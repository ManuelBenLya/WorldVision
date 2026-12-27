import { lineY, pointerX, ruleX, ruleY, tip } from '@observablehq/plot'
import type { PlotOptions } from '@observablehq/plot'
import { useCallback, useMemo } from 'react'
import { Link, useSearchParams } from 'react-router'
import {
  baseStyle,
  choropleth,
  COUNTRY_SHAPES,
  horizontalBars,
  tickFormatFor,
  tipStyle,
} from '../charts/common'
import type { ChoroplethDatum } from '../charts/common'
import { PlotFigure } from '../charts/PlotFigure'
import { Kpi, Kpis } from '../components/Kpi'
import { MultiSelect } from '../components/MultiSelect'
import { LoadError, Notice } from '../components/Notice'
import { Segmented } from '../components/Segmented'
import { TableScroll } from '../components/TableScroll'
import { useTheme } from '../components/ThemeProvider'
import { useFiles, useManifest } from '../data/hooks'
import { dataUntil, tableFiles } from '../data/manifest'
import type { Country, CountryDayNews } from '../data/types'
import { fmtDay, fmtInt, fmtPercent, fmtSigned } from '../format'
import type { Mode } from '../theme'
import { BAR, sequentialRamp } from '../theme'
import type { CountryTotals, Measure, Period, TypeTotal, TypeTrend } from './dashboardData'
import {
  countryTotals,
  dataSpan,
  DAY,
  DEFAULT_PERIOD,
  effectivePeriod,
  GLOBAL,
  inContinents,
  inRange,
  MEASURES,
  MIN_STORIES_FOR_SHARES,
  PERIODS,
  periodAvailable,
  periodWindow,
  totalHeadlines,
  totalStories,
  typeTotals,
  typeTrends,
} from './dashboardData'
import { DashboardSkeleton } from './skeletons'

function formatMeasure(measure: Measure, value: number | null): string {
  return measure === 'share' ? fmtPercent(value) : fmtInt(value)
}

function change(now: number, before: number): string | undefined {
  return before > 0
    ? `${fmtSigned(((now - before) / before) * 100, 0)}% vs previous period`
    : undefined
}

export default function DashboardPage() {
  const { mode } = useTheme()
  const [params, setParams] = useSearchParams()
  const chosenPeriod: Period =
    PERIODS.find((p) => String(p) === params.get('period')) ?? DEFAULT_PERIOD
  const continentParam = params.get('continent') ?? ''
  const continents = continentParam.split(',').filter(Boolean)
  const type = params.get('type') || null
  const measure: Measure = type !== null && params.get('measure') === 'share' ? 'share' : 'stories'
  const trendCountry = params.get('trend')

  const set = (key: string, value: string | null) => {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value) next.set(key, value)
        else next.delete(key)
        return next
      },
      { replace: true },
    )
  }

  const manifest = useManifest()
  const daily = useFiles<CountryDayNews>(tableFiles(manifest.data, 'country_daily_news'))
  const countryRows = useFiles<Country>(tableFiles(manifest.data, 'countries'))
  const countries = useMemo(
    () => new Map((countryRows.data ?? []).map((c) => [c.country_iso3, c])),
    [countryRows.data],
  )
  const until = manifest.data ? dataUntil(manifest.data) : null

  const loaded = manifest.data !== undefined
  const view = useMemo(() => {
    // Without the manifest there are no files to ask for, and no files read as no rows.
    if (!loaded || !daily.data) return null
    const span = dataSpan(daily.data, until)
    const period = effectivePeriod(chosenPeriod, span.availableDays)
    const window = periodWindow(span, period)
    const scope = inContinents(
      daily.data,
      new Set(continentParam.split(',').filter(Boolean)),
      countries,
    )
    const current = scope.filter((r) => inRange(r.news_day, window.start, window.end))
    const previous =
      window.availableDays >= 2 * period
        ? scope.filter((r) => inRange(r.news_day, window.previousStart, window.previousEnd))
        : []
    const types = typeTotals(current)
    const totals = countryTotals(current, type, countries)
    const plotted =
      measure === 'share'
        ? totals.filter((t) => t.share !== null)
        : totals.filter((t) => t.stories > 0)
    // Every type ever seen, so that a type without stories in the period stays selectable.
    const allTypes = typeTotals(daily.data)
    // The trends show at least a week, so that one day still has some context.
    const trendStart = Math.max(window.first, window.end - (Math.max(period, 7) - 1) * DAY)
    return {
      period,
      window,
      trendStart,
      scope,
      current,
      previous,
      types,
      allTypes,
      totals,
      plotted,
    }
  }, [loaded, daily.data, until, chosenPeriod, continentParam, type, measure, countries])

  const error = manifest.error ?? daily.error ?? countryRows.error
  if (error) {
    return (
      <>
        <h1>Dashboard</h1>
        <LoadError error={error} />
      </>
    )
  }
  if (!view) return <DashboardSkeleton />

  const { period } = view
  const continentOptions = [
    ...[...new Set([...countries.values()].map((c) => c.continent_name))]
      .filter((c): c is string => Boolean(c))
      .sort()
      .map((c) => ({ value: c, label: c })),
    { value: GLOBAL, label: 'Global (no country)' },
  ]
  const lockedPeriods = PERIODS.filter((p) => !periodAvailable(p, view.window.availableDays))
  const days = (n: number) => (n === 1 ? '1 day' : `${fmtInt(n)} days`)
  const typeName = (key: string | null) =>
    key === null
      ? 'All types'
      : (view.allTypes.find((t) => t.news_type === key)?.news_type_name ?? key)
  const selection = type === null ? 'stories' : `${typeName(type).toLowerCase()} stories`

  const stories = totalStories(view.current, type)
  const allStories = totalStories(view.current, null)
  const headlines = totalHeadlines(view.current, type)
  const countriesWithNews = view.totals.filter((t) => t.stories > 0).length
  const topType = view.types[0]
  const globalStories = totalStories(
    view.current.filter((r) => r.country_iso3 === null),
    type,
  )

  return (
    <div className="dashboard-page">
      <h1>Dashboard</h1>
      <p className="lede">
        What the world’s news is about: the stories on the news map, by type and country, kept day
        by day.
      </p>
      <form className="filter-bar" aria-label="Dashboard filters">
        <Segmented
          label="Period"
          options={PERIODS.map((p) => ({
            value: String(p),
            label: days(p),
            disabled: lockedPeriods.includes(p),
            title: lockedPeriods.includes(p)
              ? `Opens when the history, which starts on ${fmtDay(view.window.first)}, is longer than ${days(PERIODS[PERIODS.indexOf(p) - 1] ?? 0)}`
              : undefined,
          }))}
          value={String(period)}
          onChange={(value) => {
            set('period', value === String(DEFAULT_PERIOD) ? null : value)
          }}
        />
        <MultiSelect
          label="Continents"
          options={continentOptions}
          selected={continents}
          onChange={(values) => {
            set('continent', values.join(',') || null)
          }}
        />
        <label className="field">
          <span className="field-label">News type</span>
          <select
            value={type ?? ''}
            onChange={(e) => {
              set('type', e.target.value || null)
            }}
          >
            <option value="">All types</option>
            {view.allTypes.map((t) => (
              <option key={t.news_type} value={t.news_type}>
                {t.news_type_name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field-label">Map and ranking</span>
          <select
            value={measure}
            disabled={type === null}
            onChange={(e) => {
              set('measure', e.target.value === 'stories' ? null : e.target.value)
            }}
          >
            {Object.entries(MEASURES).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </form>
      {(lockedPeriods.length > 0 || view.window.availableDays < period) && (
        <Notice>
          {`The history by news type starts on ${fmtDay(view.window.first)} (${days(view.window.availableDays)} so far)`}
          {view.window.availableDays < period &&
            `, so this view covers ${days(view.window.availableDays)}, not ${days(period)}`}
          .
          {lockedPeriods.length > 0 &&
            ` The ${lockedPeriods.join(' and ')} day ${lockedPeriods.length > 1 ? 'periods open' : 'period opens'} as it grows.`}
        </Notice>
      )}
      <p className="caption">
        {view.window.start >= view.window.end
          ? fmtDay(view.window.end)
          : `${fmtDay(Math.max(view.window.start, view.window.first))} – ${fmtDay(view.window.end)}`}{' '}
        (UTC)
        {view.previous.length > 0 &&
          `, compared with the ${period === 1 ? 'day' : days(period)} before`}
        . A story is the headlines about one event grouped together, counted on the day it first
        appeared; the current, incomplete day is left out.
      </p>
      <Kpis>
        <Kpi
          label={type === null ? 'Stories' : `${typeName(type)} stories`}
          value={fmtInt(stories)}
          note={change(stories, totalStories(view.previous, type))}
        />
        <Kpi
          label="Headlines"
          value={fmtInt(headlines)}
          note={change(headlines, totalHeadlines(view.previous, type))}
        />
        <Kpi label="Countries with news" value={fmtInt(countriesWithNews)} />
        {type === null ? (
          <Kpi
            label="Most frequent type"
            value={topType?.news_type_name ?? '—'}
            note={topType ? `${fmtPercent(topType.share)} of the stories` : undefined}
          />
        ) : (
          <Kpi
            label="Share of all stories"
            value={fmtPercent(allStories ? stories / allStories : null)}
          />
        )}
      </Kpis>

      <div className="two-columns">
        <section className="card">
          <h2>Stories by type</h2>
          <TypeBars
            rows={view.types}
            mode={mode}
            onPick={(key) => {
              set('type', key === type ? null : key)
            }}
          />
          <p className="caption">Click a type to filter the page by it; click it again to clear.</p>
        </section>
        <section className="card">
          <h2>Top 15 countries · {measure === 'share' ? `share of ${selection}` : selection}</h2>
          <TopCountries rows={view.plotted} measure={measure} mode={mode} />
        </section>
      </div>

      <section className="card">
        <h2>
          {measure === 'share'
            ? `Share of ${selection} in each country`
            : `${type === null ? 'Stories' : typeName(type) + ' stories'} by country`}
        </h2>
        <CountryMap rows={view.plotted} measure={measure} mode={mode} label={selection} />
        <p className="caption">
          {measure === 'share'
            ? `Countries with at least ${MIN_STORIES_FOR_SHARES} stories in the period. `
            : 'Counts favour the countries with the most English-language coverage; with a type chosen, its share of each country’s stories is fairer. '}
          {globalStories > 0 &&
            `${fmtInt(globalStories)} global stories (world markets, the climate) have no country.`}
        </p>
      </section>

      <section className="card">
        <div className="section-heading">
          <h2>Stories per day by type{period < 7 && ' · last 7 days'}</h2>
          <label className="field inline">
            <span className="field-label">Scope</span>
            <select
              value={trendCountry ?? ''}
              onChange={(e) => {
                set('trend', e.target.value || null)
              }}
            >
              <option value="">{continents.length ? continents.join(', ') : 'World'}</option>
              {[...view.totals]
                .sort((a, b) => a.country_name.localeCompare(b.country_name))
                .map((t) => (
                  <option key={t.country_iso3} value={t.country_iso3}>
                    {t.country_name}
                  </option>
                ))}
            </select>
          </label>
        </div>
        <Trends
          trends={typeTrends(
            trendCountry ? view.scope.filter((r) => r.country_iso3 === trendCountry) : view.scope,
            view.trendStart,
            view.window.end,
          )}
          selected={type}
          mode={mode}
        />
        <p className="caption">
          Each panel has its own scale, so that a rare type is not a flat line next to politics.
        </p>
      </section>

      <p className="caption">
        <Link to="/">Open the news map</Link> to read the stories themselves.
      </p>

      <details className="table-section">
        <summary>Table by country</summary>
        <CountryTable rows={view.totals} type={type === null ? null : typeName(type)} />
      </details>
    </div>
  )
}

function TypeBars({
  rows,
  mode,
  onPick,
}: {
  rows: TypeTotal[]
  mode: Mode
  onPick: (type: string) => void
}) {
  const build = useCallback(
    (): PlotOptions =>
      horizontalBars(rows, {
        x: (r) => r.stories,
        y: (r) => r.news_type_name,
        format: (v) => fmtInt(v),
        mode,
        xLabel: 'Stories',
        marginLeft: 170,
      }),
    [rows, mode],
  )
  const pick = useCallback(
    (value: unknown) => {
      onPick((value as TypeTotal).news_type)
    },
    [onPick],
  )
  return (
    <div className="clickable-chart">
      <PlotFigure
        build={build}
        label={`Stories by news type: ${rows.map((r) => `${r.news_type_name} ${fmtInt(r.stories)}`).join(', ') || 'none in the period'}`}
        onPick={pick}
      />
    </div>
  )
}

function CountryMap({
  rows,
  measure,
  mode,
  label,
}: {
  rows: CountryTotals[]
  measure: Measure
  mode: Mode
  label: string
}) {
  const build = useCallback(
    (width: number): PlotOptions => {
      const shapes = new Map(COUNTRY_SHAPES.map((s) => [s.id, s]))
      const data: ChoroplethDatum[] = []
      for (const row of rows) {
        const shape = row.iso_numeric ? shapes.get(row.iso_numeric) : undefined
        const value = measure === 'share' ? row.share : row.stories
        if (shape && value !== null) {
          data.push({
            shape,
            name: row.country_name,
            value,
            label: formatMeasure(measure, value),
          })
        }
      }
      return choropleth(data, {
        mode,
        height: Math.round(width * 0.45),
        color: {
          type: measure === 'share' ? 'linear' : 'log',
          range: sequentialRamp(mode),
          legend: true,
          label:
            measure === 'share'
              ? `Share of ${label}`
              : label.charAt(0).toUpperCase() + label.slice(1),
          tickFormat: measure === 'share' ? (v: number) => fmtPercent(v) : undefined,
          // Powers of ten only: over a short span Plot also marks 2–9 of each decade.
          ticks: measure === 'share' ? undefined : powersOfTen(data),
        },
      })
    },
    [rows, measure, mode, label],
  )
  return <PlotFigure build={build} label={`World map of ${label} by country`} />
}

function powersOfTen(data: ChoroplethDatum[]): number[] {
  const most = Math.max(1, ...data.map((d) => d.value))
  const ticks: number[] = []
  for (let tick = 1; tick <= most; tick *= 10) ticks.push(tick)
  return ticks
}

function TopCountries({
  rows,
  measure,
  mode,
}: {
  rows: CountryTotals[]
  measure: Measure
  mode: Mode
}) {
  const build = useCallback((): PlotOptions => {
    const value = (r: CountryTotals) => (measure === 'share' ? (r.share ?? 0) : r.stories)
    const top = [...rows].sort((a, b) => value(b) - value(a)).slice(0, 15)
    return horizontalBars(top, {
      x: value,
      y: (r) => r.country_name,
      format: (v) => formatMeasure(measure, v),
      axisFormat: measure === 'share' ? (v) => fmtPercent(v) : undefined,
      mode,
      xLabel: MEASURES[measure],
    })
  }, [rows, measure, mode])
  return (
    <PlotFigure build={build} label={`Top 15 countries by ${MEASURES[measure].toLowerCase()}`} />
  )
}

/** Small multiples: one panel per news type, each with its own y scale and a crosshair. */
function Trends({
  trends,
  selected,
  mode,
}: {
  trends: TypeTrend[]
  selected: string | null
  mode: Mode
}) {
  if (trends.length === 0) return <p className="caption">No stories in the period.</p>
  return (
    <div className="small-multiples type-trends">
      {trends.map((trend) => (
        <TrendPanel
          key={trend.news_type}
          trend={trend}
          selected={trend.news_type === selected}
          mode={mode}
        />
      ))}
    </div>
  )
}

function TrendPanel({
  trend,
  selected,
  mode,
}: {
  trend: TypeTrend
  selected: boolean
  mode: Mode
}) {
  const build = useCallback(
    (): PlotOptions => ({
      height: 110,
      marginLeft: 40,
      marginTop: 8,
      style: baseStyle(),
      x: { type: 'utc', label: null, ticks: 3 },
      y: {
        label: null,
        grid: true,
        nice: true,
        zero: true,
        ticks: 2,
        tickFormat: tickFormatFor(Math.max(0, ...trend.points.map((p) => p.stories))),
      },
      marks: [
        ruleY([0], { stroke: 'var(--axis)' }),
        lineY(trend.points, {
          x: 'day',
          y: 'stories',
          stroke: BAR[mode],
          strokeWidth: 2,
          strokeLinejoin: 'round',
          strokeLinecap: 'round',
        }),
        ruleX(
          trend.points,
          pointerX({ x: 'day', stroke: 'var(--text-secondary)', strokeWidth: 1 }),
        ),
        tip(
          trend.points,
          pointerX({
            x: 'day',
            y: 'stories',
            ...tipStyle(mode),
            title: (p: { day: number; stories: number }) =>
              `${fmtInt(p.stories)} stories\n${fmtDay(p.day)}`,
          }),
        ),
      ],
    }),
    [trend, mode],
  )
  return (
    <figure className={selected ? 'panel selected' : 'panel'}>
      <figcaption>
        {trend.news_type_name} <span>{fmtInt(trend.total)}</span>
      </figcaption>
      <PlotFigure
        build={build}
        label={`${trend.news_type_name} stories per day: ${trend.points.map((p) => `${fmtDay(p.day)} ${fmtInt(p.stories)}`).join(', ')}`}
      />
    </figure>
  )
}

function CountryTable({ rows, type }: { rows: CountryTotals[]; type: string | null }) {
  const sorted = [...rows].sort((a, b) => b.all_stories - a.all_stories)
  return (
    <TableScroll label="Stories by country">
      <thead>
        <tr>
          <th scope="col">Country</th>
          <th scope="col" className="num">
            Stories
          </th>
          {type !== null && (
            <th scope="col" className="num">
              {type}
            </th>
          )}
          {type !== null && (
            <th scope="col" className="num">
              Share
            </th>
          )}
          <th scope="col" className="num">
            Headlines{type !== null ? ` (${type.toLowerCase()})` : ''}
          </th>
          <th scope="col">Most frequent type</th>
        </tr>
      </thead>
      <tbody>
        {sorted.map((r) => (
          <tr key={r.country_iso3}>
            <td>{r.country_name}</td>
            <td className="num">{fmtInt(r.all_stories)}</td>
            {type !== null && <td className="num">{fmtInt(r.stories)}</td>}
            {type !== null && <td className="num">{fmtPercent(r.share)}</td>}
            <td className="num">{fmtInt(r.headlines)}</td>
            <td>{r.top_type ?? '—'}</td>
          </tr>
        ))}
      </tbody>
    </TableScroll>
  )
}
