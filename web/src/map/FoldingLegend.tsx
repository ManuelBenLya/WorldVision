import type { ReactNode } from 'react'
import { Icon } from '../components/Icon'
import { useFold } from '../components/useFold'

/** The globe's legend, in its corner. It opens upwards: the button stays under the pointer. */
export function FoldingLegend({ children }: { children: ReactNode }) {
  const [open, setOpen] = useFold('worldvision-map-legend')
  return (
    <div className="map-legend">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => {
          setOpen(!open)
        }}
      >
        Legend
        <Icon name={open ? 'down' : 'up'} />
      </button>
      {open && (
        <ul className="legend" aria-label="Legend">
          {children}
        </ul>
      )}
    </div>
  )
}
