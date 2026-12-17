import 'maplibre-gl/dist/maplibre-gl.css'
import { Map as MapLibreMap, NavigationControl, Popup, setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { GeoJSONSource, PointLike } from 'maplibre-gl'
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react'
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
import { Ripples } from './ripple'
import { idleSpin } from './spin'

// MapLibre finds its worker next to its own module, which a bundler moves: point at it.
setWorkerUrl(workerUrl)

const STORIES = 'stories'
const GLOW = 'stories-glow'
const DENSITY = 'density'
/** Pixels around the pointer that still count as a hit: targets larger than the dots. */
const HIT_SLOP = 5

interface Props {
  /** The stories to draw: only those with a point. */
  shown: PlacedPoint[]
  matching: MapPoint[]
  view: MapView
  colouring: Colouring
  selected: string | null
  onSelect: (storyId: string) => void
}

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
 * markers animated by CSS (ripple.ts); the globe turns slowly while idle (spin.ts).
 */
export function StoryMap({ shown, matching, view, colouring, selected, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const drawn = useMemo(() => layout(shown, colouring), [shown, colouring])
  const latest = useRef({ shown, drawn, matching, view, selected, onSelect })
  useLayoutEffect(() => {
    latest.current = { shown, drawn, matching, view, selected, onSelect }
  })
  const updaters = useRef<{
    applyStories: () => void
    applyView: () => void
    applySelection: () => void
    applyDensity: () => void
  } | null>(null)

  // Create the map once.
  useEffect(() => {
    if (!container.current) return
    const map = new MapLibreMap({
      container: container.current,
      style: basemapStyle(),
      transformStyle: spaceStyle,
      center: [12, 22],
      zoom: 1.9,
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
    const spin = idleSpin(map, () => latest.current.selected === null)
    let hovered: number | null = null
    let selectedFeature: number | null = null
    let densityStale = true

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
      applySelection()
    }

    const applyStories = () => {
      clearHover()
      const { shown: s, drawn } = latest.current
      void map
        .getSource<GeoJSONSource>(STORIES)
        ?.setData(storyFeatures(s, drawn))
        .then(applySelection)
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
      const { shown: s, drawn, selected: storyId } = latest.current
      const index = storyId === null ? -1 : s.findIndex((p) => p.story_id === storyId)
      const target = drawn[index]
      selectedFeature = target ? index : null
      ripples.select(target ?? null)
      if (!target) return
      map.setFeatureState({ source: STORIES, id: index }, { selected: true })
      spin.interrupt()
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

    function clearHover() {
      if (hovered !== null) map.setFeatureState({ source: STORIES, id: hovered }, { hover: false })
      hovered = null
      ripples.leave()
      popup.remove()
      map.getCanvas().style.cursor = ''
    }

    /** The index of the story drawn nearest the pointer, within HIT_SLOP of its dot. */
    const storyAt = (point: { x: number; y: number }): number | null => {
      if (latest.current.view === 'density' || !map.getLayer(STORIES)) return null
      const box: [PointLike, PointLike] = [
        [point.x - HIT_SLOP, point.y - HIT_SLOP],
        [point.x + HIT_SLOP, point.y + HIT_SLOP],
      ]
      let best: number | null = null
      let bestDistance = Infinity
      for (const feature of map.queryRenderedFeatures(box, { layers: [STORIES] })) {
        const d = typeof feature.id === 'number' ? latest.current.drawn[feature.id] : undefined
        if (!d) continue
        const p = map.project(d.at)
        const distance = Math.hypot(p.x - point.x, p.y - point.y)
        if (distance > d.radius + HIT_SLOP || !onNearSide(map, d.at)) continue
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
      pointer = event.point
      if (!frame) frame = requestAnimationFrame(onFrame)
    })
    map.getCanvas().addEventListener('mouseleave', onLeave)
    map.on('click', (event) => {
      const index = storyAt(event.point)
      const story = index === null ? undefined : latest.current.shown[index]
      const d = index === null ? undefined : latest.current.drawn[index]
      if (!story || !d) return
      ripples.splash(d.at, d.color, d.radius)
      latest.current.onSelect(story.story_id)
    })
    map.on('style.load', install)

    updaters.current = { applyStories, applyView, applySelection, applyDensity }
    return () => {
      cancelAnimationFrame(frame)
      map.getCanvas().removeEventListener('mouseleave', onLeave)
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
  useEffect(() => {
    if (mapRef.current?.getLayer(STORIES)) updaters.current?.applySelection()
  }, [selected])

  return (
    <div ref={container} className="story-map" aria-label="Map of news stories" role="region" />
  )
}
