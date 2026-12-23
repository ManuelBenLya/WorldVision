import { useEffect, useRef } from 'react'
import { fmtInt } from '../format'
import { FilterBar } from './FilterBar'
import type { FilterBarProps } from './FilterBar'

/**
 * The map's filters on a phone, full screen. They apply as they change, like on a wide
 * screen; the button at the bottom only closes. A modal dialog keeps the focus inside and
 * closes with Escape and, where the browser supports it, with the Back gesture.
 */
export function FiltersDialog({
  count,
  onReset,
  onClose,
  ...filterBar
}: Omit<FilterBarProps, 'onPhone' | 'onDone' | 'children'> & {
  /** Stories on the map with the current filters. */
  count: number
  /** Present when there is something to reset. */
  onReset?: (() => void) | undefined
  onClose: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  return (
    <dialog
      ref={dialog}
      className="filters-dialog"
      aria-labelledby="filters-heading"
      onClose={onClose}
    >
      <header>
        <h2 id="filters-heading">Filters</h2>
        {onReset && (
          <button type="button" className="button" onClick={onReset}>
            Reset
          </button>
        )}
        <button type="button" className="sheet-button" aria-label="Close" onClick={onClose}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </header>
      <FilterBar {...filterBar} onPhone onDone={onClose}>
        <div className="filters-done">
          <button type="submit" className="button primary">
            Show {fmtInt(count)} {count === 1 ? 'story' : 'stories'}
          </button>
        </div>
      </FilterBar>
    </dialog>
  )
}
