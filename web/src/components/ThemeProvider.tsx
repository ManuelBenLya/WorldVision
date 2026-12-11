import { createContext, useContext, useEffect, useState } from 'react'
import type { Mode } from '../theme'

const STORAGE_KEY = 'worldvision-theme'

interface ThemeState {
  mode: Mode
  toggle: () => void
}

const ThemeContext = createContext<ThemeState>({ mode: 'light', toggle: () => undefined })

function initialMode(): Mode {
  const stored = localStorage.getItem(STORAGE_KEY)
  if (stored === 'light' || stored === 'dark') return stored
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

/** Light or dark, from the system until the reader picks one. */
export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [mode, setMode] = useState<Mode>(initialMode)
  useEffect(() => {
    document.documentElement.dataset.theme = mode
  }, [mode])
  const toggle = () => {
    setMode((current) => {
      const next = current === 'dark' ? 'light' : 'dark'
      localStorage.setItem(STORAGE_KEY, next)
      return next
    })
  }
  return <ThemeContext value={{ mode, toggle }}>{children}</ThemeContext>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useTheme(): ThemeState {
  return useContext(ThemeContext)
}
