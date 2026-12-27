// The fields view: any instance, as its fields. The fallback for every type.
//
// - Each value is drawn by what it is (`values.ts`): an instance id is a link
//   to it once search finds it, a URL a web link, a list a list, else plain text.
// - The parts an instance declares in its own `fields:` block (a project's
//   context, the homes' tasks and sessions, a task's description) are drawn in
//   their own interface below: a document in the reader, a directory in the
//   collection ("context in the reader, tasks as a table, sessions as a list").
//   That needs `api.instance(address)` (`GET /api/instance`, optional, see
//   `FieldsApi`); without it each part is a link that opens it.
// - An interface whose renderer is a path to its own code opens here, with the
//   path shown: running such code is later (dev plan Q13).
// - Links dispatch the bubbling `jah:open` event ({href, id, block}).

import { collection } from '../collection'
import { reader } from '../reader'
import { dirOf, jahDetail, joinPath, openJah, typeName } from '../reader/links'
import { nowDate } from '../reader/render'
import type { InstanceView, MountedRenderer, Renderer, RendererApi, RendererProps } from '../types'
import { drawValue } from './values'
import './fields.css'

export { drawValue, jahLink, looksLikeAddress, valueText } from './values'
export type { ValueContext } from './values'

/** A `RendererApi` that can also fetch another instance's view (`GET /api/instance?address=`). */
export type FieldsApi = RendererApi & {
  instance?(address: string): Promise<InstanceView>
}

export type FieldsHandle = MountedRenderer & {
  root: HTMLElement
  /** Resolves when ids are checked and the parts are loaded. */
  settled(): Promise<void>
}

/** The built-in renderers (`types/interface/type.yaml`); any other `renderer` is a path to code. */
export const BUILT_IN_RENDERERS = ['writer', 'reader', 'collection', 'fields', 'session'] as const

/** Renderers a part is drawn in, inside the fields view. A page part reads in the reader. */
const NESTED: Record<string, Renderer> = { reader, collection, writer: reader }

/** Rows a directory part shows before "show all". */
const PART_LIMIT = 8

type PartEntry = { address: string; type: string; storage: string | null; id: string | null }

export function isRendererPath(renderer: unknown): renderer is string {
  return typeof renderer === 'string' && renderer !== '' && !(BUILT_IN_RENDERERS as readonly string[]).includes(renderer)
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v) && !(v instanceof Date)
}

/** A declared part: an entry of `fields:` that lives in its own file or folder, or names an instance. */
function isPartEntry(v: unknown): v is Record<string, unknown> {
  return isRecord(v) && (typeof v.storage === 'string' || typeof v.id === 'string')
}

/** The folder an instance's parts are stored under. */
function baseOf(view: InstanceView): string {
  return /\.(?:md|ya?ml|json)$/i.test(view.path) ? dirOf(view.path) : view.path
}

function partEntry(v: Record<string, unknown>, base: string): PartEntry | null {
  const storage = typeof v.storage === 'string' && v.storage !== 'instance_ref' ? v.storage : null
  const id = typeof v.id === 'string' ? v.id : null
  const path = storage ? joinPath(base, storage.replace(/\/+$/, '')) : null
  const address = id ?? path
  return address ? { address, type: String(v.type ?? ''), storage, id } : null
}

/** What to call the instance: its title, else its name, else a Now page's date, else its id or path. */
export function titleOf(view: InstanceView): string {
  const f = view.fields
  for (const v of [f.title, f.name]) if (typeof v === 'string' && v.trim()) return v.trim()
  return nowDate(view.id) ?? view.id ?? view.path.split('/').filter(Boolean).pop() ?? view.address
}

function chrome(tag: string, className: string, text: string): HTMLElement {
  const e = document.createElement(tag)
  e.className = `${className} jah-chrome`
  e.textContent = text
  return e
}

/** A quiet link in chrome: gray mono, its affordance shown on hover. */
function ghostLink(address: string, text: string, title?: string): HTMLAnchorElement {
  const a = document.createElement('a')
  a.className = 'ghost-link jah-chrome'
  a.href = `jah:${address}`
  a.textContent = text
  a.title = title ?? address
  a.addEventListener('click', (e) => {
    e.preventDefault()
    openJah(a, jahDetail(address))
  })
  return a
}

export function mountFields(el: HTMLElement, props: RendererProps): FieldsHandle {
  const api = props.api as FieldsApi
  const root = document.createElement('div')
  root.className = 'jah-fields'
  root.dataset.renderer = 'fields'
  el.append(root)

  let nested: MountedRenderer[] = []
  let pending: Promise<unknown>[] = []
  let generation = 0
  const track = (p: Promise<unknown>) => {
    pending.push(p)
  }

  const drawPart = (name: string, value: unknown, base: string, mine: number): HTMLElement => {
    const section = document.createElement('section')
    section.className = 'fields-part'
    section.dataset.field = name
    const head = document.createElement('h2')
    head.className = 'part-head jah-chrome'
    section.append(head)
    const entries = (Array.isArray(value) ? value : [value]).filter(isPartEntry).map((v) => partEntry(v, base)).filter((e): e is PartEntry => e !== null)

    if (entries.length !== 1 || Array.isArray(value)) {
      head.append(chrome('span', 'part-name', name))
      const ul = document.createElement('ul')
      ul.className = 'part-entries'
      for (const entry of entries) {
        const li = document.createElement('li')
        li.append(ghostLink(entry.address, entry.id ?? entry.storage ?? entry.address))
        if (entry.storage && entry.id) li.append(chrome('span', 'part-meta', entry.storage))
        ul.append(li)
      }
      section.append(ul)
      return section
    }

    const entry = entries[0]
    head.append(ghostLink(entry.address, name, `${entry.address}${entry.type ? ` · ${typeName(entry.type)}` : ''}`))
    if (entry.storage) head.append(chrome('span', 'part-meta', entry.storage))
    const nestable = !entry.storage || entry.storage.endsWith('/') || /\.md$/i.test(entry.storage)
    if (!api.instance || !nestable) return section

    const body = document.createElement('div')
    body.className = 'part-body'
    body.append(chrome('p', 'part-loading', '…'))
    section.append(body)
    const load = api.instance(entry.address).then(
      (partView) => {
        if (mine !== generation) return
        body.replaceChildren()
        const renderer = NESTED[partView.interface.renderer]
        if (!renderer) {
          section.classList.add('is-link-only')
          body.remove()
          return
        }
        const options = { ...(partView.interface.options ?? {}) }
        if (renderer === collection && options.limit === undefined) options.limit = PART_LIMIT
        const shown: InstanceView = { ...partView, interface: { ...partView.interface, options } }
        const handle = renderer.mount(body, { view: shown, api, onChange: () => {} })
        nested.push(handle)
        const settled = (handle as { settled?: () => Promise<unknown> }).settled
        if (settled) return settled()
      },
      (error: unknown) => {
        if (mine !== generation) return
        body.replaceChildren(chrome('p', 'part-error', `could not open: ${error instanceof Error ? error.message : String(error)}`))
      },
    )
    track(load)
    return section
  }

  const draw = (view: InstanceView) => {
    generation += 1
    const mine = generation
    for (const h of nested) h.destroy()
    nested = []
    pending = []
    root.replaceChildren()
    const f = view.fields

    if (isRendererPath(view.interface.renderer)) {
      const notice = document.createElement('p')
      notice.className = 'fields-notice jah-chrome'
      const code = document.createElement('code')
      code.textContent = view.interface.renderer
      notice.append('renderer ', code, ' is its own code, which does not run in this version; shown as its fields')
      root.append(notice)
    }

    const title = document.createElement('h1')
    title.className = 'fields-title'
    title.textContent = titleOf(view)
    root.append(title)
    const where = [typeName(view.type), view.id, view.path].filter((v, i, a) => v && a.indexOf(v) === i)
    root.append(chrome('p', 'fields-meta', where.join(' · ')))

    const titleKey = typeof f.title === 'string' && f.title.trim() ? 'title' : typeof f.name === 'string' && f.name.trim() ? 'name' : null
    const declared = isRecord(f.fields) ? f.fields : {}
    const dl = document.createElement('dl')
    dl.className = 'fields-list'
    const row = (name: string, value: unknown) => {
      const div = document.createElement('div')
      div.className = 'field'
      div.dataset.field = name
      const dt = chrome('dt', 'field-name', name)
      const dd = document.createElement('dd')
      dd.className = 'field-value'
      if (name === 'renderer' && isRendererPath(value)) {
        const code = document.createElement('code')
        code.className = 'value-path'
        code.textContent = value
        dd.append(code)
      } else {
        const node = drawValue(value, { api, track })
        if (!node.textContent && !(node instanceof HTMLElement && node.querySelector('*'))) dd.append(chrome('span', 'value-none', 'none'))
        else dd.append(node)
      }
      div.append(dt, dd)
      dl.append(div)
    }
    for (const [name, value] of Object.entries(f)) {
      if (name === 'id' || name === 'type' || name === 'fields' || name === titleKey) continue
      row(name, value)
    }
    // Scalars declared with a value in `fields:` (`published_url: {type: scalar, value: …}`).
    for (const [name, decl] of Object.entries(declared)) {
      if (!isPartEntry(decl) && isRecord(decl) && 'value' in decl && !(name in f)) row(name, decl.value)
    }
    if (dl.children.length) root.append(dl)

    const base = baseOf(view)
    for (const [name, value] of Object.entries(declared)) {
      const isPart = Array.isArray(value) ? value.some(isPartEntry) : isPartEntry(value)
      if (isPart) root.append(drawPart(name, value, base, mine))
    }
  }

  draw(props.view)

  return {
    root,
    settled: async () => {
      // Parts may start more work (their own ids) as they load.
      let seen = 0
      while (seen < pending.length) {
        const batch = pending.slice(seen)
        seen = pending.length
        await Promise.all(batch)
      }
    },
    update(next) {
      draw(next)
    },
    destroy() {
      generation += 1
      for (const h of nested) h.destroy()
      nested = []
      root.remove()
    },
  }
}

export const fields: Renderer = {
  name: 'fields',
  mount(el, props) {
    return mountFields(el, props)
  },
}
