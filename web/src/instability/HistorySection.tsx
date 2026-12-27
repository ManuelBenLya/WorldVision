import type { PlotOptions } from '@observablehq/plot'
import { useCallback, useLayoutEffect, useMemo, useRef } from 'react'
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
  rangeDays,
  TOP_LINES,
  topCountries,
} from '../charts/series'
import type { Line, Range, Rank } from '../charts/series'
import type { Step } from '../charts/steps'
import { MultiSelect } from '../components/MultiSelect'
import { Segmented } from '../components/Segmented'
import { TableScroll } from '../components/TableScroll'
import type { Country, CountryIndex, CountryViolenceRisk } from '../data/types'
import { fmtDay, fmtInt, fmtMonth, fmtPercent } from '../format'
import type { Mode } from '../theme'
import { ListButtons } from './ListButtons'
import type { List } from './ListButtons'
import { MIN_RISK } from './ranking'
import type { Region } from './regions'
import { ScoreNote } from './ScoreNote'
import type { ScoreKey } from './scores'
import { fmtProbability, riskMonths } from './violenceRisk'

/** What the history draws for each of the page's lists. */
interface History {
  label: string
  score: ScoreKey
  /** A score a day (the 7 days to it), or one a month. */
  step: Step
  /** The countries a continent's lines are for. */
  rank: Rank
  ranges: readonly Range[]
  range: Range
  value: (value: number) => string
  date: (day: number) => string
  /** What a cell of the heatmap is about. */
  period: (day: number) => string
}

const HISTORY: Record<List, History> = {
  // In percent. At the top every line would be flat, close to 100%: the ones that moved.
  risk: {
    label: 'Violence risk',
    score: 'violence_risk',
    step: 'month',
    rank: 'change',
    ranges: ['6m', '1y', 'all'],
    range: 'all',
    value: (v) => fmtProbability(v / 100),
    date: fmtMonth,
    period: riskMonths,
  },
  unusual: {
    label: 'Escalation',
    score: 'escalation_score',
    step: 'day',
    rank: 'mean',
    ranges: ['1m', '3m', '6m', 'all'],
    range: '3m',
    value: fmtInt,
    date: fmtDay,
    period: (day) => `7 days to ${fmtDay(day)}`,
  },
}

const RANGE_LABELS: Record<Range, string> = {
  '1m': '1 month',
  '3m': '3 months',
  '6m': '6 months',
  '1y': '1 year',
  all: 'All',
}

/** The whole world, among the continents. */
const WORLD = 'World'

function pick<T extends string>(keys: readonly T[], value: string | null, fallback: T): T {
  return keys.find((k) => k === value) ?? fallback
}

/**
 * The index over time: lines (the top countries of a continent, or up to six continents
 * and countries side by side) or a heatmap of every scored country. State lives in the
 * URL: top (the page's list), view, lines, continent, compare, range.
 */
export function HistorySection({
  list,
  lists,
  region,
  index,
  risk,
  countries,
  params,
  set,
  selected,
  mode,
  onList,
  onSelectCountry,
}: {
  list: List
  /** Whether there are two lists to choose from. */
  lists: boolean
  region: Region | null
  index: CountryIndex[]
  risk: CountryViolenceRisk[]
  countries: ReadonlyMap<string, Country>
  params: URLSearchParams
  set: (key: string, value: string | null) => void
  selected: string
  mode: Mode
  onList: (list: List) => void
  onSelectCountry: (iso3: string) => void
}) {
  const history = HISTORY[list]
  const view = params.get('view') === 'heatmap' ? 'heatmap' : 'lines'

  const section = useRef<HTMLElement>(null)
  // The page above changes height with the list: keep this section where it was clicked.
  const top = useRef<number | null>(null)
  useLayoutEffect(() => {
    if (top.current === null || !section.current) return
    window.scrollBy(0, section.current.getBoundingClientRect().top - top.current)
    top.current = null
  }, [list])

  const names = useMemo(
    () =>
      new Map(
        [...countries.values()].map((c) => [
          c.country_iso3,
          { name: c.country_name, continent: c.continent_name },
        ]),
      ),
    [countries],
  )
  const layout = useMemo(
    () =>
      list === 'risk'
        ? riskLayout(risk, names)
        : heatmapLayout(index, (r) => r.escalation_score, names),
    [list, index, risk, names],
  )
  // Three in four countries never leave the bottom of the scale.
  const grid = useMemo(() => {
    if (list !== 'risk') return layout
    const seen = new Set(risk.filter((r) => r.violence_risk >= MIN_RISK).map((r) => r.country_iso3))
    return riskLayout(
      risk.filter((r) => seen.has(r.country_iso3)),
      names,
    )
  }, [list, layout, risk, names])

  if (!layout || !grid) return null
  const note = <ScoreNote score={history.score} label={history.label} />
  return (
    <section className="card history-section" ref={section}>
      <div className="section-heading">
        <h2>History · {history.label.toLowerCase()}</h2>
      </div>
      <div className="top-controls">
        {lists && (
          <ListButtons
            list={list}
            onList={(next) => {
              top.current = section.current?.getBoundingClientRect().top ?? null
              onList(next)
            }}
          />
        )}
        <Segmented
          label="View"
          hideLabel
          options={[
            { value: 'lines', label: 'Time series' },
            { value: 'heatmap', label: 'Heatmap' },
          ]}
          value={view}
          onChange={(v) => {
            set('view', v === 'lines' ? null : v)
          }}
        />
      </div>
      {view === 'lines' ? (
        <LinesView
          layout={layout}
          history={history}
          region={region}
          note={note}
          params={params}
          set={set}
          mode={mode}
          onSelectCountry={onSelectCountry}
        />
      ) : (
        <>
          <p className="caption">
            {list === 'risk'
              ? `Each column is a month, and each cell the probability of at least 25 deaths in that month or the next. Only the ${fmtInt(grid.rows.length)} countries that reached ${fmtPercent(MIN_RISK)} in some month. `
              : 'Each column is a day, and each cell the score of the 7 days to that day (0–100). Grey means no score that week, not stability. '}
            Countries are grouped by continent, highest average first. Click a country to see why.
          </p>
          <HistoryHeatmap
            layout={grid}
            history={history}
            selected={selected}
            mode={mode}
            onSelect={onSelectCountry}
          />
          {note}
          <details className="table-section">
            <summary>
              {list === 'risk' ? 'Table by month' : 'Table of monthly averages'} ·{' '}
              {history.label.toLowerCase()}
            </summary>
            <MonthlyTable layout={grid} history={history} />
          </details>
        </>
      )}
    </section>
  )
}

/** The violence risk by month, in percent. */
function riskLayout(
  rows: CountryViolenceRisk[],
  names: ReadonlyMap<string, { name: string; continent: string | null }>,
): HeatmapLayout | null {
  return heatmapLayout(
    rows.map((r) => ({ ...r, date_day: r.month_start })),
    (r) => r.violence_risk * 100,
    names,
    'month',
  )
}

/**
 * What the time series draws, from the URL: every continent for the world, the top
 * countries of a continent (the page's region by default), or the picked continents and countries (all continents
 * by default), over a range of days.
 */
function resolveLines(
  layout: HeatmapLayout,
  values: ReturnType<typeof lineValues>,
  history: History,
  mode: Mode,
  url: {
    lines: string | null
    compare: string | null
    continent: string | null
    range: string | null
    region: string | null
  },
) {
  const continents = layout.groups.map((g) => g.continent)
  const names = new Map(layout.rows.map((r) => [r.iso3, r.name]))
  const compare = url.lines === 'compare'
  const range = pick(history.ranges, url.range, history.range)
  const continent = pick([WORLD, ...continents], url.continent ?? url.region, WORLD)
  // Continents by name, countries by ISO3, in the order they were picked. All continents
  // when nothing was picked yet; "none" (or anything unknown) leaves the list empty.
  const picked = (url.compare === null ? continents.slice(0, MAX_LINES) : url.compare.split(','))
    .filter((key) => continents.includes(key) || names.has(key))
    .slice(0, MAX_LINES)
  const average = (name: string) => ({
    key: name,
    label: `${name} (average)`,
    values: values.continents.get(name),
  })
  const country = (iso3: string) => ({
    key: iso3,
    label: names.get(iso3) ?? iso3,
    values: values.countries.get(iso3),
  })
  let series
  if (compare)
    series = picked.map((key) => (continents.includes(key) ? average(key) : country(key)))
  else if (continent === WORLD) series = continents.slice(0, MAX_LINES).map(average)
  else {
    const days = rangeDays(layout, range)
    series = topCountries(layout, values, continent, days, history.rank).map((r) => country(r.iso3))
  }
  const [start, end] = rangeDays(layout, range)
  return {
    compare,
    continent,
    picked,
    range,
    start,
    end,
    lines: buildLines(series, [start, end], mode, layout.step),
  }
}

function LinesView({
  layout,
  history,
  region,
  note,
  params,
  set,
  mode,
  onSelectCountry,
}: {
  layout: HeatmapLayout
  history: History
  region: Region | null
  note: ReactNode
  params: URLSearchParams
  set: (key: string, value: string | null) => void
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
      resolveLines(layout, values, history, mode, {
        lines: linesParam,
        compare: compareParam,
        continent: continentParam,
        range: rangeParam,
        region: region?.name ?? null,
      }),
    [layout, values, history, mode, linesParam, compareParam, continentParam, rangeParam, region],
  )
  const { label } = history
  const monthly = history.step === 'month'
  const { compare, continent, picked, range, start, end, lines } = chart
  const continents = layout.groups.map((g) => g.continent)
  const names = new Map(layout.rows.map((r) => [r.iso3, r.name]))

  const build = useCallback(
    (width: number): PlotOptions =>
      linesPlot(chart.lines, {
        mode,
        width,
        range: [chart.start, chart.end],
        format: history,
      }),
    [chart, mode, history],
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
        <Segmented
          label="Lines"
          options={[
            { value: 'top', label: 'By region' },
            { value: 'compare', label: 'Compare' },
          ]}
          value={compare ? 'compare' : 'top'}
          onChange={(v) => {
            set('lines', v === 'compare' ? v : null)
          }}
        />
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
            <span className="field-label">Region</span>
            <select
              value={continent}
              onChange={(e) => {
                set('continent', e.target.value)
              }}
            >
              {[WORLD, ...continents].map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
        )}
        <Segmented
          label="Range"
          options={history.ranges.map((r) => ({
            value: r,
            label: RANGE_LABELS[r],
          }))}
          value={range}
          onChange={(r) => {
            set('range', r === history.range ? null : r)
          }}
        />
      </div>
      <p className="caption">
        {compare || continent === WORLD
          ? `A continent’s line is the average of its countries${monthly ? ', not the probability for the whole continent' : ' with a score that day'}. `
          : monthly
            ? `Up to ${fmtInt(TOP_LINES)} countries of ${continent}: the ones whose risk changed the most over these months. `
            : `Up to ${fmtInt(TOP_LINES)} countries of ${continent}: the highest averages over these days, among the countries with a score on at least ${fmtInt(MIN_SCORED_SHARE * 100)}% of them. `}
        {monthly
          ? 'Each point is the probability (%) of at least 25 deaths in that month or the next.'
          : 'Each point is the score of the 7 days to that day (0–100); a dashed stretch means no score those days (too little news).'}{' '}
        {history.date(start)} → {history.date(end)}.
      </p>
      {lines.length === 0 ? (
        <p className="caption">
          {compare
            ? 'Pick a continent or a country to draw.'
            : monthly
              ? `No country of ${continent} changed by a point or more over these months.`
              : `No country of ${continent} has a score on ${fmtInt(MIN_SCORED_SHARE * 100)}% of these days.`}
        </p>
      ) : (
        <>
          <LineLegend
            lines={lines}
            history={history}
            onSelectCountry={onSelectCountry}
            isCountry={names}
          />
          <PlotFigure
            build={build}
            label={`${label} over time: ${lines.map((l) => l.label).join(', ')}`}
          />
          {note}
          <details className="table-section">
            <summary>Table of the lines · {label.toLowerCase()}</summary>
            <LinesTable lines={lines} history={history} />
          </details>
        </>
      )}
    </>
  )
}

/** Each line's swatch, name and last value; a country's name opens it in "Why?". */
function LineLegend({
  lines,
  history,
  isCountry,
  onSelectCountry,
}: {
  lines: Line[]
  history: History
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
            {line.last
              ? `${history.value(line.last.value)} · ${history.date(line.last.day)}`
              : 'no score'}
          </span>
        </li>
      ))}
    </ul>
  )
}

/** The lines' table view: one row per day or month, newest first. */
function LinesTable({ lines, history }: { lines: Line[]; history: History }) {
  const days = (lines[0]?.points ?? []).map((p, i) => ({ day: p.day, i })).reverse()
  return (
    <TableScroll label={`Scores of the lines by ${history.step}`}>
      <thead>
        <tr>
          <th scope="col">{history.step === 'day' ? 'Day' : 'Month'}</th>
          {lines.map((line) => (
            <th key={line.key} scope="col" className="num">
              {line.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {days.map(({ day, i }) => (
          <tr key={day}>
            <td>{history.date(day)}</td>
            {lines.map((line) => {
              const value = line.points[i]?.value
              return (
                <td key={line.key} className="num">
                  {value === undefined || Number.isNaN(value) ? '—' : history.value(value)}
                </td>
              )
            })}
          </tr>
        ))}
      </tbody>
    </TableScroll>
  )
}

function HistoryHeatmap({
  layout,
  history,
  selected,
  mode,
  onSelect,
}: {
  layout: HeatmapLayout
  history: History
  selected: string
  mode: Mode
  onSelect: (iso3: string) => void
}) {
  const build = useCallback(
    (width: number): PlotOptions =>
      heatmapPlot(layout, {
        mode,
        width,
        selected,
        label: history.step === 'month' ? 'Probability (%)' : history.label,
        describe: (c) => `${history.value(c.value)} · ${c.name}\n${history.period(c.day)}`,
      }),
    [layout, mode, selected, history],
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
        label={`${history.label} of ${fmtInt(layout.rows.length)} countries by ${history.step}, ${history.date(layout.firstDay)} to ${history.date(layout.lastDay)}`}
        onPick={pickCell}
      />
    </div>
  )
}

/** The heatmap's table view: one row per country, in the heatmap's order, one column per
 *  month. */
function MonthlyTable({ layout, history }: { layout: HeatmapLayout; history: History }) {
  const { months, means } = useMemo(() => monthlyMeans(layout), [layout])
  return (
    <TableScroll
      label={
        history.step === 'month' ? 'Scores by country and month' : 'Monthly averages by country'
      }
    >
      <thead>
        <tr>
          <th scope="col">Country</th>
          {months.map((month) => (
            <th key={month} scope="col" className="num">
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
                    {mean === null ? '—' : history.value(mean)}
                  </td>
                ))}
              </tr>
            ))}
        </tbody>
      ))}
    </TableScroll>
  )
}
