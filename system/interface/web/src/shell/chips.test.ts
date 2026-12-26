// @vitest-environment happy-dom
// The chip limit: at most three per view, the view's own only, and the next
// one shows when one is answered. Placement and accept/reject wiring.

import { describe, expect, it, vi } from 'vitest'
import type { Act } from '../renderers/types'
import { ChipLayer, MAX_CHIPS, chipsFor, describeSuggestion, placementBlock, placementOf } from './chips'
import { EMOJI_PAGE, EMOJI_PAGE_EDITED, PY, emojiDom, fakeHighlights } from './emoji-page'

let n = 0
function suggest(at: string, act: Record<string, unknown> = { op: 'edit', at, before: 'a', after: 'b' }, why = 'because'): Act {
  n += 1
  return { id: `2026-12-22.${100 + n}`, t: '2026-12-22T10:00:00-03:00', actor: 'jah', via: 'claude-code', op: 'suggest', at, act, why }
}

const view = { id: 'page.issue-0-thoughts', address: 'page.issue-0-thoughts' }

describe('chipsFor', () => {
  it('keeps at most three, in record order', () => {
    const all = [1, 2, 3, 4, 5].map((i) => suggest(`page.issue-0-thoughts#^k3f${i}`))
    const chips = chipsFor(all, view)
    expect(MAX_CHIPS).toBe(3)
    expect(chips).toHaveLength(3)
    expect(chips.map((c) => c.id)).toEqual(all.slice(0, 3).map((c) => c.id))
  })

  it("keeps only the view's own suggestions: block, field and instance addresses", () => {
    const mine = [suggest('page.issue-0-thoughts#^k3f9'), suggest('page.issue-0-thoughts#about'), suggest('page.issue-0-thoughts')]
    const others = [suggest('page.now-2026-12-22#about'), suggest('page.issue-0-thoughts-2#^k3f9')]
    expect(chipsFor([...others, ...mine], view).map((c) => c.id)).toEqual(mine.map((c) => c.id))
  })

  it('answering one lets the fourth show', () => {
    const all = [1, 2, 3, 4].map((i) => suggest(`page.issue-0-thoughts#^k3f${i}`))
    expect(chipsFor(all, view).map((c) => c.id)).not.toContain(all[3].id)
    expect(chipsFor(all.slice(1), view).map((c) => c.id)).toContain(all[3].id)
  })

  it('matches a view opened at a block address', () => {
    const s = suggest('page.issue-0-thoughts#^k3f9')
    expect(chipsFor([s], { id: null, address: 'page.issue-0-thoughts#^k3f9:2-12' })).toHaveLength(1)
  })
})

describe('placement and words', () => {
  it('sits beside the block of its address', () => {
    expect(placementBlock(suggest('page.issue-0-thoughts#^k3f9'))).toBe('k3f9')
  })

  it('a placement sits beside the block it places', () => {
    const s = suggest('page.now-2026-12-22#in', { op: 'edit', at: 'page.now-2026-12-22#in', before: null, after: { 'project.demo': ['n7c1'] } })
    expect(placementBlock(s)).toBe('n7c1')
    expect(describeSuggestion(s)).toMatchObject({ op: 'belongs in', before: null, after: 'project.demo: n7c1' })
  })

  it('a placement says only what changes', () => {
    const said = (before: unknown, after: unknown) => {
      const { before: b, after: a } = describeSuggestion(suggest('page.a#in', { op: 'edit', at: 'page.a#in', before, after }))
      return [b, a]
    }
    expect(said({ 'project.x': ['k3f9'] }, { 'project.x': ['k3f9', 'n7c1'] })).toEqual([null, 'project.x: n7c1'])
    expect(said({ 'project.x': ['k3f9'] }, { 'project.y': ['k3f9'] })).toEqual(['project.x: k3f9', 'project.y: k3f9'])
    expect(said(['project.x'], ['project.x', 'project.y'])).toEqual([null, 'project.y: the whole page'])
    expect(said({ 'project.x': ['k3f9'] }, { 'project.x': 'all' })).toEqual([null, 'project.x: the whole page'])
    expect(said(['project.x'], { 'project.x': ['k3f9'] })).toEqual(['project.x: the whole page', 'project.x: k3f9'])
    expect(said(['project.x'], null)).toEqual(['project.x: the whole page', null])
  })

  it('a title change sits at the top', () => {
    expect(placementBlock(suggest('page.issue-0-thoughts#title', { op: 'edit', at: 'page.issue-0-thoughts#title', before: 'A', after: 'B' }))).toBeNull()
  })
})

describe('ChipLayer', () => {
  function layer() {
    const content = document.createElement('div')
    content.innerHTML = '<p>one</p><ul><li data-block-id="k3f9"><p>two</p></li></ul>'
    const margin = document.createElement('aside')
    document.body.append(content, margin)
    const onAccept = vi.fn(async () => {})
    const onReject = vi.fn(async () => {})
    const chips = new ChipLayer({ margin, content, onAccept, onReject })
    return { content, margin, chips, onAccept, onReject }
  }

  it('draws no more than three chips, even when given more', () => {
    const { margin, chips } = layer()
    chips.set([1, 2, 3, 4, 5].map((i) => suggest(`page.issue-0-thoughts#^k3f${i}`)))
    expect(margin.querySelectorAll('.chip')).toHaveLength(3)
    expect(chips.count).toBe(3)
    chips.destroy()
  })

  it('opens a card on click, and accept and reject call back with the suggestion', async () => {
    const { margin, chips, onAccept, onReject } = layer()
    const a = suggest('page.issue-0-thoughts#^k3f9', { op: 'edit', at: 'page.issue-0-thoughts#^k3f9', before: 'old words', after: 'new words' }, 'Sharper.')
    const b = suggest('page.issue-0-thoughts#title')
    chips.set([a, b])
    const chip = margin.querySelector<HTMLElement>(`.chip[data-ref="${a.id}"]`)!
    expect(chip.querySelector('.chip-text')!.textContent).toBe('Sharper.')
    expect(chip.querySelector<HTMLElement>('.chip-card')!.hidden).toBe(true)
    chip.querySelector<HTMLButtonElement>('.chip-label')!.click()
    expect(chip.querySelector<HTMLElement>('.chip-card')!.hidden).toBe(false)
    expect(chip.querySelector('.chip-before')!.textContent).toBe('old words')
    expect(chip.querySelector('.chip-after')!.textContent).toBe('new words')
    chip.querySelector<HTMLButtonElement>('[data-act="accept"]')!.click()
    await Promise.resolve()
    expect(onAccept).toHaveBeenCalledWith(a)
    margin.querySelector<HTMLButtonElement>(`.chip[data-ref="${b.id}"] [data-act="reject"]`)!.click()
    await Promise.resolve()
    expect(onReject).toHaveBeenCalledWith(b)
    chips.set([b])
    expect(margin.querySelectorAll('.chip')).toHaveLength(1)
    chips.destroy()
  })

  it('shows the error when answering fails, and lets it be tried again', async () => {
    const { margin, chips, onAccept } = layer()
    onAccept.mockRejectedValueOnce(new Error('409: not an open suggestion'))
    chips.set([suggest('page.issue-0-thoughts#^k3f9')])
    const accept = margin.querySelector<HTMLButtonElement>('[data-act="accept"]')!
    accept.click()
    await new Promise((r) => setTimeout(r, 0))
    expect(margin.querySelector<HTMLElement>('.chip-error')!.hidden).toBe(false)
    expect(accept.disabled).toBe(false)
    chips.destroy()
  })
})

describe('an open chip', () => {
  it('marks its block, and says the words a placement is about', () => {
    const fake = fakeHighlights()
    try {
      const root = emojiDom()
      const margin = document.createElement('aside')
      document.body.append(margin)
      const layer = new ChipLayer({ margin, content: root, onAccept: async () => {}, onReject: async () => {}, source: () => EMOJI_PAGE, highlight: 'jah-chip-main' })
      layer.set([suggest('page.emoji#in', { op: 'edit', at: 'page.emoji#in', before: null, after: { 'project.demo': ['k3f9'] } })])
      const words = root.querySelector('[data-block-id="k3f9"]')!.textContent!.trim()
      margin.querySelector<HTMLButtonElement>('.chip-label')!.click()
      expect(margin.querySelector('.chip-after')?.textContent).toBe(`project.demo: “${words}”`)
      expect(fake.marks.get('jah-chip-main')!.map((r) => r.toString().trim())).toEqual([words])
      layer.destroy()
      expect(fake.marks.has('jah-chip-main')).toBe(false)
    } finally {
      fake.restore()
    }
  })
})

describe('placement by range (code points)', () => {
  it('a placed line is found by its words when the page changed, and never taken for another', () => {
    const root = emojiDom()
    const place = (span: string, words: string) =>
      suggest('page.emoji#in', { op: 'edit', at: 'page.emoji#in', before: null, after: { 'project.demo': [span] }, words: { [span]: words } })
    // The range is another line's now: the words say which one is meant.
    expect(placementOf(place(':0-9', 'Who 💡 the call is for'), root, EMOJI_PAGE).block!.tagName).toBe('H1')
    // Gone from the page: beside the title, with the words that were kept.
    const gone = place(':33-56', 'A line that is gone')
    expect(placementOf(gone, root, EMOJI_PAGE).block).toBeNull()
    const margin = document.createElement('aside')
    const layer = new ChipLayer({ margin, content: root, onAccept: async () => {}, onReject: async () => {}, source: () => EMOJI_PAGE })
    layer.set([gone])
    margin.querySelector<HTMLButtonElement>('.chip-label')!.click()
    expect(margin.querySelector('.chip-after')?.textContent).toBe('project.demo: “A line that is gone”')
    layer.destroy()
  })

  it('a placement of a line with no id sits beside that line, marks it and says its words', () => {
    const fake = fakeHighlights()
    try {
      const root = emojiDom()
      const margin = document.createElement('aside')
      document.body.append(margin)
      const span = PY.headingAt.split(':')[1]
      const s = suggest('page.emoji#in', { op: 'edit', at: 'page.emoji#in', before: null, after: { 'project.demo': [`:${span}`] }, words: { [`:${span}`]: 'Who 💡 the call is for' } })
      expect(placementOf(s, root, EMOJI_PAGE).block!.tagName).toBe('H1')
      const layer = new ChipLayer({ margin, content: root, onAccept: async () => {}, onReject: async () => {}, source: () => EMOJI_PAGE, highlight: 'jah-chip-main' })
      layer.set([s])
      margin.querySelector<HTMLButtonElement>('.chip-label')!.click()
      expect(margin.querySelector('.chip-after')?.textContent).toBe('project.demo: “Who 💡 the call is for”')
      expect(fake.marks.get('jah-chip-main')).toHaveLength(1)
      layer.destroy()
    } finally {
      fake.restore()
    }
  })

  it("a suggestion at a block's span sits beside that block, not at the top", () => {
    const root = emojiDom()
    const heading = suggest(PY.headingAt, { op: 'edit', at: PY.headingAt, before: 'Who 💡 the call is for', after: 'Who the call is for' })
    expect(placementBlock(heading)).toBeNull()
    expect(placementOf(heading, root, EMOJI_PAGE).block!.tagName).toBe('H1')
    const edited = emojiDom('data-block-id', 'the call, again')
    expect(placementOf(suggest(PY.lastEditAt), edited, EMOJI_PAGE_EDITED).block!.textContent).toBe('the call, again')
  })

  it('a range inside a block points at its words; the reader\'s data-block counts', () => {
    const root = emojiDom('data-block')
    const found = placementOf(suggest('page.emoji#^k3f9:4-14'), root, EMOJI_PAGE)
    expect(found.block!.getAttribute('data-block')).toBe('k3f9')
    expect(found.range!.toString()).toBe('trajectory')
  })

  it('opening a chip marks its range; closing clears it', () => {
    const fake = fakeHighlights()
    try {
      const root = emojiDom()
      const margin = document.createElement('aside')
      document.body.append(margin)
      const layer = new ChipLayer({ margin, content: root, onAccept: async () => {}, onReject: async () => {}, source: () => EMOJI_PAGE, highlight: 'jah-chip-main' })
      layer.set([suggest(`page.emoji:${PY.bodyCallLast.join('-')}`)])
      const label = margin.querySelector<HTMLButtonElement>('.chip-label')!
      label.click()
      expect(fake.marks.get('jah-chip-main')!.map((r) => r.toString())).toEqual(['call'])
      label.click()
      expect(fake.marks.has('jah-chip-main')).toBe(false)
      layer.destroy()
    } finally {
      fake.restore()
    }
  })
})
