import { NavLink, Outlet, useLocation } from 'react-router'
import { Footer } from './Footer'
import { useTheme } from './ThemeProvider'
import { useCompact } from './useCompact'

/** `short` and `icon` (a path on a 24px grid) are for the phone's bottom bar. */
const PAGES = [
  {
    to: '/',
    label: 'Live map',
    short: 'Map',
    icon: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c5 5.5 5 12.5 0 18M12 3c-5 5.5-5 12.5 0 18',
  },
  {
    to: '/dashboard',
    label: 'Dashboard',
    short: 'Dashboard',
    icon: 'M5 20v-8M12 20V4M19 20v-5',
  },
  {
    to: '/instability',
    label: 'Instability index',
    short: 'Index',
    icon: 'M3 13h4l3-8 4 14 3-6h4',
  },
]

export function Layout() {
  const { mode, toggle } = useTheme()
  const compact = useCompact()
  // On a phone the map fills the screen between the bars and does not scroll.
  const mapFills = useLocation().pathname === '/' && compact
  return (
    <div className={mapFills ? 'app app-map' : 'app'}>
      <header className="app-header">
        <NavLink to="/" className="brand" aria-label="WorldVision home">
          <img src="/favicon.svg" alt="" width={24} height={24} />
          WorldVision
        </NavLink>
        <nav aria-label="Pages">
          {PAGES.map((page) => (
            <NavLink
              key={page.to}
              to={page.to}
              end
              className="nav-link"
              aria-label={compact ? page.label : undefined}
            >
              {compact && (
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d={page.icon} />
                </svg>
              )}
              {compact ? page.short : page.label}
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
      {!mapFills && <Footer />}
    </div>
  )
}
