import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { BrowserRouter, Link, Route, Routes } from 'react-router'
import { Layout } from './components/Layout'
import { Notice } from './components/Notice'
import { ThemeProvider } from './components/ThemeProvider'

// Each page is its own chunk: the map page alone pulls in MapLibre, the others Plot.
const MapPage = lazy(() => import('./pages/MapPage'))
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const InstabilityPage = lazy(() => import('./pages/InstabilityPage'))

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false } },
})

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<Layout />}>
              <Route index element={<Page element={<MapPage />} />} />
              <Route path="dashboard" element={<Page element={<DashboardPage />} />} />
              <Route path="instability" element={<Page element={<InstabilityPage />} />} />
              <Route
                path="*"
                element={
                  <Notice tone="warning">
                    This page does not exist. <Link to="/">Back to the map</Link>.
                  </Notice>
                }
              />
            </Route>
          </Routes>
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  )
}

function Page({ element }: { element: React.ReactNode }) {
  return <Suspense fallback={<p className="loading">Loading…</p>}>{element}</Suspense>
}
