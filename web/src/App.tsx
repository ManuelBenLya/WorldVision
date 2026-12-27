import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { BrowserRouter, Link, Route, Routes } from 'react-router'
import { Layout } from './components/Layout'
import { Notice } from './components/Notice'
import { ThemeProvider } from './components/ThemeProvider'
import { DashboardSkeleton, IndexSkeleton, MapSkeleton } from './pages/skeletons'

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
              <Route index element={page(<MapPage />, <MapSkeleton />)} />
              <Route path="dashboard" element={page(<DashboardPage />, <DashboardSkeleton />)} />
              <Route path="instability" element={page(<InstabilityPage />, <IndexSkeleton />)} />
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

/** A page, and its skeleton while its chunk loads: the page draws the same one while it
 *  waits for its data. */
function page(element: React.ReactNode, skeleton: React.ReactNode) {
  return <Suspense fallback={skeleton}>{element}</Suspense>
}
