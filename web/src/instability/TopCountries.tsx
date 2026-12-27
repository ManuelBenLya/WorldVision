import { Segmented } from '../components/Segmented'
import type { CountryIndex, CountryTopStory, CountryViolenceRisk } from '../data/types'
import { decodeEntities, fmtInt, fmtPercent, safeUrl } from '../format'
import { DRIVER_LABELS, MIN_RISK, MIN_VIOLENCE_ARTICLES, TOP } from './ranking'
import { REGIONS } from './regions'
import type { Region } from './regions'
import { deathMonths, fmtProbability, MIN_SHOWN, riskMonths } from './violenceRisk'

/** The page's two rankings: where deadly violence is most likely, and whose news changed. */
export type List = 'risk' | 'unusual'

type Named<T> = T & { country_name: string }

export function TopCountries({
  list,
  lists,
  region,
  risk,
  unusual,
  filtered,
  stories,
  onList,
  onRegion,
  onCountry,
}: {
  list: List
  /** Whether there are two lists to choose from. */
  lists: boolean
  region: Region | null
  /** The countries of the region, like `unusual`, highest first. */
  risk: Named<CountryViolenceRisk>[]
  unusual: Named<CountryIndex>[]
  /** Whether `unusual` leaves out the countries with little news about violence. */
  filtered: boolean
  stories: ReadonlyMap<string, CountryTopStory>
  onList: (list: List) => void
  onRegion: (region: string | null) => void
  onCountry: (iso3: string) => void
}) {
  return (
    <section className="card top-countries">
      <div className="section-heading">
        <h2>
          {list === 'risk'
            ? 'Where deadly violence is most likely'
            : 'Unusual this week · escalation (0–100)'}
        </h2>
      </div>
      <div className="top-controls">
        {lists && (
          <Segmented
            label="What the list and the map show"
            hideLabel
            options={[
              { value: 'risk', label: 'Violence risk' },
              { value: 'unusual', label: 'Unusual this week' },
            ]}
            value={list}
            onChange={onList}
          />
        )}
        <select
          aria-label="Region"
          value={region?.key ?? ''}
          onChange={(e) => {
            onRegion(e.target.value || null)
          }}
        >
          <option value="">World</option>
          {REGIONS.map((r) => (
            <option key={r.key} value={r.key}>
              {r.name}
            </option>
          ))}
        </select>
      </div>
      {list === 'risk' ? (
        <RiskRanking risk={risk} region={region} onCountry={onCountry} />
      ) : (
        <>
          {filtered && (
            <p className="caption">
              Whose news changed most against their own previous 12 weeks, not who is worst. Only
              countries with at least {fmtInt(MIN_VIOLENCE_ARTICLES)} articles about physical
              violence this week, or a violence risk of {fmtPercent(MIN_RISK)} or more.
            </p>
          )}
          <UnusualRanking rows={unusual.slice(0, TOP)} stories={stories} onCountry={onCountry} />
          {unusual.length === 0 && region && <p>No country of {region.name} this week.</p>}
        </>
      )}
    </section>
  )
}

function CountryButton({
  row,
  onCountry,
}: {
  row: Named<{ country_iso3: string }>
  onCountry: (iso3: string) => void
}) {
  return (
    <button
      type="button"
      className="link-button"
      onClick={() => {
        onCountry(row.country_iso3)
      }}
    >
      {row.country_name}
    </button>
  )
}

/** Numbers and no bars: at the top every probability is close to 100%. */
function RiskRanking({
  risk,
  region,
  onCountry,
}: {
  risk: Named<CountryViolenceRisk>[]
  region: Region | null
  onCountry: (iso3: string) => void
}) {
  const month = risk[0]?.month_start
  if (month === undefined) return null
  const likely = risk.filter((r) => r.violence_risk >= MIN_SHOWN)
  const rows = likely.slice(0, TOP)
  const place = region ? ` of ${region.name}` : ''
  return (
    <>
      <p className="caption">
        Probability of at least 25 deaths in organised violence in {riskMonths(month)}. Deaths are
        those UCDP published for {deathMonths(month, 3)}.
      </p>
      <table className="rank-table">
        <thead>
          <tr>
            <th scope="col">Country</th>
            <th scope="col" className="num">
              Risk
            </th>
            <th scope="col" className="num">
              Deaths, 3 months
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.country_iso3}>
              <td>
                <CountryButton row={r} onCountry={onCountry} />
              </td>
              <td className="num">{fmtProbability(r.violence_risk)}</td>
              <td className="num">{fmtInt(r.deaths_3m)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="caption">
        {likely.length > rows.length
          ? `The first ${fmtInt(rows.length)} of the ${fmtInt(likely.length)} countries${place} at ${fmtPercent(MIN_SHOWN)} or more.`
          : `The other ${fmtInt(risk.length - rows.length)} countries${place} are below ${fmtPercent(MIN_SHOWN)}.`}
      </p>
    </>
  )
}

/** Each country with its score and the most covered story of the kind that drives it. */
function UnusualRanking({
  rows,
  stories,
  onCountry,
}: {
  rows: Named<CountryIndex>[]
  stories: ReadonlyMap<string, CountryTopStory>
  onCountry: (iso3: string) => void
}) {
  return (
    <ol className="rank-list">
      {rows.map((r) => {
        const story = stories.get(r.country_iso3)
        const url = story && safeUrl(story.source_url)
        const title = story && decodeEntities(story.title)
        return (
          <li key={r.country_iso3}>
            <div className="rank-row">
              <CountryButton row={r} onCountry={onCountry} />
              <strong>{fmtInt(r.escalation_score)}</strong>
            </div>
            <div className="rank-bar" aria-hidden="true">
              <span style={{ width: `${r.escalation_score ?? 0}%` }} />
            </div>
            <p>
              {r.top_driver && `${DRIVER_LABELS[r.top_driver]}: `}
              {url ? (
                <a href={url} target="_blank" rel="noreferrer">
                  {title}
                </a>
              ) : (
                (title ?? 'no headline on the map')
              )}
            </p>
          </li>
        )
      })}
    </ol>
  )
}
