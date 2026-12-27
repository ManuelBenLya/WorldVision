import { lineY, pointerX, ruleX, ruleY, tip } from '@observablehq/plot'
import type { PlotOptions } from '@observablehq/plot'
import { useCallback } from 'react'
import { baseStyle, tipStyle } from '../charts/common'
import { PlotFigure } from '../charts/PlotFigure'
import { TableScroll } from '../components/TableScroll'
import type { CountryViolenceRisk } from '../data/types'
import { fmtInt, fmtSigned } from '../format'
import type { Mode } from '../theme'
import { BAR } from '../theme'
import { deathMonths, fmtProbability, riskMonths } from './violenceRisk'

/** Why a country has its violence risk: the three facts behind it, and its past months. */
export function RiskReasons({
  name,
  row,
  history,
  mode,
}: {
  name: string
  row: CountryViolenceRisk
  history: CountryViolenceRisk[]
  mode: Mode
}) {
  return (
    <>
      <h3>Violence risk</h3>
      <p className="caption">
        {fmtProbability(row.violence_risk)} is the probability of at least 25 deaths in organised
        violence in {name} in {riskMonths(row.month_start)}. It comes from three facts, not from the
        news.
      </p>
      <div className="two-columns">
        <figure className="panel">
          <figcaption>What it is based on</figcaption>
          <dl className="facts">
            <Fact
              label="Deaths, last 3 published months"
              note={deathMonths(row.month_start, 3)}
              value={fmtInt(row.deaths_3m)}
            />
            <Fact
              label="Deaths, last 12 published months"
              note={deathMonths(row.month_start, 12)}
              value={fmtInt(row.deaths_12m)}
            />
            <Fact
              label={`Political stability, ${row.stability_year}`}
              note="World Bank, from about −2.5 (least stable) to +2.5"
              value={fmtSigned(row.political_stability)}
            />
          </dl>
          <p className="caption">
            Deaths recorded by UCDP, without the events it dates across several months. The total
            above differs because it ends today, with the last months still to be published.
          </p>
        </figure>
        <figure className="panel">
          <figcaption>Violence risk by month (%)</figcaption>
          <RiskHistory rows={history} mode={mode} />
        </figure>
      </div>
    </>
  )
}

function Fact({ label, note, value }: { label: string; note: string; value: string }) {
  return (
    <div>
      <dt>
        {label}
        <small>{note}</small>
      </dt>
      <dd>{value}</dd>
    </div>
  )
}

function RiskHistory({ rows, mode }: { rows: CountryViolenceRisk[]; mode: Mode }) {
  const build = useCallback((): PlotOptions => {
    const points = [...rows]
      .sort((a, b) => a.month_start - b.month_start)
      .map((r) => ({ ...r, percent: r.violence_risk * 100 }))
    return {
      height: 200,
      marginLeft: 40,
      style: baseStyle(),
      x: { type: 'utc', label: null, ticks: 5 },
      y: { label: null, domain: [0, 100], grid: true, ticks: 5 },
      marks: [
        ruleY([0], { stroke: 'var(--axis)' }),
        lineY(points, {
          x: 'month_start',
          y: 'percent',
          stroke: BAR[mode],
          strokeWidth: 2,
          strokeLinejoin: 'round',
          strokeLinecap: 'round',
        }),
        ruleX(
          points,
          pointerX({ x: 'month_start', stroke: 'var(--text-secondary)', strokeWidth: 1 }),
        ),
        tip(
          points,
          pointerX({
            x: 'month_start',
            y: 'percent',
            ...tipStyle(mode),
            title: (r: CountryViolenceRisk) =>
              `${fmtProbability(r.violence_risk)}\n${riskMonths(r.month_start)}`,
          }),
        ),
      ],
    }
  }, [rows, mode])
  return <PlotFigure build={build} label="Violence risk by month" />
}

/** The map's table view: every country, highest risk first, with the facts behind it. */
export function RiskTable({ rows }: { rows: (CountryViolenceRisk & { country_name: string })[] }) {
  return (
    <TableScroll label="Violence risk by country">
      <thead>
        <tr>
          <th scope="col">Country</th>
          <th scope="col" className="num">
            Violence risk
          </th>
          <th scope="col" className="num">
            Deaths, 3 months
          </th>
          <th scope="col" className="num">
            Deaths, 12 months
          </th>
          <th scope="col" className="num">
            Political stability
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.country_iso3}>
            <td>{r.country_name}</td>
            <td className="num">{fmtProbability(r.violence_risk)}</td>
            <td className="num">{fmtInt(r.deaths_3m)}</td>
            <td className="num">{fmtInt(r.deaths_12m)}</td>
            <td className="num">{fmtSigned(r.political_stability)}</td>
          </tr>
        ))}
      </tbody>
    </TableScroll>
  )
}
