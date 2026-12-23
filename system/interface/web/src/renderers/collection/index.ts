// The `collection` renderer: a stub until lane J8 builds it.
// J8 replaces this file and keeps the export: `export const collection: Renderer`.

import type { Renderer } from '../types'

export const collection: Renderer = {
  name: 'collection',
  mount(el, { view }) {
    const box = document.createElement('div')
    box.className = 'renderer-stub jah-chrome'
    box.dataset.renderer = 'collection'
    const draw = (address: string) => {
      box.textContent = `collection · not built yet · ${address}`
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
