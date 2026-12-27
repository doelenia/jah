// The collection: a directory's items. A list for pages, documents and sessions;
// a table for everything else, whose columns come from the content type's fields
// (`item_fields`, or the fields the items have); a board when an interface asks
// for one (`options: {layout: board, group_by: status}`).
//
// The items come on the view (`CollectionView.items`, optional, see `types.ts`).
// A click on an item dispatches the bubbling `jah:open` event ({href, id, block}),
// like the writer; the shell opens it.

import { jahDetail, openJah } from '../reader/links'
import { drawValue, valueText } from '../fields/values'
import type { InstanceView, MountedRenderer, Renderer, RendererProps } from '../types'
import type { CollectionItem, CollectionOptions, CollectionView, FieldDecl } from './types'
import './collection.css'

export type { CollectionItem, CollectionOptions, CollectionView, FieldDecl } from './types'

export type CollectionHandle = MountedRenderer & {
  root: HTMLElement
  /** Resolves when the ids in the cells are checked. */
  settled(): Promise<void>
}

/** Content types drawn as a list by default. */
const LIST_TYPES = new Set(['page', 'document', 'session', 'session_artifact', 'source', 'context'])
/** Fields that name an item rather than describe it. */
const NAME_FIELDS = new Set(['id', 'type', 'name', 'title', 'fields'])

function contentType(view: InstanceView): string {
  return String(view.fields.content_type ?? '').replace(/^type\./, '')
}

function optionsOf(view: InstanceView): CollectionOptions {
  return (view.interface.options ?? {}) as CollectionOptions
}

export function layoutOf(view: CollectionView): 'list' | 'table' | 'board' {
  const asked = optionsOf(view).layout
  if (asked === 'list' || asked === 'table' || asked === 'board') return asked
  return LIST_TYPES.has(contentType(view)) ? 'list' : 'table'
}

/** A field kept in its own file or folder, or one holding nested values, is not a column. */
function isColumn(decl: FieldDecl | undefined): boolean {
  if (!decl) return true
  if (decl.storage) return false
  const type = String(decl.type ?? 'scalar')
  return type === 'scalar' || !type.startsWith('type.')
}

function isScalar(value: unknown): boolean {
  return value === null || typeof value !== 'object' || value instanceof Date || (Array.isArray(value) && value.every((v) => v === null || typeof v !== 'object'))
}

/** Table columns: `options.columns`, else the content type's fields, else the fields the items have. */
export function columnsOf(view: CollectionView, items: CollectionItem[] = view.items ?? []): string[] {
  const asked = optionsOf(view).columns
  if (Array.isArray(asked) && asked.length) return asked.map(String)
  if (view.item_fields && Object.keys(view.item_fields).length) {
    return Object.entries(view.item_fields)
      .filter(([name, decl]) => !NAME_FIELDS.has(name) && isColumn(decl))
      .map(([name]) => name)
  }
  const seen: string[] = []
  for (const item of items) {
    for (const [name, value] of Object.entries(item.fields ?? {})) {
      if (!NAME_FIELDS.has(name) && !seen.includes(name) && isScalar(value)) seen.push(name)
    }
  }
  return seen
}

/** What an item is called: its title, a session's goal, else its name, else the end of its path. */
export function titleOf(item: CollectionItem): string {
  const f = item.fields ?? {}
  const pick = (v: unknown) => (typeof v === 'string' && v.trim() ? v.trim() : v instanceof Date ? v.toISOString().slice(0, 10) : null)
  if (/session$/.test(item.type ?? '') && pick(f.goal)) return pick(f.goal)!
  return pick(item.title) ?? pick(f.title) ?? pick(f.name) ?? (item.path ?? item.address).split('/').filter(Boolean).pop() ?? item.address
}

/** A date for an item: `created`, `created_at`, or the date in a Now page's or a session's id. */
export function dateOf(item: CollectionItem): string | null {
  const f = item.fields ?? {}
  for (const v of [f.created, f.created_at, f.date]) {
    if (v instanceof Date) return v.toISOString().slice(0, 10)
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}/.test(v)) return v.slice(0, 10)
  }
  return /(\d{4}-\d{2}-\d{2})/.exec(item.id ?? item.address)?.[1] ?? null
}

function compareBy(field: string, decl: FieldDecl | undefined): (a: CollectionItem, b: CollectionItem) => number {
  const order = Array.isArray(decl?.allowed_values) ? decl!.allowed_values.map(String) : null
  const key = (item: CollectionItem) => (field === 'title' ? titleOf(item) : field === 'date' ? (dateOf(item) ?? '') : valueText(item.fields?.[field]))
  return (a, b) => {
    const ka = key(a)
    const kb = key(b)
    if (order) {
      const ia = order.indexOf(ka)
      const ib = order.indexOf(kb)
      if (ia !== ib) return (ia < 0 ? order.length : ia) - (ib < 0 ? order.length : ib)
    }
    if (!ka !== !kb) return ka ? -1 : 1
    return ka.localeCompare(kb, undefined, { numeric: true, sensitivity: 'base' })
  }
}

export function mountCollection(el: HTMLElement, props: RendererProps): CollectionHandle {
  const { api } = props
  const root = document.createElement('div')
  root.className = 'jah-collection'
  root.dataset.renderer = 'collection'
  el.append(root)

  let view = props.view as CollectionView
  let sort: { field: string; desc: boolean } | null = null
  let showAll = false
  let pending: Promise<unknown>[] = []
  const track = (p: Promise<unknown>) => {
    pending.push(p)
  }

  const itemLink = (item: CollectionItem, className: string): HTMLAnchorElement => {
    const a = document.createElement('a')
    a.className = className
    a.href = `jah:${item.address}`
    a.dataset.address = item.address
    return a
  }

  const sorted = (items: CollectionItem[], layout: string): CollectionItem[] => {
    const asked = optionsOf(view).sort
    const s = sort ?? (asked ? { field: asked.replace(/^-/, ''), desc: asked.startsWith('-') } : null)
    if (s) {
      const out = [...items].sort(compareBy(s.field, view.item_fields?.[s.field]))
      return s.desc ? out.reverse() : out
    }
    // A list with a date on every item shows the newest first.
    if (layout === 'list' && items.length > 1 && items.every((i) => dateOf(i))) {
      return [...items].sort((a, b) => dateOf(b)!.localeCompare(dateOf(a)!))
    }
    return items
  }

  const drawList = (items: CollectionItem[]): HTMLElement => {
    const ul = document.createElement('ul')
    ul.className = 'collection-list'
    for (const item of items) {
      const li = document.createElement('li')
      const a = itemLink(item, 'collection-item')
      const title = document.createElement('span')
      title.className = 'item-title'
      title.textContent = titleOf(item)
      a.append(title)
      // A Now page is called by its date: no need to say it twice.
      const date = dateOf(item)
      const meta = [item.fields?.status, date === title.textContent ? null : date].filter((v) => typeof v === 'string' && v).join(' · ')
      if (meta) {
        const m = document.createElement('span')
        m.className = 'item-meta jah-chrome'
        m.textContent = meta
        a.append(m)
      }
      li.append(a)
      ul.append(li)
    }
    return ul
  }

  const drawTable = (items: CollectionItem[]): HTMLElement => {
    const columns = columnsOf(view, items)
    const wrap = document.createElement('div')
    wrap.className = 'collection-table-wrap'
    const table = document.createElement('table')
    table.className = 'collection-table'
    const head = table.createTHead().insertRow()
    for (const field of ['title', ...columns]) {
      const th = document.createElement('th')
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'jah-chrome'
      button.dataset.sort = field
      const on = sort?.field === field
      button.textContent = (field === 'title' ? 'name' : field) + (on ? (sort!.desc ? ' ↓' : ' ↑') : '')
      button.title = `sort by ${field === 'title' ? 'name' : field}`
      th.append(button)
      head.append(th)
    }
    const body = table.createTBody()
    for (const item of items) {
      const row = body.insertRow()
      row.dataset.address = item.address
      const first = row.insertCell()
      const a = itemLink(item, 'collection-item')
      a.textContent = titleOf(item)
      first.append(a)
      for (const field of columns) {
        const cell = row.insertCell()
        cell.dataset.field = field
        cell.append(drawValue(item.fields?.[field], { api, inline: true, track }))
      }
    }
    wrap.append(table)
    return wrap
  }

  const drawBoard = (items: CollectionItem[]): HTMLElement => {
    const field = String(optionsOf(view).group_by ?? 'status')
    const decl = view.item_fields?.[field]
    const lanes: string[] = Array.isArray(decl?.allowed_values) ? decl!.allowed_values.map(String) : []
    for (const item of items) {
      const v = valueText(item.fields?.[field])
      if (v && !lanes.includes(v)) lanes.push(v)
    }
    if (items.some((i) => !valueText(i.fields?.[field]))) lanes.push('')
    const board = document.createElement('div')
    board.className = 'collection-board'
    board.dataset.groupBy = field
    for (const lane of lanes) {
      const inLane = items.filter((i) => valueText(i.fields?.[field]) === lane)
      const section = document.createElement('section')
      section.className = 'board-lane'
      section.dataset.lane = lane
      const h = document.createElement('h3')
      h.className = 'jah-chrome'
      h.textContent = `${lane || 'none'} · ${inLane.length}`
      section.append(h)
      for (const item of inLane) {
        const a = itemLink(item, 'collection-item board-card')
        const title = document.createElement('span')
        title.className = 'item-title'
        title.textContent = titleOf(item)
        a.append(title)
        const meta = [item.fields?.priority, dateOf(item)].filter((v) => typeof v === 'string' && v).join(' · ')
        if (meta) {
          const m = document.createElement('span')
          m.className = 'item-meta jah-chrome'
          m.textContent = meta
          a.append(m)
        }
        section.append(a)
      }
      board.append(section)
    }
    return board
  }

  const draw = () => {
    pending = []
    root.replaceChildren()
    const layout = layoutOf(view)
    root.dataset.layout = layout
    const items = view.items
    if (!Array.isArray(items)) {
      root.append(chrome('collection-empty', 'items not given'))
      return
    }
    if (!items.length) {
      root.append(chrome('collection-empty', 'no items'))
      return
    }
    const all = sorted(items, layout)
    const limit = Number(optionsOf(view).limit)
    const shown = layout !== 'board' && !showAll && limit > 0 && all.length > limit ? all.slice(0, limit) : all
    root.append(layout === 'list' ? drawList(shown) : layout === 'board' ? drawBoard(shown) : drawTable(shown))
    if (shown.length < all.length) {
      const more = document.createElement('button')
      more.type = 'button'
      more.className = 'collection-more jah-chrome'
      more.textContent = `show all ${all.length}`
      root.append(more)
    }
  }

  const onClick = (event: MouseEvent) => {
    const target = event.target as Element
    const a = target.closest<HTMLAnchorElement>('a.collection-item')
    if (a && root.contains(a)) {
      event.preventDefault()
      openJah(a, jahDetail(a.dataset.address!))
      return
    }
    const sortButton = target.closest<HTMLButtonElement>('button[data-sort]')
    if (sortButton && root.contains(sortButton)) {
      const field = sortButton.dataset.sort!
      sort = sort?.field === field ? (sort.desc ? null : { field, desc: true }) : { field, desc: false }
      draw()
      return
    }
    if (target.closest('button.collection-more')) {
      showAll = true
      draw()
    }
  }
  root.addEventListener('click', onClick)
  draw()

  return {
    root,
    settled: async () => {
      await Promise.all(pending)
    },
    update(next) {
      view = next as CollectionView
      draw()
    },
    destroy() {
      root.removeEventListener('click', onClick)
      root.remove()
    },
  }
}

function chrome(className: string, text: string): HTMLElement {
  const p = document.createElement('p')
  p.className = `${className} jah-chrome`
  p.textContent = text
  return p
}

export const collection: Renderer = {
  name: 'collection',
  mount(el, props) {
    return mountCollection(el, props)
  },
}
