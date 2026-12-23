// One field value, drawn by what it is: an instance id becomes a link to it
// (once `api.search` finds it; until then, and if it is not found, it stays text),
// a web URL a web link, a list a list, anything else plain text.
// Used by the fields renderer and the collection's cells.

import { classifyHref, isInstanceId, jahDetail, openJah, resolveId, splitAddress, typeName } from '../reader/links'
import type { RendererApi } from '../types'

export type ValueContext = {
  api: RendererApi
  /** Draw lists and maps on one line (table cells). */
  inline?: boolean
  /** Collects the pending id checks, so a caller (or a test) can wait for them. */
  track?(pending: Promise<unknown>): void
}

/** Text for a value on one line, for sorting and for cells of maps. */
export function valueText(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (value instanceof Date) return value.toISOString().slice(0, 10)
  if (Array.isArray(value)) return value.map(valueText).join(', ')
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${k}: ${valueText(v)}`)
      .join(', ')
  }
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  return String(value)
}

/** True when a value looks like an address worth checking (`project.demo`, `page.x#^k3f9`). */
export function looksLikeAddress(value: string): boolean {
  const { id, block } = splitAddress(value)
  return isInstanceId(id) && (block === null || /^[a-z0-9]{4}$/.test(block))
}

/** A link to a Jah address, opening through `jah:open`. */
export function jahLink(address: string, text: string, title?: string): HTMLAnchorElement {
  const a = document.createElement('a')
  a.className = 'value-link jah-link'
  a.href = `jah:${address}`
  a.dataset.jahId = splitAddress(address).id
  a.textContent = text
  if (title) a.title = title
  a.addEventListener('click', (e) => {
    e.preventDefault()
    openJah(a, jahDetail(address))
  })
  return a
}

function drawString(value: string, ctx: ValueContext): Node {
  const span = document.createElement('span')
  span.className = 'value'
  span.textContent = value
  if (/^https?:\/\//i.test(value) && !/\s/.test(value)) {
    const target = classifyHref(value)
    if (target.kind === 'web') {
      const a = document.createElement('a')
      a.className = 'value-link'
      a.href = target.href
      a.target = '_blank'
      a.rel = 'noopener noreferrer'
      a.textContent = value
      span.replaceChildren(a)
    }
    return span
  }
  if (looksLikeAddress(value)) {
    const { id, block } = splitAddress(value)
    span.classList.add('value-id')
    const pending = resolveId(ctx.api, id).then((hit) => {
      if (!hit) return
      const text = block ? `${hit.title} #^${block}` : hit.title
      span.replaceChildren(jahLink(value, text, `${value} · ${typeName(hit.type)}`))
    })
    ctx.track?.(pending)
    return span
  }
  if (value.includes('\n')) span.classList.add('value-text')
  return span
}

/** Draw a value. Empty values draw as an empty node; callers decide how to show "none". */
export function drawValue(value: unknown, ctx: ValueContext): Node {
  if (value === null || value === undefined || value === '') return document.createTextNode('')
  if (typeof value === 'string') return drawString(value, ctx)
  if (typeof value !== 'object' || value instanceof Date) return document.createTextNode(valueText(value))
  if (Array.isArray(value)) {
    if (ctx.inline || value.every((v) => typeof v !== 'object' || v === null)) {
      const span = document.createElement('span')
      span.className = 'value-list'
      value.forEach((v, i) => {
        if (i) span.append(', ')
        span.append(drawValue(v, { ...ctx, inline: true }))
      })
      return span
    }
    const ul = document.createElement('ul')
    ul.className = 'value-items'
    for (const v of value) {
      const li = document.createElement('li')
      li.append(drawValue(v, ctx))
      ul.append(li)
    }
    return ul
  }
  const entries = Object.entries(value as Record<string, unknown>)
  if (ctx.inline) {
    const span = document.createElement('span')
    span.className = 'value-map'
    entries.forEach(([k, v], i) => {
      if (i) span.append(', ')
      span.append(drawValue(k, { ...ctx, inline: true }), ': ', drawValue(v, { ...ctx, inline: true }))
    })
    return span
  }
  const dl = document.createElement('dl')
  dl.className = 'value-map'
  for (const [k, v] of entries) {
    const row = document.createElement('div')
    const dt = document.createElement('dt')
    dt.append(drawValue(k, { ...ctx, inline: true }))
    const dd = document.createElement('dd')
    dd.append(drawValue(v, ctx))
    row.append(dt, dd)
    dl.append(row)
  }
  return dl
}
