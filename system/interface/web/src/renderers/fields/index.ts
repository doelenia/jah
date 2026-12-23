// The `fields` renderer: a stub until lane J8 builds it.
// J8 replaces this file and keeps the export: `export const fields: Renderer`.

import type { Renderer } from '../types'

export const fields: Renderer = {
  name: 'fields',
  mount(el, { view }) {
    const box = document.createElement('div')
    box.className = 'renderer-stub jah-chrome'
    box.dataset.renderer = 'fields'
    const draw = (address: string) => {
      box.textContent = `fields · not built yet · ${address}`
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
