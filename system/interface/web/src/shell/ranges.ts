// Ranges in a pane, both ways (`interface.md` §2: offsets count code points,
// 0-based, end exclusive). The DOM counts UTF-16 units; `../util/codepoints`
// converts.
//
// - **Within a block** (`page.x#^k3f9:2-12`): offsets in the block's text as
//   drawn: the text nodes of the block's own line (`lineOf`), in document
//   order, and one character for each line break. Python counts the same way
//   (`pages/drawn.py`); `system/tests/fixtures/drawn.json` holds shared cases.
// - **Within the body** (`page.x:120-148`): offsets in the page's body, the
//   file after its frontmatter, as `pages.lib` counts them. The DOM does not
//   draw the body as written (markers, block ids and marks are gone), so the
//   two are joined by text: the selected text is looked up in the body, and the
//   body's text at a range is looked up in what is drawn, the same occurrence
//   (first, second…) on both sides. A range that spans what is not drawn (a
//   whole block's span, as `diff_blocks` writes it) is found by its first
//   line's words.
//
// The writer marks blocks with an id `data-block-id`, the reader `data-block`;
// both are read.

import { splitFrontmatter } from '../markdown/frontmatter'
import { splitAddress } from '../util/address'
import { cpLength, toCodePoints, toUtf16 } from '../util/codepoints'

/** Blocks that carry an id, in either renderer. */
export const BLOCK_WITH_ID = '[data-block-id], [data-block]'

/** What a block element is, for a range that names no block. */
const ANY_BLOCK = `${BLOCK_WITH_ID}, li, p, h1, h2, h3, h4, h5, h6, pre, blockquote, .callout, td, th`

/** Text that is not the page's body: the title drawn from the frontmatter, chrome. */
const NOT_BODY = '.writer-title, .reader-title, [data-no-select-act], .jah-chrome'

const BLOCK_ID = /^[a-z0-9]{4}$/

/** The id a block element carries, in either renderer. */
export function blockIdOf(el: Element): string | null {
  return el.getAttribute('data-block-id') ?? el.getAttribute('data-block')
}

/** The element of the block with id `id` inside `root`, in either renderer. */
export function findBlock(root: ParentNode, id: string | null | undefined): HTMLElement | null {
  if (!id || !BLOCK_ID.test(id)) return null
  return root.querySelector<HTMLElement>(`[data-block-id="${id}"], [data-block="${id}"]`)
}

/** The block element around a node, inside `root`. */
export function blockAround(node: Node | null, root: Element): HTMLElement | null {
  const el = node instanceof Element ? node : node?.parentElement ?? null
  const block = el?.closest<HTMLElement>(ANY_BLOCK) ?? null
  return block && root.contains(block) && block !== root ? block : null
}

function textNodes(root: Node, skip?: string): Text[] {
  const out: Text[] = []
  const walker = document.createTreeWalker(root, 4 /* NodeFilter.SHOW_TEXT */)
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (skip) {
      const away = n.parentElement?.closest(skip)
      if (away && (root as Node).contains(away)) continue
    }
    out.push(n as Text)
  }
  return out
}

/** What draws a block's own words: a text node, or a line break inside the block. */
type Piece = { node: Text | Element; text: string }

/**
 * The pieces of what `root` draws, in document order. A `<br>` is one
 * character, unless it is the editor's own (`ProseMirror-trailingBreak`) or the
 * text after it already starts with the line break (the reader writes both).
 */
function pieces(root: Node): Piece[] {
  const out: Piece[] = []
  const walker = document.createTreeWalker(root, 5 /* SHOW_ELEMENT | SHOW_TEXT */)
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (n instanceof Text) out.push({ node: n, text: n.data })
    else if (n instanceof Element && n.tagName === 'BR' && !n.classList.contains('ProseMirror-trailingBreak')) {
      const after = n.nextSibling
      if (!(after instanceof Text && after.data.startsWith('\n'))) out.push({ node: n, text: '\n' })
    }
  }
  return out
}

/** What holds a block's own words, not those of the blocks inside it. */
const LINE = 'p, h1, h2, h3, h4, h5, h6, pre'

/**
 * The element holding a block's own line: the block itself, or the first line
 * inside a list item. Null where the block's text is more than one line drawn
 * here: a callout (its own text is the icon, and the lines inside it are other
 * blocks), and a later paragraph of a quote (the quote is one block).
 */
export function lineOf(block: Element): Element | null {
  if (block.matches(LINE)) {
    const quote = block.parentElement?.closest('blockquote')
    return quote && block !== quote.firstElementChild ? null : block
  }
  if (block.matches('.callout')) return null
  const line = block.querySelector(LINE)
  if (!line || (block.tagName === 'LI' && line.closest('li') !== block)) return block
  return line
}

/** The DOM point at UTF-16 offset `u` of the nodes' joined text. A start between two nodes goes to the next one. */
function pointAt(nodes: Text[], u: number, side: 'start' | 'end'): { node: Text; offset: number } | null {
  let acc = 0
  for (const t of nodes) {
    const len = t.data.length
    if (side === 'start' ? u < acc + len : u <= acc + len) return { node: t, offset: Math.max(0, u - acc) }
    acc += len
  }
  const last = nodes[nodes.length - 1]
  return last ? { node: last, offset: last.data.length } : null
}

/** A DOM range over UTF-16 offsets `[start, end)` of the nodes' joined text. */
function rangeAt(nodes: Text[], start: number, end: number): Range | null {
  const a = pointAt(nodes, start, 'start')
  const b = pointAt(nodes, end, 'end')
  if (!a || !b) return null
  const range = document.createRange()
  range.setStart(a.node, a.offset)
  range.setEnd(b.node, b.offset)
  return range
}

/** Which UTF-16 offsets of a text may start or end a match: all, or a mask's. */
type Mask = ((i: number) => boolean) | null

function allowed(mask: Mask, at: number, len: number): boolean {
  return !mask || (mask(at) && mask(at + len - 1))
}

/** How many times `needle` starts in `hay` before UTF-16 offset `limit` (overlaps counted). */
function occurrencesBefore(hay: string, needle: string, limit: number, mask: Mask = null): number {
  let n = 0
  for (let i = hay.indexOf(needle); i >= 0 && i < limit; i = hay.indexOf(needle, i + 1)) if (allowed(mask, i, needle.length)) n++
  return n
}

/** Where the `k`-th (from 0) occurrence of `needle` starts in `hay`, or -1. */
function nthIndexOf(hay: string, needle: string, k: number, mask: Mask = null): number {
  let n = 0
  for (let i = hay.indexOf(needle); i >= 0; i = hay.indexOf(needle, i + 1)) {
    if (!allowed(mask, i, needle.length)) continue
    if (n === k) return i
    n++
  }
  return -1
}

/** A line's syntax before its words: indent, quotes, a callout's marker, a heading's, a list marker, a box. */
const LINE_SYNTAX = /^\s*(?:>\s?)*(?:\[!callout\]\s*)?(?:#{1,6}\s+)?(?:(?:[-*+]|\d+[.)])\s+)?(?:\[[ xX]\]\s+)?/
const LINE_ID = /\s+\^[a-z0-9]{4}\s*$/
const LINK_TARGET = /\]\([^)]*\)/g

/**
 * The offsets of a body that hold drawn words, not syntax: a line's prefix
 * (`- [ ] `, `# `, `> [!callout] `), its trailing block id and link targets
 * are left out, so a word inside them is never taken for the one on screen.
 */
function wordsMask(body: string): Mask {
  const syntax = new Uint8Array(body.length)
  let start = 0
  for (const line of body.split('\n')) {
    const prefix = LINE_SYNTAX.exec(line)?.[0].length ?? 0
    syntax.fill(1, start, start + prefix)
    const id = LINE_ID.exec(line)
    if (id) syntax.fill(1, start + id.index, start + line.length)
    for (const m of line.matchAll(LINK_TARGET)) syntax.fill(1, start + m.index! + 1, start + m.index! + m[0].length)
    start += line.length + 1
  }
  return (i) => syntax[i] !== 1
}

// --- DOM → address

/** Code points from the start of `el` to the DOM point (`node`, `offset`), a line break counting as one. */
export function cpOffset(el: Node, node: Node, offset: number): number {
  const range = document.createRange()
  range.selectNodeContents(el)
  range.setEnd(node, offset)
  return cpLength(pieces(range.cloneContents()).map((p) => p.text).join(''))
}

/** The drawn body text of `root` before the DOM point (`node`, `offset`). */
function drawnBefore(root: Element, nodes: Text[], node: Node, offset: number): string {
  const range = document.createRange()
  range.selectNodeContents(root)
  range.setEnd(node, offset)
  let out = ''
  for (const t of nodes) {
    if (t === node) {
      out += t.data.slice(0, offset)
      break
    }
    if (range.comparePoint(t, t.data.length) !== 0) break
    out += t.data
  }
  return out
}

/**
 * The body range, in code points, of what a DOM range selects in `root`, for
 * the page file `content`; null when the body does not hold the text as written.
 */
export function bodyRangeOf(root: Element, range: Range, content: string): [number, number] | null {
  const text = range.toString()
  if (!text) return null
  const body = splitFrontmatter(content).body
  const nodes = textNodes(root, NOT_BODY)
  const drawn = nodes.map((t) => t.data).join('')
  const before = drawnBefore(root, nodes, range.startContainer, range.startOffset)
  // The same occurrence of the text in the body's words as in what is drawn.
  const mask = wordsMask(body)
  let at = nthIndexOf(body, text, occurrencesBefore(drawn, text, before.length + 1) - 1, mask)
  if (at < 0) at = nthIndexOf(body, text, 0, mask)
  if (at < 0) at = body.indexOf(text)
  if (at < 0) return null
  const start = toCodePoints(body, at)
  return [start, start + cpLength(text)]
}

// --- address → DOM

/** A DOM range over code points `[start, end)` of a block's text as drawn. */
export function blockRange(block: Element, start: number, end: number): Range | null {
  const parts = pieces(lineOf(block) ?? block)
  const text = parts.map((p) => p.text).join('')
  const from = toUtf16(text, start)
  const to = toUtf16(text, Math.max(start, end))
  const range = document.createRange()
  let acc = 0
  let begun = false
  for (const { node, text: held } of parts) {
    const next = acc + held.length
    if (!begun && from < next) {
      if (node instanceof Text) range.setStart(node, Math.max(0, from - acc))
      else range.setStartBefore(node)
      begun = true
    }
    if (begun && to <= next) {
      if (node instanceof Text) range.setEnd(node, Math.max(0, to - acc))
      else range.setEndAfter(node)
      return range
    }
    acc = next
  }
  const last = parts[parts.length - 1]
  if (!last) return null
  if (last.node instanceof Text) {
    if (!begun) range.setStart(last.node, last.node.data.length)
    range.setEnd(last.node, last.node.data.length)
  } else {
    if (!begun) range.setStartAfter(last.node)
    range.setEndAfter(last.node)
  }
  return range
}

/** A line of markdown as drawn: no indent, quote, marker, box, heading, id or marks. */
function drawnWords(line: string): string {
  if (/^\s*(?:>\s?)*\[!callout\]/.test(line)) return ''
  return line
    .replace(/\s+\^[a-z0-9]{4}\s*$/, '')
    .replace(/^\s*(?:>\s?)*/, '')
    .replace(/^#{1,6}\s+/, '')
    .replace(/^(?:[-*+]|\d+[.)])\s+/, '')
    .replace(/^\[[ xX]\]\s+/, '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\*\*|__|~~|`/g, '')
    .trim()
}

/**
 * A DOM range in `root` for the body range `[start, end)` (code points) of
 * the file `content`; null when what it holds is not drawn.
 */
export function bodyRange(root: Element, content: string, start: number, end: number): Range | null {
  const body = splitFrontmatter(content).body
  const s16 = toUtf16(body, start)
  const e16 = toUtf16(body, Math.max(start, end))
  if (e16 <= s16) return null
  const nodes = textNodes(root, NOT_BODY)
  const drawn = nodes.map((t) => t.data).join('')
  const mask = wordsMask(body)
  const find = (text: string, from: number): Range | null => {
    if (!text) return null
    let at = nthIndexOf(drawn, text, occurrencesBefore(body, text, from, mask))
    if (at < 0) at = drawn.indexOf(text)
    return at < 0 ? null : rangeAt(nodes, at, at + text.length)
  }
  const held = body.slice(s16, e16)
  const exact = find(held, s16)
  if (exact) return exact
  // The range spans what is not drawn: the first line whose words are.
  let offset = s16
  for (const line of held.split('\n')) {
    const words = drawnWords(line)
    const found = find(words, offset + Math.max(0, line.indexOf(words)))
    if (found) return found
    offset += line.length + 1
  }
  return null
}

/** What an address names inside a pane: the block it sits in, and its range when it has one. */
export function locate(root: Element, address: string, content?: string): { block: HTMLElement | null; range: Range | null } {
  const { block, range } = splitAddress(address)
  const el = findBlock(root, block)
  let r: Range | null = null
  if (range) {
    if (block) r = el ? blockRange(el, range[0], range[1]) : null
    else if (content !== undefined) r = bodyRange(root, content, range[0], range[1])
  }
  return { block: el ?? (r ? blockAround(r.startContainer, root) : null), range: r }
}

type HighlightRegistry = { set(name: string, value: unknown): void; delete(name: string): void }

/**
 * Mark a range with the CSS Custom Highlight API (`::highlight(<name>)` in
 * `shell.css`), or clear the mark with null. Where the browser lacks the API
 * nothing is drawn. It never touches the selection, so it writes no `select` act.
 */
export function markRange(name: string, range: Range | null): void {
  const registry = (globalThis as { CSS?: { highlights?: HighlightRegistry } }).CSS?.highlights
  const Highlight = (globalThis as { Highlight?: new (...ranges: Range[]) => unknown }).Highlight
  if (!registry) return
  if (range && Highlight) registry.set(name, new Highlight(range))
  else registry.delete(name)
}
