// The `reader` renderer: a stub until lane J8 builds it.
// J8 replaces this file and keeps the export: `export const reader: Renderer`.

import type { Renderer } from '../types'

export const reader: Renderer = {
  name: 'reader',
  mount(el, { view }) {
    const box = document.createElement('div')
    box.className = 'renderer-stub jah-chrome'
    box.dataset.renderer = 'reader'
    const draw = (address: string) => {
      box.textContent = `reader · not built yet · ${address}`
    }
    draw(view.address)
    el.append(box)
    return {
      update(next) {
        draw(next.address)
      },
      destroy() {
        box.remove()
      },
    }
  },
}
