/**
 * Scrolls the page so an element starts just below the sticky header, whose height
 * changes when the navigation wraps on a narrow screen.
 */
export function scrollBelowHeader(element: HTMLElement | null) {
  if (!element) return
  const header = document.querySelector('.app-header')?.getBoundingClientRect().height ?? 0
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  window.scrollTo({
    top: element.getBoundingClientRect().top + window.scrollY - header - 12,
    behavior: reduced ? 'auto' : 'smooth',
  })
}
