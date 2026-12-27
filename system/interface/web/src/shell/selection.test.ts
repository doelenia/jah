// @vitest-environment happy-dom
// A selection as an address: in one block with an id, offsets in its text;
// otherwise offsets in the page body, found by the selected text.

import { afterEach, describe, expect, it } from 'vitest'
import { splitFrontmatter } from '../markdown/frontmatter'
import { createFakeApi } from '../renderers/fake-api'
import { mountReader } from '../renderers/reader'
import type { InstanceView } from '../renderers/types'
import { mountWriter } from '../renderers/writer'
import { splitAddress } from '../util/address'
import { EMOJI_PAGE, PY, emojiDom, selectText, textAt } from './emoji-page'
import { locate } from './ranges'
import { selectionAddress } from './selection'

const content = '---\nid: page.issue-0-thoughts\n---\n\n# Who the call is for\n\n- Thesis\n  - a trajectory, not a description ^k3f9\n'

function page() {
  const root = document.createElement('div')
  root.innerHTML =
    '<h1 class="writer-title">Issue 0 — thoughts</h1>' +
    '<div class="writer-content"><h1>Who the call is for</h1>' +
    '<ul><li><div class="li-body"><p>Thesis</p></div><ul><li data-block-id="k3f9"><div class="li-body"><p>a <strong>trajectory</strong>, not a description</p></div></li></ul></li></ul></div>'
  document.body.append(root)
  return root
}

function select(start: Node, startOffset: number, end: Node, endOffset: number): Selection {
  const sel = document.getSelection()!
  const range = document.createRange()
  range.setStart(start, startOffset)
  range.setEnd(end, endOffset)
  sel.removeAllRanges()
  sel.addRange(range)
  return sel
}

afterEach(() => {
  document.getSelection()?.removeAllRanges()
  document.body.replaceChildren()
})

describe('selectionAddress', () => {
  it('names the block and the range in its text, across marks', () => {
    const root = page()
    const strong = root.querySelector('strong')!.firstChild!
    const sel = select(strong, 0, strong, 10)
    expect(selectionAddress(root, sel, { target: 'page.issue-0-thoughts', content })).toBe('page.issue-0-thoughts#^k3f9:2-12')
  })

  it('falls back to the body range when the block has no id', () => {
    const root = page()
    const h = root.querySelector('.writer-content h1')!.firstChild!
    const sel = select(h, 0, h, 3)
    // The body starts after the frontmatter: "\n# Who the call is for…", so "Who" is 3-6.
    expect(selectionAddress(root, sel, { target: 'page.issue-0-thoughts', content })).toBe('page.issue-0-thoughts:3-6')
  })

  it('gives nothing for a collapsed selection, the title, or one outside the pane', () => {
    const root = page()
    const p = root.querySelector('li[data-block-id] p')!.firstChild!
    expect(selectionAddress(root, select(p, 1, p, 1), { target: 'page.x', content })).toBeNull()
    const title = root.querySelector('.writer-title')!.firstChild!
    expect(selectionAddress(root, select(title, 0, title, 5), { target: 'page.x', content })).toBeNull()
    const outside = document.createElement('p')
    outside.textContent = 'elsewhere'
    document.body.append(outside)
    expect(selectionAddress(root, select(outside.firstChild!, 0, outside.firstChild!, 4), { target: 'page.x', content })).toBeNull()
  })
})

describe('selectionAddress counts code points, as pages.lib does', () => {
  const target = { target: 'page.emoji', content: EMOJI_PAGE }

  it('an emoji before a selection in a block: the same range as Python', () => {
    const root = emojiDom()
    // UTF-16 would say 5-15.
    expect(selectionAddress(root, selectText(root, 'trajectory'), target)).toBe(`page.emoji#^k3f9:${PY.k3f9Trajectory.join('-')}`)
  })

  it('the reader marks its blocks data-block: read the same way', () => {
    const root = emojiDom('data-block')
    expect(selectionAddress(root, selectText(root, 'trajectory'), target)).toBe(`page.emoji#^k3f9:${PY.k3f9Trajectory.join('-')}`)
  })

  it('emojis before a selection in the body: the same range as Python', () => {
    const root = emojiDom()
    // UTF-16 would say 73-78.
    expect(selectionAddress(root, selectText(root, 'ahead'), target)).toBe(`page.emoji:${PY.bodyAhead.join('-')}`)
  })

  it('a word that is also inside syntax, and twice on screen: the occurrence selected', () => {
    const root = emojiDom()
    // "call" first appears in the body inside `[!callout]`, which is never drawn.
    expect(selectionAddress(root, selectText(root, 'call', 0), target)).toBe(`page.emoji:${PY.bodyCallHeading.join('-')}`)
    expect(selectionAddress(root, selectText(root, 'call', 1), target)).toBe(`page.emoji:${PY.bodyCallLast.join('-')}`)
  })
})

describe('selections that no one block names, in the writer and in the reader', () => {
  const PAGE =
    '---\nid: page.x\ntitle: The title\n---\n\n' +
    '# Who 💡 the **call** is for\n\n' +
    '- a **bold *and* plain** start\n  - see [the notes](jah:page.y#^aaaa "notes") now ^k3f9\n- last item\n\n' +
    'One line\nand the *next* one,  \nthen a third.\n\n' +
    '> [!callout] 📌 ^c4c4\n> inside the call\n>\n> - [ ] a task ^t5t5\n\n' +
    '| A | B |\n|---|---|\n| the call | y |\n\n' +
    '```\ncode **as is**\n```\n'
  const body = splitFrontmatter(PAGE).body

  /** The page as one of the two draws it, in a pane's content element. */
  function draw(by: 'writer' | 'reader'): HTMLElement {
    const root = document.createElement('div')
    document.body.append(root)
    const view: InstanceView = {
      address: 'page.x', id: 'page.x', type: 'type.page', path: 'items/pages/x.md', fields: { title: 'The title' }, content: PAGE,
      interface: { id: `interface.${by}`, renderer: by, alternatives: [] }, actions: [],
    }
    ;(by === 'writer' ? mountWriter : mountReader)(root, { view, api: createFakeApi(), onChange: () => {} })
    return root
  }

  /** Select from the start of `a` to the end of `b`, as drawn (`[words, which one]`). */
  function pick(root: Element, a: [string, number?], b: [string, number?]): Selection {
    const from = textAt(root, a[0], a[1] ?? 0)
    const to = textAt(root, b[0], b[1] ?? 0)
    return select(from.node, from.offset, to.node, to.offset + b[0].length)
  }

  const CASES: [string, [string, number?], [string, number?], string][] = [
    ['bold text and what is after it, in a block with no id', ['and'], ['start'], 'and* plain** start'],
    ['a whole heading with bold in it', ['Who'], ['is for'], 'Who 💡 the **call** is for'],
    ['a line break', ['line'], ['next'], 'line\nand the *next'],
    ['a hard line break', ['one,'], ['then'], 'one,  \nthen'],
    ['two blocks', ['the ', 0], ['a '], 'the **call** is for\n\n- a'],
    ['a block with an id, and one without', ['notes'], ['last'], 'notes](jah:page.y#^aaaa "notes") now ^k3f9\n- last'],
    ['into a callout and its list', ['third'], ['task'], 'third.\n\n> [!callout] 📌 ^c4c4\n> inside the call\n>\n> - [ ] a task'],
    ['to the end of a code block', ['task'], ['as is**'], 'task ^t5t5\n\n| A | B |\n|---|---|\n| the call | y |\n\n```\ncode **as is**'],
  ]

  for (const by of ['writer', 'reader'] as const) {
    for (const [name, a, b, held] of CASES) {
      it(`${by}: ${name}`, () => {
        const root = draw(by)
        const sel = pick(root, a, b)
        const words = sel.toString().replace(/\s+/g, '')
        const address = selectionAddress(root, sel, { target: 'page.x', content: PAGE })!
        const { block, range } = splitAddress(address)
        expect(block).toBeNull()
        expect([...body].slice(...range!).join('')).toBe(held)
        // And back: the address is drawn where the selection was.
        expect(locate(root, address, PAGE).range!.toString().replace(/\s+/g, '')).toBe(words)
      })
    }

    it(`${by}: a link in a block with an id stays in the block, counted as drawn`, () => {
      const root = draw(by)
      expect(selectionAddress(root, pick(root, ['see'], ['now']), { target: 'page.x', content: PAGE })).toBe('page.x#^k3f9:0-17')
    })

    it(`${by}: from the title into the page, the page's part; the title alone, nothing`, () => {
      const root = draw(by)
      const title = root.querySelector(`.${by}-title`)!
      const call = textAt(root, 'call')
      const at = (end: Node, offset: number) => selectionAddress(root, select(title, 0, end, offset), { target: 'page.x', content: PAGE })
      const range = splitAddress(at(call.node, 4)!).range!
      expect([...body].slice(...range).join('')).toBe('Who 💡 the **call')
      expect(at(title, title.childNodes.length)).toBeNull()
    })

    it(`${by}: an edit on its way: the words are still found, the same occurrence`, () => {
      const root = draw(by)
      const sel = pick(root, ['inside'], ['call', 1])
      const newer = PAGE.replace('# Who', '# Whoever').replace('last item', 'the last item')
      const range = splitAddress(selectionAddress(root, sel, { target: 'page.x', content: newer })!).range!
      expect([...splitFrontmatter(newer).body].slice(...range).join('')).toBe('inside the call')
    })
  }
})
