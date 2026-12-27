import { useEffect, useRef } from 'react'
import { NavigationType, NavLink, Outlet, useLocation, useNavigationType } from 'react-router'
import { useManifest } from '../data/hooks'
import { dataUntil } from '../data/manifest'
import { fmtShortDateTime } from '../format'
import { Footer } from './Footer'
import { Icon } from './Icon'
import type { IconName } from './Icon'
import { useTheme } from './ThemeProvider'
import { useCompact } from './useCompact'

/** `short` is for the phone's bottom bar, `title` for the browser's tab. */
const PAGES: { to: string; label: string; short: string; title: string; icon: IconName }[] = [
  { to: '/', label: 'Live map', short: 'Map', title: 'World events map', icon: 'map' },
  {
    to: '/dashboard',
    label: 'Dashboard',
    short: 'Dashboard',
    title: 'Dashboard',
    icon: 'dashboard',
  },
  {
    to: '/instability',
    label: 'Instability index',
    short: 'Index',
    title: 'Instability index',
    icon: 'index',
  },
]

/**
 * A page change in an app like this one is silent: the tab keeps its title, the focus
 * stays on the link and the scroll where it was. This does what a page load would do.
 */
function usePageChange(pathname: string) {
  const main = useRef<HTMLElement>(null)
  const previous = useRef(pathname)
  const arrival = useNavigationType()
  useEffect(() => {
    const title = PAGES.find((page) => page.to === pathname)?.title ?? 'Page not found'
    document.title = `${title} · WorldVision`
    if (previous.current === pathname) return
    previous.current = pathname
    if (arrival !== NavigationType.Pop) window.scrollTo(0, 0)
    main.current?.focus({ preventScroll: true })
  }, [pathname, arrival])
  return main
}

export function Layout() {
  const { mode, toggle } = useTheme()
  const compact = useCompact()
  const { pathname } = useLocation()
  const main = usePageChange(pathname)
  const manifest = useManifest().data
  const until = manifest ? dataUntil(manifest) : null
  // On a phone the map fills the screen between the bars and does not scroll.
  const mapFills = pathname === '/' && compact
  return (
    <div className={mapFills ? 'app app-map' : 'app'}>
      <a
        className="skip-link"
        href="#content"
        onClick={(event) => {
          // Not a navigation: the URL holds the filters and the history the open layers.
          event.preventDefault()
          main.current?.focus()
        }}
      >
        Skip to the content
      </a>
      <header className="app-header">
        <NavLink to="/" className="brand" aria-label="WorldVision home">
          <img src="/favicon.svg" alt="" width={26} height={26} />
          WorldVision
        </NavLink>
        <nav aria-label="Pages">
          {PAGES.map((page) => (
            <NavLink key={page.to} to={page.to} end className="nav-link">
              <Icon name={page.icon} />
              {compact ? page.short : page.label}
            </NavLink>
          ))}
        </nav>
        {!compact && until !== null && (
          <p className="freshness">
            News up to {fmtShortDateTime(until)}
            <span className="freshness-pace"> · updated every hour</span>
          </p>
        )}
        <button
          type="button"
          className="theme-toggle"
          onClick={toggle}
          aria-label={`Switch to ${mode === 'dark' ? 'light' : 'dark'} mode`}
        >
          <Icon name={mode === 'dark' ? 'sun' : 'moon'} />
        </button>
      </header>
      <main className="app-main" id="content" ref={main} tabIndex={-1}>
        <Outlet />
      </main>
      {!mapFills && <Footer />}
    </div>
  )
}
