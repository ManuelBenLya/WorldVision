import { useState } from 'react'
import { useCompact } from './useCompact'

function read(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

/** A legend that folds: open at first on a wide screen, closed on a phone, then as the
 *  reader left it. Where storage is off it lasts as long as the page. */
export function useFold(key: string): [boolean, (open: boolean) => void] {
  const compact = useCompact()
  const [stored, setStored] = useState(() => read(key))
  const setOpen = (open: boolean) => {
    const value = open ? 'open' : 'closed'
    setStored(value)
    try {
      localStorage.setItem(key, value)
    } catch {
      // Kept in this page only.
    }
  }
  return [stored === null ? !compact : stored === 'open', setOpen]
}
