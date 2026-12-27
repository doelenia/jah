// Markdown → safe HTML for reading: Jah's documents, and pages in the page format
// (`types/page/README.md`): the frontmatter title, callouts that hold blocks,
// checklists, hidden block ids, `jah:` links and images through `api.fileUrl`.
//
// It uses the page markdown-it configuration (`createMarkdownIt`), so a page
// reads the way the writer parses it. Raw HTML is never rendered (`html: false`),
// and every link and image passes `classifyHref` / `classifySrc`.

import type { Env as MdEnv, StateCore, Token } from 'markdown-it'
import { readFrontmatter } from '../../markdown/frontmatter'
import { createMarkdownIt } from '../../markdown/md'
import { classifyHref, classifySrc, type ClassifyContext } from './links'

export type RenderOptions = {
  /** The URL of a file the text links to by a path relative to it (`files/2026-12/9f2c1a.png`). */
  fileUrl?(relPath: string): string
  /** Where the text lives, from the principal root; relative links resolve against its folder. */
  path?: string
  /** Read the text as a page: frontmatter, its title, and `files/` links. Default: when it has frontmatter. */
  page?: boolean
}

export type Rendered = {
  /** The body as HTML (no title). */
  html: string
  /** The page title (frontmatter `title`, or a Now page's date), or null. */
  title: string | null
  frontmatter: Record<string, unknown>
}

/** `^k3f9` at the end of a block's line (as `parsePage` reads it). */
const TRAILING_ID_RE = /[ \t]+\^([a-z0-9]{4})$/
const TASK_RE = /^\[([ xX])\](?:[ \t]+|$)/
const CALLOUT_RE = /^\[!callout\](?:[ \t]+(.*?))?[ \t]*$/i
const DEFAULT_ICON = '💡'

type JahEnv = Required<Pick<RenderOptions, 'fileUrl'>> & ClassifyContext
type Env = { jah?: JahEnv }

const NO_ENV: JahEnv = { fileUrl: (p) => p }

/** An attribute as a string (markdown-it also allows numbers). */
function attr(t: Token, name: string): string | null {
  const v = t.attrGet(name)
  return v === null ? null : String(v)
}

const md = createMarkdownIt()
const escapeHtml = md.utils.escapeHtml

function closeOf(tokens: Token[], i: number): number {
  if (tokens[i].nesting !== 1) return i
  let depth = 0
  for (let j = i; j < tokens.length; j++) {
    depth += tokens[j].nesting
    if (depth === 0) return j
  }
  return tokens.length - 1
}

function reparse(state: StateCore, inline: Token, content: string): void {
  inline.content = content
  inline.children = content ? (state.md.parseInline(content, state.env)[0]?.children ?? []) : []
}

function takeId(content: string): { content: string; id: string | null } {
  const m = TRAILING_ID_RE.exec(content)
  return m ? { content: content.slice(0, m.index), id: m[1] } : { content, id: null }
}

/** Callouts: a quote whose first line is `[!callout] <icon>` becomes a box holding its blocks. */
function callouts(state: StateCore): void {
  const tokens = state.tokens
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i]
    if (t.type !== 'blockquote_open' || tokens[i + 1]?.type !== 'paragraph_open') continue
    const inline = tokens[i + 2]
    const newline = inline.content.indexOf('\n')
    const firstLine = newline < 0 ? inline.content : inline.content.slice(0, newline)
    const m = CALLOUT_RE.exec(firstLine)
    if (!m) continue
    let icon = m[1] ?? ''
    let blockId: string | null = null
    const idm = /(?:^|[ \t]+)\^([a-z0-9]{4})$/.exec(icon)
    if (idm) {
      blockId = idm[1]
      icon = icon.slice(0, idm.index)
    }
    const close = closeOf(tokens, i)
    t.type = 'callout_open'
    t.tag = 'div'
    t.meta = { icon: icon.trim() || DEFAULT_ICON, blockId }
    tokens[close].type = 'callout_close'
    tokens[close].tag = 'div'
    const rest = newline < 0 ? '' : inline.content.slice(newline + 1)
    if (rest.trim()) reparse(state, inline, rest)
    else tokens.splice(i + 1, 3)
  }
}

/** Checklists and block ids: the marker and the id leave the text and become attributes. */
function blocks(state: StateCore): void {
  const tokens = state.tokens
  const done = new Set<Token>()
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i]
    if (t.type === 'list_item_open' && tokens[i + 1]?.type === 'paragraph_open') {
      const inline = tokens[i + 2]
      let content = inline.content
      const task = TASK_RE.exec(content)
      if (task) {
        content = content.slice(task[0].length)
        const checked = task[1] !== ' '
        t.attrSet('data-checked', String(checked))
        t.meta = { ...(t.meta ?? {}), checked }
        // The item's text gets its own element, so a done item can be struck through without its children.
        const para = tokens[i + 1]
        para.hidden = false
        para.attrJoin('class', 'li-text')
        tokens[closeOf(tokens, i + 1)].hidden = false
      }
      const taken = takeId(content)
      if (taken.id) {
        content = taken.content
        t.attrSet('data-block', taken.id)
      }
      if (content !== inline.content) reparse(state, inline, content)
      done.add(inline)
    } else if ((t.type === 'paragraph_open' || t.type === 'heading_open') && tokens[i + 1]?.type === 'inline') {
      const inline = tokens[i + 1]
      if (done.has(inline)) continue
      const taken = takeId(inline.content)
      if (!taken.id) continue
      reparse(state, inline, taken.content)
      t.attrSet('data-block', taken.id)
    } else if (t.type === 'callout_open' && t.meta?.blockId) {
      t.attrSet('data-block', String(t.meta.blockId))
    }
  }
}

md.core.ruler.push('jah_page', (state) => {
  if (state.inlineMode) return
  callouts(state)
  blocks(state)
})

const rules = md.renderer.rules

rules.callout_open = (tokens, idx) => {
  const t = tokens[idx]
  const block = attr(t, 'data-block')
  return (
    `<div class="callout"${block ? ` data-block="${escapeHtml(block)}"` : ''}>` +
    `<span class="callout-icon" aria-hidden="true">${escapeHtml(String(t.meta?.icon ?? DEFAULT_ICON))}</span>` +
    `<div class="callout-body">\n`
  )
}
rules.callout_close = () => '</div></div>\n'

rules.list_item_open = (tokens, idx, options, _env, self) => {
  const t = tokens[idx]
  const out = self.renderToken(tokens, idx, options)
  if (typeof t.meta?.checked !== 'boolean') return out
  const checked = t.meta.checked as boolean
  return `${out}<span class="li-check" role="img" aria-label="${checked ? 'done' : 'not done'}" data-checked="${checked}"></span>`
}

rules.link_open = (tokens, idx, options, env: MdEnv | undefined, self) => {
  const t = tokens[idx]
  const jah = (env as Env | undefined)?.jah ?? NO_ENV
  const target = classifyHref(attr(t, 'href') ?? '', jah)
  const close = tokens.slice(idx + 1).find((x) => x.type === 'link_close')
  const title = attr(t, 'title')
  switch (target.kind) {
    case 'jah':
      t.attrs = [
        ['href', target.href],
        ['class', 'jah-link'],
        ['data-jah-id', target.id],
        ...(target.block ? ([['data-jah-block', target.block]] as [string, string][]) : []),
        ...(title ? ([['title', title]] as [string, string][]) : []),
      ]
      return self.renderToken(tokens, idx, options)
    case 'web':
    case 'file': {
      const href = target.kind === 'web' ? target.href : jah.fileUrl(target.path)
      t.attrs = [
        ['href', href],
        ['target', '_blank'],
        ['rel', 'noopener noreferrer'],
        ...(title ? ([['title', title]] as [string, string][]) : []),
      ]
      return self.renderToken(tokens, idx, options)
    }
    case 'anchor':
      t.attrs = [
        ['href', `#${target.block}`],
        ['class', 'anchor-link'],
        ['data-anchor', target.block],
      ]
      return self.renderToken(tokens, idx, options)
    default:
      if (close) close.meta = { ...(close.meta ?? {}), dead: true }
      return `<span class="link-dead" title="${escapeHtml(attr(t, 'href') ?? '')}">`
  }
}
rules.link_close = (tokens, idx) => (tokens[idx].meta?.dead ? '</span>' : '</a>')

rules.image = (tokens, idx, _options, env: MdEnv | undefined, self) => {
  const t = tokens[idx]
  const alt = self.renderInlineAsText(t.children ?? [], md.options, env ?? {})
  const src = classifySrc(attr(t, 'src') ?? '')
  if (src.kind === 'none') return `<span class="image-dead">${escapeHtml(alt)}</span>`
  const url = src.kind === 'web' ? src.src : ((env as Env | undefined)?.jah ?? NO_ENV).fileUrl(src.path)
  const title = attr(t, 'title')
  return `<img class="page-image" src="${escapeHtml(url)}" alt="${escapeHtml(alt)}"${title ? ` title="${escapeHtml(title)}"` : ''} loading="lazy">`
}

// Tables may be wide; they scroll inside the column instead of widening it.
rules.table_open = () => '<div class="table-wrap"><table>\n'
rules.table_close = () => '</table></div>\n'

/** A Now page's date (`page.now-2026-12-22` → `2026-12-22`), or null. */
export function nowDate(id: unknown): string | null {
  return typeof id === 'string' ? (/^page\.now-(\d{4}-\d{2}-\d{2})$/.exec(id)?.[1] ?? null) : null
}

/** Render a page or a document for reading. */
export function renderMarkdown(text: string, options: RenderOptions = {}): Rendered {
  const hasFrontmatter = /^---[ \t]*\r?\n/.test(text)
  const page = options.page ?? hasFrontmatter
  let body = text
  let frontmatter: Record<string, unknown> = {}
  if (hasFrontmatter) ({ frontmatter, body } = readFrontmatter(text))
  let title: string | null = null
  if (page) {
    const raw = frontmatter.title
    title = raw === undefined || raw === null || raw === '' ? nowDate(frontmatter.id) : raw instanceof Date ? raw.toISOString().slice(0, 10) : String(raw)
  }
  const env: Env = { jah: { fileUrl: options.fileUrl ?? ((p) => p), path: options.path, page } }
  return { html: md.render(body, env), title, frontmatter }
}
