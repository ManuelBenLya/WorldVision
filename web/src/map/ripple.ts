import { Marker } from 'maplibre-gl'
import type { LngLatLike, Map as MapLibreMap } from 'maplibre-gl'

/**
 * Water-drop ripples on the globe. Each effect is a MapLibre marker laid flat on the
 * surface (pitch and rotation aligned with the map), holding rings that CSS animates with
 * `transform` and `opacity` only: the browser's compositor runs them, so neither the map
 * nor React redraws anything while they play. Styles live in styles.css (`.ripple`).
 */

/** How far a ring grows, as a multiple of the dot's diameter. The CSS keyframes start at
 *  about 1 / scale (`ripple` 0.15, `splash` 0.1): keep them in sync. */
export const RIPPLE_SCALE = 7
export const SPLASH_SCALE = 10
/** A story cited by the chat and opened from its answer: wider rings, which `focus`
 *  starts at about 1 / FOCUS_SCALE (0.06). The radius is at least FOCUS_MIN_RADIUS, so a
 *  small or undrawn story still gets a pulse that is easy to find. */
export const FOCUS_SCALE = 16
export const FOCUS_MIN_RADIUS = 5

type Kind = 'hover' | 'splash' | 'selected' | 'focus'

const RINGS: Record<Kind, number> = { hover: 3, splash: 2, selected: 1, focus: 3 }
const SCALES: Record<Kind, number> = {
  hover: RIPPLE_SCALE,
  splash: SPLASH_SCALE,
  selected: RIPPLE_SCALE,
  focus: FOCUS_SCALE,
}

function rippleElement(kind: Kind, color: string, radius: number): HTMLElement {
  const scale = SCALES[kind]
  // MapLibre sets the marker element's transform and opacity (it hides markers on the far
  // side of the globe), so the rings live in an inner box with a fade of its own.
  const marker = document.createElement('div')
  marker.className = 'ripple'
  marker.setAttribute('aria-hidden', 'true')
  const rings = document.createElement('div')
  rings.className = `ripple-rings ripple-${kind}`
  // The rings are drawn at their final size and scaled down: their stroke is fine at the
  // start and widens as they spread, like a wave.
  rings.style.setProperty('--ripple-color', color)
  rings.style.setProperty('--ripple-size', `${Math.round(2 * radius * scale)}px`)
  for (let i = 0; i < RINGS[kind]; i++) rings.append(document.createElement('span'))
  marker.append(rings)
  return marker
}

function flatMarker(element: HTMLElement, at: LngLatLike): Marker {
  return new Marker({
    element,
    pitchAlignment: 'map',
    rotationAlignment: 'map',
    // Hidden, not dimmed, on the far side of the globe.
    opacityWhenCovered: '0',
  }).setLngLat(at)
}

export class Ripples {
  private hovered: { key: string; marker: Marker } | null = null
  private selected: Marker | null = null

  constructor(private readonly map: MapLibreMap) {}

  /** Rings keep falling on the point under the pointer; `key` identifies that point. */
  hover(key: string, at: LngLatLike, color: string, radius: number): void {
    if (this.hovered?.key === key) return
    this.leave()
    const marker = flatMarker(rippleElement('hover', color, radius), at).addTo(this.map)
    this.hovered = { key, marker }
  }

  /** The pointer left the point: its rings fade out. */
  leave(): void {
    if (!this.hovered) return
    const { marker } = this.hovered
    this.hovered = null
    marker.getElement().classList.add('ripple-leaving')
    setTimeout(() => marker.remove(), 220)
  }

  /** One larger splash, on a click. */
  splash(at: LngLatLike, color: string, radius: number): void {
    const element = rippleElement('splash', color, radius)
    const marker = flatMarker(element, at).addTo(this.map)
    let pending = RINGS.splash
    element.addEventListener('animationend', () => {
      pending -= 1
      if (pending === 0) marker.remove()
    })
    // Reduced motion plays no animation, so animationend never fires.
    setTimeout(() => marker.remove(), 1500)
  }

  /** A slow pulse on the selected story, a wider one (`focus`) on a story opened from the
   *  chat's answer, or none. */
  select(
    target: { at: LngLatLike; color: string; radius: number } | null,
    kind: 'selected' | 'focus' = 'selected',
  ): void {
    this.selected?.remove()
    this.selected = target
      ? flatMarker(rippleElement(kind, target.color, target.radius), target.at).addTo(this.map)
      : null
  }

  remove(): void {
    this.hovered?.marker.remove()
    this.hovered = null
    this.select(null)
  }
}
