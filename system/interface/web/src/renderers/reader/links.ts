// Links, shared by the reader, collection, fields and session renderers.
//
// - `classifyHref`: which links are safe to follow, and how. `createMarkdownIt()`
//   keeps links exactly as written, so everything drawn from markdown passes here.
// - `openJah`: a `jah:` link is never followed by the browser. The renderer
//   dispatches a bubbling `jah:open` event ({href, id, block}, as the writer does)
//   and the shell decides where to open it.
// - `resolveId`: an instance id → its search hit, through `api.search`.

import type { RendererApi, SearchHit } from '../types'
import type { JahOpenDetail } from '../writer'

export type { JahOpenDetail }

/** What a link is, once checked. */
export type LinkTarget =
  /** A Jah address: an instance id or a path from the principal root, maybe with a block. */
  | { kind: 'jah'; href: string; id: string; block: string | null }
  /** http(s) or mailto, opened in a new tab. `href` is the normalized URL. */
  | { kind: 'web'; href: string }
  /** A file beside a page (`files/2026-12/a.pdf`), shown through `api.fileUrl`. */
  | { kind: 'file'; path: string }
  /** A place in the same text (`#^k3f9`, `#notes`). */
  | { kind: 'anchor'; block: string }
  /** Anything else (javascript:, data:, file:, an absolute path, an unknown scheme): not a link. */
  | { kind: 'none' }

/** Characters a browser ignores or strips when it reads a URL, and look-alike blanks. */
const IGNORED = /[\u0000-\u0020\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g
const SCHEME = /^([a-z][a-z0-9+.-]*):/i
const WEB_PROTOCOLS = new Set(['http:', 'https:', 'mailto:'])

/** Split `jah:<target>#^<block>` (the `jah:` already removed). */
export function splitAddress(address: string): { id: string; block: string | null } {
  const hash = address.indexOf('#^')
  return hash < 0 ? { id: address, block: null } : { id: address.slice(0, hash), block: address.slice(hash + 2) }
}

/** The folder of a path from the principal root ('' at the root). */
export function dirOf(path: string): string {
  const i = path.lastIndexOf('/')
  return i < 0 ? '' : path.slice(0, i)
}

/** Join a relative path onto a folder; null when it climbs out of the principal root. */
export function joinPath(dir: string, rel: string): string | null {
  const parts = dir ? dir.split('/').filter(Boolean) : []
  for (const part of rel.split('/')) {
    if (!part || part === '.') continue
    if (part === '..') {
      if (!parts.length) return null
      parts.pop()
    } else parts.push(part)
  }
  return parts.join('/')
}

/** Percent-escapes read back (`jah:fellowship.%E5%BC%A0`, as some hosts write a link); as written when they are not valid. */
function decoded(s: string): string {
  try {
    return decodeURI(s)
  } catch {
    return s
  }
}

export type ClassifyContext = {
  /** The path of the text the link sits in, from the principal root: relative links resolve against its folder. */
  path?: string
  /** True for a page: its `files/…` links go through `api.fileUrl`. */
  page?: boolean
}

/**
 * Check a link as written. Only `jah:`, http(s), mailto, in-text anchors and
 * relative paths survive; a relative path becomes a Jah address (or, on a page,
 * a file under its `files/`).
 */
export function classifyHref(raw: string, ctx: ClassifyContext = {}): LinkTarget {
  const probe = raw.replace(IGNORED, '')
  if (!probe) return { kind: 'none' }
  const scheme = SCHEME.exec(probe)?.[1]?.toLowerCase()
  if (scheme === 'jah') {
    const rest = decoded(raw.trim().replace(/^jah:/i, ''))
    const { id, block } = splitAddress(rest)
    if (!id || /[\s<>"'`]/.test(id) || id.startsWith('/') || id.split('/').includes('..')) return { kind: 'none' }
    if (block !== null && !/^[A-Za-z0-9_-]+$/.test(block)) return { kind: 'none' }
    return { kind: 'jah', href: `jah:${rest}`, id, block }
  }
  if (scheme) {
    let url: URL
    try {
      url = new URL(raw.trim())
    } catch {
      return { kind: 'none' }
    }
    return WEB_PROTOCOLS.has(url.protocol) ? { kind: 'web', href: url.href } : { kind: 'none' }
  }
  if (probe.startsWith('#')) {
    const name = probe.slice(1).replace(/^\^/, '')
    return /^[A-Za-z0-9_-]+$/.test(name) ? { kind: 'anchor', block: name } : { kind: 'none' }
  }
  // No scheme: a path. Absolute paths and protocol-relative URLs are not followed.
  if (probe.startsWith('/') || probe.startsWith('\\')) return { kind: 'none' }
  const rel = raw.trim().split('#')[0].split('?')[0]
  if (!rel || /[\\<>"`]/.test(rel)) return { kind: 'none' }
  const path = decoded(rel)
  if (ctx.page && /^(?:\.\/)?files\//.test(path) && !path.split('/').includes('..')) {
    return { kind: 'file', path: path.replace(/^\.\//, '') }
  }
  const joined = joinPath(dirOf(ctx.path ?? ''), path)
  if (!joined) return { kind: 'none' }
  const block = /#\^([A-Za-z0-9_-]+)$/.exec(raw.trim())?.[1] ?? null
  return { kind: 'jah', href: `jah:${joined}${block ? `#^${block}` : ''}`, id: joined, block }
}

/** Check an image source: http(s), raster data URLs, and paths relative to the page. */
export function classifySrc(raw: string): { kind: 'web'; src: string } | { kind: 'file'; path: string } | { kind: 'none' } {
  const probe = raw.replace(IGNORED, '')
  if (!probe) return { kind: 'none' }
  if (/^data:image\/(?:png|jpe?g|gif|webp|avif);/i.test(probe)) return { kind: 'web', src: raw.trim() }
  if (SCHEME.test(probe)) {
    try {
      const url = new URL(raw.trim())
      return url.protocol === 'https:' || url.protocol === 'http:' ? { kind: 'web', src: url.href } : { kind: 'none' }
    } catch {
      return { kind: 'none' }
    }
  }
  if (probe.startsWith('/') || probe.startsWith('\\') || /[\\<>"`]/.test(raw)) return { kind: 'none' }
  return { kind: 'file', path: raw.trim().replace(/^\.\//, '') }
}

/** The `jah:open` detail for an address (`page.x#^k3f9`, `projects/demo/context.md`). */
export function jahDetail(address: string): JahOpenDetail {
  const { id, block } = splitAddress(address.replace(/^jah:/, ''))
  return { href: `jah:${address.replace(/^jah:/, '')}`, id, block }
}

/** Ask the shell to open an address: a bubbling `jah:open` event from `el`. */
export function openJah(el: Element, detail: JahOpenDetail): void {
  el.dispatchEvent(new CustomEvent<JahOpenDetail>('jah:open', { bubbles: true, detail }))
}

/** Ask the shell to start a chat on an address: a bubbling `jah:chat` event from `el`. */
export function chatJah(el: Element, address: string): void {
  el.dispatchEvent(new CustomEvent<{ address: string }>('jah:chat', { bubbles: true, detail: { address } }))
}

/** Ask the shell to tell the principal something: a bubbling `jah:say` event from `el`. */
export function sayJah(el: Element, text: string): void {
  el.dispatchEvent(new CustomEvent<{ text: string }>('jah:say', { bubbles: true, detail: { text } }))
}

/** An instance id, as opposed to a path (`projects/demo/context.md`). */
export function isInstanceId(target: string): boolean {
  return INSTANCE_ID.test(target) && !FILE_SUFFIX.test(target)
}

// The name's letters and digits may be of any script, as in `addresses/grammar.py`.
const INSTANCE_ID = /^[a-z][a-z0-9_-]*\.[\p{L}\p{N}][\p{L}\p{M}\p{N}._-]*$/u
const FILE_SUFFIX = /\.(?:md|ya?ml|json|txt|html?|css|js|ts|py|png|jpe?g|gif|webp|svg|pdf|csv)$/i

const CACHE_MS = 30_000
const caches = new WeakMap<RendererApi, Map<string, { at: number; hit: Promise<SearchHit | null | undefined> }>>()

/**
 * The search hit whose id is exactly `id`, or null. Cached per API for 30 s; a
 * failed search is not cached and resolves to undefined (unknown, not missing).
 */
export function resolveId(api: RendererApi, id: string): Promise<SearchHit | null | undefined> {
  let cache = caches.get(api)
  if (!cache) caches.set(api, (cache = new Map()))
  const now = Date.now()
  const known = cache.get(id)
  if (known && now - known.at < CACHE_MS) return known.hit
  const hit = api.search(id).then(
    (hits) => hits.find((h) => h.id === id) ?? null,
    () => {
      cache!.delete(id)
      return undefined
    },
  )
  cache.set(id, { at: now, hit })
  return hit
}

/** The short name of a type id (`type.page` → `page`). */
export function typeName(type: string | undefined): string {
  return (type ?? '').replace(/^type\./, '')
}
