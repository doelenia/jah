// The reader: Jah's writing, rendered for reading. It shows documents (Jah's
// words: `context.md`, `description.md`) and pages (the principal's, as the
// reading view beside the writer). It never changes the text.
//
// - A page shows its frontmatter title; block ids are hidden but kept as
//   `data-block` attributes, and an address with a block (`page.x#^k3f9`) scrolls
//   to that block and marks it.
// - `jah:` links are checked through `api.search`: a link whose id is found
//   shows the target's title on hover (and as its text when the link text was
//   the bare address); one that is not found is drawn as plain gray text and does
//   not open. A click on a live one dispatches the bubbling `jah:open` event
//   ({href, id, block}), like the writer; the shell opens it.
// - Web links open in a new tab; anything else (javascript:, data:, …) is not a link.
// - Images and `files/` links go through `api.fileUrl`.

import { readFrontmatter } from '../../markdown/frontmatter'
import type { InstanceView, MountedRenderer, Renderer, RendererApi, RendererProps } from '../types'
import { isInstanceId, jahDetail, openJah, resolveId, typeName } from './links'
import { renderMarkdown } from './render'
import './reader.css'

export { classifyHref, classifySrc, isInstanceId, jahDetail, openJah, resolveId } from './links'
export type { JahOpenDetail, LinkTarget } from './links'
export { renderMarkdown } from './render'
export type { RenderOptions, Rendered } from './render'

export type ReaderHandle = MountedRenderer & {
  /** The reader's root element. */
  root: HTMLElement
  /** Resolves when the `jah:` links of the last draw are checked. */
  settled(): Promise<void>
}

/** A value for a quoted attribute selector. */
function quoteAttr(value: string): string {
  return value.replace(/["\\]/g, '\\$&')
}

function isPage(view: InstanceView): boolean {
  return view.type === 'type.page' || view.type === 'page' || /^---[ \t]*\r?\n/.test(view.content ?? '')
}

/** The id `api.fileUrl` takes for this text. */
function pageIdOf(view: InstanceView, frontmatter: Record<string, unknown>): string {
  return view.id ?? (typeof frontmatter.id === 'string' ? frontmatter.id : view.address)
}

/**
 * Check every `jah:` link under `root` through `api.search`. Found: its title
 * goes on hover, and replaces link text that was only the address. Not found:
 * the link is marked `is-unresolved`. Paths are not searched.
 */
export async function resolveLinks(root: HTMLElement, api: RendererApi, isCurrent: () => boolean = () => true): Promise<void> {
  const links = [...root.querySelectorAll<HTMLAnchorElement>('a.jah-link[data-jah-id]')]
  const ids = [...new Set(links.map((a) => a.dataset.jahId!).filter(isInstanceId))]
  const hits = new Map(await Promise.all(ids.map(async (id) => [id, await resolveId(api, id)] as const)))
  if (!isCurrent()) return
  for (const a of links) {
    const id = a.dataset.jahId!
    if (!hits.has(id)) continue
    const hit = hits.get(id)
    if (hit === undefined) continue
    if (hit === null) {
      a.classList.add('is-unresolved')
      a.title = `not found in Jah: ${id}`
      continue
    }
    a.classList.remove('is-unresolved')
    const text = (a.textContent ?? '').trim()
    if (text === a.getAttribute('href') || text === id) a.textContent = hit.title + (a.dataset.jahBlock ? ` #^${a.dataset.jahBlock}` : '')
    if (!a.title) a.title = `${hit.title} · ${typeName(hit.type)} · ${hit.path}`
  }
}

/**
 * Handle a click on a link drawn by `renderMarkdown`: `jah:` links open through
 * `jah:open`, anchors scroll inside `root`. Returns true when it handled it.
 */
export function handleLinkClick(root: HTMLElement, event: MouseEvent): boolean {
  const target = event.target as Element | null
  const a = target?.closest?.('a')
  if (!a || !root.contains(a)) return false
  if (a.classList.contains('jah-link')) {
    event.preventDefault()
    if (a.classList.contains('is-unresolved')) return true
    openJah(a, jahDetail(a.getAttribute('href') ?? ''))
    return true
  }
  if (a.classList.contains('anchor-link')) {
    // Never touch the location: the shell may route on it.
    event.preventDefault()
    const name = a.getAttribute('data-anchor') ?? ''
    const block = root.querySelector(`[data-block="${quoteAttr(name)}"]`)
    block?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
    return true
  }
  return false
}

export function mountReader(el: HTMLElement, props: RendererProps): ReaderHandle {
  const { api } = props
  const root = document.createElement('div')
  root.className = 'jah-reader'
  root.dataset.renderer = 'reader'
  el.append(root)

  let generation = 0
  let pending: Promise<void> = Promise.resolve()
  let drawn: { content: string | undefined; path: string; id: string | null; address: string } | null = null

  const draw = (view: InstanceView) => {
    generation += 1
    const mine = generation
    drawn = { content: view.content, path: view.path, id: view.id, address: view.address }
    const page = isPage(view)
    const text = view.content ?? ''
    const pageId = pageIdOf(view, view.id === null && page ? readFrontmatter(text).frontmatter : {})
    const rendered = renderMarkdown(text, { page, path: view.path, fileUrl: (rel) => api.fileUrl(pageId, rel) })
    const html = rendered.html

    root.replaceChildren()
    if (rendered.title !== null) {
      const h = document.createElement('h1')
      h.className = 'reader-title'
      h.textContent = rendered.title
      root.append(h)
    }
    const body = document.createElement('div')
    body.className = 'reader-content'
    body.innerHTML = html
    root.append(body)
    if (view.content === undefined || (!text.trim() && rendered.title === null)) {
      const empty = document.createElement('p')
      empty.className = 'reader-empty jah-chrome'
      empty.textContent = view.content === undefined ? 'no text to read' : 'empty'
      root.append(empty)
    }

    const block = /#\^([A-Za-z0-9_-]+)$/.exec(view.address)?.[1]
    if (block) {
      const target = body.querySelector<HTMLElement>(`[data-block="${quoteAttr(block)}"]`)
      if (target) {
        target.classList.add('is-target')
        target.scrollIntoView?.({ block: 'center' })
      }
    }

    pending = resolveLinks(body, api, () => mine === generation).catch((error) => console.error('reader: link check failed', error))
  }

  const onClick = (event: MouseEvent) => {
    handleLinkClick(root, event)
  }
  root.addEventListener('click', onClick)
  draw(props.view)

  return {
    root,
    settled: () => pending,
    update(next) {
      if (drawn && drawn.content === next.content && drawn.path === next.path && drawn.id === next.id && drawn.address === next.address) return
      draw(next)
    },
    destroy() {
      generation += 1
      root.removeEventListener('click', onClick)
      root.remove()
    },
  }
}

export const reader: Renderer = {
  name: 'reader',
  mount(el, props) {
    return mountReader(el, props)
  },
}
