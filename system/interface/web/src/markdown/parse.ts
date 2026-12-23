// parsePage: a page file (frontmatter, then a markdown body) → {frontmatter, doc}.
//
// The body is read with markdown-it and turned into the writer's ProseMirror
// JSON. Every top-level block also keeps its exact source (`md`, see MdSource),
// so `serializePage` can write unedited blocks back byte for byte.

import type { Token } from 'markdown-it'
import { readFrontmatter } from './frontmatter'
import { md } from './md'
import { serializeBlock } from './serialize'
import { M, N, type Mark, type MdSource, type PageDoc, type PageNode, type ParsedPage } from './types'

/** `^k3f9` at the end of a block's line. */
const TRAILING_ID_RE = /[ \t]+\^([a-z0-9]{4})$/
/** A checklist marker at the start of a list item. */
const TASK_RE = /^\[([ xX])\](?:[ \t]+|$)/
/** The callout's first line: `[!callout] 💡`. */
const CALLOUT_RE = /^\[!callout\](?:[ \t]+(.*?))?[ \t]*$/i

type Env = Record<string, unknown>
type Dedent = (line: string) => string

type Ctx = {
  env: Env
  lines: string[]
  dedent: Dedent
}

export function parsePage(markdown: string): ParsedPage {
  const { frontmatter, body } = readFrontmatter(markdown)
  return { frontmatter, doc: parseBody(body) }
}

/** Parse a markdown body (no frontmatter) into a doc with sources on its top-level blocks. */
export function parseBody(body: string): PageDoc {
  const env: Env = {}
  const tokens = md.parse(body, env)
  const lines = body.split('\n')
  const offsets: number[] = []
  {
    let o = 0
    for (const line of lines) {
      offsets.push(o)
      o += line.length + 1
    }
  }
  const ctx: Ctx = { env, lines, dedent: (l) => l }

  // Top-level segments: each block with its line range, plus any lines between
  // blocks that markdown-it dropped (link definitions), kept as raw blocks.
  type Segment = { node: PageNode; start: number; end: number }
  const segments: Segment[] = []
  let prevEnd = 0
  const pushGap = (from: number, to: number) => {
    let a = from
    let b = to
    while (a < b && !lines[a].trim()) a++
    while (b > a && !lines[b - 1].trim()) b--
    if (a < b) segments.push({ node: rawBlock(lines.slice(a, b).join('\n')), start: a, end: b })
  }
  let i = 0
  while (i < tokens.length) {
    const t = tokens[i]
    const close = closeOf(tokens, i)
    if (t.map) {
      let [start, end] = t.map
      while (end > start && !lines[end - 1].trim()) end--
      pushGap(prevEnd, start)
      const node = convertBlock(tokens, i, close, ctx)
      if (node) segments.push({ node, start, end })
      prevEnd = Math.max(prevEnd, end)
    }
    i = close + 1
  }
  pushGap(prevEnd, lines.length)

  if (!segments.length) {
    const md: MdSource = { src: '', c: '', pos: 0, sep: '', body }
    return { type: 'doc', content: [{ type: N.paragraph, attrs: { md } }] }
  }

  let charEnd = 0
  const content = segments.map((s, pos) => {
    const startChar = offsets[s.start]
    const endChar = offsets[s.end - 1] + lines[s.end - 1].length
    const source: MdSource = {
      src: body.slice(startChar, endChar),
      c: serializeBlock(s.node),
      pos,
      sep: body.slice(charEnd, startChar),
    }
    if (pos === segments.length - 1) {
      source.last = true
      source.trail = body.slice(endChar)
    }
    charEnd = endChar
    s.node.attrs = { ...(s.node.attrs ?? {}), md: source }
    return s.node
  })
  return { type: 'doc', content }
}

// ---------------------------------------------------------------- blocks

/** Index of the token that closes the one at `i` (itself when it opens nothing). */
function closeOf(tokens: Token[], i: number): number {
  if (tokens[i].nesting !== 1) return i
  let depth = 0
  for (let j = i; j < tokens.length; j++) {
    depth += tokens[j].nesting
    if (depth === 0) return j
  }
  return tokens.length - 1
}

/** Convert the blocks between `from` and `to` (exclusive) into nodes. */
function convertChildren(tokens: Token[], from: number, to: number, ctx: Ctx): PageNode[] {
  const out: PageNode[] = []
  let i = from
  while (i < to) {
    const close = closeOf(tokens, i)
    const node = convertBlock(tokens, i, close, ctx)
    if (node) out.push(node)
    i = close + 1
  }
  return out
}

function convertBlock(tokens: Token[], i: number, close: number, ctx: Ctx): PageNode | null {
  const t = tokens[i]
  switch (t.type) {
    case 'paragraph_open':
      return paragraph(tokens[i + 1], ctx)
    case 'heading_open':
      return heading(Number(t.tag.slice(1)), tokens[i + 1], ctx)
    case 'bullet_list_open':
    case 'ordered_list_open':
      return list(tokens, i, close, ctx)
    case 'blockquote_open':
      return quote(tokens, i, close, ctx)
    case 'fence':
    case 'code_block': {
      const text = t.content.replace(/\n$/, '')
      const language = t.type === 'fence' ? t.info.trim() || null : null
      return { type: N.codeBlock, attrs: { language }, ...(text ? { content: [{ type: N.text, text }] } : {}) }
    }
    case 'hr':
      return { type: N.horizontalRule }
    default:
      // Anything else (a table, say) is kept as written.
      if (t.map) return rawBlock(rawLines(t.map, ctx))
      return null
  }
}

function rawLines(map: [number, number], ctx: Ctx): string {
  let [start, end] = map
  while (end > start && !ctx.lines[end - 1].trim()) end--
  return ctx.lines.slice(start, end).map(ctx.dedent).join('\n')
}

function rawBlock(text: string): PageNode {
  return { type: N.rawBlock, ...(text ? { content: [{ type: N.text, text }] } : {}) }
}

/** Strip a trailing block id from an inline token's source; returns the id. */
function takeId(content: string): { content: string; id: string | null } {
  const m = TRAILING_ID_RE.exec(content)
  if (!m) return { content, id: null }
  return { content: content.slice(0, m.index), id: m[1] }
}

function paragraph(inline: Token, ctx: Ctx): PageNode {
  const { content, id } = takeId(inline.content)
  const children = id ? inlineFromSource(content, ctx) : inlineNodes(inline.children ?? [])
  return withContent({ type: N.paragraph, attrs: id ? { blockId: id } : {} }, children)
}

function heading(level: number, inline: Token, ctx: Ctx): PageNode {
  const { content, id } = takeId(inline.content)
  const children = id ? inlineFromSource(content, ctx) : inlineNodes(inline.children ?? [])
  return withContent({ type: N.heading, attrs: { level, ...(id ? { blockId: id } : {}) } }, children)
}

function withContent(node: PageNode, children: PageNode[]): PageNode {
  if (children.length) node.content = children
  if (node.attrs && !Object.keys(node.attrs).length) delete node.attrs
  return node
}

function list(tokens: Token[], i: number, close: number, ctx: Ctx): PageNode {
  const open = tokens[i]
  const ordered = open.type === 'ordered_list_open'
  const itemLevel = open.level + 1
  // Tight when markdown-it hid its paragraphs (no blank lines between items).
  let tight = true
  for (let j = i + 1; j < close; j++) {
    if (tokens[j].type === 'paragraph_open' && tokens[j].level === itemLevel + 1) {
      tight = tokens[j].hidden
      break
    }
  }
  const items: PageNode[] = []
  let j = i + 1
  while (j < close) {
    const end = closeOf(tokens, j)
    if (tokens[j].type === 'list_item_open') items.push(listItem(tokens, j, end, ctx))
    j = end + 1
  }
  const attrs: Record<string, unknown> = {}
  if (ordered) {
    const start = open.attrGet('start')
    attrs.start = start ? Number(start) : 1
  }
  if (!tight) attrs.tight = false
  return { type: ordered ? N.orderedList : N.bulletList, ...(Object.keys(attrs).length ? { attrs } : {}), content: items }
}

function listItem(tokens: Token[], i: number, close: number, ctx: Ctx): PageNode {
  const open = tokens[i]
  // How far this item's content is indented, for raw blocks inside it.
  let width = 2
  if (open.map) {
    const first = ctx.dedent(ctx.lines[open.map[0]] ?? '')
    const m = /^([ \t]*)([-+*]|\d{1,9}[.)])([ \t]*)/.exec(first)
    if (m) width = m[1].length + m[2].length + Math.max(1, m[3].length > 4 ? 1 : m[3].length)
  }
  const inner: Ctx = { ...ctx, dedent: (l) => ctx.dedent(l).replace(new RegExp(`^ {0,${width}}`), '') }

  let checked: boolean | null = null
  let blockId: string | null = null
  const children: PageNode[] = []
  let j = i + 1
  let first = true
  while (j < close) {
    const end = closeOf(tokens, j)
    const t = tokens[j]
    if (first && t.type === 'paragraph_open') {
      const inline = tokens[j + 1]
      let content = inline.content
      let changed = false
      const task = TASK_RE.exec(content)
      if (task) {
        checked = task[1] !== ' '
        content = content.slice(task[0].length)
        changed = true
      }
      const taken = takeId(content)
      if (taken.id) {
        blockId = taken.id
        content = taken.content
        changed = true
      }
      const inlineChildren = changed ? inlineFromSource(content, ctx) : inlineNodes(inline.children ?? [])
      children.push(withContent({ type: N.paragraph }, inlineChildren))
    } else {
      const node = convertBlock(tokens, j, end, inner)
      if (node) children.push(node)
    }
    first = false
    j = end + 1
  }
  // The writer's list item always starts with a paragraph.
  if (!children.length || children[0].type !== N.paragraph) children.unshift({ type: N.paragraph })
  const attrs: Record<string, unknown> = { checked }
  if (blockId) attrs.blockId = blockId
  return { type: N.listItem, attrs, content: children }
}

function quote(tokens: Token[], i: number, close: number, ctx: Ctx): PageNode {
  const inner: Ctx = { ...ctx, dedent: (l) => ctx.dedent(l).replace(/^ {0,3}> ?/, '') }
  const firstOpen = tokens[i + 1]
  if (firstOpen && firstOpen.type === 'paragraph_open') {
    const inline = tokens[i + 2]
    const newline = inline.content.indexOf('\n')
    const firstLine = newline < 0 ? inline.content : inline.content.slice(0, newline)
    const rest = newline < 0 ? '' : inline.content.slice(newline + 1)
    const m = CALLOUT_RE.exec(firstLine)
    if (m) {
      let icon = m[1] ?? ''
      let blockId: string | null = null
      const idm = /(?:^|[ \t]+)\^([a-z0-9]{4})$/.exec(icon)
      if (idm) {
        blockId = idm[1]
        icon = icon.slice(0, idm.index)
      }
      const children: PageNode[] = []
      if (rest.trim()) {
        const taken = takeId(rest)
        children.push(withContent({ type: N.paragraph, attrs: taken.id ? { blockId: taken.id } : {} }, inlineFromSource(taken.content, ctx)))
      }
      const firstClose = closeOf(tokens, i + 1)
      children.push(...convertChildren(tokens, firstClose + 1, close, inner))
      if (!children.length) children.push({ type: N.paragraph })
      const attrs: Record<string, unknown> = { icon }
      if (blockId) attrs.blockId = blockId
      return { type: N.callout, attrs, content: children }
    }
  }
  const children = convertChildren(tokens, i + 1, close, inner)
  return { type: N.blockquote, content: children.length ? children : [{ type: N.paragraph }] }
}

// ---------------------------------------------------------------- inline

function inlineFromSource(source: string, ctx: Ctx): PageNode[] {
  if (!source) return []
  const tokens = md.parseInline(source, ctx.env)
  return inlineNodes(tokens[0]?.children ?? [])
}

function textOf(tokens: Token[]): string {
  return tokens.map((t) => (t.children ? textOf(t.children) : t.type === 'softbreak' || t.type === 'hardbreak' ? '\n' : t.content)).join('')
}

function inlineNodes(tokens: Token[]): PageNode[] {
  const out: PageNode[] = []
  const marks: Mark[] = []
  // Nested emphasis (`*a *b* c*`) opens the same mark twice; a node carries each mark once.
  const current = (): Mark[] => {
    const seen = new Set<string>()
    const list: Mark[] = []
    for (const m of marks) {
      const key = m.type === M.link ? `link\u0000${String(m.attrs?.href)}` : m.type
      if (m.type === M.link) {
        // An inner link replaces an outer one.
        for (let k = list.length - 1; k >= 0; k--) if (list[k].type === M.link) list.splice(k, 1)
      } else if (seen.has(key)) continue
      seen.add(key)
      list.push({ ...m })
    }
    return list
  }
  const push = (node: PageNode) => {
    const list = current()
    if (list.length) node.marks = list
    out.push(node)
  }
  const pop = (type: string) => {
    for (let k = marks.length - 1; k >= 0; k--) {
      if (marks[k].type === type) {
        marks.splice(k, 1)
        return
      }
    }
  }
  for (const t of tokens) {
    switch (t.type) {
      case 'text':
      case 'text_special':
      case 'html_inline':
        if (t.content) push({ type: N.text, text: t.content })
        break
      case 'softbreak':
        out.push({ type: N.hardBreak, attrs: { soft: true } })
        break
      case 'hardbreak':
        out.push({ type: N.hardBreak })
        break
      case 'strong_open':
        marks.push({ type: M.bold })
        break
      case 'strong_close':
        pop(M.bold)
        break
      case 'em_open':
        marks.push({ type: M.italic })
        break
      case 'em_close':
        pop(M.italic)
        break
      case 's_open':
        marks.push({ type: M.strike })
        break
      case 's_close':
        pop(M.strike)
        break
      case 'link_open':
        marks.push({ type: M.link, attrs: { href: t.attrGet('href') ?? '', title: t.attrGet('title') ?? null } })
        break
      case 'link_close':
        pop(M.link)
        break
      case 'code_inline':
        if (t.content) out.push({ type: N.text, text: t.content, marks: [...current(), { type: M.code }] })
        break
      case 'image':
        push({
          type: N.image,
          attrs: { src: t.attrGet('src') ?? '', alt: textOf(t.children ?? []), title: t.attrGet('title') ?? null },
        })
        break
      default:
        if (t.content) push({ type: N.text, text: t.content })
    }
  }
  // Adjacent text with the same marks is one node, as the editor holds it.
  const merged: PageNode[] = []
  for (const node of out) {
    const prev = merged[merged.length - 1]
    if (prev && prev.type === N.text && node.type === N.text && JSON.stringify(prev.marks ?? []) === JSON.stringify(node.marks ?? [])) {
      prev.text = (prev.text ?? '') + (node.text ?? '')
    } else merged.push(node)
  }
  return merged
}
