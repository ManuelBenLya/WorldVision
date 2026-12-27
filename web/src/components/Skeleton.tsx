import { useState } from 'react'

/** The length of the `sheen` animation in styles.css. */
const SHEEN_MS = 1800

/**
 * What a page shows while it loads: its own layout in grey shapes, with a light passing
 * over each card. A screen reader hears only that it is loading.
 */
export function Skeleton({
  label = 'Loading data…',
  className = '',
  children,
}: {
  label?: string
  className?: string
  children: React.ReactNode
}) {
  // A page's code and then its data draw the same skeleton twice: the light goes on from
  // where it was instead of starting again.
  const [offset] = useState(() => -(performance.now() % SHEEN_MS))
  return (
    <div
      className={`skeleton ${className}`}
      style={{ '--sheen-at': `${offset}ms` } as React.CSSProperties}
    >
      <p className="visually-hidden" role="status">
        {label}
      </p>
      {children}
    </div>
  )
}

/** A grey shape: a line of text, or a block of the given height. */
export function Bone({
  width,
  height,
  className = '',
}: {
  width?: string | number
  height?: string | number
  className?: string
}) {
  return <span className={`bone ${className}`} style={{ width, height }} aria-hidden="true" />
}

/** The lines of a paragraph, the last one shorter. */
export function BoneText({ lines = 2 }: { lines?: number }) {
  return (
    <span className="bone-text" aria-hidden="true">
      {Array.from({ length: lines }, (_, i) => (
        <Bone key={i} width={i === lines - 1 && lines > 1 ? '62%' : '100%'} />
      ))}
    </span>
  )
}

/** Horizontal bars, longest first, as in a ranking. */
export function BoneBars({ rows }: { rows: number }) {
  return (
    <span className="bone-bars" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => (
        <span key={i}>
          <Bone width={`${50 + ((i * 37) % 45)}%`} />
          <Bone width={`${Math.round(96 * 0.84 ** i) + 3}%`} height="100%" />
        </span>
      ))}
    </span>
  )
}

/** A line that goes up and down, as in a chart over time. */
export function BoneLine({ height }: { height: number }) {
  return (
    <svg
      className="bone-line"
      viewBox="0 0 200 60"
      preserveAspectRatio="none"
      style={{ height }}
      aria-hidden="true"
    >
      <path d="M0 44L22 38 44 46 66 28 88 34 110 16 132 26 154 20 176 32 200 12" />
    </svg>
  )
}
