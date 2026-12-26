// @vitest-environment happy-dom
// Ranges from an address to the DOM (chips, scrolling), in code points, and
// back again through the selection. Expected values are Python's `pages.lib`
// (`emoji-page.ts`).

import { afterEach, describe, expect, it } from 'vitest'
import { EMOJI_PAGE, EMOJI_PAGE_EDITED, PY, emojiDom, fakeHighlights, selectText } from './emoji-page'
import { blockRange, findBlock, locate, markRange } from './ranges'
import { selectionAddress } from './selection'

afterEach(() => {
  document.getSelection()?.removeAllRanges()
  document.body.replaceChildren()
})

describe('locate: an address in a drawn page', () => {
  it('a range in a block, after an emoji', () => {
    const root = emojiDom()
    const li = findBlock(root, 'k3f9')!
    expect(blockRange(li, 4, 14)!.toString()).toBe('trajectory')
    const found = locate(root, `page.emoji#^k3f9:${PY.k3f9Trajectory.join('-')}`, EMOJI_PAGE)
    expect(found.block).toBe(li)
    expect(found.range!.toString()).toBe('trajectory')
  })

  it('finds the block in the reader too (data-block)', () => {
    const root = emojiDom('data-block')
    expect(locate(root, 'page.emoji#^k3f9:4-14', EMOJI_PAGE).range!.toString()).toBe('trajectory')
  })

  it('a range in the body, after emojis, the occurrence it names', () => {
    const root = emojiDom()
    expect(locate(root, `page.emoji:${PY.bodyAhead.join('-')}`, EMOJI_PAGE).range!.toString()).toBe('ahead')
    const heading = locate(root, `page.emoji:${PY.bodyCallHeading.join('-')}`, EMOJI_PAGE)
    expect(heading.range!.toString()).toBe('call')
    expect(heading.block!.tagName).toBe('H1')
    const last = locate(root, `page.emoji:${PY.bodyCallLast.join('-')}`, EMOJI_PAGE)
    expect(last.range!.toString()).toBe('call')
    expect(last.block!.textContent).toBe('the call again')
  })

  it("a block's whole span, as diff_blocks writes it for a block with no id", () => {
    const root = emojiDom()
    const heading = locate(root, PY.headingAt, EMOJI_PAGE)
    expect(heading.block!.tagName).toBe('H1')
    expect(heading.range!.toString()).toBe('Who 💡 the call is for')
    const edited = emojiDom('data-block-id', 'the call, again')
    const last = locate(edited, PY.lastEditAt, EMOJI_PAGE_EDITED)
    expect(last.block!.textContent).toBe('the call, again')
  })

  it('no range: the block alone; no body text given: nothing for a body range', () => {
    const root = emojiDom()
    expect(locate(root, 'page.emoji#^k3f9', EMOJI_PAGE)).toEqual({ block: findBlock(root, 'k3f9'), range: null })
    expect(locate(root, 'page.emoji:69-74')).toEqual({ block: null, range: null })
    expect(locate(root, 'page.emoji#^zzzz:1-2', EMOJI_PAGE)).toEqual({ block: null, range: null })
  })

  it('round trip: what a selection names, locate draws back', () => {
    const root = emojiDom()
    const content = EMOJI_PAGE
    for (const [needle, n] of [['trajectory', 0], ['ahead', 0], ['call', 0], ['call', 1], ['Ideas 🚀', 0], ['🚀 first', 0]] as const) {
      const sel = selectText(root, needle, n)
      const picked = sel.getRangeAt(0)
      const address = selectionAddress(root, sel, { target: 'page.emoji', content })!
      expect(address).not.toBeNull()
      const back = locate(root, address, content).range!
      expect(back.toString()).toBe(needle)
      expect(back.startContainer).toBe(picked.startContainer)
      expect(back.startOffset).toBe(picked.startOffset)
    }
  })
})

describe('markRange', () => {
  it('marks through CSS highlights and clears; without the API it does nothing', () => {
    markRange('jah-target-main', null)
    const fake = fakeHighlights()
    try {
      const root = emojiDom()
      markRange('jah-target-main', locate(root, 'page.emoji:69-74', EMOJI_PAGE).range)
      expect(fake.marks.get('jah-target-main')!.map((r) => r.toString())).toEqual(['ahead'])
      markRange('jah-target-main', null)
      expect(fake.marks.has('jah-target-main')).toBe(false)
    } finally {
      fake.restore()
    }
  })
})
