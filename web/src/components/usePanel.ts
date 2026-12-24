import { useLayoutEffect, useRef } from 'react'

/**
 * For a scrolling box that shows one content or another (the map's side panel, the phone's
 * sheet). Each content keeps its own scroll position, so a story opens at its top and
 * closing it leads back to the same place of the list. The button that made the change is
 * often gone with the old content: the box takes the focus it leaves, or a keyboard and a
 * screen reader would start again from the top of the page.
 */
export function usePanel(contentKey: string) {
  const box = useRef<HTMLDivElement>(null)
  const scrolls = useRef(new Map<string, number>())
  const shown = useRef(contentKey)
  useLayoutEffect(() => {
    if (!box.current || shown.current === contentKey) return
    shown.current = contentKey
    box.current.scrollTop = scrolls.current.get(contentKey) ?? 0
    if (document.activeElement === document.body) box.current.focus({ preventScroll: true })
  }, [contentKey])
  const onScroll = (event: React.UIEvent) => {
    scrolls.current.set(contentKey, event.currentTarget.scrollTop)
  }
  return { box, onScroll }
}
