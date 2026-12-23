// @vitest-environment happy-dom
// A selection as an address: in one block with an id, offsets in its text;
// otherwise offsets in the page body, found by the selected text.

import { afterEach, describe, expect, it } from 'vitest'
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
