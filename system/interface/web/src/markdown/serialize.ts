// serializePage: {frontmatter, doc} → a page file in the page format.
//
// Each top-level block is written in the page format (`serializeBlock`). A block
// that still serializes to what it did when the file was parsed is unchanged, so
// its original text is written instead, with the original spacing around it
// when its neighbour is also unchanged. A page nobody edited comes back byte for
// byte; an edited page changes only where it was edited.

import { writeFrontmatter } from './frontmatter'
import { md } from './md'
import { BLOCK_ID_RE, M, N, type Frontmatter, type Mark, type MdSource, type PageDoc, type PageNode } from './types'

export function serializePage(frontmatter: Frontmatter, doc: PageDoc): string {
  const head = writeFrontmatter(frontmatter)
  return head + serializeBody(doc, head !== '')
}

function sourceOf(node: PageNode): MdSource | null {
  const s = node.attrs?.md as MdSource | null | undefined
  return s && typeof s === 'object' && typeof s.c === 'string' ? s : null
}

/** Serialize a doc's blocks. `afterFrontmatter` puts a blank line before a new first block. */
export function serializeBody(doc: { content?: PageNode[] }, afterFrontmatter: boolean): string {
  const all = doc.content ?? []
  const blocks: { text: string; src: MdSource | null; same: boolean }[] = []
  for (const node of all) {
    const canon = serializeBlock(node)
    if (!canon) continue
    const src = sourceOf(node)
    const same = !!src && src.c === canon
    blocks.push({ text: same && src ? src.src : canon, src, same })
  }
  if (!blocks.length) {
    const placeholder = all.map(sourceOf).find((s) => s && s.body !== undefined)
    return placeholder?.body ?? ''
  }
  let out = ''
  blocks.forEach((b, i) => {
    let sep: string
    if (i === 0) sep = b.same && b.src && b.src.pos === 0 ? b.src.sep : afterFrontmatter ? '\n' : ''
    else {
      const p = blocks[i - 1]
      sep = b.same && p.same && b.src && p.src && b.src.pos === p.src.pos + 1 ? b.src.sep : '\n\n'
    }
    out += sep + b.text
  })
  const last = blocks[blocks.length - 1]
  out += last.same && last.src?.last && last.src.trail !== undefined ? last.src.trail : '\n'
  return out
}

// ---------------------------------------------------------------- blocks

/** One block in the page format: its lines joined by `\n`, no trailing newline. "" for nothing. */
export function serializeBlock(node: PageNode): string {
  switch (node.type) {
    case N.paragraph:
      return paragraphMd(node)
    case N.heading:
      return headingMd(node)
    case N.bulletList:
    case N.orderedList:
      return listMd(node)
    case N.listItem:
      return itemMd(node, '-', true)
    case N.blockquote:
      return prefixLines(joinBlocks(node.content ?? [], true), '> ')
    case N.callout:
      return calloutMd(node)
    case N.codeBlock:
      return codeMd(node)
    case N.horizontalRule:
      return '---'
    case N.rawBlock:
      return textContent(node)
    default:
      return node.content ? joinBlocks(node.content, false) : escapeText(node.text ?? '', '', '')
  }
}

function blockId(node: PageNode): string | null {
  const id = node.attrs?.blockId
  return typeof id === 'string' && BLOCK_ID_RE.test(id) ? id : null
}

/** Inline text plus a block id, or with an id-like ending escaped when there is none. */
function withId(text: string, id: string | null): string {
  if (id && text) return `${text} ^${id}`
  return text.replace(/([ \t])\^([a-z0-9]{4})$/, '$1\\^$2')
}

function paragraphMd(node: PageNode): string {
  return withId(serializeInline(node.content ?? []), blockId(node))
}

function headingMd(node: PageNode): string {
  const level = Math.min(6, Math.max(1, Number(node.attrs?.level ?? 1)))
  let text = serializeInline(node.content ?? [], { singleLine: true })
  // A run of # at the end would be read as a closing sequence.
  text = text.replace(/(^|[ \t])(#+)$/, '$1\\$2')
  text = withId(text, blockId(node))
  return '#'.repeat(level) + (text ? ` ${text}` : '')
}

function listMd(node: PageNode): string {
  const ordered = node.type === N.orderedList
  const tight = node.attrs?.tight !== false
  const start = Number(node.attrs?.start ?? 1) || 1
  return (node.content ?? [])
    .map((item, i) => itemMd(item, ordered ? `${start + i}.` : '-', tight))
    .join(tight ? '\n' : '\n\n')
}

function itemMd(item: PageNode, marker: string, tight: boolean): string {
  const checked = item.attrs?.checked
  const task = checked === true ? '[x]' : checked === false ? '[ ]' : ''
  const kids = item.content ?? []
  let first = ''
  let rest = kids
  if (kids[0]?.type === N.paragraph) {
    first = withId(serializeInline(kids[0].content ?? []), blockId(item) ?? blockId(kids[0]))
    rest = kids.slice(1)
  }
  let text = task ? (first ? `${task} ${first}` : task) : first
  const restText = joinBlocks(rest, tight)
  if (restText) text += (text ? separator({ type: N.paragraph }, firstOf(rest), tight) : '') + restText
  const indent = ' '.repeat(marker.length + 1)
  return text
    .split('\n')
    .map((line, i) => (i === 0 ? (line ? `${marker} ${line}` : marker) : line ? indent + line : ''))
    .join('\n')
}

function calloutMd(node: PageNode): string {
  const icon = String(node.attrs?.icon ?? '').trim()
  const id = blockId(node)
  let text = '[!callout]' + (icon ? ` ${icon}` : '') + (id ? ` ^${id}` : '')
  const kids = (node.content ?? []).filter((k) => serializeBlock(k) !== '')
  kids.forEach((k, i) => {
    // The header line and a first paragraph are one markdown paragraph, as in the format.
    const sep = i === 0 ? (k.type === N.paragraph ? '\n' : separator({ type: N.paragraph }, k, true)) : separator(kids[i - 1], k, true)
    text += sep + serializeBlock(k)
  })
  return prefixLines(text, '> ')
}

function codeMd(node: PageNode): string {
  const text = textContent(node)
  const longest = Math.max(0, ...(text.match(/`+/g) ?? []).map((r) => r.length))
  const fence = '`'.repeat(Math.max(3, longest + 1))
  const lang = typeof node.attrs?.language === 'string' ? node.attrs.language : ''
  return `${fence}${lang}\n${text}${text ? '\n' : ''}${fence}`
}

function firstOf(nodes: PageNode[]): PageNode {
  return nodes.find((n) => serializeBlock(n) !== '') ?? { type: N.paragraph }
}

/** Blocks inside a container. Compact (no blank line) where markdown allows it. */
function joinBlocks(nodes: PageNode[], compact: boolean): string {
  let out = ''
  let prev: PageNode | null = null
  for (const n of nodes) {
    const s = serializeBlock(n)
    if (!s) continue
    out += prev ? separator(prev, n, compact) + s : s
    prev = n
  }
  return out
}

function separator(prev: PageNode, next: PageNode, compact: boolean): string {
  return compact && canFollowDirectly(prev, next) ? '\n' : '\n\n'
}

/** Can `next` start on the line right after `prev` without changing what either is? */
function canFollowDirectly(prev: PageNode, next: PageNode): boolean {
  if (prev.type === N.rawBlock || next.type === N.rawBlock) return false
  const quote = (n: PageNode) => n.type === N.blockquote || n.type === N.callout
  const isList = (n: PageNode) => n.type === N.bulletList || n.type === N.orderedList
  if (prev.type === N.heading || prev.type === N.horizontalRule || prev.type === N.codeBlock) return true
  if (next.type === N.heading || next.type === N.codeBlock) return true
  if (prev.type === N.paragraph) return quote(next) || (isList(next) && listInterrupts(next))
  // A list of the other kind starts a new list; one of the same kind would join it.
  if (isList(prev)) return quote(next) || (isList(next) && next.type !== prev.type && listInterrupts(next))
  if (quote(prev)) return isList(next) && listInterrupts(next)
  return false
}

/** A list can start right after paragraph text when its first item is not empty (and an ordered one starts at 1). */
function listInterrupts(list: PageNode): boolean {
  if (list.type === N.orderedList && Number(list.attrs?.start ?? 1) !== 1) return false
  const item = list.content?.[0]
  if (!item) return false
  if (item.attrs?.checked === true || item.attrs?.checked === false) return true
  const p = item.content?.[0]
  return !!p && p.type === N.paragraph && serializeInline(p.content ?? []) !== ''
}

function prefixLines(text: string, prefix: string): string {
  return text
    .split('\n')
    .map((l) => (l ? prefix + l : prefix.trimEnd()))
    .join('\n')
}

function textContent(node: PageNode): string {
  if (node.text !== undefined) return node.text
  return (node.content ?? []).map(textContent).join('')
}

// ---------------------------------------------------------------- inline

type Item =
  | { kind: 'text'; text: string; marks: Mark[]; code: boolean }
  | { kind: 'break'; soft: boolean }
  | { kind: 'image'; node: PageNode; marks: Mark[] }

/** Marks that open and close around text, outermost first. Code wraps one text item. */
const ORDER: string[] = [M.link, M.bold, M.italic, M.strike]

function markKey(m: Mark): string {
  if (m.type === M.link) return `link\u0000${String(m.attrs?.href ?? '')}\u0000${String(m.attrs?.title ?? '')}`
  return m.type
}

function stackMarks(marks: Mark[]): Mark[] {
  return marks.filter((m) => ORDER.includes(m.type)).sort((a, b) => ORDER.indexOf(a.type) - ORDER.indexOf(b.type))
}

function sameMarks(a: Mark[], b: Mark[]): boolean {
  const ka = a.map(markKey).sort().join('\u0001')
  const kb = b.map(markKey).sort().join('\u0001')
  return ka === kb
}

function itemsOf(nodes: PageNode[], singleLine: boolean): Item[] {
  const items: Item[] = []
  const visit = (n: PageNode) => {
    if (n.type === N.text) {
      const text = (n.text ?? '').replace(/\r?\n/g, ' ')
      if (!text) return
      const code = (n.marks ?? []).some((m) => m.type === M.code)
      let marks = stackMarks(n.marks ?? [])
      // Bold, italic or strike on spaces alone mean nothing in markdown.
      if (!code && !text.trim()) marks = marks.filter((m) => m.type === M.link)
      const prev = items[items.length - 1]
      if (prev && prev.kind === 'text' && prev.code === code && sameMarks(prev.marks, marks)) prev.text += text
      else items.push({ kind: 'text', text, marks, code })
    } else if (n.type === N.hardBreak) {
      if (singleLine) visit({ type: N.text, text: ' ', marks: n.marks })
      else items.push({ kind: 'break', soft: !!n.attrs?.soft })
    } else if (n.type === N.image) {
      items.push({ kind: 'image', node: n, marks: stackMarks(n.marks ?? []) })
    } else if (n.content) {
      n.content.forEach(visit)
    } else if (n.text) {
      visit({ type: N.text, text: n.text, marks: n.marks })
    }
  }
  nodes.forEach(visit)
  // Breaks at either end show nothing in markdown.
  while (items.length && items[0].kind === 'break') items.shift()
  while (items.length && items[items.length - 1].kind === 'break') items.pop()
  return items
}

function itemMarks(it: Item | undefined): Mark[] {
  return !it || it.kind === 'break' ? [] : it.marks
}

function firstChar(it: Item | undefined): string {
  if (!it) return ''
  if (it.kind === 'break') return '\n'
  if (it.kind === 'image') return '!'
  return it.text[0] ?? ''
}

/** Serialize inline nodes (text with marks, line breaks, images) to markdown. */
export function serializeInline(nodes: PageNode[], opts: { singleLine?: boolean } = {}): string {
  const items = itemsOf(nodes, !!opts.singleLine)
  let out = ''
  let stack: Mark[] = []

  const closeTo = (keep: number) => {
    if (keep >= stack.length) return
    // Closing delimiters must not follow a space: move trailing spaces after them.
    const ws = /[ \t]*$/.exec(out)?.[0] ?? ''
    out = out.slice(0, out.length - ws.length)
    for (let s = stack.length - 1; s >= keep; s--) out += closer(stack[s])
    out += ws
    stack = stack.slice(0, keep)
  }

  for (let k = 0; k < items.length; k++) {
    const it = items[k]
    let want: Mark[]
    if (it.kind === 'break') {
      // A break keeps open only what both sides share.
      const before = itemMarks(items[k - 1])
      const after = itemMarks(items[k + 1])
      want = before.filter((m) => after.some((a) => markKey(a) === markKey(m)))
    } else want = it.marks
    let keep = 0
    while (keep < stack.length && want.some((w) => markKey(w) === markKey(stack[keep]))) keep++
    closeTo(keep)

    if (it.kind === 'break') {
      out = out.replace(/[ \t]+$/, '')
      const next = items[k + 1]
      out += it.soft && next && next.kind !== 'break' ? '\n' : '\\\n'
      continue
    }

    const atLineStart = out === '' || out.endsWith('\n')
    const toOpen = want.filter((w) => !stack.some((s) => markKey(s) === markKey(w)))

    if (it.kind === 'image') {
      for (const m of toOpen) {
        out += opener(m)
        stack.push(m)
      }
      out += imageMd(it.node)
      continue
    }

    let body = it.text
    if (atLineStart) body = body.replace(/^[ \t]+/, '')
    if (!body) continue

    // A URL whose text is the URL stays bare (or `<url>`) when it reads back as the same link.
    const link = toOpen.find((m) => m.type === M.link)
    if (link && !it.code && toOpen.length === 1 && singleItemLink(items, k, link)) {
      const href = String(link.attrs?.href ?? '')
      const form = autolinkForm(body, href, out, stack.length ? undefined : items[k + 1], stack.length > 0)
      if (form) {
        out += form
        continue
      }
    }

    let lead = ''
    if (toOpen.length) {
      lead = /^[ \t]*/.exec(body)?.[0] ?? ''
      body = body.slice(lead.length)
      out += lead
      for (const m of toOpen) {
        out += opener(m)
        stack.push(m)
      }
    }
    if (it.code) {
      out += codeSpan(body)
    } else {
      const before = out.slice(-1)
      const after = firstChar(items[k + 1])
      let escaped = escapeText(body, before, after, stack.some((m) => m.type === M.link))
      if (atLineStart && !lead && !toOpen.length) escaped = escapeLineStart(escaped)
      out += escaped
    }
  }
  closeTo(0)
  return out.replace(/[ \t]+$/, '')
}

/** True when only item `k` carries this link (so the link's text is that item's text). */
function singleItemLink(items: Item[], k: number, link: Mark): boolean {
  const has = (it: Item | undefined) => !!it && it.kind !== 'break' && it.marks.some((m) => markKey(m) === markKey(link))
  return !has(items[k - 1]) && !has(items[k + 1])
}

/** A link written as its URL: bare when it reads back the same, else `<url>`; null for neither. */
function autolinkForm(text: string, href: string, out: string, next: Item | undefined, enclosed: boolean): string | null {
  if (text !== href || !/^(?:https?|ftp):\/\/[^\s<>]*$/i.test(href) || href.includes('\\')) return null
  // Inside bold or italic, closing delimiters follow: only the bracketed form is safe.
  if (enclosed) return `<${href}>`
  const before = out.slice(-1)
  // What follows, as it will be written: linkify would take a following `\` into the URL.
  let after = ''
  if (next?.kind === 'text' && !next.code && sameMarks(next.marks, [])) after = escapeText(next.text.slice(0, 32), text.slice(-1), '')
  else if (next) return `<${href}>`
  const found = md.linkify.match(text + after)
  const bare = !!found && found[0].index === 0 && found[0].lastIndex === text.length && found[0].url === href
  if (bare && (!before || /[^A-Za-z0-9.+-]/.test(before))) return text
  return `<${href}>`
}

function opener(m: Mark): string {
  switch (m.type) {
    case M.link:
      return '['
    case M.bold:
      return '**'
    case M.italic:
      return '*'
    case M.strike:
      return '~~'
    default:
      return ''
  }
}

function closer(m: Mark): string {
  switch (m.type) {
    case M.link:
      return `](${destination(String(m.attrs?.href ?? ''))}${title(m.attrs?.title)})`
    case M.bold:
      return '**'
    case M.italic:
      return '*'
    case M.strike:
      return '~~'
    default:
      return ''
  }
}

function imageMd(node: PageNode): string {
  const alt = escapeText(String(node.attrs?.alt ?? ''), '', '')
  return `![${alt}](${destination(String(node.attrs?.src ?? ''))}${title(node.attrs?.title)})`
}

function title(value: unknown): string {
  if (typeof value !== 'string' || !value) return ''
  return ` "${value.replace(/["\\]/g, '\\$&')}"`
}

function balanced(s: string): boolean {
  let depth = 0
  for (const c of s) {
    if (c === '(') depth++
    else if (c === ')' && --depth < 0) return false
  }
  return depth === 0
}

const ENTITY_RE = /&(?=#[0-9]{1,7};|#[xX][0-9a-fA-F]{1,6};|[A-Za-z][A-Za-z0-9]{1,31};)/g

function destination(href: string): string {
  if (!href) return '<>'
  const safe = href.replace(/\\(?=[!-/:-@[-`{-~])/g, '\\\\').replace(ENTITY_RE, '\\&')
  if (/[\s<>]/.test(href) || !balanced(href)) return `<${safe.replace(/[<>]/g, '\\$&')}>`
  return safe
}

function codeSpan(text: string): string {
  const runs = new Set((text.match(/`+/g) ?? []).map((r) => r.length))
  let len = 1
  while (runs.has(len)) len++
  const fence = '`'.repeat(len)
  const pad = text.startsWith('`') || text.endsWith('`') || /^ .*\S.* $/.test(text) ? ' ' : ''
  return fence + pad + text + pad + fence
}

const ALWAYS = new Set(['\\', '*', '`', '[', ']'])
const WORD = /[\p{L}\p{N}]/u

/** Escape what markdown would read as syntax in plain text. */
export function escapeText(s: string, before: string, after: string, inLink = false): string {
  let out = ''
  for (let i = 0; i < s.length; i++) {
    const c = s[i]
    const prev = i > 0 ? s[i - 1] : before
    const next = i < s.length - 1 ? s[i + 1] : after
    if (ALWAYS.has(c)) out += `\\${c}`
    else if (c === '_') out += WORD.test(prev) && WORD.test(next) ? '_' : '\\_'
    else if (c === '~') out += prev === '~' || next === '~' ? '\\~' : '~'
    else if (c === '<') out += /[A-Za-z/!?]/.test(next) ? '\\<' : '<'
    else if (c === '&') out += /^&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});/.test(s.slice(i)) ? '\\&' : '&'
    else if (c === ':' && !inLink && s.startsWith('//', i + 1) && /(?:^|[^A-Za-z0-9.+-])(?:https?|ftp)$/i.test(before + s.slice(0, i))) out += '\\:'
    else out += c
  }
  return out
}

/** Escape what would start a block at the beginning of a line. */
export function escapeLineStart(s: string): string {
  if (/^#{1,6}(?:[ \t]|$)/.test(s)) return `\\${s}`
  if (s.startsWith('>')) return `\\${s}`
  if (/^[-+](?:[ \t]|$)/.test(s)) return `\\${s}`
  if (/^\d{1,9}[.)](?:[ \t]|$)/.test(s)) return s.replace(/^(\d{1,9})([.)])/, '$1\\$2')
  if (/^(?:=+|-+)[ \t]*$/.test(s)) return `\\${s}`
  if (/^(?:-[ \t]*){3,}$/.test(s)) return `\\${s}`
  if (s.startsWith('~~~')) return `\\${s}`
  return s
}
