import { lineY, pointerX, ruleX, ruleY, tip } from '@observablehq/plot'
import type { PlotOptions } from '@observablehq/plot'
import { useCallback, useMemo, useRef } from 'react'
import { Link, useSearchParams } from 'react-router'
import { baseStyle, choropleth, COUNTRY_SHAPES, horizontalBars, tipStyle } from '../charts/common'
import type { ChoroplethDatum } from '../charts/common'
import { heatmapLayout, heatmapPlot, monthlyMeans } from '../charts/heatmap'
import type { HeatmapCell, HeatmapLayout } from '../charts/heatmap'
import { PlotFigure } from '../charts/PlotFigure'
import { Kpi } from '../components/Kpi'
import { DataState, Notice } from '../components/Notice'
import { useTheme } from '../components/ThemeProvider'
import { useFiles, useManifest } from '../data/hooks'
import { tableFiles } from '../data/manifest'
import type { Country, CountryIndex, CountryTopStory } from '../data/types'
import { decodeEntities, fmtDay, fmtInt, fmtMonth, fmtSigned, safeUrl } from '../format'
import { scrollBelowHeader } from '../scroll'
import type { Mode } from '../theme'
import { BAR, sequentialRamp } from '../theme'

const SCORES = {
  escalation_score: 'Escalation (this week vs the country’s own normal)',
  instability_score: 'Instability (escalation and baseline risk)',
  baseline_risk: 'Baseline risk (structural)',
} as const
type Score = keyof typeof SCORES

/** Scores the history heatmap can show. All exist on the same days: a country's week
 *  has either all of them or none (too little news, or too short a history). */
const HISTORY_SCORES = {
  escalation_score: 'Escalation',
  conflict_pillar: 'Conflict pillar',
  protest_pillar: 'Protest pillar',
  sentiment_pillar: 'Sentiment pillar',
  instability_score: 'Instability',
} as const
type HistoryScore = keyof typeof HISTORY_SCORES

const PILLARS = {
  conflict_pillar: 'Conflict',
  protest_pillar: 'Protests',
  sentiment_pillar: 'Sentiment',
} as const

const DRIVERS = { conflict: 'conflict', protest: 'protests', sentiment: 'sentiment' }

interface Scored extends CountryIndex {
  country_name: string
  iso_numeric: string | null
}

function fmtScore(value: number | null | undefined): string {
  return value == null ? '—' : fmtInt(value)
}

export default function InstabilityPage() {
  const { mode } = useTheme()
  const [params, setParams] = useSearchParams()
  const score = (Object.keys(SCORES).find((s) => s === params.get('score')) ??
    'escalation_score') as Score
  const history = (Object.keys(HISTORY_SCORES).find((s) => s === params.get('history')) ??
    'escalation_score') as HistoryScore
  const why = useRef<HTMLElement>(null)

  const manifest = useManifest()
  const index = useFiles<CountryIndex>(tableFiles(manifest.data, 'country_instability'))
  const countryRows = useFiles<Country>(tableFiles(manifest.data, 'countries'))
  const topStories = useFiles<CountryTopStory>(tableFiles(manifest.data, 'country_top_stories'))

  const view = useMemo(() => {
    if (!index.data || !countryRows.data) return null
    const countries = new Map(countryRows.data.map((c) => [c.country_iso3, c]))
    const named = (row: CountryIndex): Scored => ({
      ...row,
      country_name: countries.get(row.country_iso3)?.country_name ?? row.country_iso3,
      iso_numeric: countries.get(row.country_iso3)?.country_iso_numeric ?? null,
    })
    const latestDay = Math.max(...index.data.map((r) => r.date_day))
    const latest = index.data.filter((r) => r.date_day === latestDay).map(named)
    const ranked = latest
      .filter((r) => r.escalation_score !== null)
      .sort((a, b) => (b.escalation_score ?? 0) - (a.escalation_score ?? 0))
    return { latestDay, latest, ranked, countries }
  }, [index.data, countryRows.data])

  const layout = useMemo(() => {
    if (!index.data || !view) return null
    const countries = new Map(
      [...view.countries.values()].map((c) => [
        c.country_iso3,
        { name: c.country_name, continent: c.continent_name },
      ]),
    )
    return heatmapLayout(index.data, (r) => r[history], countries)
  }, [index.data, view, history])

  const error = manifest.error ?? index.error ?? countryRows.error
  if (error || !view) {
    return (
      <>
        <h1>Instability index</h1>
        <DataState error={error} loading={!error} />
      </>
    )
  }

  const chosen = params.get('country')
  // Any country with a row on the latest day: the heatmap also opens countries without a
  // score this week.
  const row = view.latest.find((r) => r.country_iso3 === chosen) ?? view.ranked[0]
  const choices = !row || view.ranked.includes(row) ? view.ranked : [...view.ranked, row]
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

  return (
    <div className="instability-page">
      <h1>Instability index</h1>
      <Notice>
        <strong>Experimental (v1).</strong> Escalation measures how unusual a country’s news is this
        week; it is not a reliable sign of rising violence: in the backtest against UCDP, the weekly
        top 10 did no better than chance. It is not a forecast. Baseline risk combines UCDP
        fatalities (about a month behind) and World Bank political stability. Sources: GDELT, UCDP
        and World Bank (CC BY 4.0).{' '}
        <a href="https://github.com/ManuelBenLya/WorldVision/blob/main/docs/index-methodology.md">
          Methodology
        </a>
      </Notice>
      {!row ? (
        <Notice tone="warning">
          No country has a score yet: the index needs at least 9 weeks of event history.
        </Notice>
      ) : (
        <>
          <p className="caption">Scores for the 7 days to {fmtDay(view.latestDay)}.</p>
          <div className="two-columns">
            <section>
              <h2>Unusual this week · escalation (0–100)</h2>
              <Ranking rows={view.ranked.slice(0, 15)} mode={mode} />
            </section>
            <section>
              <div className="section-heading">
                <h2>World map</h2>
                <label className="field inline">
                  <span className="field-label">Score</span>
                  <select
                    value={score}
                    onChange={(e) => {
                      set('score', e.target.value === 'escalation_score' ? null : e.target.value)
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
              <ScoreMap rows={view.latest} score={score} mode={mode} />
              <p className="caption">
                {view.ranked.length} countries have enough news volume for an escalation score. Grey
                means no score, not stability.
              </p>
            </section>
          </div>

          <section className="country-detail" ref={why}>
            <div className="section-heading">
              <h2>Why? {row.country_name}</h2>
              <label className="field inline">
                <span className="field-label">Country</span>
                <select
                  value={row.country_iso3}
                  onChange={(e) => {
                    set('country', e.target.value)
                  }}
                >
                  {[...choices]
                    .sort((a, b) => a.country_name.localeCompare(b.country_name))
                    .map((r) => (
                      <option key={r.country_iso3} value={r.country_iso3}>
                        {r.country_name}
                      </option>
                    ))}
                </select>
              </label>
            </div>
            <div className="kpis">
              <Kpi label="Escalation" value={fmtScore(row.escalation_score)} />
              <Kpi label="Baseline risk" value={fmtScore(row.baseline_risk)} />
              <Kpi
                label="Instability"
                value={fmtScore(row.instability_score)}
                note={
                  row.score_delta === null
                    ? undefined
                    : `${fmtSigned(row.score_delta, 0)} vs 7 days earlier`
                }
              />
            </div>
            {row.fatalities_365d !== null && (
              <p className="caption">
                UCDP fatalities in the past 12 months: {fmtInt(row.fatalities_365d)}
              </p>
            )}
            <div className="two-columns">
              <figure className="panel">
                <figcaption>Pillars, 0–100 (0 = a normal week)</figcaption>
                {row.escalation_score === null ? (
                  <p className="caption">
                    No score for the 7 days to {fmtDay(view.latestDay)}: too little news, or too
                    short a history.
                  </p>
                ) : (
                  <Pillars row={row} mode={mode} />
                )}
              </figure>
              <figure className="panel">
                <figcaption>Escalation over time (0–100)</figcaption>
                <EscalationHistory
                  rows={index.data?.filter((r) => r.country_iso3 === row.country_iso3) ?? []}
                  mode={mode}
                />
              </figure>
            </div>
            <h3>Top stories of the week</h3>
            <p className="caption">
              {row.top_driver && row.top_driver !== 'sentiment'
                ? `Main driver: ${DRIVERS[row.top_driver]}. Stories of that kind, most covered first.`
                : 'Most covered stories of any kind.'}
            </p>
            <ul className="country-stories">
              {(topStories.data ?? [])
                .filter((s) => s.country_iso3 === row.country_iso3)
                .sort((a, b) => a.story_rank - b.story_rank)
                .map((story) => {
                  const url = safeUrl(story.source_url)
                  return (
                    <li key={story.story_id}>
                      {url ? (
                        <a href={url} target="_blank" rel="noreferrer">
                          {decodeEntities(story.title)}
                        </a>
                      ) : (
                        decodeEntities(story.title)
                      )}
                      <small>
                        {story.source_name} ·{' '}
                        <Link to={`/?story=${story.story_id}&window=7d`}>show on the map</Link>
                      </small>
                    </li>
                  )
                })}
            </ul>
          </section>

          {layout && (
            <section className="history-section">
              <div className="section-heading">
                <h2>History by country</h2>
                <label className="field inline">
                  <span className="field-label">Score</span>
                  <select
                    value={history}
                    onChange={(e) => {
                      set('history', e.target.value === 'escalation_score' ? null : e.target.value)
                    }}
                  >
                    {Object.entries(HISTORY_SCORES).map(([key, label]) => (
                      <option key={key} value={key}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <p className="caption">
                Each column is a day, and each cell the score of the 7 days to that day (0–100).
                Countries are grouped by continent, highest average first. Grey means no score that
                week, not stability. Click a country to see why.
              </p>
              <HistoryHeatmap
                layout={layout}
                label={HISTORY_SCORES[history]}
                selected={row.country_iso3}
                mode={mode}
                onSelect={(iso3) => {
                  set('country', iso3)
                  scrollBelowHeader(why.current)
                }}
              />
            </section>
          )}

          <details className="table-section">
            <summary>Table of all scored countries</summary>
            <ScoredTable rows={view.ranked} />
          </details>
          {layout && (
            <details className="table-section">
              <summary>Table of monthly averages · {HISTORY_SCORES[history].toLowerCase()}</summary>
              <HistoryTable layout={layout} />
            </details>
          )}
        </>
      )}
    </div>
  )
}

function Ranking({ rows, mode }: { rows: Scored[]; mode: Mode }) {
  const build = useCallback(
    (): PlotOptions =>
      horizontalBars(rows, {
        x: (r) => r.escalation_score ?? 0,
        y: (r) => r.country_name,
        format: (v) => fmtInt(v),
        mode,
        xLabel: 'Escalation (0–100)',
        domain: [0, 100],
      }),
    [rows, mode],
  )
  return <PlotFigure build={build} label="Top 15 countries by escalation this week" />
}

function ScoreMap({ rows, score, mode }: { rows: Scored[]; score: Score; mode: Mode }) {
  const build = useCallback(
    (width: number): PlotOptions => {
      const shapes = new Map(COUNTRY_SHAPES.map((s) => [s.id, s]))
      const data: ChoroplethDatum[] = []
      for (const row of rows) {
        const shape = row.iso_numeric ? shapes.get(row.iso_numeric) : undefined
        const value = row[score]
        if (shape && value !== null) {
          data.push({ shape, name: row.country_name, value, label: fmtInt(value) })
        }
      }
      return choropleth(data, {
        mode,
        height: Math.round(width * 0.45),
        color: {
          type: 'linear',
          domain: [0, 100],
          range: sequentialRamp(mode),
          legend: true,
          label: 'Score',
        },
      })
    },
    [rows, score, mode],
  )
  return <PlotFigure build={build} label={`World map of ${SCORES[score].toLowerCase()}`} />
}

function Pillars({ row, mode }: { row: Scored; mode: Mode }) {
  const build = useCallback(
    (): PlotOptions =>
      horizontalBars(
        Object.entries(PILLARS).map(([key, label]) => ({
          label,
          value: Math.max(0, row[key as keyof typeof PILLARS] ?? 0),
        })),
        {
          x: (d) => d.value,
          y: (d) => d.label,
          format: (v) => fmtInt(v),
          mode,
          xLabel: 'Score (0–100)',
          domain: [0, 100],
        },
      ),
    [row, mode],
  )
  return <PlotFigure build={build} label={`Escalation pillars of ${row.country_name}`} />
}

function EscalationHistory({ rows, mode }: { rows: CountryIndex[]; mode: Mode }) {
  const build = useCallback((): PlotOptions => {
    const points = rows
      .filter((r) => r.escalation_score !== null)
      .sort((a, b) => a.date_day - b.date_day)
    return {
      height: 200,
      marginLeft: 40,
      style: baseStyle(),
      x: { type: 'utc', label: null, ticks: 5 },
      y: { label: null, domain: [0, 100], grid: true, ticks: 5 },
      marks: [
        ruleY([0], { stroke: 'var(--axis)' }),
        lineY(points, {
          x: 'date_day',
          y: 'escalation_score',
          stroke: BAR[mode],
          strokeWidth: 2,
          strokeLinejoin: 'round',
          strokeLinecap: 'round',
        }),
        ruleX(points, pointerX({ x: 'date_day', stroke: 'var(--text-secondary)', strokeWidth: 1 })),
        tip(
          points,
          pointerX({
            x: 'date_day',
            y: 'escalation_score',
            ...tipStyle(mode),
            title: (r: CountryIndex) =>
              `${fmtScore(r.escalation_score)}\n7 days to ${fmtDay(r.date_day)}`,
          }),
        ),
      ],
    }
  }, [rows, mode])
  return <PlotFigure build={build} label="Escalation score over time" />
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
  const pick = useCallback(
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
        onPick={pick}
      />
    </div>
  )
}

/** The heatmap's table view: one row per country, in the heatmap's order, one column per
 *  month. */
function HistoryTable({ layout }: { layout: HeatmapLayout }) {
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

function ScoredTable({ rows }: { rows: Scored[] }) {
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Country</th>
            <th className="num">Escalation</th>
            <th className="num">Instability</th>
            <th className="num">Baseline risk</th>
            <th className="num">Conflict</th>
            <th className="num">Protests</th>
            <th className="num">Sentiment</th>
            <th className="num">Incidents (7 days)</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.country_iso3}>
              <td>{r.country_name}</td>
              <td className="num">{fmtScore(r.escalation_score)}</td>
              <td className="num">{fmtScore(r.instability_score)}</td>
              <td className="num">{fmtScore(r.baseline_risk)}</td>
              <td className="num">{fmtScore(r.conflict_pillar)}</td>
              <td className="num">{fmtScore(r.protest_pillar)}</td>
              <td className="num">{fmtScore(r.sentiment_pillar)}</td>
              <td className="num">{fmtInt(r.incidents_7d)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
