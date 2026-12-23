import { useLayoutEffect, useRef } from 'react'
import { settle, SNAP_CSS } from '../map/sheet'
import type { Snap } from '../map/sheet'
import { useSideways } from './useCompact'

/** Pixels a finger moves before a press on the handle is a drag, not a tap. */
const DRAG_SLOP = 6

interface Drag {
  pointer: number
  startY: number
  startHeight: number
  available: number
  moving: boolean
  /** The last two moves, for the speed on letting go. */
  last: { y: number; t: number }
  velocity: number
}

/**
 * The phone's panel: a sheet over the bottom of the map with three heights. Only its
 * handle drags it, so its content scrolls and the globe turns without fighting over the
 * gesture; a tap on the handle and its button do the same without dragging. The drag
 * writes the height straight to the element: React renders once, when it settles.
 * On a phone on its side it is a fixed panel on the right.
 */
export function BottomSheet({
  title,
  contentKey,
  snap,
  onSnap,
  close,
  children,
}: {
  title: string
  /** What is shown: each content keeps its own scroll position. */
  contentKey: string
  snap: Snap
  onSnap: (snap: Snap) => void
  close?: { label: string; onClose: () => void } | undefined
  children: React.ReactNode
}) {
  const fixed = useSideways()
  const sheet = useRef<HTMLElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const drag = useRef<Drag | null>(null)
  /** The click that ends a drag is not a tap. */
  const dragged = useRef(false)
  const scrolls = useRef(new Map<string, number>())

  useLayoutEffect(() => {
    if (body.current) body.current.scrollTop = scrolls.current.get(contentKey) ?? 0
  }, [contentKey])

  const toggle = () => {
    onSnap(snap === 'peek' ? 'half' : snap === 'half' ? 'full' : 'peek')
  }

  const onPointerDown = (event: React.PointerEvent) => {
    const element = sheet.current
    if (fixed || !element?.parentElement || !event.isPrimary || event.button !== 0) return
    dragged.current = false
    // A mouse can leave the handle in one move: capture it now, unless that would take the
    // click from a button. A finger stays with what it touched.
    if (!(event.target instanceof Element && event.target.closest('button'))) {
      event.currentTarget.setPointerCapture(event.pointerId)
    }
    drag.current = {
      pointer: event.pointerId,
      startY: event.clientY,
      startHeight: element.offsetHeight,
      available: element.parentElement.clientHeight,
      moving: false,
      last: { y: event.clientY, t: event.timeStamp },
      velocity: 0,
    }
  }
  const onPointerMove = (event: React.PointerEvent) => {
    const d = drag.current
    if (!d || event.pointerId !== d.pointer || !sheet.current) return
    const up = d.startY - event.clientY
    if (!d.moving) {
      if (Math.abs(up) < DRAG_SLOP) return
      d.moving = true
      dragged.current = true
      // From here on the handle gets every move, and the button under the finger no click.
      event.currentTarget.setPointerCapture(event.pointerId)
      sheet.current.dataset.dragging = ''
    }
    const elapsed = event.timeStamp - d.last.t
    if (elapsed > 0) d.velocity = (d.last.y - event.clientY) / elapsed
    d.last = { y: event.clientY, t: event.timeStamp }
    sheet.current.style.height = `${Math.max(48, Math.min(d.available, d.startHeight + up))}px`
  }
  const onPointerEnd = (event: React.PointerEvent) => {
    const d = drag.current
    drag.current = null
    if (!d?.moving || !sheet.current) return
    const height = sheet.current.offsetHeight
    // A finger that rests before letting go is not a flick.
    const velocity = event.timeStamp - d.last.t > 80 ? 0 : d.velocity
    const next = event.type === 'pointercancel' ? snap : settle(height, velocity, d.available)
    delete sheet.current.dataset.dragging
    sheet.current.style.height = SNAP_CSS[next]
    if (next !== snap) onSnap(next)
  }

  return (
    <section
      ref={sheet}
      className="sheet"
      data-snap={snap}
      style={{ height: fixed ? '100%' : SNAP_CSS[snap] }}
      aria-label={title}
    >
      <div
        className="sheet-handle"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerEnd}
        onPointerCancel={onPointerEnd}
        onClick={(event) => {
          const onButton = event.target instanceof Element && event.target.closest('button')
          if (!fixed && !dragged.current && !onButton) toggle()
        }}
      >
        <h2>{title}</h2>
        {!fixed && (
          <button
            type="button"
            className="sheet-button"
            aria-label={snap === 'full' ? 'Lower the panel' : 'Raise the panel'}
            onClick={toggle}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d={snap === 'full' ? 'M6 9l6 6 6-6' : 'M6 15l6-6 6 6'} />
            </svg>
          </button>
        )}
        {close && (
          <button
            type="button"
            className="sheet-button"
            aria-label={close.label}
            onClick={close.onClose}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        )}
      </div>
      <div
        ref={body}
        className="sheet-body"
        onScroll={(event) => {
          scrolls.current.set(contentKey, event.currentTarget.scrollTop)
        }}
      >
        {children}
      </div>
    </section>
  )
}
