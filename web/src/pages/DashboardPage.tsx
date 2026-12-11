import { lineY, ruleX, ruleY, tip, pointerX } from '@observablehq/plot'
import type { PlotOptions } from '@observablehq/plot'
import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router'
import { baseStyle, choropleth, horizontalBars, tickFormatFor, tipStyle } from '../charts/common'
import type { ChoroplethDatum } from '../charts/common'
import { COUNTRY_SHAPES } from '../charts/common'
import { PlotFigure } from '../charts/PlotFigure'
import { Kpi } from '../components/Kpi'
import { MultiSelect } from '../components/MultiSelect'
import { DataState, Notice } from '../components/Notice'
import { useTheme } from '../components/ThemeProvider'
import { useFiles, useManifest } from '../data/hooks'
import { dataUntil, tableFiles } from '../data/manifest'
import type { Country, CountryDay } from '../data/types'
import { fmtDay, fmtDecimal, fmtInt, fmtSigned } from '../format'
import type { Group, Mode } from '../theme'
import { DIVERGING_RED_BLUE, GROUPS, groupColor, sequentialRamp } from '../theme'
import type { CountryTotals, Metric, Period, TrendPoint } from './dashboardData'
import {
  absQuantile,
  countryTotals,
  dailyTrend,
  inRange,
  METRICS,
  MIN_EVENTS_FOR_SHARES,
  PERIODS,
  periodWindow,
  sum,
} from './dashboardData'

const TREND_GROUPS: Exclude<Group, 'other'>[] = ['conflict', 'protest', 'cooperation']

function formatMetric(metric: Metric, value: number | null): string {
  if (metric === 'weighted_avg_tone') return fmtSigned(value, 2)
  return METRICS[metric].share ? fmtDecimal(value) : fmtInt(value)
}

export default function DashboardPage() {
  const { mode } = useTheme()
  const [params, setParams] = useSearchParams()
  const period: Period = PERIODS.find((p) => String(p) === params.get('period')) ?? 30
  const metric = (Object.keys(METRICS).find((m) => m === params.get('metric')) ??
    'protest_events') as Metric
  const continentParam = params.get('continent') ?? ''
  const continents = continentParam.split(',').filter(Boolean)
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
  const daily = useFiles<CountryDay>(tableFiles(manifest.data, 'country_daily'))
  const countryRows = useFiles<Country>(tableFiles(manifest.data, 'countries'))
  const countries = useMemo(
    () => new Map((countryRows.data ?? []).map((c) => [c.country_iso3, c])),
    [countryRows.data],
  )
  const until = manifest.data ? dataUntil(manifest.data) : null

  const view = useMemo(() => {
    if (!daily.data) return null
    const window = periodWindow(daily.data, until, period)
    const continentSet = new Set(continentParam.split(',').filter(Boolean))
    const scope = continentSet.size
      ? daily.data.filter((r) =>
          continentSet.has(countries.get(r.country_iso3)?.continent_name ?? ''),
        )
      : daily.data
    const current = scope.filter((r) => inRange(r.event_day, window.start, window.end))
    const previous = scope.filter((r) =>
      inRange(r.event_day, window.previousStart, window.previousEnd),
    )
    const totals = countryTotals(current, countries)
    const plotted = METRICS[metric].share
      ? totals.filter((t) => t.total_events >= MIN_EVENTS_FOR_SHARES)
      : totals
    return { window, scope, current, previous, totals, plotted }
  }, [daily.data, until, period, continentParam, metric, countries])

  const error = manifest.error ?? daily.error ?? countryRows.error
  if (error || !view) {
    return (
      <>
        <h1>Dashboard</h1>
        <DataState error={error} loading={!error} />
      </>
    )
  }

  const continentOptions = [...new Set([...countries.values()].map((c) => c.continent_name))]
    .filter((c): c is string => Boolean(c))
    .sort()
    .map((c) => ({ value: c, label: c }))

  return (
    <div className="dashboard-page">
      <h1>Dashboard</h1>
      <form className="filter-bar" aria-label="Dashboard filters">
        <fieldset className="segmented" aria-label="Period">
          {PERIODS.map((p) => (
            <button
              key={p}
              type="button"
              aria-pressed={p === period}
              onClick={() => {
                set('period', p === 30 ? null : String(p))
              }}
            >
              {p} days
            </button>
          ))}
        </fieldset>
        <MultiSelect
          label="Continents"
          options={continentOptions}
          selected={continents}
          onChange={(values) => {
            set('continent', values.join(',') || null)
          }}
        />
        <label className="field">
          <span className="field-label">Metric</span>
          <select
            value={metric}
            onChange={(e) => {
              set('metric', e.target.value === 'protest_events' ? null : e.target.value)
            }}
          >
            {Object.entries(METRICS).map(([key, m]) => (
              <option key={key} value={key}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
      </form>
      {view.window.availableDays < period && (
        <Notice>
          Only {view.window.availableDays} complete days of data: the history is shorter than the
          period.
        </Notice>
      )}
      <p className="caption">
        {fmtDay(view.window.start)} – {fmtDay(view.window.end)} (UTC), compared with the {period}{' '}
        days before. The current, incomplete day is left out.
      </p>
      <div className="kpis">
        {(
          [
            ['Events', 'total_events'],
            ['Protests', 'protest_events'],
            ['Armed violence', 'armed_violence_events'],
            ['Formal agreements signed', 'formal_agreement_events'],
          ] as const
        ).map(([label, field]) => {
          const now = sum(view.current, field)
          const before = sum(view.previous, field)
          const delta = before ? (now - before) / before : null
          return (
            <Kpi
              key={field}
              label={label}
              value={fmtInt(now)}
              note={delta === null ? undefined : `${fmtSigned(delta * 100, 0)}% vs previous period`}
            />
          )
        })}
      </div>

      <section>
        <h2>{METRICS[metric].label}</h2>
        <MetricMap rows={view.plotted} metric={metric} mode={mode} />
        {METRICS[metric].share && (
          <p className="caption">
            Only countries with at least {MIN_EVENTS_FOR_SHARES} events in the period. Absolute
            counts favour countries with more English-language media coverage.
          </p>
        )}
      </section>

      <div className="two-columns">
        <section>
          <h2>Top 15 countries · {METRICS[metric].label}</h2>
          <TopCountries rows={view.plotted} metric={metric} mode={mode} />
        </section>
        <section>
          <div className="section-heading">
            <h2>Daily trend</h2>
            <label className="field inline">
              <span className="field-label">Scope</span>
              <select
                value={trendCountry ?? ''}
                onChange={(e) => {
                  set('trend', e.target.value || null)
                }}
              >
                <option value="">Global</option>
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
          <Trend
            points={dailyTrend(
              view.scope.filter(
                (r) =>
                  inRange(r.event_day, view.window.start, view.window.end) &&
                  (!trendCountry || r.country_iso3 === trendCountry),
              ),
            )}
            mode={mode}
          />
          <p className="caption">
            Events per publication day (UTC). Each panel has its own scale: protests are about 1% of
            cooperation events and would be a flat line on a shared axis.
          </p>
        </section>
      </div>

      <details className="table-section">
        <summary>Table by country</summary>
        <CountryTable rows={view.totals} />
      </details>
    </div>
  )
}

function MetricMap({ rows, metric, mode }: { rows: CountryTotals[]; metric: Metric; mode: Mode }) {
  const build = useCallback(
    (width: number): PlotOptions => {
      const shapes = new Map(COUNTRY_SHAPES.map((s) => [s.id, s]))
      const data: ChoroplethDatum[] = []
      for (const row of rows) {
        const shape = row.iso_numeric ? shapes.get(row.iso_numeric) : undefined
        const value = row[metric]
        if (shape && value !== null) {
          data.push({ shape, name: row.country_name, value, label: formatMetric(metric, value) })
        }
      }
      const diverging = METRICS[metric].kind === 'diverging'
      const limit = absQuantile(data.map((d) => d.value))
      return choropleth(data, {
        mode,
        height: Math.round(width * 0.45),
        color: diverging
          ? {
              type: 'linear',
              domain: [-limit, 0, limit],
              range: DIVERGING_RED_BLUE[mode],
              clamp: true,
              legend: true,
              label: METRICS[metric].label,
            }
          : {
              type: 'linear',
              range: sequentialRamp(mode),
              legend: true,
              label: METRICS[metric].label,
            },
      })
    },
    [rows, metric, mode],
  )
  return <PlotFigure build={build} label={`World map of ${METRICS[metric].label.toLowerCase()}`} />
}

function TopCountries({
  rows,
  metric,
  mode,
}: {
  rows: CountryTotals[]
  metric: Metric
  mode: Mode
}) {
  const build = useCallback((): PlotOptions => {
    const top = [...rows]
      .filter((r) => r[metric] !== null)
      .sort((a, b) => (b[metric] ?? 0) - (a[metric] ?? 0))
      .slice(0, 15)
    return horizontalBars(top, {
      x: (r) => r[metric] ?? 0,
      y: (r) => r.country_name,
      format: (v) => formatMetric(metric, v),
      mode,
      xLabel: METRICS[metric].label,
    })
  }, [rows, metric, mode])
  return (
    <PlotFigure
      build={build}
      label={`Top 15 countries by ${METRICS[metric].label.toLowerCase()}`}
    />
  )
}

/** Small multiples: one panel per group, each with its own y scale and a crosshair. */
function Trend({ points, mode }: { points: TrendPoint[]; mode: Mode }) {
  return (
    <div className="small-multiples">
      {TREND_GROUPS.map((group) => (
        <TrendPanel key={group} points={points} group={group} mode={mode} />
      ))}
    </div>
  )
}

function TrendPanel({
  points,
  group,
  mode,
}: {
  points: TrendPoint[]
  group: Exclude<Group, 'other'>
  mode: Mode
}) {
  const build = useCallback(
    (): PlotOptions => ({
      height: 140,
      marginLeft: 50,
      style: baseStyle(),
      x: { type: 'utc', label: null, ticks: 5 },
      y: {
        label: null,
        grid: true,
        nice: true,
        zero: true,
        ticks: 3,
        tickFormat: tickFormatFor(Math.max(0, ...points.map((p) => p[group]))),
      },
      marks: [
        ruleY([0], { stroke: 'var(--axis)' }),
        lineY(points, {
          x: 'day',
          y: group,
          stroke: groupColor(group, mode),
          strokeWidth: 2,
          strokeLinejoin: 'round',
          strokeLinecap: 'round',
        }),
        ruleX(points, pointerX({ x: 'day', stroke: 'var(--text-secondary)', strokeWidth: 1 })),
        tip(
          points,
          pointerX({
            x: 'day',
            y: group,
            ...tipStyle(mode),
            title: (p: TrendPoint) => `${fmtInt(p[group])} events\n${fmtDay(p.day)}`,
          }),
        ),
      ],
    }),
    [points, group, mode],
  )
  return (
    <figure className="panel">
      <figcaption>
        <span
          className="line-key"
          style={{ background: groupColor(group, mode) }}
          aria-hidden="true"
        />
        {GROUPS[group].label}
      </figcaption>
      <PlotFigure build={build} label={`Daily ${GROUPS[group].label.toLowerCase()} events`} />
    </figure>
  )
}

function CountryTable({ rows }: { rows: CountryTotals[] }) {
  const sorted = [...rows].sort((a, b) => b.total_events - a.total_events)
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Country</th>
            <th className="num">Events</th>
            <th className="num">Protests</th>
            <th className="num">Armed violence</th>
            <th className="num">Protests/1,000</th>
            <th className="num">Conflict %</th>
            <th className="num">Tone</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr key={r.country_iso3}>
              <td>{r.country_name}</td>
              <td className="num">{fmtInt(r.total_events)}</td>
              <td className="num">{fmtInt(r.protest_events)}</td>
              <td className="num">{fmtInt(r.armed_violence_events)}</td>
              <td className="num">{fmtDecimal(r.protests_per_1000)}</td>
              <td className="num">{fmtDecimal(r.conflict_share_pct)}</td>
              <td className="num">{fmtSigned(r.weighted_avg_tone, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
