import { useManifest } from '../data/hooks'
import { dataUntil } from '../data/manifest'
import { fmtDateTime } from '../format'

/** The data's date, its sources (their licences ask for it) and the code. Under every
 *  page, but at the end of the map's sheet on a phone. */
export function Footer() {
  const manifest = useManifest().data
  const until = manifest ? dataUntil(manifest) : null
  return (
    <footer className="app-footer">
      {until !== null && <span>Data up to {fmtDateTime(until)}, updated every hour</span>}
      <span>
        Sources: <a href="https://www.gdeltproject.org/">GDELT</a>,{' '}
        <a href="https://ucdp.uu.se/">UCDP</a> and{' '}
        <a href="https://data.worldbank.org/">World Bank</a> (UCDP and World Bank data under CC BY
        4.0)
      </span>
      <span>
        <a href="https://github.com/ManuelBenLya/WorldVision">Source code</a>
      </span>
    </footer>
  )
}
