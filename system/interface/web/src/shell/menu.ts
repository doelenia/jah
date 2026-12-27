// A small menu under a button, for what does not fit beside it. It closes on a
// choice, a press outside it, or Escape.

export type MenuItem = { label: string; run(): void; data?: Record<string, string> }

export function menuButton(label: string, items: MenuItem[]): HTMLElement {
  const wrap = document.createElement('span')
  wrap.className = 'menu-wrap'
  const button = document.createElement('button')
  button.type = 'button'
  button.className = 'btn btn-sub'
  button.textContent = label
  button.setAttribute('aria-haspopup', 'menu')
  button.setAttribute('aria-expanded', 'false')
  wrap.append(button)

  let menu: HTMLElement | null = null
  const close = () => {
    menu?.remove()
    menu = null
    button.setAttribute('aria-expanded', 'false')
    document.removeEventListener('mousedown', onOutside, true)
    document.removeEventListener('keydown', onKey, true)
  }
  const onOutside = (e: Event) => {
    if (!wrap.contains(e.target as Node)) close()
  }
  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'Escape') close()
  }
  button.addEventListener('click', () => {
    if (menu) return close()
    menu = document.createElement('div')
    menu.className = 'menu jah-chrome'
    menu.setAttribute('role', 'menu')
    for (const item of items) {
      const b = document.createElement('button')
      b.type = 'button'
      b.className = 'menu-item'
      b.setAttribute('role', 'menuitem')
      b.textContent = item.label
      Object.assign(b.dataset, item.data ?? {})
      b.addEventListener('click', () => {
        close()
        item.run()
      })
      menu.append(b)
    }
    wrap.append(menu)
    button.setAttribute('aria-expanded', 'true')
    document.addEventListener('mousedown', onOutside, true)
    document.addEventListener('keydown', onKey, true)
  })
  return wrap
}
