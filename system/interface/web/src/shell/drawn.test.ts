// @vitest-environment happy-dom
// What a block draws, against the cases the engines are tested on too
// (`system/tests/fixtures/drawn.json`, `pages/test_drawn.py`): a range in a
// block means the same words on both sides (`interface.md` §2).

import { readFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { md } from '../markdown/md'
import { blockRange, cpOffset, lineOf } from './ranges'
import { selectionAddress } from './selection'

const cases = JSON.parse(readFileSync('../../tests/fixtures/drawn.json', 'utf8')) as [string, string][]

afterEach(() => {
  document.getSelection()?.removeAllRanges()
  document.body.replaceChildren()
})

function drawn(html: string): HTMLElement {
  const root = document.createElement('div')
  root.innerHTML = html
  document.body.append(root)
  return root
}

function select(range: Range): Selection {
  const sel = document.getSelection()!
  sel.removeAllRanges()
  sel.addRange(range)
  return sel
}

describe('a block as drawn, as the engines count it', () => {
  it('every shared case, as markdown-it draws it', () => {
    expect(cases.length).toBeGreaterThan(50)
    for (const [source, text] of cases) {
      const p = drawn(`<p data-block="k3f9">${md.renderInline(source)}</p>`).querySelector('p')!
      expect(cpOffset(p, p, p.childNodes.length), source).toBe([...text].length)
    }
  })

  it('a range after marks and a line break, both ways', () => {
    for (const html of [
      '<p data-block-id="k3f9">a <strong>b</strong> 💡<br>second line<br class="ProseMirror-trailingBreak"></p>', // the writer
      '<p data-block="k3f9">a <strong>b</strong> 💡<br>\nsecond line</p>', // the reader
    ]) {
      const p = drawn(html).querySelector('p')!
      const range = blockRange(p, 6, 12)!
      expect(range.toString().trim()).toBe('second')
      expect(selectionAddress(p.parentElement!, select(range), { target: 'page.x' })).toBe('page.x#^k3f9:6-12')
      document.body.replaceChildren()
    }
  })

  it("a callout's lines are not its own text, nor a quote's second paragraph", () => {
    const root = drawn(
      '<div class="callout" data-block="k3f9"><span class="callout-icon">💡</span><div class="callout-body"><p>inside</p></div></div>' +
        '<blockquote><p>first</p><p data-block="q1q1">second</p></blockquote><blockquote><p data-block="q2q2">alone</p></blockquote>',
    )
    const content = '---\nid: page.x\n---\n> [!callout] 💡 ^k3f9\n> inside\n\n> first\n>\n> second ^q1q1\n\n> alone ^q2q2\n'
    const body = content.split('---\n')[2]
    const inBody = (word: string) => {
      const start = [...body.slice(0, body.indexOf(word))].length
      return `page.x:${start}-${start + word.length}`
    }
    const at = (word: string) => {
      const p = [...root.querySelectorAll('p')].find((el) => el.textContent === word)!
      const range = document.createRange()
      range.selectNodeContents(p)
      return selectionAddress(root, select(range), { target: 'page.x', content })
    }
    expect(lineOf(root.querySelector('.callout')!)).toBeNull()
    expect(at('inside')).toBe(inBody('inside'))
    expect(at('first')).toBe(inBody('first'))
    expect(at('second')).toBe(inBody('second'))
    expect(at('alone')).toBe('page.x#^q2q2:0-5')
  })
})
