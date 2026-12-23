// Every renderer slot, each drawn on a sample with the fake API, and links to
// the dev pages. (This was the index before the shell took it.)

import '../styles/base.css'
import './dev.css'
import { parsePage } from '../markdown/parse'
import { fixtures } from '../markdown/fixtures'
import { createFakeApi } from '../renderers/fake-api'
import { renderers } from '../renderers'
import type { InstanceView } from '../renderers/types'

const app = document.getElementById('app')!
app.innerHTML = `
  <header class="dev-bar jah-chrome">
    <span>jah · web · renderers</span>
    <a href="/">shell</a>
    <a href="/src/dev/writer.html">writer dev page</a>
  </header>
  <div class="dev-slots" id="slots"></div>
`
const slots = app.querySelector<HTMLElement>('#slots')!
const api = createFakeApi()
const sample = fixtures['readme-sample']
const { frontmatter } = parsePage(sample)

for (const [name, renderer] of Object.entries(renderers)) {
  const view: InstanceView = {
    address: 'page.issue-0-thoughts',
    id: 'page.issue-0-thoughts',
    type: 'type.page',
    path: 'personal/pages/issue-0-thoughts.md',
    fields: frontmatter,
    content: sample,
    interface: { id: `interface.${name}`, renderer: name, alternatives: [] },
    actions: [],
  }
  const slot = document.createElement('section')
  slot.className = 'dev-slot'
  slot.dataset.slot = name
  slot.innerHTML = `<header class="jah-chrome">${name}</header>`
  const body = document.createElement('div')
  slot.append(body)
  slots.append(slot)
  renderer.mount(body, { view, api, onChange: () => {} })
}
