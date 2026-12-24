// The writer on a fixture, with the fake API. Pick a fixture; write; the right
// column shows the markdown `onChange` gives and whether it equals the file.

import '../styles/base.css'
import './dev.css'
import { parsePage } from '../markdown/parse'
import { fixtures } from '../markdown/fixtures'
import { createFakeApi } from '../renderers/fake-api'
import type { InstanceView } from '../renderers/types'
import { mountWriter, type JahOpenDetail, type WriterHandle } from '../renderers/writer'

const names = Object.keys(fixtures)
const params = new URLSearchParams(location.search)
let current = params.get('fixture') && fixtures[params.get('fixture')!] ? params.get('fixture')! : 'readme-sample'

const app = document.getElementById('app')!
app.innerHTML = `
  <header class="dev-bar jah-chrome">
    <span>jah · writer · dev</span>
    <label>fixture <select id="fixture"></select></label>
    <span id="state" class="dev-state"></span>
    <button id="reset" type="button">reset</button>
  </header>
  <div class="dev-columns">
    <main id="main"></main>
    <aside class="dev-side jah-chrome">
      <div class="dev-side-head"><span>onChange</span><span id="count"></span></div>
      <pre id="out" class="dev-out"></pre>
      <div class="dev-side-head"><span>api</span></div>
      <ol id="log" class="dev-log"></ol>
    </aside>
  </div>
`

const select = app.querySelector<HTMLSelectElement>('#fixture')!
for (const name of names) select.append(new Option(name, name, false, name === current))
const main = app.querySelector<HTMLElement>('#main')!
const out = app.querySelector<HTMLElement>('#out')!
const state = app.querySelector<HTMLElement>('#state')!
const count = app.querySelector<HTMLElement>('#count')!
const logList = app.querySelector<HTMLElement>('#log')!

const log = (line: string) => {
  const li = document.createElement('li')
  li.textContent = line
  logList.prepend(li)
}

const base = createFakeApi({ latency: 120 })
const api = {
  ...base,
  async search(q: string) {
    const hits = await base.search(q)
    log(`search("${q}") → ${hits.length}`)
    return hits
  },
  async upload(file: File | Blob, pageId: string) {
    const path = await base.upload(file, pageId)
    log(`upload(${(file as File).name ?? 'blob'}, ${pageId}) → ${path}`)
    return path
  },
}

let handle: WriterHandle | null = null
let changes = 0

function viewFor(name: string): InstanceView {
  const text = fixtures[name]
  const { frontmatter } = parsePage(text)
  const id = typeof frontmatter.id === 'string' ? frontmatter.id : `page.${name}`
  return {
    address: id,
    id,
    type: 'type.page',
    // As the daemon would place it: every page in the pages home, under its id without `page.`.
    path: `items/pages/${id.replace(/^page\./, '')}.md`,
    fields: frontmatter,
    content: text,
    interface: {
      id: 'interface.writer',
      renderer: 'writer',
      alternatives: [
        { id: 'interface.reader', renderer: 'reader' },
        { id: 'interface.fields', renderer: 'fields' },
      ],
    },
    actions: [],
  }
}

function show(markdown: string) {
  const original = fixtures[current]
  out.textContent = markdown
  const same = markdown === original
  state.textContent = same ? '● same as the file' : '● changed'
  state.classList.toggle('is-changed', !same)
  count.textContent = changes ? `${changes} call${changes === 1 ? '' : 's'}` : 'no calls yet'
}

function open(name: string) {
  handle?.destroy()
  current = name
  changes = 0
  history.replaceState(null, '', `?fixture=${encodeURIComponent(name)}`)
  handle = mountWriter(main, {
    view: viewFor(name),
    api,
    onChange(markdown) {
      changes += 1
      show(markdown)
    },
  })
  show(fixtures[name])
  ;(window as unknown as { __writer: unknown }).__writer = { handle, api: base, fixtures, current: () => current, changes: () => changes, out: () => out.textContent }
}

main.addEventListener('jah:open', (e) => {
  const d = (e as CustomEvent<JahOpenDetail>).detail
  log(`jah:open ${d.id}${d.block ? ` #^${d.block}` : ''}`)
})

select.addEventListener('change', () => open(select.value))
app.querySelector('#reset')!.addEventListener('click', () => open(current))
open(current)
