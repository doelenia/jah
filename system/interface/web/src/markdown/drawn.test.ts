// @vitest-environment happy-dom
// What a page draws, and where each character comes from: against the cases the
// engines are tested on (`system/tests/fixtures/drawn.json`), against
// markdown-it on made-up text, and against the two renderers on whole pages.

import { readFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { createFakeApi } from '../renderers/fake-api'
import { renderMarkdown } from '../renderers/reader/render'
import type { InstanceView } from '../renderers/types'
import { mountWriter } from '../renderers/writer'
import { drawnBody, drawnInline, type Drawn } from './drawn'
import { fixtures } from './fixtures'
import { splitFrontmatter } from './frontmatter'
import { md } from './md'

const cases = JSON.parse(readFileSync('../../tests/fixtures/drawn.json', 'utf8')) as [string, string][]

afterEach(() => document.body.replaceChildren())

type Tok = { type: string; content: string }

/** An inline source as markdown-it draws it. */
function asDrawn(source: string): string {
  const children = (md.parseInline(source, {})[0]?.children ?? []) as Tok[]
  return children.map((t) => (t.type === 'softbreak' || t.type === 'hardbreak' ? '\n' : t.type === 'image' ? '' : t.content)).join('')
}

/** Every place is in order and holds the character it stands for. */
function checkPlaces(source: string, drawn: Drawn): void {
  expect(drawn.from).toHaveLength(drawn.text.length)
  expect(drawn.to).toHaveLength(drawn.text.length)
  for (let i = 0; i < drawn.text.length; i++) {
    const [a, b] = [drawn.from[i], drawn.to[i]]
    if (i) expect(a, JSON.stringify(source)).toBeGreaterThanOrEqual(drawn.from[i - 1])
    if (b - a === 1 && !/\s/.test(drawn.text[i])) expect(source[a], JSON.stringify(source)).toBe(drawn.text[i])
  }
}

describe('drawnInline', () => {
  it('every case the engines are tested on', () => {
    for (const [source, text] of cases) {
      const drawn = drawnInline(source)
      expect(drawn.text, source).toBe(text)
      checkPlaces(source, drawn)
    }
  })

  it('says where the words are, past marks, links, entities and backslashes', () => {
    const at = (source: string, word: string) => {
      const d = drawnInline(source)
      const i = d.text.indexOf(word)
      return source.slice(d.from[i], d.to[i + word.length - 1])
    }
    expect(at('a **bold** word', 'bold word')).toBe('bold** word')
    expect(at('see [the page](jah:page.x "the page") now', 'page now')).toBe('page](jah:page.x "the page") now')
    expect(at('AT&amp;T and `a*b` \\*c\\*', 'T&T')).toBe('T&amp;T')
    expect(at('AT&amp;T and `a*b` \\*c\\*', 'a*b *c')).toBe('a*b` \\*c')
    expect(at('one  \ntwo', 'one\ntwo')).toBe('one  \ntwo')
  })

  it('resolves the reference links the page defines', () => {
    const known = (label: string) => label.toLowerCase() === 'ref'
    expect(drawnInline('[a *b*][Ref] c, [ref][] and [ref], not [x][y] or [z]', known).text).toBe('a b c, ref and ref, not [x][y] or [z]')
  })

  it('made-up text, as markdown-it draws it', () => {
    let s = 7
    const next = () => (s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32
    const pieces = ['a', 'word', ' ', ' ', '*', '**', '***', '_', '__', '~~', '~~~', '`', '``', '[', ']', '](u)', '](u "t")', '![', '\\', '\n', '  \n', '&amp;', '&no;', '<https://x.y>', '<', '(', ')', '.', '"', 'é', '💡', '中', '：']
    let compared = 0
    for (let n = 0; n < 4000; n++) {
      let source = ''
      for (let k = 1 + Math.floor(next() * 12); k > 0; k--) source += pieces[Math.floor(next() * pieces.length)]
      source = source.trim()
      const drawn = drawnInline(source)
      expect(drawn.text, JSON.stringify(source)).toBe(asDrawn(source))
      checkPlaces(source, drawn)
      compared++
    }
    expect(compared).toBe(4000)
  })
})

describe('drawnBody', () => {
  const NOT_BODY = '.writer-title, .reader-title, .jah-chrome'
  const words = (root: Element): string => {
    root.querySelectorAll(NOT_BODY).forEach((el) => el.remove())
    return (root.textContent ?? '').replace(/\s+/g, '')
  }
  const extra: Record<string, string> = {
    'marks and links': '---\nid: page.x\n---\n\n- [ ] do **this** ^k3f9\n  - [x] and [that](jah:page.y#^aaaa) ^b2b2\n\n1. one\n2. two `code` &amp; more\n\nA line\nand *another* one ^c3c3\n\n## Heading ## \n',
    'callouts and quotes': '---\nid: page.x\n---\n> [!callout] 💡 ^k3f9\n> inside **bold** ^q1q1\n>\n> - a list\n>   - in it ^q2q2\n\n> a quote\n> of two lines\n>\n> and more\n\n> [!callout]\n> no icon\n',
    'code, a rule and a table': '---\nid: page.x\n---\n\n```js\nconst a = "**not bold**" ^zzzz\n  indented()\n```\n\n    old style\n\n---\n\n| A | **B** |\n|---|---|\n| x \\| y | [z](u) |\n| w | |\n\nafter\n',
    'reference links': '---\nid: page.x\n---\n\nSee [the *spec*][s] and [s].\n\n[s]: https://a.b/c "t"\n\nend\n',
    'a crlf file': '---\r\nid: page.x\r\n---\r\n\r\n- one **two**\r\n- three ^k3f9\r\n',
  }

  for (const [name, text] of [...Object.entries(fixtures), ...Object.entries(extra)]) {
    it(`${name}: as the writer draws it, and as the reader does`, () => {
      const { body } = splitFrontmatter(text)
      const id = 'page.x'
      const view: InstanceView = { address: id, id, type: 'type.page', path: 'items/pages/x.md', fields: {}, content: text, interface: { id: 'interface.writer', renderer: 'writer', alternatives: [] }, actions: [] }
      const el = document.createElement('div')
      document.body.append(el)
      const writer = mountWriter(el, { view, api: createFakeApi(), onChange: () => {} })
      const inWriter = drawnBody(body, 'writer')
      expect(inWriter.text).toBe(words(el))
      writer.destroy()
      const page = document.createElement('div')
      page.innerHTML = renderMarkdown(text, { page: true }).html
      const inReader = drawnBody(body, 'reader')
      expect(inReader.text).toBe(words(page))
      checkPlaces(body, inWriter)
      checkPlaces(body, inReader)
    })
  }
})
