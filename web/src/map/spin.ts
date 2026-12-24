import type { Map as MapLibreMap } from 'maplibre-gl'

/** Seconds without interaction before the globe starts turning. */
export const IDLE_MS = 8000
/** Degrees of longitude per second at world zoom; slower as the camera nears the ground. */
export const DEGREES_PER_SECOND = 4
/** Above this zoom the globe stays still. */
export const MAX_SPIN_ZOOM = 3
const FULL_SPEED_ZOOM = 1.5

/** Degrees the globe turns in one second at `zoom`. */
export function spinStep(zoom: number): number {
  if (zoom >= MAX_SPIN_ZOOM) return 0
  if (zoom <= FULL_SPEED_ZOOM) return DEGREES_PER_SECOND
  return (DEGREES_PER_SECOND * (MAX_SPIN_ZOOM - zoom)) / (MAX_SPIN_ZOOM - FULL_SPEED_ZOOM)
}

export const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/**
 * Turns the globe slowly while nobody touches it, as MapLibre's "animate a globe" example
 * does: one linear one-second `easeTo` after another. Any pointer, wheel, touch or key
 * on the map stops it; it starts again after IDLE_MS. `canSpin` vetoes it (a story is open).
 * Returns `interrupt` (stop now, restart the idle wait), `start` (turn now, without the
 * wait) and `dispose`.
 */
export function idleSpin(
  map: MapLibreMap,
  canSpin: () => boolean,
): { interrupt: () => void; start: () => void; dispose: () => void } {
  let spinning = false
  let timer: ReturnType<typeof setTimeout> | undefined

  const step = () => {
    const degrees = spinStep(map.getZoom())
    if (!spinning || degrees === 0 || !canSpin() || document.hidden) {
      spinning = false
      return
    }
    const center = map.getCenter()
    center.lng += degrees
    map.easeTo({ center, duration: 1000, easing: (t) => t })
  }

  const start = () => {
    clearTimeout(timer)
    if (spinning || reducedMotion() || !canSpin() || document.hidden) return
    spinning = true
    step()
  }

  const wait = () => {
    clearTimeout(timer)
    timer = setTimeout(start, IDLE_MS)
  }

  const interrupt = () => {
    if (spinning) {
      spinning = false
      map.stop()
    }
    wait()
  }

  // Only the spin's own easeTo ends without an originalEvent.
  const onMoveEnd = (event: { originalEvent?: Event }) => {
    if (spinning && !event.originalEvent) step()
  }
  const onVisibility = () => {
    if (document.hidden) interrupt()
    else wait()
  }

  const container = map.getContainer()
  const inputs = ['pointerdown', 'wheel', 'touchstart', 'keydown'] as const
  // Capture: the spin stops before MapLibre handles the gesture.
  for (const type of inputs) container.addEventListener(type, interrupt, { capture: true })
  map.on('moveend', onMoveEnd)
  document.addEventListener('visibilitychange', onVisibility)
  wait()

  return {
    interrupt,
    start,
    dispose: () => {
      clearTimeout(timer)
      spinning = false
      for (const type of inputs) container.removeEventListener(type, interrupt, { capture: true })
      map.off('moveend', onMoveEnd)
      document.removeEventListener('visibilitychange', onVisibility)
    },
  }
}
