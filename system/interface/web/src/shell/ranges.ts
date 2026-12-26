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
//   draw the body as written (markers, block ids, marks and link targets are
//   gone), so the two are joined by what is drawn: `../markdown/drawn` gives
//   the body's words with their places in it, and the DOM's words are the same
//   ones in the same order, white space aside. So a range may run across marks,
//   links, line breaks and blocks. When the pane and the text differ (an edit
//   on its way), the words themselves are looked up, the same occurrence
//   (first, second…) on both sides.
//
// The writer marks blocks with an id `data-block-id`, the reader `data-block`;
// both are read.

import { drawnBody, type Drawn } from '../markdown/drawn'
import { splitFrontmatter } from '../markdown/frontmatter'
import { splitAddress } from '../util/address'
import { cpLength, toCodePoints, toUtf16 } from '../util/codepoints'

/** Blocks that carry an id, in either renderer. */
export const BLOCK_WITH_ID = '[data-block-id], [data-block]'

/** What a block element is, for a range that names no block. */
const ANY_BLOCK = `${BLOCK_WITH_ID}, li, p, h1, h2, h3, h4, h5, h6, pre, blockquote, .callout, td, th`

/** Text that is not the page's body: the title drawn from the frontmatter, chrome. */
export const NOT_BODY = '.writer-title, .reader-title, [data-no-select-act], .jah-chrome'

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

// --- the body's words, on screen and in the file

/** The words a pane draws, without white space, and the text nodes that hold them. */
type Words = { text: string; nodes: Text[]; held: string[] }

function wordsOf(root: Element): Words {
  const nodes = textNodes(root, NOT_BODY)
  const held = nodes.map((t) => t.data.replace(/\s+/g, ''))
  return { text: held.join(''), nodes, held }
}

/** The DOM range over the words `[start, end)`, from the first one's start to the last one's end. */
function rangeOfWords(words: Words, start: number, end: number): Range | null {
  if (end <= start) return null
  const point = (index: number): { node: Text; offset: number } | null => {
    let acc = 0
    for (let n = 0; n < words.nodes.length; n++) {
      if (index < acc + words.held[n].length) {
        const data = words.nodes[n].data
        for (let i = 0; i < data.length; i++) if (!/\s/.test(data[i]) && acc++ === index) return { node: words.nodes[n], offset: i }
      }
      acc += words.held[n].length
    }
    return null
  }
  const a = point(start)
  const b = point(end - 1)
  if (!a || !b) return null
  const range = document.createRange()
  range.setStart(a.node, a.offset)
  range.setEnd(b.node, b.offset + 1)
  return range
}

/** Which of the words a DOM range holds, `[start, end)`. */
function wordsIn(words: Words, range: Range): [number, number] {
  const count = (s: string) => s.replace(/\s+/g, '').length
  let start = -1
  let end = 0
  let acc = 0
  words.nodes.forEach((node, n) => {
    const starts = node === range.startContainer
    const ends = node === range.endContainer
    const at = starts ? 0 : range.comparePoint(node, 0) // -1 before the range, 0 in it, 1 after
    if (at === 0) {
      if (start < 0) start = acc + (starts ? count(node.data.slice(0, range.startOffset)) : 0)
      end = acc + (ends ? count(node.data.slice(0, range.endOffset)) : words.held[n].length)
    }
    acc += words.held[n].length
  })
  return start < 0 ? [0, 0] : [start, end]
}

let last: { body: string; writer?: Drawn; reader?: Drawn } | null = null

/** The body's words as the writer or the reader draws them; kept for the body asked last. */
function bodyWords(body: string, by: 'writer' | 'reader'): Drawn {
  if (last?.body !== body) last = { body }
  return (last[by] ??= drawnBody(body, by))
}

/** Those of the renderer that drew `words`, or the writer's when neither did (an edit on its way). */
function bodyFor(body: string, words: Words): Drawn {
  const writer = bodyWords(body, 'writer')
  if (writer.text === words.text) return writer
  const reader = bodyWords(body, 'reader')
  return reader.text === words.text ? reader : writer
}

/** How many times `needle` starts in `hay` before `limit` (overlaps counted). */
function occurrencesBefore(hay: string, needle: string, limit: number): number {
  let n = 0
  for (let i = hay.indexOf(needle); i >= 0 && i < limit; i = hay.indexOf(needle, i + 1)) n++
  return n
}

/** Where words `[start, end)` of `from` are in `to`: the same place when both are alike, else the same occurrence, else the first, or -1. */
function sameWords(from: string, to: string, start: number, end: number): number {
  if (from === to) return start
  const needle = from.slice(start, end)
  if (!needle) return -1
  let k = occurrencesBefore(from, needle, start)
  let at = to.indexOf(needle)
  const first = at
  while (k-- > 0 && at >= 0) at = to.indexOf(needle, at + 1)
  return at < 0 ? first : at
}

// --- DOM → address

/** Code points from the start of `el` to the DOM point (`node`, `offset`), a line break counting as one. */
export function cpOffset(el: Node, node: Node, offset: number): number {
  const range = document.createRange()
  range.selectNodeContents(el)
  range.setEnd(node, offset)
  return cpLength(pieces(range.cloneContents()).map((p) => p.text).join(''))
}

/**
 * The body range, in code points, of what a DOM range selects in `root`, for
 * the page file `content`: from its first word to its last, whatever marks,
 * links and blocks are between. Null when the body does not draw those words.
 */
export function bodyRangeOf(root: Element, range: Range, content: string): [number, number] | null {
  const words = wordsOf(root)
  const [start, end] = wordsIn(words, range)
  if (end <= start) return null
  const body = splitFrontmatter(content).body
  const drawn = bodyFor(body, words)
  const at = sameWords(words.text, drawn.text, start, end)
  if (at < 0) return null
  const [from, to] = [drawn.from[at], drawn.to[at + end - start - 1]]
  return to > from ? [toCodePoints(body, from), toCodePoints(body, to)] : null // a callout's own icon is not in the file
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

/**
 * A DOM range in `root` for the body range `[start, end)` (code points) of
 * the file `content`; null when nothing it holds is drawn.
 */
export function bodyRange(root: Element, content: string, start: number, end: number): Range | null {
  const body = splitFrontmatter(content).body
  const s16 = toUtf16(body, start)
  const e16 = toUtf16(body, Math.max(start, end))
  const words = wordsOf(root)
  const drawn = bodyFor(body, words)
  const from = drawn.from.findIndex((a, i) => a >= s16 && drawn.to[i] <= e16 && drawn.to[i] > a)
  if (from < 0) return null
  let to = from
  while (to < drawn.text.length && drawn.to[to] <= e16) to++
  const at = sameWords(drawn.text, words.text, from, to)
  if (at >= 0) return rangeOfWords(words, at, at + to - from)
  // The pane shows something else there now: the first line of it that is still drawn.
  for (let i = from; i < to; ) {
    const newline = body.indexOf('\n', drawn.from[i])
    let j = i
    while (j < to && (newline < 0 || drawn.from[j] < newline)) j++
    const line = sameWords(drawn.text, words.text, i, j)
    if (line >= 0) return rangeOfWords(words, line, line + j - i)
    i = j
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
