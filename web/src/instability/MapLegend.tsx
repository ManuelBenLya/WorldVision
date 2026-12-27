import { useState } from 'react'
import { Segmented } from '../components/Segmented'
import { useCompact } from '../components/useCompact'
import type { PlacedPoint } from '../data/types'
import { fmtInt } from '../format'
import { WINDOWS } from '../map/filters'
import { groupColor, MAP_MARK, MAP_MODE, MAP_NO_DATA, MAP_RAMPS } from '../theme'
import { MAP_WINDOWS, MAX_STORIES, NEWS_LAYERS } from './mapLayers'
import type { MapWindow, NewsLayer } from './mapLayers'

const LAYER_LABELS: Record<NewsLayer, string> = { conflict: 'Conflict news', protest: 'Protests' }

const STORAGE_KEY = 'worldvision-index-legend'

/** What the index map draws, under it: the scale, the news layers and their time window. It
 *  folds: open at first on a wide screen, closed on a phone, then as the reader left it. */
export function MapLegend({
  risk,
  layers,
  window,
  stories,
  onLayers,
  onWindow,
}: {
  /** The violence risk's scale instead of the news scores'. */
  risk: boolean
  layers: NewsLayer[]
  window: MapWindow
  stories: PlacedPoint[]
  onLayers: (layers: NewsLayer[]) => void
  onWindow: (window: MapWindow) => void
}) {
  const ramp = MAP_RAMPS[risk ? 'risk' : 'news']
  const compact = useCompact()
  const [stored, setStored] = useState(() => localStorage.getItem(STORAGE_KEY))
  const open = stored === null ? !compact : stored === 'open'
  return (
    <details
      className="score-legend"
      open={open}
      onToggle={(e) => {
        const next = e.currentTarget.open
        // Also fired when the page opens it: only a change is the reader's.
        if (next === open) return
        const value = next ? 'open' : 'closed'
        localStorage.setItem(STORAGE_KEY, value)
        setStored(value)
      }}
    >
      <summary>Legend and layers</summary>
      <div className="score-scale">
        <span>{risk ? 'Probability' : 'Score'}</span>
        <span>{risk ? '0%' : '0'}</span>
        <span
          className="score-ramp"
          style={{ background: `linear-gradient(to right, ${ramp.join(', ')})` }}
        />
        <span>{risk ? '100%' : '100'}</span>
        {risk && (
          <span className="score-key">
            <i style={{ background: ramp[3], borderColor: MAP_MARK }} />
            50% or more
          </span>
        )}
        <span className="score-key">
          <i style={{ background: MAP_NO_DATA }} />
          No score
        </span>
      </div>
      <div className="score-layers">
        {NEWS_LAYERS.map((layer) => (
          <label key={layer} className="toggle">
            <input
              type="checkbox"
              checked={layers.includes(layer)}
              onChange={(e) => {
                onLayers(
                  NEWS_LAYERS.filter((l) => (l === layer ? e.target.checked : layers.includes(l))),
                )
              }}
            />
            <i className="score-dot" style={{ background: groupColor(layer, MAP_MODE) }} />
            {LAYER_LABELS[layer]}
          </label>
        ))}
        <Segmented
          label="News of the last"
          hideLabel
          options={MAP_WINDOWS.map((key) => ({
            value: key,
            label: WINDOWS.find((w) => w.key === key)?.label ?? key,
          }))}
          value={window}
          onChange={onWindow}
        />
      </div>
      <p className="caption" aria-live="polite">
        {stories.length === MAX_STORIES
          ? `The ${fmtInt(MAX_STORIES)} most covered stories worldwide.`
          : `${fmtInt(stories.length)} stories worldwide.`}{' '}
        Select a country or a dot for more.
      </p>
    </details>
  )
}
