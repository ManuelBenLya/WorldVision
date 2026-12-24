import type { IControl } from 'maplibre-gl'

const STORAGE_KEY = 'worldvision-spin'
const PAUSE = 'M8.5 5v14M15.5 5v14'
const PLAY = 'M8 5.5v13l10.5-6.5z'

/**
 * A button under the zoom ones that stops the idle globe from turning: anything that moves
 * on its own for more than five seconds needs one (WCAG 2.2.2). The choice is remembered.
 */
export class SpinControl implements IControl {
  paused = localStorage.getItem(STORAGE_KEY) === 'paused'
  private container: HTMLElement | null = null

  constructor(private readonly onChange: (paused: boolean) => void) {}

  onAdd(): HTMLElement {
    const container = document.createElement('div')
    container.className = 'maplibregl-ctrl maplibregl-ctrl-group'
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'spin-button'
    button.innerHTML = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path/></svg>'
    const draw = () => {
      const label = this.paused ? 'Let the globe turn' : 'Stop the globe from turning'
      button.title = label
      button.setAttribute('aria-label', label)
      button.querySelector('path')?.setAttribute('d', this.paused ? PLAY : PAUSE)
    }
    button.addEventListener('click', () => {
      this.paused = !this.paused
      if (this.paused) localStorage.setItem(STORAGE_KEY, 'paused')
      else localStorage.removeItem(STORAGE_KEY)
      draw()
      this.onChange(this.paused)
    })
    draw()
    container.append(button)
    this.container = container
    return container
  }

  onRemove() {
    this.container?.remove()
    this.container = null
  }
}
