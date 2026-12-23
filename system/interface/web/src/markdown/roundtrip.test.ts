// Round trips: every fixture comes back unchanged, byte for byte; the page-format
// fixtures also come back unchanged from the serializer alone (without the kept
// sources), and an edit changes only what was edited.

import { describe, expect, it } from 'vitest'
import { parsePage, serializeBlock, serializePage } from './index'
import { stripSources, fixtures, find, textOf } from './fixtures'
import type { PageDoc, PageNode } from './types'

/** Written elsewhere, in other markdown styles: only the byte-for-byte round trip holds. */
const NOT_CANONICAL = new Set(['foreign-style'])

describe('fixtures round-trip', () => {
  for (const [name, text] of Object.entries(fixtures)) {
    describe(name, () => {
      it('unchanged in, unchanged out', () => {
        const { frontmatter, doc } = parsePage(text)
        expect(serializePage(frontmatter, doc)).toBe(text)
      })

      it('comes back the same through JSON (as the editor holds it)', () => {
        const { frontmatter, doc } = parsePage(text)
        const copy = JSON.parse(JSON.stringify(doc)) as PageDoc
        expect(serializePage(frontmatter, copy)).toBe(text)
      })

      if (NOT_CANONICAL.has(name)) {
        it('keeps its meaning when rewritten in the page format', () => {
          const { frontmatter, doc } = parsePage(text)
          const rewritten = serializePage(frontmatter, stripSources(doc))
          expect(stripSources(parsePage(rewritten).doc)).toEqual(stripSources(doc))
        })
      } else {
        it('is in the page format: the serializer alone writes it back', () => {
          const { frontmatter, doc } = parsePage(text)
          expect(serializePage(frontmatter, stripSources(doc))).toBe(text)
        })
      }
    })
  }
})

describe('the README sample', () => {
  const { frontmatter, doc } = parsePage(fixtures['readme-sample'])

  it('reads the frontmatter', () => {
    expect(frontmatter).toEqual({
      id: 'page.issue-0-thoughts',
      type: 'page',
      title: 'Issue 0 — thoughts',
      created: '2026-12-21T10:02-03:00',
      about: { 'project.ausna': 'all' },
    })
  })

  it('reads the blocks', () => {
    const types = doc.content.map((n) => n.type)
    expect(types).toEqual(['heading', 'callout', 'bulletList', 'paragraph', 'paragraph'])
    const callout = doc.content[1]
    expect(callout.attrs?.icon).toBe('💡')
    expect(callout.content!.map((n) => n.type)).toEqual(['paragraph', 'bulletList'])
    expect(textOf(callout.content![0])).toBe('The call is for people who already act on a conviction.')
    const checks = callout.content![1].content!.map((i) => i.attrs?.checked)
    expect(checks).toEqual([false, true])
    const nested = doc.content[2].content![0].content![1]
    expect(nested.content![0].attrs?.blockId).toBe('k3f9')
    expect(textOf(nested.content![0])).toBe('a trajectory, not a description')
  })

  it('reads jah: links and images', () => {
    const links = find(doc, (n) => n.type === 'text' && !!n.marks?.some((m) => m.type === 'link')).map(
      (n) => n.marks!.find((m) => m.type === 'link')!.attrs!.href,
    )
    expect(links).toEqual(['jah:context.ausna', 'https://example.com/draft'])
    const image = find(doc, (n) => n.type === 'image')[0]
    expect(image.attrs).toMatchObject({ src: 'files/2026-12/9f2c1a.png', alt: 'whiteboard after the call' })
  })
})

describe('callouts', () => {
  it('hold a heading and a checklist', () => {
    const { doc } = parsePage(fixtures['callout-blocks'])
    const first = doc.content[0]
    expect(first.type).toBe('callout')
    expect(first.content!.map((n) => n.type)).toEqual(['heading', 'bulletList', 'orderedList'])
    expect(first.content![1].content!.map((i) => i.attrs?.checked)).toEqual([false, true])
    const second = doc.content[1]
    expect(second.attrs).toMatchObject({ icon: '⚠️', blockId: 'w4rn' })
    expect(second.content!.map((n) => n.type)).toEqual(['paragraph', 'paragraph'])
    expect(doc.content[2].content!.map((n) => n.type)).toEqual(['heading', 'paragraph', 'blockquote'])
    expect(doc.content[3].type).toBe('blockquote')
  })
})

describe('edits change only what was edited', () => {
  const text = fixtures['readme-sample']

  it('editing one list item rewrites only that list', () => {
    const { frontmatter, doc } = parsePage(text)
    const item = doc.content[2].content![0].content![1].content![1]
    item.content![0].content = [{ type: 'text', text: 'invites everyone to tell their own story' }]
    const out = serializePage(frontmatter, doc)
    expect(out).toBe(text.replace("invites everyone's own story", 'invites everyone to tell their own story'))
  })

  it('checking a box changes one character', () => {
    const { frontmatter, doc } = parsePage(text)
    doc.content[1].content![1].content![0].attrs!.checked = true
    expect(serializePage(frontmatter, doc)).toBe(text.replace('- [ ] ask about the date', '- [x] ask about the date'))
  })

  it('changing the title in place changes only the title line', () => {
    const { frontmatter, doc } = parsePage(text)
    frontmatter.title = 'Issue 0 — who it is for'
    expect(serializePage(frontmatter, doc)).toBe(text.replace('title: Issue 0 — thoughts', 'title: Issue 0 — who it is for'))
  })

  it('adding a block id appends it to the block line', () => {
    const { frontmatter, doc } = parsePage(text)
    doc.content[0].attrs = { ...doc.content[0].attrs, blockId: 'wh0c' }
    expect(serializePage(frontmatter, doc)).toBe(text.replace('# Who the call is for', '# Who the call is for ^wh0c'))
  })

  it('moving a block moves its text', () => {
    const { frontmatter, doc } = parsePage(text)
    const [heading, callout] = doc.content
    doc.content[0] = callout
    doc.content[1] = heading
    const out = serializePage(frontmatter, doc)
    const calloutText = serializeBlock(callout)
    expect(out).toContain(`---\n\n${calloutText}\n\n# Who the call is for\n\n- Thesis`)
  })

  it('deleting a block removes it and its spacing', () => {
    const { frontmatter, doc } = parsePage(text)
    doc.content.splice(3, 1)
    const out = serializePage(frontmatter, doc)
    expect(out).toBe(text.replace(/See \[Ausna context\][^\n]*\n\n/, ''))
  })

  it('a new last paragraph ends the file with one newline', () => {
    const { frontmatter, doc } = parsePage(text)
    doc.content.push({ type: 'paragraph', content: [{ type: 'text', text: 'One more thing.' }] })
    expect(serializePage(frontmatter, doc)).toBe(`${text}\nOne more thing.\n`)
  })

  it('empty paragraphs (blank lines typed in the editor) write nothing', () => {
    const { frontmatter, doc } = parsePage(text)
    doc.content.splice(1, 0, { type: 'paragraph' }, { type: 'paragraph' })
    expect(serializePage(frontmatter, doc)).toBe(text)
  })

  it('an empty page keeps its body, and a new one gets a blank line after the frontmatter', () => {
    const empty = fixtures['empty-body']
    const parsed = parsePage(empty)
    expect(serializePage(parsed.frontmatter, parsed.doc)).toBe(empty)
    parsed.doc.content = [{ type: 'paragraph', content: [{ type: 'text', text: 'First words.' }] }]
    expect(serializePage(parsed.frontmatter, parsed.doc)).toBe(`${empty}\nFirst words.\n`)
  })

  it('a foreign file keeps every block it did not edit', () => {
    const foreign = fixtures['foreign-style']
    const { frontmatter, doc } = parsePage(foreign)
    const para = doc.content.find((n: PageNode) => n.type === 'paragraph' && textOf(n).startsWith('Two blank'))!
    para.content = [{ type: 'text', text: 'Edited.' }]
    const out = serializePage(frontmatter, doc)
    expect(out).toContain('* star bullets\n* with _underscore emphasis_ and __strong__')
    expect(out).toContain('| a | b |\n|---|---|\n| 1 | 2 |')
    expect(out).toContain('\n\nEdited.\n\n')
    expect(out).toContain('# A comment the writer keeps.')
    expect(out.endsWith('Trailing text without a final newline')).toBe(true)
  })
})

describe('a new page with no frontmatter source', () => {
  it('writes frontmatter from the object', () => {
    const out = serializePage(
      { id: 'page.new', type: 'page', title: 'New', created: '2026-12-23T10:00-03:00' },
      { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'Hello.' }] }] },
    )
    expect(out).toBe('---\nid: page.new\ntype: page\ntitle: New\ncreated: 2026-12-23T10:00-03:00\n---\n\nHello.\n')
  })
})
