import '../map/worker'
import { FullscreenControl, Map as MapLibreMap, NavigationControl, Popup } from 'maplibre-gl'
import type { GeoJSONSource, IControl, MapMouseEvent, PointLike } from 'maplibre-gl'
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react'
import type { ReactNode } from 'react'
import type { PlacedPoint } from '../data/types'
import { decodeEntities } from '../format'
import { basemapStyle, FLAT_OFFLINE_STYLE, flatStyle, MAP_FONT } from '../map/basemap'
import { radiusScale, spiralPositions } from '../map/filters'
import { groupColor, MAP_MARK, MAP_MODE, SPACE } from '../theme'
import { countryFill, markedOpacity } from './mapLayers'
import type { MapValue, Ramp } from './mapLayers'
import type { Bounds } from './regions'
import { NAMES, SHAPES } from './shapes'

const COUNTRIES = 'countries'
const BORDERS = 'country-borders'
const MARKS = 'country-marks'
const CHOSEN = 'country-chosen'
const COUNTRY_NAMES = 'country-names'
const STORIES = 'stories'
/** From this zoom on the basemap names the countries itself. */
const BASEMAP_NAMES_ZOOM = 2
/** Pixels around the pointer that still count as a hit, for a mouse and for a finger. */
const HIT_SLOP = 4
const TOUCH_SLOP = 14
/** The dots are smaller than the news map's: here the countries come first. */
const DOT_SCALE = 0.75
const CENTER: [number, number] = [14, 24]
const HOME = 'M4 11.5L12 4l8 7.5M6.5 9.5V20h11V9.5'

interface Props {
  values: MapValue[]
  ramp: Ramp
  /** Outline the countries at 50 or more. */
  marked: boolean
  /** What the values are, for the country's label: "Violence risk". */
  measure: string
  /** The news drawn over the countries, most covered first. */
  stories: PlacedPoint[]
  /** The country open in "Why?", by its numeric code. */
  chosen: string | null
  /** The region to show, null for the whole world. A new one moves the map there. */
  bounds: Readonly<Bounds> | null
  onCountry: (iso3: string) => void
  onStory: (storyId: string) => void
  /** What goes under the map, also when it fills the screen: its layers and its legend. */
  children: ReactNode
}

function storyFeatures(
  stories: PlacedPoint[],
  positions: [number, number][],
): GeoJSON.FeatureCollection {
  const radius = radiusScale(stories)
  return {
    type: 'FeatureCollection',
    features: stories.map((s, i) => ({
      type: 'Feature',
      id: i,
      geometry: { type: 'Point', coordinates: positions[i] ?? [s.lon, s.lat] },
      properties: {
        color: groupColor(s.map_colour ?? 'other', MAP_MODE),
        radius: radius(s.importance) * DOT_SCALE,
        // The most covered in front.
        order: -i,
      },
    })),
  }
}

/** A popup's text, built with text nodes: headlines come from third-party pages. */
function card(
  title: string,
  lines: (string | null)[],
  action?: { label: string; run: () => void },
): HTMLElement {
  const box = document.createElement('div')
  box.className = 'map-tooltip'
  const add = (tag: string, value: string) => {
    const el = document.createElement(tag)
    el.textContent = value
    box.append(el)
    return el
  }
  add('strong', title)
  for (const line of lines) if (line) add('div', line)
  if (action) {
    const button = add('button', action.label) as HTMLButtonElement
    button.type = 'button'
    button.addEventListener('click', action.run)
  }
  return box
}

/** How much of the world's height the map shows at most: from the Arctic to Cape Horn. */
const WORLD_HEIGHT = 0.66

/** The zoom at which the world fills the map, without Antarctica. */
function worldZoom({ clientWidth, clientHeight }: HTMLElement): number {
  return Math.log2(Math.max(clientWidth, clientHeight / WORLD_HEIGHT) / 512)
}

/** Back to the whole world, next to the zoom buttons. */
class HomeControl implements IControl {
  private container: HTMLElement | null = null

  constructor(private readonly onHome: () => void) {}

  onAdd(): HTMLElement {
    const container = document.createElement('div')
    container.className = 'maplibregl-ctrl maplibregl-ctrl-group'
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'spin-button'
    button.title = 'Show the whole world'
    button.setAttribute('aria-label', button.title)
    button.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${HOME}"/></svg>`
    button.addEventListener('click', this.onHome)
    container.append(button)
    this.container = container
    return container
  }

  onRemove() {
    this.container?.remove()
    this.container = null
  }
}

/**
 * The index's map: every country coloured by its score, with the week's conflict and protest
 * news over them. Dark in both page themes, like the news map. The countries lie under the
 * basemap's water, which cuts them at the exact coast. MapLibre owns the canvas: new data
 * repaints it and keeps the camera.
 */
export default function ScoreMap(props: Props) {
  const { values, ramp, marked, stories, chosen, bounds, children } = props
  const frame = useRef<HTMLDivElement>(null)
  const container = useRef<HTMLDivElement>(null)
  const positions = useMemo(() => spiralPositions(stories), [stories])
  const latest = useRef({ ...props, positions })
  useLayoutEffect(() => {
    latest.current = { ...props, positions }
  })
  const updaters = useRef<{
    countries: () => void
    stories: () => void
    region: () => void
  } | null>(null)

  useEffect(() => {
    if (!container.current || !frame.current) return
    // The light of the page's skeleton goes on until the countries are drawn.
    container.current.dataset.loading = ''
    const map = new MapLibreMap({
      container: container.current,
      style: basemapStyle(FLAT_OFFLINE_STYLE),
      transformStyle: flatStyle,
      center: CENTER,
      zoom: worldZoom(container.current),
      minZoom: -1,
      // The country shapes are drawn for a world map: closer, their borders show it.
      maxZoom: 7,
      pixelRatio: Math.min(window.devicePixelRatio, 2),
      fadeDuration: 150,
      attributionControl: { compact: true },
      dragRotate: false,
      // The page scrolls past the map: zooming takes Ctrl or two fingers, until full screen.
      cooperativeGestures: true,
    })
    map.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    // What the map frames, also at a new size (full screen), until the reader moves it.
    let framed: Readonly<Bounds> | 'world' | null = latest.current.bounds ?? 'world'
    const frameIt = (animate: boolean) => {
      if (framed === null) return
      const camera =
        framed === 'world'
          ? { center: CENTER, zoom: worldZoom(map.getContainer()) }
          : map.cameraForBounds([...framed], { padding: 12 })
      if (!camera) return
      if (animate) map.easeTo({ ...camera, duration: 900 })
      else map.jumpTo(camera)
    }
    frameIt(false)
    map.on('movestart', (event) => {
      if (event.originalEvent) framed = null
    })
    map.on('resize', () => {
      frameIt(false)
    })
    const home = new HomeControl(() => {
      framed = 'world'
      frameIt(true)
    })
    map.addControl(home, 'top-right')
    map.addControl(new FullscreenControl({ container: frame.current }), 'top-right')
    map.touchZoomRotate.disableRotation()

    const options = { maxWidth: '300px', className: 'story-popup' }
    const hover = new Popup({ ...options, closeButton: false, closeOnClick: false, offset: 12 })
    const pinned = new Popup({ ...options, offset: 8 })

    const paintCountries = () => {
      if (!map.getLayer(COUNTRIES)) return
      const { values, ramp, marked, chosen } = latest.current
      map.setPaintProperty(COUNTRIES, 'fill-color', countryFill(values, ramp))
      map.setPaintProperty(MARKS, 'line-opacity', marked ? markedOpacity(values) : 0)
      map.setFilter(CHOSEN, ['==', ['get', 'iso'], chosen ?? 'none'])
    }
    const paintStories = () => {
      const { stories, positions } = latest.current
      void map.getSource<GeoJSONSource>(STORIES)?.setData(storyFeatures(stories, positions))
    }

    let ready = false
    map.on('style.load', () => {
      ready = true
      delete map.getContainer().dataset.loading
      const { stories, positions } = latest.current
      map.addSource(COUNTRIES, { type: 'geojson', data: SHAPES })
      map.addSource(STORIES, { type: 'geojson', data: storyFeatures(stories, positions) })
      // Under the water, which hides what the shapes draw beyond the coast.
      const water = map.getStyle().layers.find((l) => l.type === 'fill')?.id
      const line = (id: string, color: string, width: number) => {
        map.addLayer(
          {
            id,
            type: 'line',
            source: COUNTRIES,
            layout: { 'line-join': 'round' },
            paint: { 'line-color': color, 'line-width': width },
          },
          water,
        )
      }
      map.addLayer({ id: COUNTRIES, type: 'fill', source: COUNTRIES }, water)
      line(BORDERS, SPACE.border, 0.6)
      line(MARKS, MAP_MARK, 1.2)
      line(CHOSEN, SPACE.ink, 2)
      // The bare style has no letters to write them with.
      if (map.getStyle().glyphs) {
        map.addSource(COUNTRY_NAMES, { type: 'geojson', data: NAMES })
        map.addLayer({
          id: COUNTRY_NAMES,
          type: 'symbol',
          source: COUNTRY_NAMES,
          maxzoom: BASEMAP_NAMES_ZOOM,
          layout: {
            'text-field': ['get', 'name'],
            'text-font': MAP_FONT,
            'text-size': ['interpolate', ['linear'], ['zoom'], 0, 9, 2, 11.5],
            'text-transform': 'uppercase',
            'text-max-width': 7,
            'text-padding': 3,
            'symbol-sort-key': ['get', 'order'],
          },
          paint: {
            'text-color': SPACE.labelOnColour,
            'text-halo-color': SPACE.ocean,
            'text-halo-width': 1,
          },
        })
      }
      map.addLayer({
        id: STORIES,
        type: 'circle',
        source: STORIES,
        layout: { 'circle-sort-key': ['get', 'order'] },
        paint: {
          'circle-color': ['get', 'color'],
          // Smaller on the whole world, where the dots of a region pile up.
          'circle-radius': [
            'interpolate',
            ['linear'],
            ['zoom'],
            0,
            ['*', ['get', 'radius'], 0.7],
            4,
            ['*', ['get', 'radius'], 1.4],
          ],
          // A light ring: orange alone is too close to the red of a country at risk.
          'circle-stroke-color': SPACE.ink,
          'circle-stroke-width': 0.9,
        },
      })
      paintCountries()
    })
    // Without the basemap (offline, or CARTO down) the countries still draw, on plain sea.
    map.on('error', () => {
      if (ready) return
      ready = true
      // With a transformation MapLibre waits for the style that failed.
      map.setStyle(FLAT_OFFLINE_STYLE, { diff: false, transformStyle: undefined })
    })

    let touching = false
    const onPointer = (event: PointerEvent) => {
      touching = event.pointerType === 'touch'
    }

    /** What is under the pointer: the nearest dot within reach, else the country. */
    const hit = (point: { x: number; y: number }) => {
      if (!map.getLayer(STORIES)) return null
      const slop = touching ? TOUCH_SLOP : HIT_SLOP
      const box: [PointLike, PointLike] = [
        [point.x - slop, point.y - slop],
        [point.x + slop, point.y + slop],
      ]
      const { stories, positions, values } = latest.current
      let nearest = Infinity
      let index = -1
      for (const f of map.queryRenderedFeatures(box, { layers: [STORIES] })) {
        const at = typeof f.id === 'number' ? positions[f.id] : undefined
        if (!at) continue
        const p = map.project(at)
        const distance = Math.hypot(p.x - point.x, p.y - point.y)
        if (distance < nearest || index < 0) {
          nearest = distance
          index = Number(f.id)
        }
      }
      const story = stories[index]
      const at = positions[index]
      if (story && at) return { key: story.story_id, story, at }
      const [shape] = map.queryRenderedFeatures([point.x, point.y], { layers: [COUNTRIES] })
      const iso: unknown = shape?.properties.iso
      const country = values.find((v) => v.iso_numeric !== null && v.iso_numeric === iso)
      return country ? { key: country.country_iso3, country } : null
    }
    const storyLines = (s: PlacedPoint) => [
      [s.news_type_name, s.location_name].filter(Boolean).join(' · '),
      s.source_name,
    ]

    let last: MapMouseEvent | null = null
    let request = 0
    let over: string | null = null
    const leave = () => {
      last = null
      over = null
      hover.remove()
      map.getCanvas().style.cursor = ''
    }
    const move = () => {
      request = 0
      if (!last) return
      const target = pinned.isOpen() ? null : hit(last.point)
      map.getCanvas().style.cursor = target ? 'pointer' : ''
      if (!target) {
        over = null
        hover.remove()
        return
      }
      hover.setLngLat(target.at ?? last.lngLat)
      if (target.key === over) return
      over = target.key
      hover
        .setDOMContent(
          target.story
            ? card(decodeEntities(target.story.title), storyLines(target.story))
            : card(target.country.country_name, [
                `${latest.current.measure}: ${target.country.label}`,
              ]),
        )
        .addTo(map)
    }
    map.on('mousemove', (event) => {
      if (touching) return
      last = event
      if (!request) request = requestAnimationFrame(move)
    })
    map.on('mouseout', leave)
    map.on('dragstart', leave)
    map.on('click', (event) => {
      const target = hit(event.point)
      leave()
      if (!target) return
      /** Full screen hides the rest of the page: leave it before going there. */
      const go = (then: () => void) => () => {
        pinned.remove()
        if (document.fullscreenElement) void document.exitFullscreen().then(then)
        else then()
      }
      const { onCountry, onStory, measure } = latest.current
      pinned
        .setLngLat(target.at ?? event.lngLat)
        .setDOMContent(
          target.story
            ? card(decodeEntities(target.story.title), storyLines(target.story), {
                label: 'Open the story on the news map',
                run: go(() => {
                  onStory(target.story.story_id)
                }),
              })
            : card(target.country.country_name, [`${measure}: ${target.country.label}`], {
                label: 'See why',
                run: go(() => {
                  onCountry(target.country.country_iso3)
                }),
              }),
        )
        .addTo(map)
    })
    const box = map.getContainer()
    for (const type of ['pointerdown', 'pointermove'] as const) {
      box.addEventListener(type, onPointer, { capture: true })
    }

    updaters.current = {
      countries: paintCountries,
      stories: () => {
        pinned.remove()
        leave()
        paintStories()
      },
      region: () => {
        pinned.remove()
        leave()
        framed = latest.current.bounds ?? 'world'
        frameIt(true)
      },
    }
    return () => {
      cancelAnimationFrame(request)
      for (const type of ['pointerdown', 'pointermove'] as const) {
        box.removeEventListener(type, onPointer, { capture: true })
      }
      updaters.current = null
      map.remove()
    }
  }, [])

  useEffect(() => {
    updaters.current?.countries()
  }, [values, ramp, marked, chosen])
  useEffect(() => {
    updaters.current?.stories()
  }, [stories, positions])
  useEffect(() => {
    updaters.current?.region()
  }, [bounds])

  return (
    <div className="score-map" ref={frame}>
      <div
        ref={container}
        className="story-map"
        role="region"
        aria-label={`Map of ${props.measure.toLowerCase()} and news`}
        aria-description="The same scores are in the tables at the end of this page."
      />
      {children}
    </div>
  )
}
