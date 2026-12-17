import { NavLink, Outlet } from 'react-router'
import { useManifest } from '../data/hooks'
import { dataUntil } from '../data/manifest'
import { fmtDateTime } from '../format'
import { useTheme } from './ThemeProvider'

const PAGES = [
  { to: '/', label: 'Live map' },
  { to: '/dashboard', label: 'Dashboard' },
  { to: '/instability', label: 'Instability index' },
]

export function Layout() {
  const { mode, toggle } = useTheme()
  return (
    <div className="app">
      <header className="app-header">
        <NavLink to="/" className="brand" aria-label="WorldVision home">
          <img src="/favicon.svg" alt="" width={24} height={24} />
          WorldVision
        </NavLink>
        <nav aria-label="Pages">
          {PAGES.map((page) => (
            <NavLink key={page.to} to={page.to} end className="nav-link">
              {page.label}
            </NavLink>
          ))}
        </nav>
        <button
          type="button"
          className="theme-toggle"
          onClick={toggle}
          aria-label={`Switch to ${mode === 'dark' ? 'light' : 'dark'} mode`}
        >
          {mode === 'dark' ? '☀' : '☾'}
        </button>
      </header>
      <main className="app-main">
        <Outlet />
      </main>
      <Footer />
    </div>
  )
}

function Footer() {
  const manifest = useManifest().data
  const until = manifest ? dataUntil(manifest) : null
  return (
    <footer className="app-footer">
      {until !== null && <span>Data up to {fmtDateTime(until)}</span>}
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
