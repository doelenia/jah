// Margin chips: Jah's open suggestions beside the block they touch, at most
// three per view (`interface-v3.md` §7; `knowledge.design-ghost-interactive-chip`).
// A chip is a ghost until hovered; a click opens the proposed change with
// accept and reject. Only the principal's click answers a suggestion.

import type { Act } from '../renderers/types'
import { splitFrontmatter } from '../markdown/frontmatter'
import { splitAddress } from '../util/address'
import { toCodePoints, toUtf16 } from '../util/codepoints'
import { blockRange, findBlock, locate, markRange } from './ranges'

export const MAX_CHIPS = 3

/** The open suggestions a view shows: those whose `at` names its instance, in record order, at most three. */
export function chipsFor(suggestions: Act[], view: { id: string | null; address: string }, max = MAX_CHIPS): Act[] {
  const targets = new Set([view.id, splitAddress(view.address).target].filter(Boolean) as string[])
  return suggestions.filter((s) => s.op === 'suggest' && typeof s.at === 'string' && targets.has(splitAddress(s.at).target)).slice(0, max)
}

/**
 * The block a chip sits beside: the block of its `at`; for a field change that
 * names blocks (an `in` placing `n7c1` in a project), the first block it adds;
 * otherwise none (the chip sits at the top, beside the title).
 */
export function placementBlock(s: Act): string | null {
  const at = splitAddress(String(s.at ?? ''))
  if (at.block) return at.block
  const act = (s.act ?? {}) as Record<string, unknown>
  const ids = (v: unknown): string[] => {
    if (typeof v === 'string') return /^[a-z0-9]{4}$/.test(v) ? [v] : []
    if (Array.isArray(v)) return v.flatMap(ids)
    if (v && typeof v === 'object') return Object.values(v).flatMap(ids)
    return []
  }
  const before = new Set(ids(act.before))
  return ids(act.after).find((id) => !before.has(id)) ?? null
}

/**
 * Where a chip sits and what it points at in the drawn instance: the block of
 * `placementBlock`, else the block around the range its `at` names (in code
 * points: within a block, or within the body of `content`, the page file).
 * Null when neither is drawn: the chip then sits beside the title.
 */
export function placementOf(s: Act, root: Element, content?: string): { block: HTMLElement | null; range: Range | null } {
  const ref = Object.keys(keptWords(s))[0]
  const at = ref ? lineAddress(s, ref, content) : String(s.at ?? '')
  const found = splitAddress(at).range ? locate(root, at, content) : { block: null, range: null }
  return { block: findBlock(root, placementBlock(s)) ?? found.block, range: found.range }
}

/** The words of the lines a placement names by range (`:1-35`), kept when it was made. */
const keptWords = (s: Act): Record<string, string> => (s.act as { words?: Record<string, string> } | undefined)?.words ?? {}

/**
 * The address of a line a placement names by range, as the page is now: the
 * range while its words are there, else where those words are now. '' when they
 * are gone or in more than one place, where accepting is refused as well.
 */
function lineAddress(s: Act, ref: string, content?: string): string {
  const target = splitAddress(String(s.at ?? '')).target
  const range = splitAddress(`${target}${ref}`).range
  const line = (keptWords(s)[ref] ?? '').split('\n')[0]!
  if (!range || !line || content === undefined) return ''
  const body = splitFrontmatter(content).body
  if (body.slice(toUtf16(body, range[0]), toUtf16(body, range[1])).includes(line)) return `${target}${ref}`
  const at = body.indexOf(line)
  if (at < 0 || body.indexOf(line, at + 1) >= 0) return ''
  return `${target}:${toCodePoints(body, at)}-${toCodePoints(body, at + line.length)}`
}

/** The field that says where a page belongs (`about` before 1.0.0). */
const isPlace = (field: string | null | undefined): boolean => field === 'in' || field === 'about'

function show(value: unknown, quote?: (id: string) => string | null): string | null {
  if (value === undefined || value === null || value === '') return null
  if (typeof value === 'string') return quote?.(value) ?? value
  if (Array.isArray(value)) return value.map((v) => show(v, quote) ?? '').join(', ')
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${k}: ${show(v, quote) ?? '—'}`)
      .join('; ')
  }
  return String(value)
}

/** An `in` as a map: a list names whole pages. */
function placesOf(value: unknown): Record<string, 'all' | string[]> {
  if (typeof value === 'string') return { [value]: 'all' }
  if (Array.isArray(value)) return Object.fromEntries(value.map((context) => [String(context), 'all' as const]))
  if (!value || typeof value !== 'object') return {}
  return Object.fromEntries(Object.entries(value).map(([context, v]) => [context, Array.isArray(v) ? v.map(String) : v === 'all' || v === true ? 'all' : [String(v)]]))
}

/** What `value` places that `than` does not: a line that stays where it is is not part of the change. `gone` when `value` is the old `in`. */
function placedOnlyIn(value: unknown, than: unknown, gone: boolean): Record<string, 'the whole page' | string[]> | null {
  const other = placesOf(than)
  const out: Record<string, 'the whole page' | string[]> = {}
  for (const [context, blocks] of Object.entries(placesOf(value))) {
    const there = other[context]
    if (there === 'all' && (gone || blocks === 'all')) continue // a line of a page now placed whole does not leave
    if (blocks === 'all') out[context] = 'the whole page'
    else {
      const rest = blocks.filter((id) => !there?.includes(id))
      if (rest.length) out[context] = rest
    }
  }
  return Object.keys(out).length ? out : null
}

/** What a suggestion proposes, in words for the chip's card. `quote` gives the words of a block that `in` names. */
export function describeSuggestion(s: Act, quote?: (id: string) => string | null): { op: string; before: string | null; after: string | null; why: string | null } {
  const act = (s.act ?? {}) as Record<string, unknown>
  const at = splitAddress(String(act.at ?? s.at ?? ''))
  const op = String(act.op ?? 'change')
  return {
    op: isPlace(at.field) ? 'belongs in' : at.field ? `${op} · ${at.field}` : at.block ? `${op} · ^${at.block}` : op,
    before: isPlace(at.field) ? show(placedOnlyIn(act.before, act.after, true), quote) : show(act.before),
    after: isPlace(at.field) ? show(placedOnlyIn(act.after, act.before, false), quote) : show(act.after),
    why: typeof s.why === 'string' ? s.why : null,
  }
}

export type ChipLayerOptions = {
  /** The margin column the chips are drawn in. */
  margin: HTMLElement
  /** Where the renderer draws, to find blocks by `data-block-id`. */
  content: HTMLElement
  onAccept(s: Act): Promise<void>
  onReject(s: Act): Promise<void>
  /** The file shown (a page's whole markdown), for suggestions whose `at` is a range in its body. */
  source?(): string | undefined
  /** The name of the highlight that marks an open chip's range (default `jah-chip`). */
  highlight?: string
}

const GAP = 6

export class ChipLayer {
  private readonly opts: ChipLayerOptions
  private chips = new Map<string, { s: Act; el: HTMLElement }>()
  private observer: MutationObserver | null = null
  private resize: ResizeObserver | null = null
  private pending = false
  private marked: string | null = null

  constructor(opts: ChipLayerOptions) {
    this.opts = opts
    if (typeof MutationObserver !== 'undefined') {
      this.observer = new MutationObserver(() => this.schedule())
      this.observer.observe(opts.content, { childList: true, subtree: true, characterData: true })
    }
    if (typeof ResizeObserver !== 'undefined') {
      this.resize = new ResizeObserver(() => this.schedule())
      this.resize.observe(opts.content)
    }
  }

  /** The chips to show (already limited by `chipsFor`). */
  set(suggestions: Act[]): void {
    const keep = new Set(suggestions.slice(0, MAX_CHIPS).map((s) => s.id))
    for (const [id, chip] of this.chips) {
      if (!keep.has(id)) {
        chip.el.remove()
        this.chips.delete(id)
        if (this.marked === id) this.mark(null)
      }
    }
    for (const s of suggestions.slice(0, MAX_CHIPS)) {
      if (!this.chips.has(s.id)) {
        const el = this.draw(s)
        this.opts.margin.append(el)
        this.chips.set(s.id, { s, el })
      }
    }
    this.layout()
  }

  get count(): number {
    return this.chips.size
  }

  /** Put each chip beside its block, pushing down any that would overlap. */
  layout(): void {
    const marginTop = this.opts.margin.getBoundingClientRect().top
    // A chip with no block sits beside the title (or the first thing drawn).
    const head = this.opts.content.querySelector<HTMLElement>('.writer-title, h1, h2, h3, p')
    const source = this.opts.source?.()
    const wanted = [...this.chips.values()].map(({ s, el }) => {
      const target = placementOf(s, this.opts.content, source).block ?? head
      const top = target ? target.getBoundingClientRect().top - marginTop : 0
      return { el, top: Math.max(0, top) }
    })
    wanted.sort((a, b) => a.top - b.top)
    let floor = 0
    for (const w of wanted) {
      const top = Math.max(w.top, floor)
      w.el.style.top = `${top}px`
      floor = top + (w.el.offsetHeight || 22) + GAP
    }
  }

  destroy(): void {
    this.observer?.disconnect()
    this.resize?.disconnect()
    for (const { el } of this.chips.values()) el.remove()
    this.chips.clear()
    this.mark(null)
  }

  /** Mark what an open chip is about: the range it names, else its block. Or clear the mark. */
  private mark(s: Act | null): void {
    const name = this.opts.highlight ?? 'jah-chip'
    this.marked = s?.id ?? null
    const at = s ? placementOf(s, this.opts.content, this.opts.source?.()) : null
    markRange(name, at?.range ?? (at?.block ? blockRange(at.block, 0, Number.MAX_SAFE_INTEGER) : null))
  }

  /** The words of a block that `in` names: "Pack the bag" says more than `n7c1`. */
  private quote(s: Act, id: string): string | null {
    // As drawn when the block is on the page; else the words a placement kept, as its file has them.
    const kept = keptWords(s)[id]
    const source = this.opts.source?.()
    const at = kept ? lineAddress(s, id, source) : ''
    const block = kept ? (at ? locate(this.opts.content, at, source).block : null) : findBlock(this.opts.content, id)
    const words = (block ? blockRange(block, 0, Number.MAX_SAFE_INTEGER)?.toString().trim() : '') || kept?.trim()
    if (!words) return null
    return `“${words.length > 80 ? `${words.slice(0, 80).trimEnd()}…` : words}”`
  }

  private schedule(): void {
    if (this.pending) return
    this.pending = true
    setTimeout(() => {
      this.pending = false
      this.layout()
    }, 30)
  }

  private draw(s: Act): HTMLElement {
    const d = describeSuggestion(s)
    const el = document.createElement('div')
    el.className = 'chip jah-chrome'
    el.dataset.ref = s.id

    const label = document.createElement('button')
    label.type = 'button'
    label.className = 'chip-label'
    label.setAttribute('aria-expanded', 'false')
    label.title = `${d.op}${d.why ? ` — ${d.why}` : ''}`
    const icon = document.createElement('span')
    icon.className = 'chip-icon'
    icon.textContent = '✦'
    icon.setAttribute('aria-hidden', 'true')
    const text = document.createElement('span')
    text.className = 'chip-text'
    text.textContent = d.why ?? d.op
    label.append(icon, text)

    const card = document.createElement('div')
    card.className = 'chip-card'
    card.hidden = true
    const op = document.createElement('div')
    op.className = 'chip-op'
    op.textContent = d.op
    card.append(op)
    if (d.before) {
      const before = document.createElement('del')
      before.className = 'chip-before'
      before.textContent = d.before
      card.append(before)
    }
    if (d.after) {
      const after = document.createElement('ins')
      after.className = 'chip-after'
      after.textContent = d.after
      card.append(after)
    }
    const meta = document.createElement('div')
    meta.className = 'chip-meta'
    meta.textContent = [s.actor === 'jah' ? 'jah' : s.actor, s.via, s.session].filter(Boolean).join(' · ')
    const error = document.createElement('div')
    error.className = 'chip-error'
    error.hidden = true
    const actions = document.createElement('div')
    actions.className = 'chip-actions'
    const accept = document.createElement('button')
    accept.type = 'button'
    accept.className = 'btn btn-main'
    accept.dataset.act = 'accept'
    accept.textContent = 'accept'
    const reject = document.createElement('button')
    reject.type = 'button'
    reject.className = 'btn btn-sub'
    reject.dataset.act = 'reject'
    reject.textContent = 'reject'
    actions.append(accept, reject)
    card.append(meta, actions, error)

    label.addEventListener('click', () => {
      card.hidden = !card.hidden
      if (!card.hidden) {
        // Said when it opens: the page may have been drawn, or changed, since the chip was.
        const now = describeSuggestion(s, (id) => this.quote(s, id))
        for (const [cls, words] of [['.chip-before', now.before], ['.chip-after', now.after]] as const) {
          const line = card.querySelector(cls)
          if (line) line.textContent = words
        }
      }
      el.classList.toggle('is-open', !card.hidden)
      label.setAttribute('aria-expanded', String(!card.hidden))
      if (!card.hidden) this.mark(s)
      else if (this.marked === s.id) this.mark(null)
      this.layout()
    })
    const answer = async (fn: (s: Act) => Promise<void>) => {
      accept.disabled = reject.disabled = true
      error.hidden = true
      try {
        await fn(s)
      } catch (e) {
        error.textContent = e instanceof Error ? e.message : String(e)
        error.hidden = false
        accept.disabled = reject.disabled = false
      }
    }
    accept.addEventListener('click', () => void answer(this.opts.onAccept))
    reject.addEventListener('click', () => void answer(this.opts.onReject))

    el.append(label, card)
    return el
  }
}
