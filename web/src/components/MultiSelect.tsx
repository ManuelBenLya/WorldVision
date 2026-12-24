import { useEffect, useId, useRef, useState } from 'react'

export interface Option {
  value: string
  label: string
}

/**
 * A dropdown of checkboxes, with a search box when the list is long. With `max`, no more
 * than that many can be ticked, and there is no "All" button. Values keep the order in
 * which they were ticked. The list floats over the page and closes with Escape, a click
 * elsewhere or when the focus leaves; `inline` opens it in the page (the phone's dialog).
 */
export function MultiSelect({
  label,
  options,
  selected,
  onChange,
  placeholder = 'All',
  max,
  inline = false,
}: {
  label: string
  options: Option[]
  selected: string[]
  onChange: (values: string[]) => void
  placeholder?: string
  max?: number
  inline?: boolean
}) {
  const id = useId()
  const details = useRef<HTMLDetailsElement>(null)
  useEffect(() => {
    if (inline) return
    const onPointerDown = (event: PointerEvent) => {
      const element = details.current
      if (element?.open && event.target instanceof Node && !element.contains(event.target)) {
        element.open = false
      }
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
    }
  }, [inline])
  const [search, setSearch] = useState('')
  const chosen = new Set(selected)
  const visible = search
    ? options.filter((o) => o.label.toLowerCase().includes(search.toLowerCase()))
    : options
  const summary =
    selected.length === 0
      ? placeholder
      : selected.length === 1
        ? (options.find((o) => o.value === selected[0])?.label ?? selected[0])
        : `${selected.length} selected`
  const full = max !== undefined && selected.length >= max
  const toggle = (value: string) => {
    onChange(chosen.has(value) ? selected.filter((v) => v !== value) : [...selected, value])
  }
  return (
    <div className="field">
      <span className="field-label" id={`${id}-label`}>
        {label}
      </span>
      <details
        className="multiselect"
        ref={details}
        onKeyDown={(event) => {
          const element = event.currentTarget
          if (event.key !== 'Escape' || !element.open) return
          // Only the list closes, not the dialog or the story it is in.
          event.preventDefault()
          event.stopPropagation()
          element.open = false
          element.querySelector('summary')?.focus()
        }}
        onBlur={(event) => {
          const next = event.relatedTarget
          if (!inline && next instanceof Node && !event.currentTarget.contains(next)) {
            event.currentTarget.open = false
          }
        }}
      >
        <summary aria-labelledby={`${id}-label ${id}-value`}>
          <span id={`${id}-value`}>{summary}</span>
        </summary>
        <div className="multiselect-panel" role="group" aria-labelledby={`${id}-label`}>
          {options.length > 12 && (
            <input
              type="search"
              placeholder="Search…"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
              }}
              aria-label={`Search ${label.toLowerCase()}`}
            />
          )}
          <div className="multiselect-actions">
            {max === undefined ? (
              <button
                type="button"
                onClick={() => {
                  onChange(options.map((o) => o.value))
                }}
              >
                All
              </button>
            ) : (
              <span className="multiselect-note">Up to {max}</span>
            )}
            <button
              type="button"
              onClick={() => {
                onChange([])
              }}
            >
              None
            </button>
          </div>
          <ul>
            {visible.map((option) => (
              <li key={option.value}>
                <label>
                  <input
                    type="checkbox"
                    checked={chosen.has(option.value)}
                    disabled={full && !chosen.has(option.value)}
                    onChange={() => {
                      toggle(option.value)
                    }}
                  />
                  {option.label}
                </label>
              </li>
            ))}
          </ul>
        </div>
      </details>
    </div>
  )
}
