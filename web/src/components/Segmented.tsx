import { useId } from 'react'

export interface Choice<T extends string> {
  value: T
  label: string
  /** Spoken after a short label ("7d", "7 days"): the name keeps the text on screen. */
  fullName?: string
  title?: string | undefined
  disabled?: boolean
}

/** One choice of a few, all in sight: a row of buttons with its name above, like the other
 *  fields. `hideLabel` keeps the name for screen readers only. */
export function Segmented<T extends string>({
  label,
  hideLabel = false,
  options,
  value,
  onChange,
}: {
  label: string
  hideLabel?: boolean
  options: readonly Choice<T>[]
  value: T
  onChange: (value: T) => void
}) {
  const id = useId()
  const row = (
    <div
      className="segmented"
      role="group"
      aria-label={hideLabel ? label : undefined}
      aria-labelledby={hideLabel ? undefined : id}
    >
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          aria-label={option.fullName ? `${option.label} (${option.fullName})` : undefined}
          disabled={option.disabled}
          title={option.title}
          onClick={() => {
            onChange(option.value)
          }}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
  if (hideLabel) return row
  return (
    <div className="field">
      <span className="field-label" id={id}>
        {label}
      </span>
      {row}
    </div>
  )
}
