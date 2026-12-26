// What a page's markdown draws, character by character, with the place in the
// source each character comes from. It joins a page on screen to its file:
// `../shell/ranges.ts` finds a selection in the body with it, and a body range
// on screen.
//
// - `drawnInline`: a block's inline markdown. The rules are those of the
//   engines (`system/engines/pages/drawn.py`), which follow markdown-it as
//   `./md` configures it; `system/tests/fixtures/drawn.json` holds the cases
//   both are tested on. It also resolves reference links, since here the whole
//   body is known.
// - `drawnBody`: a page's body, for one of the two that draw it. They differ in
//   three places: a table (the writer shows its lines as written, the reader
//   its cells), a link definition (only the writer shows it), and a callout
//   with no icon (the reader gives it one).

import type { Env } from 'markdown-it'
import { md } from './md'

/** Text as drawn. `from[i]` and `to[i]` are where its UTF-16 unit `i` starts and ends in the source. */
export type Drawn = { text: string; from: number[]; to: number[] }

const { isMdAsciiPunct, isPunctCharCode, isWhiteSpace, unescapeAll, normalizeReference } = md.utils

const ENTITY = /&(?:#[xX][0-9a-fA-F]{1,6}|#[0-9]{1,7}|[A-Za-z][A-Za-z0-9]{1,31});/y
const AUTOLINK = /<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^<>\x00-\x20]*)>/y
const AUTOMAIL =
  /<([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*)>/y
const PLAIN = /[^\\\n`&<*_~[\]!]+/y

class Text implements Drawn {
  text = ''
  from: number[] = []
  to: number[] = []
  /** Code keeps its spaces before a line break. */
  code = false

  /** Add source `[start, end)` as it is written. */
  plain(source: string, start: number, end: number): this {
    this.text += source.slice(start, end)
    for (let i = start; i < end; i++) {
      this.from.push(i)
      this.to.push(i + 1)
    }
    return this
  }

  /** Add `text`, drawn for all of source `[start, end)`. */
  as(text: string, start: number, end: number): this {
    this.text += text
    for (let i = 0; i < text.length; i++) {
      this.from.push(start)
      this.to.push(end)
    }
    return this
  }

  add(other: Drawn): this {
    this.text += other.text
    for (let i = 0; i < other.text.length; i++) {
      this.from.push(other.from[i])
      this.to.push(other.to[i])
    }
    return this
  }

  trimEnd(): void {
    let n = this.text.length
    while (n && this.text[n - 1] === ' ') n--
    this.text = this.text.slice(0, n)
    this.from.length = this.to.length = n
  }
}

/** Emphasis characters at `at`: `length` of them, `left` and `right` used by pairs from each side. */
class Run {
  left = 0
  right = 0
  constructor(
    readonly char: string,
    readonly at: number,
    readonly length: number,
    public opens: boolean,
    public closes: boolean,
  ) {}
  /** How many are still text. */
  get count(): number {
    return this.length - this.left - this.right
  }
}

class Bracket {
  active = true
  constructor(
    readonly image: boolean,
    readonly at: number,
  ) {}
}

type Item = Text | Run | Bracket

const matchAt = (re: RegExp, source: string, i: number): RegExpExecArray | null => {
  re.lastIndex = i
  return re.exec(source)
}

const asciiPunct = (s: string, i: number): boolean => i < s.length && isMdAsciiPunct(s.charCodeAt(i))

/**
 * A block's inline markdown as an interface draws it. `isReference` says
 * whether the page defines a link label; without it `[text][ref]` stays as
 * written.
 */
export function drawnInline(source: string, isReference: (label: string) => boolean = () => false): Drawn {
  const out: Item[] = []
  const brackets: number[] = [] // places in `out` of the open brackets
  const n = source.length
  const text = (): Text => {
    const last = out[out.length - 1]
    if (last instanceof Text && !last.code) return last
    const next = new Text()
    out.push(next)
    return next
  }
  let i = 0
  while (i < n) {
    const ch = source[i]
    const m = ch === '&' ? matchAt(ENTITY, source, i) : ch === '<' ? (matchAt(AUTOLINK, source, i) ?? matchAt(AUTOMAIL, source, i)) : null
    if (ch === '\\' && asciiPunct(source, i + 1)) {
      out.push(new Text().plain(source, i + 1, i + 2))
      i += 2
    } else if (ch === '\n' || (ch === '\\' && source[i + 1] === '\n')) {
      const last = out[out.length - 1]
      if (ch === '\n' && last instanceof Text && !last.code) last.trimEnd()
      const at = i
      i += ch === '\n' ? 1 : 2
      while (i < n && (source[i] === ' ' || source[i] === '\t')) i++
      out.push(new Text().as('\n', at, i))
    } else if (ch === '`') {
      i = code(source, i, out)
    } else if (m && ch === '&') {
      out.push(new Text().as(unescapeAll(m[0]), i, i + m[0].length))
      i += m[0].length
    } else if (m) {
      out.push(new Text().plain(source, i + 1, i + 1 + m[1].length))
      i += m[0].length
    } else if (ch === '*' || ch === '_' || ch === '~') {
      let j = i
      while (source[j] === ch) j++
      const [opens, closes] = flanking(source, i, j, ch)
      out.push(ch === '~' && j - i < 2 ? new Text().plain(source, i, j) : new Run(ch, i, j - i, opens, closes))
      i = j
    } else if (ch === '[' || (ch === '!' && source[i + 1] === '[')) {
      brackets.push(out.length)
      out.push(new Bracket(ch === '!', i))
      i += ch === '!' ? 2 : 1
    } else if (ch === ']' && brackets.length) {
      const at = brackets.pop()!
      const opener = out[at] as Bracket
      const label = opener.at + (opener.image ? 2 : 1)
      const end = opener.active ? (linkEnd(source, i + 1) ?? referenceEnd(source, label, i, isReference)) : null
      if (end === null) {
        out[at] = new Text().plain(source, opener.at, label)
        out.push(new Text().plain(source, i, i + 1))
        i++
        continue
      }
      const inner = opener.image ? new Text() : flat(source, out.slice(at + 1)) // an image draws no words
      out.splice(at, out.length - at, inner)
      // A link holds no link.
      if (!opener.image) for (const k of brackets) if (!(out[k] as Bracket).image) (out[k] as Bracket).active = false
      i = end
    } else {
      const j = matchAt(PLAIN, source, i + 1) ? PLAIN.lastIndex : i + 1
      text().plain(source, i, j)
      i = j
    }
  }
  return flat(source, out)
}

/** A code span at `i`: its text, or the ticks themselves when nothing closes them. Returns where it ends. */
function code(source: string, i: number, out: Item[]): number {
  let j = i
  while (source[j] === '`') j++
  const ticks = j - i
  const closers = /`+/g
  closers.lastIndex = j
  for (let m = closers.exec(source); m; m = closers.exec(source)) {
    if (m[0].length !== ticks) continue
    let start = j
    let end = m.index
    const held = source.slice(start, end)
    if (held.length > 2 && /^[ \n]/.test(held) && /[ \n]$/.test(held) && /[^ \n]/.test(held)) {
      start++
      end--
    }
    const span = new Text().plain(source, start, end)
    span.text = span.text.replace(/\n/g, ' ')
    span.code = true
    out.push(span)
    return m.index + ticks
  }
  out.push(new Text().plain(source, i, j))
  return j
}

/** Whether the run `source[i:j]` may open and may close emphasis (CommonMark, left and right flanking). */
function flanking(source: string, i: number, j: number, ch: string): [boolean, boolean] {
  const low = i ? source.charCodeAt(i - 1) : 32
  const before = low >= 0xdc00 && low <= 0xdfff && i > 1 ? source.codePointAt(i - 2)! : low
  const after = j < source.length ? source.codePointAt(j)! : 32
  const spaceBefore = isWhiteSpace(before)
  const spaceAfter = isWhiteSpace(after)
  const punctBefore = isPunctCharCode(before)
  const punctAfter = isPunctCharCode(after)
  const left = !spaceAfter && (!punctAfter || spaceBefore || punctBefore)
  const right = !spaceBefore && (!punctBefore || spaceAfter || punctAfter)
  if (ch === '_') return [left && (!right || punctBefore), right && (!left || punctAfter)]
  return [left, right]
}

/** Where `(destination "title")` starting at `i` ends, or null when it is not one. */
function linkEnd(source: string, i: number): number | null {
  const n = source.length
  if (source[i] !== '(') return null
  const skip = (k: number): number => {
    while (k < n && (source[k] === ' ' || source[k] === '\t' || source[k] === '\n')) k++
    return k
  }
  i = skip(i + 1)
  if (source[i] === '<') {
    i++
    while (i < n && source[i] !== '>') {
      if (source[i] === '<' || source[i] === '\n') return null
      i += source[i] === '\\' ? 2 : 1
    }
    if (i >= n) return null
    i++
  } else {
    let depth = 0
    while (i < n && source.charCodeAt(i) > 0x20) {
      if (source[i] === '\\' && asciiPunct(source, i + 1)) {
        i += 2
        continue
      }
      if (source[i] === '(') depth++
      else if (source[i] === ')') {
        if (depth === 0) break
        depth--
      }
      i++
    }
    if (depth) return null
  }
  let after = skip(i)
  if (after > i && after < n && `"'(`.includes(source[after])) {
    const close = source[after] === '(' ? ')' : source[after]
    let k = after + 1
    while (k < n && source[k] !== close) k += source[k] === '\\' ? 2 : 1
    if (k >= n) return null
    after = skip(k + 1)
  }
  return source[after] === ')' ? after + 1 : null
}

/** Where a reference link whose label is `source[label:i]` ends (`[text][ref]`, `[ref][]`, `[ref]`), or null. */
function referenceEnd(source: string, label: number, i: number, isReference: (label: string) => boolean): number | null {
  const m = matchAt(/\[((?:[^[\]\\]|\\[^])*)\]/y, source, i + 1)
  if (m) return isReference(m[1] || source.slice(label, i)) ? i + 1 + m[0].length : null
  return isReference(source.slice(label, i)) ? i + 1 : null
}

/** The items' words, with matched emphasis marks gone (CommonMark's delimiter rules). */
function flat(source: string, items: Item[]): Text {
  const runs = items.filter((x): x is Run => x instanceof Run)
  runs.forEach((closer, c) => {
    while (closer.closes && closer.count) {
      let o = c - 1
      while (o >= 0 && !pairs(runs[o], closer)) o--
      if (o < 0) break
      const opener = runs[o]
      const used = closer.char === '~' || (opener.count >= 2 && closer.count >= 2) ? 2 : 1
      opener.right += used
      closer.left += used
      for (const between of runs.slice(o + 1, c)) between.opens = between.closes = false // marks inside a pair match nothing outside it
    }
  })
  const out = new Text()
  for (const x of items) {
    if (x instanceof Run) out.plain(source, x.at + x.left, x.at + x.length - x.right)
    else if (x instanceof Bracket) out.plain(source, x.at, x.at + (x.image ? 2 : 1))
    else out.add(x)
  }
  return out
}

function pairs(opener: Run, closer: Run): boolean {
  if (opener.char !== closer.char || !opener.opens || !opener.count) return false
  if (closer.char === '~') return opener.count >= 2 && closer.count >= 2
  if ((opener.closes || closer.opens) && (opener.length + closer.length) % 3 === 0) return opener.length % 3 === 0 && closer.length % 3 === 0
  return true
}

// ---------------------------------------------------------------- the body

/** Which renderer draws it. */
export type DrawnBy = 'writer' | 'reader'

/** `^k3f9` at the end of a block, a checklist's box, a callout's first line (as `./parse` reads them). */
const TRAILING_ID = /[ \t]+\^[a-z0-9]{4}$/
const TASK = /^\[[ xX]\](?:[ \t]+|$)/
const CALLOUT = /^\[!callout\](?:[ \t]+(.*?))?[ \t]*$/i
const DEFAULT_ICON = '💡'

/**
 * The words of a page's body in the order they are drawn, **without white
 * space**: no two drawings of a page agree on that, and it says nothing about
 * where a word is.
 */
export function drawnBody(body: string, by: DrawnBy): Drawn {
  const env: Env = {}
  const tokens = md.parse(body, env)
  const isReference = (label: string) => !!env.references?.[normalizeReference(label)]
  const lines = body.split('\n')
  const starts: number[] = []
  lines.reduce((at, line) => (starts.push(at), at + line.length + 1), 0)
  const out = new Text()

  /** Add drawn text, its places given by `places` (none: as they are). */
  const add = (drawn: Drawn, places?: Drawn) => {
    for (let i = 0; i < drawn.text.length; i++) {
      if (/\s/.test(drawn.text[i])) continue
      const [a, b] = [drawn.from[i], drawn.to[i]]
      out.text += drawn.text[i]
      out.from.push(places ? places.from[a] : a)
      out.to.push(places ? (b > a ? places.to[b - 1] : places.from[a]) : b)
    }
  }
  /** What markdown-it took from the lines `[first, last)` for a block, with its places in the body. */
  const taken = (content: string, first: number): Text => {
    const held = new Text()
    content.split('\n').forEach((written, k) => {
      if (k) held.as('\n', starts[first + k] ?? body.length, starts[first + k] ?? body.length)
      const words = written.trim()
      const line = lines[first + k] ?? ''
      const at = words ? line.lastIndexOf(words) : -1
      if (at >= 0) held.plain(body, starts[first + k] + at, starts[first + k] + at + words.length)
    })
    return held
  }
  const part = (held: Text, start: number, end = held.text.length): Text => {
    const p = new Text()
    p.text = held.text.slice(start, end)
    p.from = held.from.slice(start, end)
    p.to = held.to.slice(start, end)
    return p
  }
  const addInline = (held: Text) => {
    const id = TRAILING_ID.exec(held.text)
    const words = id ? part(held, 0, id.index) : held
    add(drawnInline(words.text, isReference), words)
  }
  const addLines = (first: number, last: number, quotes = 0) => {
    for (let l = first; l < last; l++) {
      let at = 0
      for (let q = 0; q < quotes; q++) at += /^ {0,3}> ?/.exec(lines[l].slice(at))?.[0].length ?? 0
      add(new Text().plain(body, starts[l] + at, starts[l] + lines[l].length))
    }
  }

  let quotes = 0
  let ended = 0 // the line after the last top-level block
  let row = { line: 0, at: 0 } // where the next cell of a table is looked for
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i]
    if (by === 'writer' && t.level === 0 && t.map && t.nesting >= 0) {
      addLines(ended, t.map[0]) // what markdown-it dropped: link definitions
      ended = t.map[1]
    }
    if (t.type === 'blockquote_open') quotes++
    else if (t.type === 'blockquote_close') quotes--
    else if (t.type === 'fence' || t.type === 'code_block') {
      add(taken(t.content.replace(/\n$/, ''), t.map![0] + (t.type === 'fence' ? 1 : 0)))
    } else if (t.type === 'table_open' && by === 'writer') {
      addLines(t.map![0], t.map![1], quotes)
      while (tokens[i].type !== 'table_close') i++
    } else if (t.type === 'tr_open') {
      row = { line: t.map![0], at: 0 }
    } else if (t.type === 'inline' && t.map) {
      let held = taken(t.content, t.map[0])
      const before = tokens[i - 2]?.type
      const inParagraph = tokens[i - 1]?.type === 'paragraph_open'
      if (inParagraph && before === 'blockquote_open') {
        const newline = held.text.indexOf('\n')
        const first = newline < 0 ? held.text : held.text.slice(0, newline)
        const callout = CALLOUT.exec(first)
        if (callout) {
          const icon = (callout[1] ?? '').replace(/(?:^|[ \t]+)\^[a-z0-9]{4}$/, '')
          const marker = '[!callout]'.length
          if (icon.trim()) {
            const at = first.indexOf(icon, marker)
            add(part(held, at, at + icon.length))
          } else if (by === 'reader') add(new Text().as(DEFAULT_ICON, held.to[marker - 1], held.to[marker - 1]))
          held = part(held, newline < 0 ? held.text.length : newline + 1)
        }
      } else if (inParagraph && before === 'list_item_open') {
        const box = TASK.exec(held.text)
        if (box) held = part(held, box[0].length)
      }
      addInline(held)
    } else if (t.type === 'inline') {
      const cell = cellAt(body, starts[row.line] + row.at, starts[row.line] + (lines[row.line]?.length ?? 0), t.content)
      row.at = cell.end - starts[row.line]
      add(drawnInline(cell.held.text, isReference), cell.held)
    }
  }
  if (by === 'writer') addLines(ended, lines.length)
  return out
}

/** A table cell's words between `start` and `end` of the body, where a `|` in them is written `\|`. */
function cellAt(body: string, start: number, end: number, content: string): { held: Text; end: number } {
  if (!content) return { held: new Text(), end: start }
  const written = content.replace(/\|/g, '\\|')
  const at = body.slice(start, end).indexOf(written)
  if (at < 0) return { held: new Text(), end: start }
  const held = new Text()
  for (let i = start + at; i < start + at + written.length; i++) if (!(body[i] === '\\' && body[i + 1] === '|')) held.plain(body, i, i + 1)
  return { held, end: start + at + written.length }
}

