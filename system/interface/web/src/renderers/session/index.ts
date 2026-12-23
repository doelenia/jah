// The `session` renderer: a stub until lane J8 builds it.
// J8 replaces this file and keeps the export: `export const session: Renderer`.

import type { Renderer } from '../types'

export const session: Renderer = {
  name: 'session',
  mount(el, { view }) {
    const box = document.createElement('div')
    box.className = 'renderer-stub jah-chrome'
    box.dataset.renderer = 'session'
    const draw = (address: string) => {
      box.textContent = `session · not built yet · ${address}`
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
