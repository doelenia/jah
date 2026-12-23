// The frame every dev page of these four renderers shares: a bar with a choice
// of fixture, the renderer in the middle, and a log of what it asked for
// (`jah:open` events, `onChange`, API calls).

import '../../styles/base.css'
import './dev-frame.css'
import type { MountedRenderer, Renderer, RendererApi, InstanceView } from '../types'

export type DevCase = { label: string; view: InstanceView; api?: RendererApi; side?: boolean }

export type DevFrame = {
  bar: HTMLElement
  log(line: string): void
  current(): { handle: MountedRenderer; view: InstanceView; api: RendererApi } | null
}

export function devFrame(title: string, renderer: Renderer, cases: DevCase[], api: RendererApi): DevFrame {
  const app = document.getElementById('app')!
  app.innerHTML = `
    <header class="r-dev-bar jah-chrome">
      <span>jah · ${title} · dev</span>
      <select data-dev="case"></select>
      <a href="/">all renderers</a>
    </header>
    <div class="r-dev-columns">
      <main class="r-dev-main"></main>
      <aside class="r-dev-log jah-chrome"><div>events</div><ol></ol></aside>
    </div>`
  const bar = app.querySelector<HTMLElement>('.r-dev-bar')!
  const select = app.querySelector<HTMLSelectElement>('select')!
  const main = app.querySelector<HTMLElement>('main')!
  const list = app.querySelector<HTMLElement>('ol')!
  const log = (line: string) => {
    const li = document.createElement('li')
    li.textContent = line
    list.prepend(li)
  }
  main.addEventListener('jah:open', (e) => log(`jah:open ${JSON.stringify((e as CustomEvent).detail)}`))

  for (const [i, c] of cases.entries()) select.add(new Option(c.label, String(i)))
  const fromHash = cases.findIndex((c) => `#${encodeURIComponent(c.label)}` === location.hash)
  select.value = String(fromHash < 0 ? 0 : fromHash)

  let current: { handle: MountedRenderer; view: InstanceView; api: RendererApi } | null = null
  const show = () => {
    current?.handle.destroy()
    const c = cases[Number(select.value)]
    history.replaceState(null, '', `#${encodeURIComponent(c.label)}`)
    main.classList.toggle('is-side', Boolean(c.side))
    const caseApi = c.api ?? api
    const handle = renderer.mount(main, { view: c.view, api: caseApi, onChange: (content) => log(`onChange (${content.length} chars)`) })
    current = { handle, view: c.view, api: caseApi }
  }
  select.addEventListener('change', show)
  window.addEventListener('hashchange', () => {
    const i = cases.findIndex((c) => `#${encodeURIComponent(c.label)}` === location.hash)
    if (i >= 0 && String(i) !== select.value) {
      select.value = String(i)
      show()
    }
  })
  show()
  return { bar, log, current: () => current }
}
