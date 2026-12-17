import type { PlotOptions } from '@observablehq/plot'
import { useCallback, useMemo } from 'react'
import type { ReactNode } from 'react'
import { heatmapLayout, heatmapPlot, monthlyMeans } from '../charts/heatmap'
import type { HeatmapCell, HeatmapLayout } from '../charts/heatmap'
import { PlotFigure } from '../charts/PlotFigure'
import {
  buildLines,
  lineValues,
  linesPlot,
  MAX_LINES,
  MIN_SCORED_SHARE,
  RANGES,
  rangeDays,
  TOP_LINES,
  topCountries,
} from '../charts/series'
import type { Line, Range } from '../charts/series'
import { MultiSelect } from '../components/MultiSelect'
import type { Country, CountryIndex } from '../data/types'
import { fmtDay, fmtInt, fmtMonth } from '../format'
import type { Mode } from '../theme'
import { ScoreNote } from './ScoreNote'

/** Scores the history can show. All exist on the same days: a country's week has either
 *  all of them or none (too little news, or too short a history). */
const SCORES = {
  escalation_score: 'Escalation',
  conflict_pillar: 'Conflict pillar',
  protest_pillar: 'Protest pillar',
  sentiment_pillar: 'Sentiment pillar',
  instability_score: 'Instability',
} as const
type Score = keyof typeof SCORES

const RANGE_LABELS: Record<Range, string> = { '1m': '1 m', '3m': '3 m', '6m': '6 m', all: 'All' }
const DEFAULT_RANGE: Range = '3m'

function fmtScore(value: number | null | undefined): string {
  return value == null ? '—' : fmtInt(value)
}

function pick<T extends string>(keys: readonly T[], value: string | null, fallback: T): T {
  return keys.find((k) => k === value) ?? fallback
}

/**
 * The index over time: lines (the top countries of a continent, or up to six continents
 * and countries side by side) or a heatmap of every scored country. State lives in the
 * URL: history (score), view, lines, continent, compare, range.
 */
export function HistorySection({
  index,
  countries,
  params,
  set,
  selected,
  mode,
  onSelectCountry,
}: {
  index: CountryIndex[]
  countries: ReadonlyMap<string, Country>
  params: URLSearchParams
  set: (key: string, value: string | null) => void
  selected: string
  mode: Mode
  onSelectCountry: (iso3: string) => void
}) {
  const score = pick(Object.keys(SCORES) as Score[], params.get('history'), 'escalation_score')
  const view = params.get('view') === 'heatmap' ? 'heatmap' : 'lines'

  const layout = useMemo(() => {
    const names = new Map(
      [...countries.values()].map((c) => [
        c.country_iso3,
        { name: c.country_name, continent: c.continent_name },
      ]),
    )
    return heatmapLayout(index, (r) => r[score], names)
  }, [index, countries, score])

  if (!layout) return null
  return (
    <section className="history-section">
      <div className="section-heading">
        <h2>History by country</h2>
        <label className="field inline">
          <span className="field-label">Score</span>
          <select
            value={score}
            onChange={(e) => {
              set('history', e.target.value === 'escalation_score' ? null : e.target.value)
            }}
          >
            {Object.entries(SCORES).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <fieldset className="segmented" aria-label="View">
        {(['lines', 'heatmap'] as const).map((v) => (
          <button
            key={v}
            type="button"
            aria-pressed={v === view}
            onClick={() => {
              set('view', v === 'lines' ? null : v)
            }}
          >
            {v === 'lines' ? 'Time series' : 'Heatmap'}
          </button>
        ))}
      </fieldset>
      {view === 'lines' ? (
        <LinesView
          layout={layout}
          label={SCORES[score]}
          note={<ScoreNote score={score} label={SCORES[score]} />}
          params={params}
          set={set}
          selected={selected}
          mode={mode}
          onSelectCountry={onSelectCountry}
        />
      ) : (
        <>
          <p className="caption">
            Each column is a day, and each cell the score of the 7 days to that day (0–100).
            Countries are grouped by continent, highest average first. Grey means no score that
            week, not stability. Click a country to see why.
          </p>
          <HistoryHeatmap
            layout={layout}
            label={SCORES[score]}
            selected={selected}
            mode={mode}
            onSelect={onSelectCountry}
          />
          <ScoreNote score={score} label={SCORES[score]} />
          <details className="table-section">
            <summary>Table of monthly averages · {SCORES[score].toLowerCase()}</summary>
            <MonthlyTable layout={layout} />
          </details>
        </>
      )}
    </section>
  )
}

/**
 * What the time series draws, from the URL: the top countries of a continent (the
 * selected country's by default), or the picked continents and countries (all continents
 * by default), over a range of days.
 */
function resolveLines(
  layout: HeatmapLayout,
  values: ReturnType<typeof lineValues>,
  mode: Mode,
  url: {
    lines: string | null
    compare: string | null
    continent: string | null
    range: string | null
    selected: string
  },
) {
  const continents = layout.groups.map((g) => g.continent)
  const names = new Map(layout.rows.map((r) => [r.iso3, r.name]))
  const compare = url.lines === 'compare'
  const range = pick(Object.keys(RANGES) as Range[], url.range, DEFAULT_RANGE)
  const continent = pick(
    continents,
    url.continent,
    layout.rows.find((r) => r.iso3 === url.selected)?.continent ?? continents[0] ?? '',
  )
  // Continents by name, countries by ISO3, in the order they were picked. All continents
  // when nothing was picked yet; "none" (or anything unknown) leaves the list empty.
  const picked = (url.compare === null ? continents.slice(0, MAX_LINES) : url.compare.split(','))
    .filter((key) => continents.includes(key) || names.has(key))
    .slice(0, MAX_LINES)
  const series = compare
    ? picked.map((key) =>
        continents.includes(key)
          ? { key, label: `${key} (average)`, values: values.continents.get(key) }
          : { key, label: names.get(key) ?? key, values: values.countries.get(key) },
      )
    : topCountries(layout, values, continent, rangeDays(layout, range)).map((r) => ({
        key: r.iso3,
        label: r.name,
        values: values.countries.get(r.iso3),
      }))
  const [start, end] = rangeDays(layout, range)
  return {
    compare,
    continent,
    picked,
    range,
    start,
    end,
    lines: buildLines(series, [start, end], mode),
  }
}

function LinesView({
  layout,
  label,
  note,
  params,
  set,
  selected,
  mode,
  onSelectCountry,
}: {
  layout: HeatmapLayout
  label: string
  note: ReactNode
  params: URLSearchParams
  set: (key: string, value: string | null) => void
  selected: string
  mode: Mode
  onSelectCountry: (iso3: string) => void
}) {
  const values = useMemo(() => lineValues(layout), [layout])
  const linesParam = params.get('lines')
  const compareParam = params.get('compare')
  const continentParam = params.get('continent')
  const rangeParam = params.get('range')
  const chart = useMemo(
    () =>
      resolveLines(layout, values, mode, {
        lines: linesParam,
        compare: compareParam,
        continent: continentParam,
        range: rangeParam,
        selected,
      }),
    [layout, values, mode, linesParam, compareParam, continentParam, rangeParam, selected],
  )
  const { compare, continent, picked, range, start, end, lines } = chart
  const continents = layout.groups.map((g) => g.continent)
  const names = new Map(layout.rows.map((r) => [r.iso3, r.name]))

  const build = useCallback(
    (width: number): PlotOptions =>
      linesPlot(chart.lines, { mode, width, range: [chart.start, chart.end] }),
    [chart, mode],
  )

  const options = [
    ...continents.map((c) => ({ value: c, label: `${c} (average)` })),
    ...[...layout.rows]
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((r) => ({ value: r.iso3, label: r.name })),
  ]

  return (
    <>
      <div className="filter-bar">
        <fieldset className="segmented" aria-label="Lines">
          {([false, true] as const).map((c) => (
            <button
              key={String(c)}
              type="button"
              aria-pressed={c === compare}
              onClick={() => {
                set('lines', c ? 'compare' : null)
              }}
            >
              {c ? 'Compare' : 'Top of a continent'}
            </button>
          ))}
        </fieldset>
        {compare ? (
          <MultiSelect
            label="Continents and countries"
            options={options}
            selected={picked}
            max={MAX_LINES}
            placeholder="None"
            onChange={(next) => {
              set('compare', next.length > 0 ? next.join(',') : 'none')
            }}
          />
        ) : (
          <label className="field">
            <span className="field-label">Continent</span>
            <select
              value={continent}
              onChange={(e) => {
                set('continent', e.target.value)
              }}
            >
              {continents.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
        )}
        <fieldset className="segmented" aria-label="Range">
          {(Object.keys(RANGES) as Range[]).map((r) => (
            <button
              key={r}
              type="button"
              aria-pressed={r === range}
              onClick={() => {
                set('range', r === DEFAULT_RANGE ? null : r)
              }}
            >
              {RANGE_LABELS[r]}
            </button>
          ))}
        </fieldset>
      </div>
      <p className="caption">
        {compare
          ? 'A continent’s line is the average of its countries with a score that day. '
          : `Up to ${fmtInt(TOP_LINES)} countries of ${continent}: the highest averages over these days, among the countries with a score on at least ${fmtInt(MIN_SCORED_SHARE * 100)}% of them. `}
        Each point is the score of the 7 days to that day (0–100); a dashed stretch means no score
        those days (too little news). {fmtDay(start)} → {fmtDay(end)}.
      </p>
      {lines.length === 0 ? (
        <p className="caption">
          {compare
            ? 'Pick a continent or a country to draw.'
            : `No country of ${continent} has a score on ${fmtInt(MIN_SCORED_SHARE * 100)}% of these days.`}
        </p>
      ) : (
        <>
          <LineLegend lines={lines} onSelectCountry={onSelectCountry} isCountry={names} />
          <PlotFigure
            build={build}
            label={`${label} over time: ${lines.map((l) => l.label).join(', ')}`}
          />
          {note}
          <details className="table-section">
            <summary>Table of the lines · {label.toLowerCase()}</summary>
            <LinesTable lines={lines} />
          </details>
        </>
      )}
    </>
  )
}

/** Each line's swatch, name and last value; a country's name opens it in "Why?". */
function LineLegend({
  lines,
  isCountry,
  onSelectCountry,
}: {
  lines: Line[]
  isCountry: ReadonlyMap<string, string>
  onSelectCountry: (iso3: string) => void
}) {
  return (
    <ul className="line-legend" aria-label="Lines">
      {lines.map((line) => (
        <li key={line.key}>
          <span className="line-swatch" style={{ background: line.colour }} aria-hidden="true" />
          {isCountry.has(line.key) ? (
            <button
              type="button"
              className="link-button"
              onClick={() => {
                onSelectCountry(line.key)
              }}
            >
              {line.label}
            </button>
          ) : (
            <span>{line.label}</span>
          )}
          <span className="line-value">
            {line.last ? `${fmtInt(line.last.value)} · ${fmtDay(line.last.day)}` : 'no score'}
          </span>
        </li>
      ))}
    </ul>
  )
}

/** The lines' table view: one row per day, newest first. */
function LinesTable({ lines }: { lines: Line[] }) {
  const days = (lines[0]?.points ?? []).map((p, i) => ({ day: p.day, i })).reverse()
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Day</th>
            {lines.map((line) => (
              <th key={line.key} className="num">
                {line.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {days.map(({ day, i }) => (
            <tr key={day}>
              <td>{fmtDay(day)}</td>
              {lines.map((line) => {
                const value = line.points[i]?.value
                return (
                  <td key={line.key} className="num">
                    {fmtScore(value === undefined || Number.isNaN(value) ? null : value)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function HistoryHeatmap({
  layout,
  label,
  selected,
  mode,
  onSelect,
}: {
  layout: HeatmapLayout
  label: string
  selected: string
  mode: Mode
  onSelect: (iso3: string) => void
}) {
  const build = useCallback(
    (width: number): PlotOptions => heatmapPlot(layout, { mode, width, selected, label }),
    [layout, mode, selected, label],
  )
  const pickCell = useCallback(
    (value: unknown) => {
      onSelect((value as HeatmapCell).iso3)
    },
    [onSelect],
  )
  return (
    <div className="history-heatmap">
      <PlotFigure
        build={build}
        label={`${label} of ${fmtInt(layout.rows.length)} countries by day, ${fmtDay(layout.firstDay)} to ${fmtDay(layout.lastDay)}`}
        onPick={pickCell}
      />
    </div>
  )
}

/** The heatmap's table view: one row per country, in the heatmap's order, one column per
 *  month. */
function MonthlyTable({ layout }: { layout: HeatmapLayout }) {
  const { months, means } = useMemo(() => monthlyMeans(layout), [layout])
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Country</th>
            {months.map((month) => (
              <th key={month} className="num">
                {fmtMonth(month)}
              </th>
            ))}
          </tr>
        </thead>
        {layout.groups.map((group) => (
          <tbody key={group.continent}>
            <tr>
              <th colSpan={months.length + 1} scope="colgroup">
                {group.continent}
              </th>
            </tr>
            {layout.rows
              .filter((r) => r.continent === group.continent)
              .map((r) => (
                <tr key={r.iso3}>
                  <td>{r.name}</td>
                  {(means.get(r.iso3) ?? []).map((mean, i) => (
                    <td key={months[i]} className="num">
                      {fmtScore(mean)}
                    </td>
                  ))}
                </tr>
              ))}
          </tbody>
        ))}
      </table>
    </div>
  )
}
