// Text that looks like markdown must stay text: whatever the writer holds, the
// file reads back as the same words and the same formatting.

import { describe, expect, it } from 'vitest'
import { parsePage, serializePage } from './index'
import { stripSources } from './fixtures'
import type { Mark, PageDoc, PageNode } from './types'

// A small seeded generator, so a failure can be replayed.
function rng(seed: number) {
  let s = seed >>> 0
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0
    return s / 2 ** 32
  }
}

const PIECES = [
  'a', 'b', 'word', ' ', ' ', '*', '**', '_', '__', '`', '``', '[', ']', '[[', '(', ')', '\\', '~', '~~', '<', '>', '&',
  '&amp;', '&#35;', '#', '# ', '- ', '+ ', '1. ', '2) ', '!', '![', '^', ' ^k3f9', '=', '===', '---', ':', '://',
  'https://x.co', 'https\\://y.co', '|', '"', "'", '\t', 'é', '💡', '[!callout]', '[ ] ', '[x] ', '```', '~~~', '1.',
]

function randomText(r: () => number, max = 8): string {
  let t = ''
  const n = 1 + Math.floor(r() * max)
  for (let i = 0; i < n; i++) t += PIECES[Math.floor(r() * PIECES.length)]
  return t
}

/** What markdown can hold of a line: no spaces at its ends. */
const trimLine = (t: string) => t.replace(/^[ \t]+|[ \t]+$/g, '')

function page(content: PageNode[]): string {
  return serializePage({}, { type: 'doc', content } as PageDoc)
}

function textBlocks(doc: PageDoc): string[] {
  const out: string[] = []
  const walk = (n: PageNode) => {
    if (n.type === 'paragraph' || n.type === 'heading') {
      out.push((n.content ?? []).map((c) => (c.type === 'hardBreak' ? '\n' : (c.text ?? ''))).join(''))
    }
    n.content?.forEach(walk)
  }
  doc.content.forEach(walk)
  return out
}

describe('plain text stays text', () => {
  const r = rng(20261223)
  for (let i = 0; i < 400; i++) {
    const text = trimLine(randomText(r))
    if (!text) continue
    for (const where of ['paragraph', 'heading', 'item', 'callout', 'checklist'] as const) {
      it(`${where}: ${JSON.stringify(text)}`, () => {
        const para: PageNode = { type: 'paragraph', content: [{ type: 'text', text }] }
        let block: PageNode
        if (where === 'paragraph') block = para
        else if (where === 'heading') block = { type: 'heading', attrs: { level: 2 }, content: para.content }
        else if (where === 'callout') block = { type: 'callout', attrs: { icon: '💡' }, content: [para] }
        else block = { type: 'bulletList', content: [{ type: 'listItem', attrs: { checked: where === 'checklist' ? false : null }, content: [para] }] }
        const md = page([block])
        const back = parsePage(md).doc
        expect(stripSources(back).content.map((n) => n.type)).toEqual([block.type])
        expect(textBlocks(back)).toEqual([text])
        // No formatting appeared out of nowhere.
        const marked = JSON.stringify(back).match(/"marks"/g)
        expect(marked, md).toBeNull()
      })
    }
  }
})

describe('lines broken by hand stay broken', () => {
  const r = rng(7)
  for (let i = 0; i < 100; i++) {
    const lines = [trimLine(randomText(r, 4)), trimLine(randomText(r, 4)), trimLine(randomText(r, 4))].filter(Boolean)
    if (lines.length < 2) continue
    it(JSON.stringify(lines), () => {
      const content: PageNode[] = []
      lines.forEach((l, k) => {
        if (k) content.push({ type: 'hardBreak' })
        content.push({ type: 'text', text: l })
      })
      const md = page([{ type: 'paragraph', content }])
      expect(textBlocks(parsePage(md).doc), md).toEqual([lines.join('\n')])
    })
  }
})

describe('formatting on words survives', () => {
  const r = rng(99)
  const WORDS = ['alpha', 'beta', 'gamma', 'delta', 'x_y', '2*3', 'a[b]', 'e~f']
  const MARKS: Mark[][] = [[], [{ type: 'bold' }], [{ type: 'italic' }], [{ type: 'bold' }, { type: 'italic' }], [{ type: 'strike' }], [{ type: 'code' }], [{ type: 'link', attrs: { href: 'jah:context.ausna', title: null } }], [{ type: 'link', attrs: { href: 'https://example.com/a_b', title: null } }, { type: 'bold' }]]
  for (let i = 0; i < 200; i++) {
    const n = 2 + Math.floor(r() * 4)
    const content: PageNode[] = []
    for (let k = 0; k < n; k++) {
      if (k) content.push({ type: 'text', text: ' ' })
      const marks = MARKS[Math.floor(r() * MARKS.length)]
      content.push({ type: 'text', text: WORDS[Math.floor(r() * WORDS.length)], ...(marks.length ? { marks } : {}) })
    }
    it(JSON.stringify(content.map((c) => [c.text, (c.marks ?? []).map((m) => m.type).join('+')])), () => {
      const md = page([{ type: 'paragraph', content }])
      const back = parsePage(md).doc.content[0].content ?? []
      // Compare letter by letter: the same characters with the same marks (spaces may move out of a mark).
      const flat = (nodes: PageNode[]) =>
        nodes.flatMap((c) => [...(c.text ?? '')].map((ch) => (ch === ' ' ? ' ' : `${ch}:${(c.marks ?? []).map((m) => m.type + (m.attrs?.href ?? '')).sort().join('+')}`)))
      expect(flat(back), md).toEqual(flat(content))
    })
  }
})

describe('cases found on real files', () => {
  const linkText = (url: string) => ({ type: 'text', text: url, marks: [{ type: 'link', attrs: { href: url, title: null } }] })

  it('a bare URL before a line break keeps its own end', () => {
    const md = page([{ type: 'paragraph', content: [linkText('https://example.com/a'), { type: 'hardBreak' }, { type: 'text', text: 'next' }] }])
    const back = parsePage(md).doc.content[0].content!
    expect(back[0].marks![0].attrs!.href, md).toBe('https://example.com/a')
  })

  it('a bare URL before escaped text keeps its own end', () => {
    const md = page([{ type: 'paragraph', content: [linkText('https://example.com/answer/'), { type: 'text', text: '<id>)' }] }])
    const back = parsePage(md).doc.content[0].content!
    expect(back[0].marks![0].attrs!.href, md).toBe('https://example.com/answer/')
    expect(back[1].text).toBe('<id>)')
  })

  it('nested emphasis gives each mark once', () => {
    const { doc } = parsePage('*a declining *field* here*\n')
    for (const n of doc.content[0].content!) expect(n.marks?.map((m) => m.type)).toEqual(['italic'])
  })
})
