// @vitest-environment happy-dom
// "Turn into page" through the real editor: what the page is made of, where it
// belongs, the link that stays, and that nothing is lost when it cannot be made.

import { afterEach, describe, expect, it } from 'vitest'
import { parsePage } from '../../markdown/parse'
import { createFakeApi } from '../fake-api'
import type { InstanceView, NewPage, PageCreated } from '../types'
import { mountWriter, type WriterHandle } from './index'
import { titleFrom, turnIntoPage } from './turn-into-page'

const mounted: WriterHandle[] = []
afterEach(() => {
  while (mounted.length) mounted.pop()!.destroy()
  document.body.replaceChildren()
})

function open(body: string, in_ = '') {
  const text = `---\nid: page.x\ntype: page\ntitle: X\ncreated: 2026-12-22T09:00-03:00\n${in_}---\n\n${body}`
  const el = document.createElement('div')
  document.body.append(el)
  const { frontmatter } = parsePage(text)
  const view: InstanceView = {
    address: 'page.x', id: 'page.x', type: 'type.page', path: 'items/pages/x.md', fields: frontmatter, content: text,
    interface: { id: 'interface.writer', renderer: 'writer', alternatives: [] }, actions: [],
  }
  let saved = text
  const handle = mountWriter(el, { view, api: createFakeApi(), onChange: (m) => (saved = m) })
  mounted.push(handle)
  const made: NewPage[] = []
  const create = (page: NewPage): Promise<PageCreated> => {
    made.push(page)
    return Promise.resolve({ id: 'page.new', path: 'items/pages/new.md', created: true })
  }
  /** The position of the innermost list item, or else the top block, that holds `needle`. */
  const at = (needle: string, type?: string) => {
    let found = -1
    handle.editor.state.doc.descendants((n, pos) => {
      if (n.isText && n.text!.includes(needle) && found < 0) {
        const $p = handle.editor.state.doc.resolve(pos)
        for (let d = $p.depth; d > 0; d--) {
          if (type ? $p.node(d).type.name === type : d === 1 || $p.node(d).type.name === 'listItem') {
            found = $p.before(d)
            break
          }
        }
      }
    })
    return found
  }
  const written = () => saved.slice(saved.indexOf('---\n\n', 4) + 5)
  return { handle, editor: handle.editor, frontmatter, made, create, at, written }
}

describe('turn into page', () => {
  it('a line becomes the title, and a link stays in its place', async () => {
    const t = open('Before.\n\nA thought about rivers\n\nAfter.\n')
    await turnIntoPage(t.editor, t.at('rivers'), t.frontmatter.in, t.create)
    expect(t.made).toEqual([{ title: 'A thought about rivers', body: '' }])
    expect(t.written()).toBe('Before.\n\n[A thought about rivers](jah:page.new)\n\nAfter.\n')
  })

  it('an outline item takes what is under it, and stays an item', async () => {
    const t = open('- one\n  - under **one**\n    - deeper\n  - more\n- two\n')
    await turnIntoPage(t.editor, t.at('one'), t.frontmatter.in, t.create)
    expect(t.made).toEqual([{ title: 'one', body: '- under **one**\n  - deeper\n- more\n' }])
    expect(t.written()).toBe('- [one](jah:page.new)\n- two\n')
  })

  it('a heading takes its section, up to the next of its level', async () => {
    const t = open('# Top\n\n## Plan\n\nFirst.\n\n### Detail\n\nSecond.\n\n## Next\n\nThird.\n')
    await turnIntoPage(t.editor, t.at('Plan'), t.frontmatter.in, t.create)
    expect(t.made).toEqual([{ title: 'Plan', body: 'First.\n\n### Detail\n\nSecond.\n' }])
    expect(t.written()).toBe('# Top\n\n[Plan](jah:page.new)\n\n## Next\n\nThird.\n')
  })

  it('a long line keeps all its words in the page, and so does a line with a link', async () => {
    const long = `${'word '.repeat(30).trim()}.`
    const t = open(`${long}\n\nSee [the map](https://example.com/map) again\n`)
    await turnIntoPage(t.editor, t.at('word'), undefined, t.create)
    expect(Array.from(t.made[0].title!).length).toBeLessThanOrEqual(80)
    expect(t.made[0].body).toBe(`${long}\n`)
    await turnIntoPage(t.editor, t.at('the map'), undefined, t.create)
    expect(t.made[1]).toEqual({ title: 'See the map again', body: 'See [the map](https://example.com/map) again\n' })
  })

  it('belongs where the block did, and the link keeps the block id', async () => {
    const t = open('Mine.\n\nPlaced here ^k3f9\n', 'in:\n  project.demo: all\n  project.club: [k3f9]\n')
    await turnIntoPage(t.editor, t.at('Placed'), t.frontmatter.in, t.create)
    await turnIntoPage(t.editor, t.at('Mine'), t.frontmatter.in, t.create)
    expect(t.made.map((m) => m.in)).toEqual([['project.club'], ['project.demo']])
    expect(t.written()).toBe('[Mine.](jah:page.new)\n\n[Placed here](jah:page.new) ^k3f9\n')
  })

  it('leaves the block as it was when the page cannot be made', async () => {
    const t = open('Keep me.\n')
    await expect(turnIntoPage(t.editor, t.at('Keep'), undefined, () => Promise.reject(new Error('offline')))).rejects.toThrow('offline')
    expect(t.editor.state.doc.textContent).toBe('Keep me.')
  })

  it('follows the block when writing goes on meanwhile, and does not drop words added to it', async () => {
    const t = open('Above.\n\nMove me\n\nGrowing\n')
    const slow = (while_: () => void) => (page: NewPage) => {
      while_()
      return t.create(page)
    }
    await turnIntoPage(t.editor, t.at('Move'), undefined, slow(() => t.editor.commands.insertContentAt(1, 'More. ')))
    expect(t.editor.state.doc.child(0).textContent).toBe('More. Above.')
    expect(t.editor.state.doc.child(1).textContent).toBe('Move me')
    expect(t.written()).toContain('[Move me](jah:page.new)')
    await turnIntoPage(t.editor, t.at('Growing'), undefined, slow(() => t.editor.commands.insertContentAt(t.at('Growing') + 1, 'Still ')))
    expect(t.written()).toContain('\n\nStill Growing\n')
  })

  it('does nothing for an empty block', async () => {
    const t = open('One.\n')
    t.editor.commands.insertContentAt(t.editor.state.doc.content.size, { type: 'paragraph' })
    expect(await turnIntoPage(t.editor, t.editor.state.doc.child(0).nodeSize, undefined, t.create)).toBeNull()
    expect(t.made).toEqual([])
  })

  it('titles: the line, its first sentence, or its first words', () => {
    expect(titleFrom('  Short   line ')).toEqual({ title: 'Short line', whole: true })
    expect(titleFrom(`One sentence. ${'x '.repeat(50)}`)).toEqual({ title: 'One sentence', whole: false })
    expect(titleFrom(`河流的想法。${'字'.repeat(90)}`)).toEqual({ title: '河流的想法', whole: false })
  })
})
