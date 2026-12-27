import { lineY, pointerX, ruleX, ruleY, tip } from '@observablehq/plot'
import type { PlotOptions } from '@observablehq/plot'
import { lazy, Suspense, useCallback, useMemo, useRef } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { baseStyle, horizontalBars, tipStyle } from '../charts/common'
import { PlotFigure } from '../charts/PlotFigure'
import { Kpi, Kpis } from '../components/Kpi'
import { LoadError, Notice } from '../components/Notice'
import { TableScroll } from '../components/TableScroll'
import { useTheme } from '../components/ThemeProvider'
import { useFiles, useManifest } from '../data/hooks'
import { dataUntil, tableFiles } from '../data/manifest'
import type {
  Country,
  CountryIndex,
  CountryTopStory,
  CountryViolenceArticles,
  CountryViolenceRisk,
  MapPoint,
} from '../data/types'
import { decodeEntities, fmtDay, fmtInt, fmtSigned, safeUrl } from '../format'
import { HistorySection } from '../instability/HistorySection'
import { firstStories, unusualCountries } from '../instability/ranking'
import { MapLegend } from '../instability/MapLegend'
import { layersFromParam, layersToParam, MAP_WINDOWS, mapStories } from '../instability/mapLayers'
import type { MapValue } from '../instability/mapLayers'
import { inRegion, regionFromParam } from '../instability/regions'
import { ScoreNote } from '../instability/ScoreNote'
import type { List } from '../instability/ListButtons'
import { TopCountries } from '../instability/TopCountries'
import { RiskReasons, RiskTable } from '../instability/ViolenceRisk'
import { fmtProbability, latestRisk, riskMonths } from '../instability/violenceRisk'
import { daysInWindow, windowMs } from '../map/filters'
import { scrollBelowHeader } from '../scroll'
import type { Mode } from '../theme'
import { BAR } from '../theme'
import { IndexSkeleton, ScoreMapSkeleton } from './skeletons'

// MapLibre and the country shapes: the rest of the page does not wait for them.
const ScoreMap = lazy(() => import('../instability/ScoreMap'))

/** The scores the map draws: the one each list ranks. */
const SCORE_LABELS = { violence_risk: 'Violence risk', escalation_score: 'Escalation' } as const
type Score = keyof typeof SCORE_LABELS

/** The scores of "Why?", in the order they appear. */
const SCORE_NOTE_ORDER = [
  ['escalation_score', 'Escalation'],
  ['conflict_pillar', 'Conflict pillar'],
  ['protest_pillar', 'Protest pillar'],
  ['sentiment_pillar', 'Sentiment pillar'],
  ['baseline_risk', 'Baseline risk'],
  ['instability_score', 'Instability'],
  ['violence_risk', 'Violence risk'],
] as const

const PILLARS = {
  conflict_pillar: 'Conflict',
  protest_pillar: 'Protests',
  sentiment_pillar: 'Sentiment',
} as const

const DRIVERS = { conflict: 'conflict', protest: 'protests', sentiment: 'sentiment' }

interface Named {
  country_name: string
  iso_numeric: string | null
}
type Scored = CountryIndex & Named
type Risk = CountryViolenceRisk & Named

function fmtScore(value: number | null | undefined): string {
  return value == null ? '—' : fmtInt(value)
}

export default function InstabilityPage() {
  const { mode } = useTheme()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const why = useRef<HTMLElement>(null)

  const manifest = useManifest()
  const index = useFiles<CountryIndex>(tableFiles(manifest.data, 'country_instability'))
  const countryRows = useFiles<Country>(tableFiles(manifest.data, 'countries'))
  const riskRows = useFiles<CountryViolenceRisk>(tableFiles(manifest.data, 'country_violence_risk'))
  const articleRows = useFiles<CountryViolenceArticles>(
    tableFiles(manifest.data, 'country_violence_articles'),
  )
  const topStories = useFiles<CountryTopStory>(tableFiles(manifest.data, 'country_top_stories'))

  const view = useMemo(() => {
    // The page can do without these two tables, but waits for them: the first list and the
    // map depend on whether they are there.
    const riskData = riskRows.data ?? (riskRows.error ? [] : null)
    const articles = articleRows.data ?? (articleRows.error ? [] : null)
    if (!index.data || !countryRows.data || !riskData || !articles) return null
    const countries = new Map(countryRows.data.map((c) => [c.country_iso3, c]))
    const named = <T extends { country_iso3: string }>(row: T): T & Named => ({
      ...row,
      country_name: countries.get(row.country_iso3)?.country_name ?? row.country_iso3,
      iso_numeric: countries.get(row.country_iso3)?.country_iso_numeric ?? null,
    })
    const latestDay = Math.max(...index.data.map((r) => r.date_day))
    const latest = index.data.filter((r) => r.date_day === latestDay).map(named)
    const ranked = latest
      .filter((r) => r.escalation_score !== null)
      .sort((a, b) => (b.escalation_score ?? 0) - (a.escalation_score ?? 0))
    const risk = latestRisk(riskData).map(named)
    const risks = new Map(risk.map((r) => [r.country_iso3, r]))
    const unusual = unusualCountries(ranked, articles, risks)
    return { latestDay, latest, ranked, risk, risks, unusual, countries }
  }, [
    index.data,
    countryRows.data,
    riskRows.data,
    riskRows.error,
    articleRows.data,
    articleRows.error,
  ])
  const firstStory = useMemo(() => firstStories(topStories.data ?? []), [topStories.data])

  // An export without the violence risk has one list, the unusual countries.
  const hasRisk = (view?.risk.length ?? 0) > 0
  const list: List = hasRisk && params.get('top') !== 'unusual' ? 'risk' : 'unusual'
  const score: Score = list === 'risk' ? 'violence_risk' : 'escalation_score'
  const mapValues = useMemo(
    () => (view ? valuesOf(view.latest, view.risk, score) : []),
    [view, score],
  )

  // The news over the map: only the days of its window.
  const mapWindow = MAP_WINDOWS.find((w) => w === params.get('window')) ?? MAP_WINDOWS[0]
  const layerParam = params.get('news')
  const anchor = manifest.data ? dataUntil(manifest.data) : null
  const days = anchor === null ? null : daysInWindow(anchor, windowMs(mapWindow))
  const points = useFiles<MapPoint>(
    days ? tableFiles(manifest.data, 'map_points', (d) => days.has(String(d))) : [],
  )
  const drawn = useMemo(
    () =>
      points.data && anchor !== null
        ? mapStories(points.data, layersFromParam(layerParam), mapWindow, anchor)
        : [],
    [points.data, layerParam, mapWindow, anchor],
  )

  const error = manifest.error ?? index.error ?? countryRows.error
  if (error) {
    return (
      <>
        <h1>Instability index</h1>
        <LoadError error={error} />
      </>
    )
  }
  // Without the manifest there are no files to ask for, and no files read as no rows.
  if (!manifest.data || !view) return <IndexSkeleton />

  const chosen = params.get('country')
  // Any country with a row on the latest day: the heatmap also opens countries without a
  // score this week.
  const find = (iso3: string | null | undefined) => view.latest.find((r) => r.country_iso3 === iso3)
  const region = regionFromParam(params.get('region'))
  const risky = inRegion(view.risk, region, view.countries)
  const unusual = inRegion(view.unusual, region, view.countries)
  const first = (list === 'risk' ? risky : unusual)[0]
  // Without news scores the index has nothing to show yet, whatever the violence risk.
  const row = view.ranked[0] && (find(chosen) ?? find(first?.country_iso3) ?? view.ranked[0])
  const { risks } = view
  const choices = view.latest.filter(
    (r) => r.escalation_score !== null || risks.has(r.country_iso3) || r === row,
  )
  const risk = row && risks.get(row.country_iso3)
  const riskMonth = view.risk[0] && riskMonths(view.risk[0].month_start)
  const stories = (topStories.data ?? [])
    .filter((s) => s.country_iso3 === row?.country_iso3)
    .sort((a, b) => a.story_rank - b.story_rank)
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
  const showList = (next: List) => {
    set('top', next === 'risk' ? null : next)
  }
  const showCountry = (iso3: string) => {
    set('country', iso3)
    scrollBelowHeader(why.current)
  }

  return (
    <div className="instability-page">
      <h1>Instability index</h1>
      <Notice>
        {hasRisk &&
          'Violence risk is the probability of deadly violence this month or the next, from recorded deaths and not from the news. '}
        Escalation measures how unusual a country’s news is this week against its own previous 12
        weeks: it does not measure violence and is not a forecast. Baseline risk combines UCDP
        fatalities (about a month behind) and World Bank political stability.{' '}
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
          <p className="caption">
            {hasRisk
              ? `Violence risk: ${riskMonth ?? ''}. Scores from the news: the 7 days to ${fmtDay(view.latestDay)}.`
              : `Scores for the 7 days to ${fmtDay(view.latestDay)}.`}
          </p>
          <div className="two-columns index-top">
            <TopCountries
              list={list}
              lists={hasRisk}
              region={region}
              risk={risky}
              unusual={unusual}
              filtered={view.unusual.length < view.ranked.length}
              stories={firstStory}
              onList={showList}
              onRegion={(next) => {
                set('region', next)
              }}
              onCountry={showCountry}
            />
            <section className="card">
              <div className="section-heading">
                <h2>
                  {region?.name ?? 'World'} map · {SCORE_LABELS[score].toLowerCase()}
                </h2>
              </div>
              <Suspense fallback={<ScoreMapSkeleton />}>
                <ScoreMap
                  values={mapValues}
                  ramp={score === 'violence_risk' ? 'risk' : 'news'}
                  marked={score === 'violence_risk'}
                  measure={SCORE_LABELS[score]}
                  stories={drawn}
                  chosen={row.iso_numeric}
                  bounds={region?.bounds ?? null}
                  onCountry={showCountry}
                  onStory={(id) => {
                    void navigate(`/?story=${id}&window=7d`)
                  }}
                >
                  <MapLegend
                    risk={score === 'violence_risk'}
                    layers={layersFromParam(layerParam)}
                    window={mapWindow}
                    stories={drawn}
                    onLayers={(layers) => {
                      set('news', layersToParam(layers))
                    }}
                    onWindow={(next) => {
                      set('window', next === MAP_WINDOWS[0] ? null : next)
                    }}
                  />
                </ScoreMap>
              </Suspense>
              <p className="caption">
                {score === 'violence_risk'
                  ? `Probability of at least 25 deaths in ${riskMonth ?? ''}, for ${fmtInt(view.risk.length)} countries.`
                  : `${fmtInt(view.ranked.length)} countries have enough news volume for an escalation score.`}{' '}
                Grey means no score, not stability.
              </p>
              <ScoreNote score={score} label={SCORE_LABELS[score]} />
            </section>
          </div>

          <section className="card country-detail" ref={why}>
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
            <Kpis>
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
              {hasRisk && (
                <Kpi
                  label="Violence risk"
                  value={fmtProbability(risk?.violence_risk)}
                  note={riskMonth}
                />
              )}
            </Kpis>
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
            {risk && (
              <RiskReasons
                name={row.country_name}
                row={risk}
                history={(riskRows.data ?? []).filter((r) => r.country_iso3 === row.country_iso3)}
                mode={mode}
              />
            )}
            <details className="table-section">
              <summary>What each score means</summary>
              {SCORE_NOTE_ORDER.filter(([key]) => key !== 'violence_risk' || hasRisk).map(
                ([key, label]) => (
                  <ScoreNote key={key} score={key} label={label} />
                ),
              )}
            </details>
            <h3>Top stories of the week</h3>
            <p className="caption">
              {row.top_driver && row.top_driver !== 'sentiment'
                ? `Main driver: ${DRIVERS[row.top_driver]}. Stories of that kind, most covered first.`
                : 'Most covered stories of any kind.'}
            </p>
            {stories.length > 0 ? (
              <ul className="country-stories">
                {stories.map((story) => {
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
            ) : (
              topStories.data && <p>No story of the week to show for {row.country_name}.</p>
            )}
          </section>

          <HistorySection
            list={list}
            lists={hasRisk}
            region={region}
            index={index.data ?? []}
            risk={riskRows.data ?? []}
            countries={view.countries}
            params={params}
            set={set}
            selected={row.country_iso3}
            mode={mode}
            onList={showList}
            onSelectCountry={showCountry}
          />

          <details className="table-section">
            <summary>Table of all scored countries</summary>
            <ScoredTable rows={view.ranked} />
          </details>
          {hasRisk && (
            <details className="table-section">
              <summary>Table of violence risk · {riskMonth}</summary>
              <RiskTable rows={view.risk} />
            </details>
          )}
        </>
      )}
    </div>
  )
}

function valuesOf(rows: Scored[], risk: Risk[], score: Score): MapValue[] {
  if (score === 'violence_risk') {
    return risk.map((r) => ({
      country_iso3: r.country_iso3,
      country_name: r.country_name,
      iso_numeric: r.iso_numeric,
      value: r.violence_risk * 100,
      label: fmtProbability(r.violence_risk),
    }))
  }
  return rows.flatMap((r) => {
    const value = r.escalation_score
    if (value === null) return []
    const { country_iso3, country_name, iso_numeric } = r
    return { country_iso3, country_name, iso_numeric, value, label: fmtInt(value) }
  })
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

function ScoredTable({ rows }: { rows: Scored[] }) {
  return (
    <TableScroll label="Scored countries">
      <thead>
        <tr>
          <th scope="col">Country</th>
          <th scope="col" className="num">
            Escalation
          </th>
          <th scope="col" className="num">
            Instability
          </th>
          <th scope="col" className="num">
            Baseline risk
          </th>
          <th scope="col" className="num">
            Conflict
          </th>
          <th scope="col" className="num">
            Protests
          </th>
          <th scope="col" className="num">
            Sentiment
          </th>
          <th scope="col" className="num">
            Incidents (7 days)
          </th>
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
    </TableScroll>
  )
}
