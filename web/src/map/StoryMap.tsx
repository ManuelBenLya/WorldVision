import 'maplibre-gl/dist/maplibre-gl.css'
import { Map as MapLibreMap, NavigationControl, Popup, setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { GeoJSONSource, MapLayerMouseEvent } from 'maplibre-gl'
import { useEffect, useLayoutEffect, useRef } from 'react'
import type { MapPoint } from '../data/types'
import type { Mode } from '../theme'
import { categoryGroup, groupColor, INK, sequentialRamp, SURFACE } from '../theme'
import { basemapStyle } from './basemap'
import type { MapView } from './filters'
import { radiusScale, spiralPositions } from './filters'

// MapLibre finds its worker next to its own module, which a bundler moves: point at it.
setWorkerUrl(workerUrl)

const STORIES = 'stories'
const DENSITY = 'density'

interface Props {
  shown: MapPoint[]
  matching: MapPoint[]
  view: MapView
  mode: Mode
  selected: string | null
  onSelect: (storyId: string) => void
}

type Collection = GeoJSON.FeatureCollection<GeoJSON.Point>

function storyFeatures(shown: MapPoint[], mode: Mode): Collection {
  const positions = spiralPositions(shown)
  const radius = radiusScale(shown)
  return {
    type: 'FeatureCollection',
    features: shown.map((p, i) => ({
      type: 'Feature',
      id: i,
      geometry: { type: 'Point', coordinates: positions[i] ?? [p.lon, p.lat] },
      properties: {
        story_id: p.story_id,
        title: p.title,
        detail: [p.category_name, p.location_name].filter(Boolean).join(' · '),
        source: p.source_name ?? '',
        color: groupColor(categoryGroup(p.category_key), mode),
        radius: radius(p.importance),
      },
    })),
  }
}

function densityFeatures(matching: MapPoint[]): Collection {
  return {
    type: 'FeatureCollection',
    features: matching.map((p) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [p.lon, p.lat] },
      properties: { weight: p.importance },
    })),
  }
}

function tooltip(properties: Record<string, unknown>): HTMLElement {
  // Built with text nodes: headlines come from third-party pages.
  const box = document.createElement('div')
  box.className = 'map-tooltip'
  for (const [tag, key] of [
    ['strong', 'title'],
    ['div', 'detail'],
    ['div', 'source'],
  ] as const) {
    const value = properties[key]
    if (typeof value === 'string' && value) {
      const el = document.createElement(tag)
      el.textContent = value
      box.append(el)
    }
  }
  return box
}

/**
 * The story map. MapLibre owns the canvas: React hands it data, and the map keeps its
 * camera when stories, filters or the run change (only the sources' data is replaced).
 */
export function StoryMap({ shown, matching, view, mode, selected, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const latest = useRef({ shown, matching, view, mode, selected, onSelect })
  useLayoutEffect(() => {
    latest.current = { shown, matching, view, mode, selected, onSelect }
  })
  const selectedFeature = useRef<number | null>(null)
  const updaters = useRef<{ applyView: () => void; applySelection: () => void } | null>(null)

  // Create the map once.
  useEffect(() => {
    if (!container.current) return
    const map = new MapLibreMap({
      container: container.current,
      style: basemapStyle(latest.current.mode),
      center: [12, 25],
      zoom: 1.1,
      minZoom: 0.5,
      maxZoom: 14,
      attributionControl: { compact: true },
      dragRotate: false,
    })
    map.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    map.touchZoomRotate.disableRotation()
    mapRef.current = map
    const popup = new Popup({ closeButton: false, closeOnClick: false, maxWidth: '320px' })
    let hovered: number | null = null

    const install = () => {
      const { shown: s, matching: m, mode: md } = latest.current
      map.addSource(STORIES, { type: 'geojson', data: storyFeatures(s, md) })
      map.addSource(DENSITY, { type: 'geojson', data: densityFeatures(m) })
      map.addLayer({
        id: DENSITY,
        type: 'heatmap',
        source: DENSITY,
        paint: {
          'heatmap-weight': ['/', ['get', 'weight'], 10],
          'heatmap-radius': 25,
          'heatmap-opacity': 0.85,
          'heatmap-color': [
            'interpolate',
            ['linear'],
            ['heatmap-density'],
            0,
            'rgba(0,0,0,0)',
            ...sequentialRamp(md)
              .slice(1)
              .flatMap((color, i, ramp) => [(i + 1) / ramp.length, color]),
          ],
        },
      })
      map.addLayer({
        id: STORIES,
        type: 'circle',
        source: STORIES,
        paint: {
          'circle-color': ['get', 'color'],
          'circle-opacity': 0.85,
          'circle-radius': [
            '+',
            ['get', 'radius'],
            ['case', ['boolean', ['feature-state', 'hover'], false], 2, 0],
          ],
          'circle-stroke-color': [
            'case',
            ['boolean', ['feature-state', 'selected'], false],
            INK[md],
            SURFACE[md],
          ],
          'circle-stroke-width': ['case', ['boolean', ['feature-state', 'selected'], false], 3, 1],
        },
      })
      applyView()
      selectedFeature.current = null
      applySelection()
    }

    const applyView = () => {
      const density = latest.current.view === 'density'
      map.setLayoutProperty(STORIES, 'visibility', density ? 'none' : 'visible')
      map.setLayoutProperty(DENSITY, 'visibility', density ? 'visible' : 'none')
    }

    const applySelection = () => {
      if (selectedFeature.current !== null) {
        map.setFeatureState({ source: STORIES, id: selectedFeature.current }, { selected: false })
      }
      const index = latest.current.shown.findIndex((p) => p.story_id === latest.current.selected)
      selectedFeature.current = index >= 0 ? index : null
      if (index >= 0) map.setFeatureState({ source: STORIES, id: index }, { selected: true })
    }

    map.on('style.load', install)
    map.on('mousemove', STORIES, (event: MapLayerMouseEvent) => {
      const feature = event.features?.[0]
      if (!feature || typeof feature.id !== 'number') return
      if (hovered !== null) map.setFeatureState({ source: STORIES, id: hovered }, { hover: false })
      hovered = feature.id
      map.setFeatureState({ source: STORIES, id: hovered }, { hover: true })
      map.getCanvas().style.cursor = 'pointer'
      popup.setLngLat(event.lngLat).setDOMContent(tooltip(feature.properties)).addTo(map)
    })
    map.on('mouseleave', STORIES, () => {
      if (hovered !== null) map.setFeatureState({ source: STORIES, id: hovered }, { hover: false })
      hovered = null
      map.getCanvas().style.cursor = ''
      popup.remove()
    })
    map.on('click', STORIES, (event: MapLayerMouseEvent) => {
      const storyId: unknown = event.features?.[0]?.properties.story_id
      if (typeof storyId === 'string') latest.current.onSelect(storyId)
    })

    // Expose the updaters to the effects below.
    updaters.current = { applyView, applySelection }
    return () => {
      popup.remove()
      map.remove()
      mapRef.current = null
    }
  }, [])

  // New stories or colours: replace the data, keep the camera.
  useEffect(() => {
    const map = mapRef.current
    const source = map?.getSource<GeoJSONSource>(STORIES)
    if (!map || !source) return
    void source.setData(storyFeatures(shown, mode)).then(() => updaters.current?.applySelection())
  }, [shown, mode])

  useEffect(() => {
    void mapRef.current?.getSource<GeoJSONSource>(DENSITY)?.setData(densityFeatures(matching))
  }, [matching])

  useEffect(() => {
    if (mapRef.current?.getLayer(STORIES)) updaters.current?.applyView()
  }, [view])

  useEffect(() => {
    if (mapRef.current?.getLayer(STORIES)) updaters.current?.applySelection()
  }, [selected])

  // A new basemap drops every layer; style.load puts them back.
  const firstMode = useRef(mode)
  useEffect(() => {
    if (mode === firstMode.current) return
    firstMode.current = mode
    mapRef.current?.setStyle(basemapStyle(mode), { diff: false })
  }, [mode])

  return (
    <div ref={container} className="story-map" aria-label="Map of news stories" role="region" />
  )
}
