import { useEffect, useRef } from 'react'
import { SPACE } from '../theme'
import { globeDiameter } from './globe'
import { GLOBE_GRID, GLOBE_LAND, GLOBE_SIZE } from './globeLand'
import type { Cover } from './sheet'

/** Where the preview's pulses are, in percent of the globe. They stand for no story. */
const PULSES: [number, number][] = [
  [46, 27],
  [70, 40],
  [22, 45],
  [58, 62],
  [84, 30],
]

/**
 * The globe while the real one loads: the same view, place and size, so that the map takes
 * over without a jump. `leaving` fades it out over the map's first frame.
 */
export function GlobePreview({
  cover,
  leaving = false,
  onGone,
}: {
  /** The part of the map under a phone's sheet and buttons, as in StoryMap. */
  cover?: ((width: number, height: number) => Cover) | undefined
  leaving?: boolean
  onGone?: () => void
}) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const element = box.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return
      const { width, height } = entry.contentRect
      const { top, bottom, left, right } = cover?.(width, height) ?? {
        top: 0,
        bottom: 0,
        left: 0,
        right: 0,
      }
      element.style.setProperty('--globe', `${globeDiameter(width, height)}px`)
      element.style.setProperty('--globe-x', `${(left + width - right) / 2}px`)
      element.style.setProperty('--globe-y', `${(top + height - bottom) / 2}px`)
    })
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [cover])
  return (
    <div
      ref={box}
      className={leaving ? 'globe-preview globe-preview-leaving' : 'globe-preview'}
      aria-hidden="true"
      onTransitionEnd={onGone}
    >
      <div className="globe-preview-ball">
        <svg viewBox={`0 0 ${GLOBE_SIZE} ${GLOBE_SIZE}`}>
          <path d={GLOBE_GRID} fill="none" stroke={SPACE.land} />
          <path d={GLOBE_LAND} fill={SPACE.land} stroke={SPACE.border} strokeWidth={0.6} />
        </svg>
        {PULSES.map(([x, y], i) => (
          <i key={i} style={{ left: `${x}%`, top: `${y}%`, animationDelay: `${i * 0.45}s` }} />
        ))}
      </div>
    </div>
  )
}
