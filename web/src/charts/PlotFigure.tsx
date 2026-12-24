import { plot } from '@observablehq/plot'
import type { PlotOptions } from '@observablehq/plot'
import { useEffect, useRef, useState } from 'react'

/** The width of an element, kept up to date. */
function useWidth(ref: React.RefObject<HTMLElement | null>): number {
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const element = ref.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.floor(entry.contentRect.width))
    })
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [ref])
  return width
}

/**
 * A chart is one image to a screen reader, named by `label`: Plot names every group of
 * marks ("bar", "tip"), which says nothing. A colour legend is a second image before it.
 */
function describe(figure: Element, label: string) {
  for (const group of figure.querySelectorAll('g[aria-label]')) group.removeAttribute('aria-label')
  const images =
    figure instanceof SVGSVGElement ? [figure] : [...figure.querySelectorAll(':scope > svg')]
  images.forEach((image, i) => {
    image.setAttribute('role', 'img')
    image.setAttribute('aria-label', i === images.length - 1 ? label : 'Colour scale')
  })
}

/**
 * An Observable Plot chart sized to its container. `build` gets the width and returns
 * the plot options; the figure re-renders when either changes. `onPick` gets the datum
 * under the pointer (a mark with the pointer transform sets it) when the chart is clicked.
 */
export function PlotFigure({
  build,
  label,
  onPick,
}: {
  build: (width: number) => PlotOptions
  label: string
  onPick?: (value: unknown) => void
}) {
  const container = useRef<HTMLDivElement>(null)
  const width = useWidth(container)
  useEffect(() => {
    const element = container.current
    if (!element || width === 0) return
    const figure = plot({ ...build(width), width })
    describe(figure, label)
    element.replaceChildren(figure)
    const pick = () => {
      const value: unknown = figure.value
      if (onPick && value != null) onPick(value)
    }
    figure.addEventListener('click', pick)
    return () => {
      figure.removeEventListener('click', pick)
      figure.remove()
    }
  }, [build, width, label, onPick])
  return <div ref={container} className="plot" />
}
