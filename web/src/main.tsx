import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/atkinson-hyperlegible-next/index.css'
import { App } from './App'
import './styles.css'

// After a deploy, a tab opened on the previous build asks for chunks that are gone:
// load the new build instead of failing (once a minute at most, so it cannot loop).
window.addEventListener('vite:preloadError', (event) => {
  const key = 'worldvision-reloaded-at'
  if (Date.now() - Number(sessionStorage.getItem(key) ?? 0) < 60_000) return
  sessionStorage.setItem(key, String(Date.now()))
  event.preventDefault()
  window.location.reload()
})

const root = document.getElementById('root')
if (!root) throw new Error('No #root element')
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
