import './worker'
import { Map as MapLibreMap, Marker, NavigationControl, Popup } from 'maplibre-gl'
import type { GeoJSONSource, PointLike } from 'maplibre-gl'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Cited } from '../ask/useAsk'
import type { MapPoint, PlacedPoint } from '../data/types'
import { hasPoint } from '../data/types'
import { relatedHeadlines } from '../format'
import type { Colouring } from '../theme'
import {
  groupColor,
  isHollow,
  MAP_MODE,
  sequentialRamp,
  SPACE,
  storyGroup,
  storyTypeLabel,
} from '../theme'
import { basemapStyle, spaceStyle } from './basemap'
import type { MapView } from './filters'
import { radiusScale, spiralPositions } from './filters'
import { GLOBE_CENTER, startZoom } from './globe'
import { GlobePreview } from './GlobePreview'
import { FOCUS_MIN_RADIUS, Ripples } from './ripple'
import type { Cover } from './sheet'
import { idleSpin, reducedMotion } from './spin'
import { SpinControl } from './spinControl'

const STORIES = 'stories'
const GLOW = 'stories-glow'
const DENSITY = 'density'
/** Pixels around the pointer that still count as a hit: targets larger than the dots. */
const HIT_SLOP = 5
/** The same for a finger, which covers the dot it aims at. */
const TOUCH_SLOP = 16
/** Opening a story from the chat's answer zooms in at least this far. */
const FOCUS_ZOOM = 3.2
/** Pixels between a cited story's point and the bottom of its number. */
const CITE_LIFT = 7

interface Props {
  /** The stories to draw: only those with a point. */
  shown: PlacedPoint[]
  matching: MapPoint[]
  view: MapView
  colouring: Colouring
  selected: string | null
  onSelect: (storyId: string) => void
  /** The stories the chat's answer cites, numbered as in the answer. Drawn whatever the
   *  filters, at their own position; selecting one flies to it with a wider pulse. */
  cited?: Cited[]
  /** The part of the map under a phone's sheet and buttons, for the map's size: the camera
   *  centres the globe, and the open story, in the rest. */
  cover?: ((width: number, height: number) => Cover) | undefined
}

const NO_CITATIONS: Cited[] = []

type Collection = GeoJSON.FeatureCollection<GeoJSON.Point>
type Position = [number, number]

/** Grey news types are drawn smaller and under the coloured ones, which stay in front. */
const GREY_SCALE = 0.7
/** A ring needs room to read as a ring: never smaller than this radius (px). */
const RING_MIN_RADIUS = 4

/** Where and how each story is drawn: its spiral position, colour, radius and layer. */
interface Drawn {
  id: number
  at: Position
  color: string
  radius: number
  coloured: boolean
  /** Drawn as a ring (TYPE_MARKS): the less frequent types. */
  hollow: boolean
}

function layout(shown: PlacedPoint[], colouring: Colouring): Drawn[] {
  const positions = spiralPositions(shown)
  const radius = radiusScale(shown)
  return shown.map((p, i) => {
    const group = storyGroup(p, colouring)
    const coloured = group !== 'other'
    const hollow = isHollow(group)
    const r = radius(p.importance) * (coloured ? 1 : GREY_SCALE)
    return {
      id: i,
      at: positions[i] ?? [p.lon, p.lat],
      color: groupColor(group, MAP_MODE),
      radius: hollow ? Math.max(r, RING_MIN_RADIUS) : r,
      coloured,
      hollow,
    }
  })
}

function storyFeatures(shown: PlacedPoint[], drawn: Drawn[]): Collection {
  return {
    type: 'FeatureCollection',
    features: shown.map((p, i) => {
      const d = drawn[i] ?? {
        at: [p.lon, p.lat],
        color: SPACE.ink,
        radius: 4,
        coloured: false,
        hollow: false,
      }
      return {
        type: 'Feature',
        id: i,
        geometry: { type: 'Point', coordinates: d.at },
        properties: {
          story_id: p.story_id,
          color: d.color,
          radius: d.radius,
          layer: d.coloured ? 1 : 0,
          hollow: d.hollow,
        },
      }
    }),
  }
}

function densityFeatures(matching: MapPoint[]): Collection {
  return {
    type: 'FeatureCollection',
    features: matching.filter(hasPoint).map((p) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [p.lon, p.lat] },
      properties: { weight: p.importance },
    })),
  }
}

function tooltip(story: MapPoint): HTMLElement {
  // Built with text nodes: headlines come from third-party pages.
  const box = document.createElement('div')
  box.className = 'map-tooltip'
  const lines: [string, string | null][] = [
    ['strong', story.title],
    [
      'div',
      [storyTypeLabel(story), story.topic_name, story.location_name].filter(Boolean).join(' · '),
    ],
    ['div', story.source_name],
    ['div', relatedHeadlines(story.n_stories)],
  ]
  for (const [tag, value] of lines) {
    if (value) {
      const el = document.createElement(tag)
      el.textContent = value
      box.append(el)
    }
  }
  return box
}

/** Degrees of arc between two points on the sphere. */
function arcDegrees([lng1, lat1]: Position, [lng2, lat2]: Position): number {
  const rad = Math.PI / 180
  const cos =
    Math.sin(lat1 * rad) * Math.sin(lat2 * rad) +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.cos((lng2 - lng1) * rad)
  return Math.acos(Math.min(1, Math.max(-1, cos))) / rad
}

/**
 * Whether a point is on the near side of the globe. MapLibre's queryRenderedFeatures also
 * returns circles on the far side, at screen positions off the globe: a point is visible
 * when the surface drawn at its projected pixel is the point itself.
 */
function onNearSide(map: MapLibreMap, at: Position): boolean {
  const back = map.unproject(map.project(at))
  return arcDegrees([back.lng, back.lat], at) < 1
}

/**
 * The story map: a dark globe in space, whatever the page theme. MapLibre owns the
 * canvas: React hands it data, and the map keeps its camera when stories, filters or the
 * run change (only the sources' data is replaced). Hover and click effects are DOM
 * markers animated by CSS (ripple.ts); the globe turns slowly while idle (spin.ts). Until
 * MapLibre draws, a preview of the globe stands in its place.
 */
export function StoryMap({
  shown,
  matching,
  view,
  colouring,
  selected,
  onSelect,
  cited = NO_CITATIONS,
  cover,
}: Props) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const [preview, setPreview] = useState<'shown' | 'leaving' | 'gone'>('shown')
  const drawn = useMemo(() => layout(shown, colouring), [shown, colouring])
  const latest = useRef({ shown, drawn, matching, view, selected, onSelect, cited, cover })
  useLayoutEffect(() => {
    latest.current = { shown, drawn, matching, view, selected, onSelect, cited, cover }
  })
  const updaters = useRef<{
    applyStories: () => void
    applyView: () => void
    applySelection: () => void
    applyDensity: () => void
    applyCited: () => void
    applyCover: () => void
  } | null>(null)

  // Create the map once.
  useEffect(() => {
    if (!container.current) return
    const map = new MapLibreMap({
      container: container.current,
      style: basemapStyle(),
      transformStyle: spaceStyle,
      center: GLOBE_CENTER,
      zoom: startZoom(container.current.clientWidth),
      minZoom: 0.8,
      maxZoom: 14,
      // Sharp on high-density screens without drawing 9x the pixels on a 3x phone.
      pixelRatio: Math.min(window.devicePixelRatio, 2),
      fadeDuration: 150,
      attributionControl: { compact: true },
      dragRotate: false,
      renderWorldCopies: false,
    })
    map.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    map.touchZoomRotate.disableRotation()
    mapRef.current = map

    const popup = new Popup({
      closeButton: false,
      closeOnClick: false,
      maxWidth: '320px',
      className: 'story-popup',
    })
    const ripples = new Ripples(map)
    const spinControl = new SpinControl((paused) => {
      if (paused) spin.interrupt()
      else spin.start()
    })
    // Whoever asks the system for less motion never sees it turn: nothing to stop.
    if (!reducedMotion()) map.addControl(spinControl, 'top-right')
    const spin = idleSpin(map, () => latest.current.selected === null && !spinControl.paused)
    let citeMarkers: { cite: Cited; marker: Marker }[] = []
    // The cited story the camera last flew to: a data refresh does not fly there again.
    let flownTo: string | null = null
    let hovered: number | null = null
    let selectedFeature: number | null = null
    let densityStale = true
    // The open story a phone's camera last centred: a data refresh does not do it again.
    let centred: string | null = null
    /** What the sheet covers now, or null on a wide screen, where nothing covers the map. */
    const covered = (): Cover | null => {
      const { clientWidth, clientHeight } = map.getContainer()
      return latest.current.cover?.(clientWidth, clientHeight) ?? null
    }
    let padding = covered()
    if (padding) map.setPadding(padding)

    const install = () => {
      const { shown: s, drawn } = latest.current
      map.addSource(STORIES, { type: 'geojson', data: storyFeatures(s, drawn) })
      map.addSource(DENSITY, { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      densityStale = true
      map.addLayer({
        id: DENSITY,
        type: 'heatmap',
        source: DENSITY,
        paint: {
          // Importance's median is about 1.2 and its top about 5: a typical story weighs 0.4.
          'heatmap-weight': ['/', ['get', 'weight'], 3],
          'heatmap-radius': 25,
          'heatmap-opacity': 0.85,
          'heatmap-color': [
            'interpolate',
            ['linear'],
            ['heatmap-density'],
            0,
            'rgba(0,0,0,0)',
            ...sequentialRamp(MAP_MODE)
              .slice(1)
              .flatMap((color, i, ramp) => [(i + 1) / ramp.length, color]),
          ],
        },
      })
      // A soft glow under each dot, then the dot: both lie on the globe's surface.
      map.addLayer({
        id: GLOW,
        type: 'circle',
        source: STORIES,
        layout: { 'circle-sort-key': ['get', 'layer'] },
        paint: {
          'circle-color': ['get', 'color'],
          'circle-radius': ['*', ['get', 'radius'], 2.6],
          'circle-blur': 1,
          'circle-opacity': ['case', ['==', ['get', 'layer'], 1], 0.32, 0.12],
          'circle-pitch-alignment': 'map',
        },
      })
      map.addLayer({
        id: STORIES,
        type: 'circle',
        source: STORIES,
        layout: { 'circle-sort-key': ['get', 'layer'] },
        paint: {
          'circle-color': ['get', 'color'],
          'circle-opacity': ['case', ['boolean', ['get', 'hollow'], false], 0.12, 0.95],
          'circle-radius': [
            '+',
            ['get', 'radius'],
            ['case', ['boolean', ['feature-state', 'hover'], false], 1.5, 0],
          ],
          'circle-stroke-color': [
            'case',
            ['boolean', ['feature-state', 'selected'], false],
            SPACE.ink,
            ['boolean', ['get', 'hollow'], false],
            ['get', 'color'],
            SPACE.ocean,
          ],
          'circle-stroke-width': [
            'case',
            ['boolean', ['feature-state', 'selected'], false],
            2.5,
            ['boolean', ['get', 'hollow'], false],
            2,
            0.75,
          ],
          'circle-pitch-alignment': 'map',
        },
      })
      applyView()
      selectedFeature = null
      applyCited()
    }

    const applyStories = () => {
      clearHover()
      const { shown: s, drawn } = latest.current
      void map
        .getSource<GeoJSONSource>(STORIES)
        ?.setData(storyFeatures(s, drawn))
        .then(() => {
          for (const { cite, marker } of citeMarkers) marker.setLngLat(citedAt(cite))
          applySelection()
        })
    }

    // The heatmap's data is only sent to MapLibre while the density view is on.
    const applyDensity = () => {
      if (latest.current.view !== 'density') {
        densityStale = true
        return
      }
      densityStale = false
      void map.getSource<GeoJSONSource>(DENSITY)?.setData(densityFeatures(latest.current.matching))
    }

    const applyView = () => {
      const density = latest.current.view === 'density'
      if (density && densityStale) applyDensity()
      if (density) clearHover()
      map.setLayoutProperty(STORIES, 'visibility', density ? 'none' : 'visible')
      map.setLayoutProperty(GLOW, 'visibility', density ? 'none' : 'visible')
      map.setLayoutProperty(DENSITY, 'visibility', density ? 'visible' : 'none')
    }

    const applySelection = () => {
      if (selectedFeature !== null) {
        map.setFeatureState({ source: STORIES, id: selectedFeature }, { selected: false })
      }
      const { shown: s, drawn, selected: storyId, cited } = latest.current
      const index = storyId === null ? -1 : s.findIndex((p) => p.story_id === storyId)
      const target = drawn[index]
      selectedFeature = target ? index : null
      if (target) map.setFeatureState({ source: STORIES, id: index }, { selected: true })
      for (const { cite, marker } of citeMarkers) {
        marker.getElement().classList.toggle('cite-marker-active', cite.story_id === storyId)
      }
      // Opened from the chat's answer: fly there, drawn or not, with a wider pulse.
      const cite = cited.find((c) => c.story_id === storyId)
      if (cite) {
        const at = target?.at ?? cite.at
        ripples.select(
          {
            at,
            color: target?.color ?? SPACE.ink,
            radius: Math.max(target?.radius ?? 0, FOCUS_MIN_RADIUS),
          },
          'focus',
        )
        if (flownTo !== cite.story_id) {
          flownTo = cite.story_id
          centred = cite.story_id
          spin.interrupt()
          map.flyTo({
            center: at,
            zoom: Math.max(map.getZoom(), FOCUS_ZOOM),
            duration: 1400,
            ...(padding && { padding }),
          })
        }
        return
      }
      flownTo = null
      ripples.select(target ?? null)
      if (!target) {
        centred = null
        return
      }
      spin.interrupt()
      if (padding) {
        if (centred === storyId) return
        centred = storyId
        map.easeTo({ center: target.at, padding, duration: 700 })
        return
      }
      // Chosen from the list on the far side of the globe: turn it into view.
      const center = map.getCenter()
      const point = map.project(target.at)
      const { clientWidth: width, clientHeight: height } = map.getContainer()
      const offscreen = point.x < 0 || point.y < 0 || point.x > width || point.y > height
      const far = arcDegrees([center.lng, center.lat], target.at) > 60
      if (offscreen || far || !onNearSide(map, target.at)) {
        map.easeTo({ center: target.at, duration: 900 })
      }
    }

    // The sheet moved: the globe follows into the part it leaves free, with the open story
    // in the middle when that part shrinks.
    const applyCover = () => {
      const next = covered()
      const shrinks = (next?.bottom ?? 0) > (padding?.bottom ?? 0)
      const { drawn, shown: s, selected: storyId } = latest.current
      const target = drawn[storyId === null ? -1 : s.findIndex((p) => p.story_id === storyId)]
      const same =
        next?.top === padding?.top &&
        next?.bottom === padding?.bottom &&
        next?.right === padding?.right
      padding = next
      if (same) return
      spin.interrupt()
      map.easeTo({
        padding: next ?? { top: 0, bottom: 0, left: 0, right: 0 },
        ...(target && shrinks && { center: target.at }),
        duration: 300,
      })
    }

    /** Where a cited story is drawn: its dot's spiral position, or its own point when the
     *  filters leave it out. */
    const citedAt = (cite: Cited): Position => {
      const { shown: s, drawn } = latest.current
      return drawn[s.findIndex((p) => p.story_id === cite.story_id)]?.at ?? cite.at
    }

    // The chat's numbered stories: upright DOM markers just above their dots, hidden on
    // the far side.
    const applyCited = () => {
      for (const { marker } of citeMarkers) marker.remove()
      citeMarkers = latest.current.cited.map((cite) => {
        const element = document.createElement('button')
        element.type = 'button'
        element.className = 'cite-marker'
        element.textContent = String(cite.n)
        element.setAttribute('aria-label', `Story ${String(cite.n)} of the answer`)
        element.addEventListener('click', () => {
          latest.current.onSelect(cite.story_id)
        })
        const marker = new Marker({
          element,
          anchor: 'bottom',
          offset: [0, -CITE_LIFT],
          opacityWhenCovered: '0',
        })
        return { cite, marker: marker.setLngLat(citedAt(cite)).addTo(map) }
      })
      applySelection()
    }

    function clearHover() {
      if (hovered !== null) map.setFeatureState({ source: STORIES, id: hovered }, { hover: false })
      hovered = null
      ripples.leave()
      popup.remove()
      map.getCanvas().style.cursor = ''
    }

    // A finger has no hover: the browser still sends a mouse move with each tap.
    let touching = false
    const onPointer = (event: PointerEvent) => {
      touching = event.pointerType === 'touch'
    }

    /** The index of the story drawn nearest the pointer, within reach of its dot. */
    const storyAt = (point: { x: number; y: number }): number | null => {
      if (latest.current.view === 'density' || !map.getLayer(STORIES)) return null
      const slop = touching ? TOUCH_SLOP : HIT_SLOP
      const box: [PointLike, PointLike] = [
        [point.x - slop, point.y - slop],
        [point.x + slop, point.y + slop],
      ]
      let best: number | null = null
      let bestDistance = Infinity
      for (const feature of map.queryRenderedFeatures(box, { layers: [STORIES] })) {
        const d = typeof feature.id === 'number' ? latest.current.drawn[feature.id] : undefined
        if (!d) continue
        const p = map.project(d.at)
        const distance = Math.hypot(p.x - point.x, p.y - point.y)
        if (distance > d.radius + slop || !onNearSide(map, d.at)) continue
        if (distance < bestDistance) {
          best = d.id
          bestDistance = distance
        }
      }
      return best
    }

    // Pointer moves are handled once per frame, and only a change of story does any work.
    let pointer: { x: number; y: number } | null = null
    let frame = 0
    const onFrame = () => {
      frame = 0
      if (!pointer) return
      const index = storyAt(pointer)
      if (index === hovered) return
      clearHover()
      const story = index === null ? undefined : latest.current.shown[index]
      const d = index === null ? undefined : latest.current.drawn[index]
      if (index === null || !story || !d) return
      hovered = index
      spin.interrupt() // a story under the pointer holds the globe still
      map.setFeatureState({ source: STORIES, id: index }, { hover: true })
      map.getCanvas().style.cursor = 'pointer'
      ripples.hover(story.story_id, d.at, d.color, d.radius)
      popup
        .setLngLat(d.at)
        // Clear of most of the ripple, which spreads RIPPLE_SCALE times the dot's size.
        .setOffset(d.radius * 4 + 6)
        .setDOMContent(tooltip(story))
        .addTo(map)
    }
    const onLeave = () => {
      pointer = null
      clearHover()
    }
    map.on('mousemove', (event) => {
      if (touching) return
      pointer = event.point
      if (!frame) frame = requestAnimationFrame(onFrame)
    })
    map.getCanvas().addEventListener('mouseleave', onLeave)
    for (const type of ['pointerdown', 'pointermove'] as const) {
      map.getContainer().addEventListener(type, onPointer, { capture: true })
    }
    map.on('resize', applyCover)
    map.on('click', (event) => {
      // A numbered marker handles its own clicks.
      const target = event.originalEvent.target
      if (target instanceof Element && target.closest('.cite-marker')) return
      const index = storyAt(event.point)
      const story = index === null ? undefined : latest.current.shown[index]
      const d = index === null ? undefined : latest.current.drawn[index]
      if (!story || !d) return
      ripples.splash(d.at, d.color, d.radius)
      latest.current.onSelect(story.story_id)
    })
    map.on('style.load', install)
    const endPreview = () => {
      setPreview((current) => (current === 'shown' ? 'leaving' : current))
    }
    map.once('style.load', () => {
      map.once('render', endPreview)
    })
    // Without a basemap there is nothing to wait for.
    map.once('error', endPreview)

    updaters.current = {
      applyStories,
      applyView,
      applySelection,
      applyDensity,
      applyCited,
      applyCover,
    }
    return () => {
      cancelAnimationFrame(frame)
      for (const { marker } of citeMarkers) marker.remove()
      map.getCanvas().removeEventListener('mouseleave', onLeave)
      for (const type of ['pointerdown', 'pointermove'] as const) {
        map.getContainer().removeEventListener(type, onPointer, { capture: true })
      }
      spin.dispose()
      ripples.remove()
      popup.remove()
      map.remove()
      mapRef.current = null
    }
  }, [])

  // New stories or colours: replace the data, keep the camera.
  useEffect(() => {
    if (mapRef.current?.getSource(STORIES)) updaters.current?.applyStories()
  }, [drawn])
  useEffect(() => {
    if (mapRef.current?.getLayer(DENSITY)) updaters.current?.applyDensity()
  }, [matching])
  useEffect(() => {
    if (mapRef.current?.getLayer(STORIES)) updaters.current?.applyView()
  }, [view])
  // Before the selection, whose camera move goes to the part the sheet leaves free.
  useEffect(() => {
    updaters.current?.applyCover()
  }, [cover])
  useEffect(() => {
    if (mapRef.current?.getLayer(STORIES)) updaters.current?.applySelection()
  }, [selected])
  useEffect(() => {
    if (mapRef.current?.getLayer(STORIES)) updaters.current?.applyCited()
  }, [cited])

  return (
    <>
      <div
        ref={container}
        className="story-map"
        role="region"
        aria-label="Map of news stories"
        aria-description="A globe with a point per story. The same stories are in the list and the table of this page."
      />
      {preview !== 'gone' && (
        <GlobePreview
          cover={cover}
          leaving={preview === 'leaving'}
          onGone={() => {
            setPreview('gone')
          }}
        />
      )}
    </>
  )
}
