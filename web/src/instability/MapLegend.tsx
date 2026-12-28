import { Segmented } from '../components/Segmented'
import { useFold } from '../components/useFold'
import type { PlacedPoint } from '../data/types'
import { fmtInt } from '../format'
import { WINDOWS } from '../map/filters'
import { groupColor, MAP_MARK, MAP_MODE, MAP_NO_DATA, MAP_RAMPS } from '../theme'
import { MAP_WINDOWS, MAX_STORIES, NEWS_LAYERS, SCORE_PARTS } from './mapLayers'
import type { MapWindow, NewsLayer, ScorePart } from './mapLayers'

const LAYER_LABELS: Record<NewsLayer, string> = {
  conflict: 'Conflict news',
  protest: 'Protest news',
}

/** What the index map draws, under it: the scale, the news layers and their time window. It
 *  folds. */
export function MapLegend({
  part,
  layers,
  window,
  stories,
  onPart,
  onLayers,
  onWindow,
}: {
  /** The part of the escalation score that colours the countries, null for the violence risk. */
  part: ScorePart | null
  layers: NewsLayer[]
  window: MapWindow
  stories: PlacedPoint[]
  onPart: (part: ScorePart['value']) => void
  onLayers: (layers: NewsLayer[]) => void
  onWindow: (window: MapWindow) => void
}) {
  const risk = part === null
  const ramp = MAP_RAMPS[risk ? 'risk' : 'news']
  const [open, setOpen] = useFold('worldvision-index-legend')
  return (
    <details
      className="score-legend"
      open={open}
      onToggle={(e) => {
        // Also fired when the page opens it: only a change is the reader's.
        if (e.currentTarget.open !== open) setOpen(e.currentTarget.open)
      }}
    >
      <summary>Legend and layers</summary>
      {part && (
        <Segmented
          label="Colour the countries by"
          options={SCORE_PARTS}
          value={part.value}
          onChange={onPart}
        />
      )}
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
        <div>
          <div className="score-news">
            {NEWS_LAYERS.map((layer) => (
              <label key={layer} className="toggle">
                <input
                  type="checkbox"
                  checked={layers.includes(layer)}
                  onChange={(e) => {
                    onLayers(
                      NEWS_LAYERS.filter((l) =>
                        l === layer ? e.target.checked : layers.includes(l),
                      ),
                    )
                  }}
                />
                <i className="score-dot" style={{ background: groupColor(layer, MAP_MODE) }} />
                {LAYER_LABELS[layer]}
              </label>
            ))}
          </div>
          {risk && <p className="caption">(not used to calculate the risk)</p>}
        </div>
        {layers.length > 0 && (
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
        )}
      </div>
      <p className="caption" aria-live="polite">
        {layers.length === 0 ? (
          'Select a country for more.'
        ) : (
          <>
            {stories.length === MAX_STORIES
              ? `The ${fmtInt(MAX_STORIES)} most covered stories worldwide.`
              : `${fmtInt(stories.length)} stories worldwide.`}{' '}
            Select a country or a dot for more.
          </>
        )}
      </p>
    </details>
  )
}
