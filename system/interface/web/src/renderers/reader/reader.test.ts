// @vitest-environment happy-dom
// The reader: the page format drawn for reading, documents with tables, `jah:`
// links checked through search, and links that must never become live.

import { afterEach, describe, expect, it, vi } from 'vitest'
import { fixtures } from '../../markdown/fixtures'
import { createFakeApi } from '../fake-api'
import { renderers } from '../index'
import type { InstanceView, RendererApi } from '../types'
import { contextDocument, hostileDocument } from './fixtures'
import { mountReader, reader, type ReaderHandle } from './index'
import { classifyHref, classifySrc, isInstanceId } from './links'
import { renderMarkdown } from './render'

const mounted: ReaderHandle[] = []
afterEach(() => {
  while (mounted.length) mounted.pop()!.destroy()
  document.body.replaceChildren()
})

function pageView(text: string, id: string, address = id): InstanceView {
  return {
    address,
    id,
    type: 'type.page',
    path: `items/pages/${id.replace(/^page\./, '')}.md`,
    fields: {},
    content: text,
    interface: { id: 'interface.reader', renderer: 'reader', alternatives: [{ id: 'interface.writer', renderer: 'writer' }] },
    actions: [],
  }
}

function docView(text: string): InstanceView {
  return {
    address: 'context.demo',
    id: 'context.demo',
    type: 'type.context',
    path: 'projects/demo/context.md',
    fields: {},
    content: text,
    interface: { id: 'interface.reader', renderer: 'reader', alternatives: [] },
    actions: [],
  }
}

function open(view: InstanceView, api: RendererApi = createFakeApi()) {
  const el = document.createElement('div')
  document.body.append(el)
  const handle = mountReader(el, { view, api, onChange: () => {} })
  mounted.push(handle)
  return { el, handle, root: handle.root }
}

describe('reader: the page format', () => {
  it('is registered under its name', () => {
    expect(renderers.reader).toBe(reader)
    expect(reader.name).toBe('reader')
  })

  it('shows the frontmatter title and not the frontmatter', () => {
    const { root } = open(pageView(fixtures['readme-sample'], 'page.issue-0-thoughts'))
    expect(root.querySelector('h1.reader-title')?.textContent).toBe('Issue 0 — thoughts')
    expect(root.textContent).not.toContain('created:')
    expect(root.textContent).not.toContain('project.ausna: all')
  })

  it("gives a Now page its date when it has no title", () => {
    const text = fixtures['now-2026-12-22'].replace(/^title: .*\n/m, '')
    const { root } = open(pageView(text, 'page.now-2026-12-22'))
    expect(root.querySelector('h1.reader-title')?.textContent).toBe('2026-12-22')
  })

  it('draws a callout as a box with its icon, holding its blocks', () => {
    const { root } = open(pageView(fixtures['callout-blocks'], 'page.callout-blocks'))
    const callouts = root.querySelectorAll('.callout')
    expect(callouts).toHaveLength(3)
    expect(callouts[0].querySelector('.callout-icon')?.textContent).toBe('💡')
    expect(callouts[0].querySelector('.callout-body h2')?.textContent).toBe('Before the call')
    expect(callouts[0].querySelectorAll('li[data-checked]')).toHaveLength(2)
    expect(callouts[0].querySelector('.callout-body ol li')?.textContent).toBe('one numbered point')
    expect(callouts[1].querySelector('.callout-icon')?.textContent).toBe('⚠️')
    expect(callouts[1].getAttribute('data-block')).toBe('w4rn')
    expect(callouts[1].querySelectorAll('.callout-body > p')).toHaveLength(2)
    expect(callouts[2].querySelector('.callout-body blockquote')?.textContent?.trim()).toBe('a quote inside the callout')
    expect(root.textContent).not.toContain('[!callout]')
    // A plain quote stays a quote.
    expect(root.querySelector('.reader-content > blockquote')?.textContent?.trim()).toBe('A plain quote, not a callout.')
  })

  it('draws the callout of the README sample with its text and checklist', () => {
    const { root } = open(pageView(fixtures['readme-sample'], 'page.issue-0-thoughts'))
    const callout = root.querySelector('.callout')!
    expect(callout.querySelector('.callout-body > p')?.textContent).toBe('The call is for people who already act on a conviction.')
    const items = [...callout.querySelectorAll('li[data-checked]')]
    expect(items.map((li) => li.getAttribute('data-checked'))).toEqual(['false', 'true'])
    expect(items.map((li) => li.querySelector('.li-text')?.textContent)).toEqual(['ask about the date', 'draft the thesis line'])
    expect(root.textContent).not.toContain('[ ]')
    expect(root.textContent).not.toContain('[x]')
  })

  it('draws checklists mixed with outlines, nested', () => {
    const { root } = open(pageView(fixtures['checklists-mixed'], 'page.checklists-mixed'))
    const tasks = root.querySelectorAll('li[data-checked]')
    expect(tasks.length).toBeGreaterThan(1)
    for (const li of tasks) expect(li.querySelector(':scope > .li-check')).not.toBeNull()
    expect(root.querySelectorAll('li:not([data-checked])').length).toBeGreaterThan(0)
    expect(root.textContent).not.toMatch(/\[[ xX]\]/)
  })

  it('hides block ids and keeps them as data-block', () => {
    const { root } = open(pageView(fixtures['block-ids'], 'page.block-ids'))
    const text = root.textContent ?? ''
    for (const id of ['h3ad', 'p1d0', 'l1st', 'n3st', 't4sk']) {
      expect(text).not.toContain(`^${id}`)
      expect(root.querySelector(`[data-block="${id}"]`)).not.toBeNull()
    }
    expect(root.querySelector('[data-block="h3ad"]')?.tagName).toBe('H2')
    expect(root.querySelector('[data-block="p1d0"]')?.tagName).toBe('P')
    expect(root.querySelector('[data-block="t4sk"]')?.getAttribute('data-checked')).toBe('false')
    // A caret mid-line, and an escaped id-like ending, stay text.
    expect(text).toContain('A caret mid-line ^nope stays as it is')
    expect(text).toContain('is escaped ^abcd')
    expect(root.querySelector('[data-block="abcd"]')).toBeNull()
  })

  it('hides the ids in the README sample and the Now page', () => {
    for (const [name, id] of [['readme-sample', 'page.issue-0-thoughts'], ['now-2026-12-22', 'page.now-2026-12-22']] as const) {
      const { root } = open(pageView(fixtures[name], id))
      expect(root.textContent).not.toMatch(/\^[a-z0-9]{4}\b/)
    }
  })

  it('marks and scrolls to the block an address points at', () => {
    const scrolled = vi.fn()
    Element.prototype.scrollIntoView = scrolled
    const { root } = open(pageView(fixtures['readme-sample'], 'page.issue-0-thoughts', 'page.issue-0-thoughts#^k3f9'))
    const target = root.querySelector('[data-block="k3f9"]')!
    expect(target.classList.contains('is-target')).toBe(true)
    expect(scrolled).toHaveBeenCalled()
  })

  it('shows images through api.fileUrl, with the page id', () => {
    const api = createFakeApi()
    const fileUrl = vi.spyOn(api, 'fileUrl').mockImplementation((pageId, rel) => `/api/file?page_id=${pageId}&path=${rel}`)
    const { root } = open(pageView(fixtures['readme-sample'], 'page.issue-0-thoughts'), api)
    const img = root.querySelector<HTMLImageElement>('img.page-image')!
    expect(fileUrl).toHaveBeenCalledWith('page.issue-0-thoughts', 'files/2026-12/9f2c1a.png')
    expect(img.getAttribute('src')).toBe('/api/file?page_id=page.issue-0-thoughts&path=files/2026-12/9f2c1a.png')
    expect(img.getAttribute('alt')).toBe('whiteboard after the call')
  })

  it('keeps formatting: bold, italic, code', () => {
    const { root } = open(pageView(fixtures.formatting, 'page.formatting'))
    expect(root.querySelector('strong')).not.toBeNull()
    expect(root.querySelector('em')).not.toBeNull()
  })

  it('draws every page fixture without leaking page syntax', () => {
    for (const [name, text] of Object.entries(fixtures)) {
      const { root } = open(pageView(text, `page.${name}`))
      const body = root.querySelector('.reader-content')!.textContent ?? ''
      expect(body, name).not.toContain('[!callout]')
      // (block-ids escapes one id-like ending on purpose; it is checked above.)
      if (name !== 'block-ids') expect(body, name).not.toMatch(/\s\^[a-z0-9]{4}$/m)
    }
  })
})

describe('reader: links', () => {
  it('opens a jah link through a bubbling jah:open event', async () => {
    const { el, handle, root } = open(pageView(fixtures.links, 'page.links'))
    await handle.settled()
    const seen: unknown[] = []
    el.addEventListener('jah:open', (e) => seen.push((e as CustomEvent).detail))
    const block = root.querySelector<HTMLAnchorElement>('a[data-jah-block="k3f9"]')!
    block.click()
    expect(seen).toEqual([{ href: 'jah:page.issue-0-thoughts#^k3f9', id: 'page.issue-0-thoughts', block: 'k3f9' }])
  })

  it('checks jah links through api.search: titles for the found, gray for the missing', async () => {
    const api = createFakeApi()
    const { el, handle, root } = open(docView(contextDocument), api)
    await handle.settled()
    expect(api.searches).toEqual(expect.arrayContaining(['page.demo-notes', 'session.demo.2026-12-22-001', 'context.nowhere', 'project.demo']))
    // Paths are not searched.
    expect(api.searches.some((q) => q.includes('/'))).toBe(false)
    const notes = root.querySelector<HTMLAnchorElement>('a[data-jah-id="page.demo-notes"]')!
    // The fake API does not know page.demo-notes: it is unresolved.
    expect(notes.classList.contains('is-unresolved')).toBe(true)
    const session = root.querySelector<HTMLAnchorElement>('a[data-jah-id="session.demo.2026-12-22-001"]')!
    expect(session.classList.contains('is-unresolved')).toBe(true)
    const missing = root.querySelector<HTMLAnchorElement>('a[data-jah-id="context.nowhere"]')!
    expect(missing.classList.contains('is-unresolved')).toBe(true)
    const seen: unknown[] = []
    el.addEventListener('jah:open', (e) => seen.push((e as CustomEvent).detail))
    missing.click()
    expect(seen).toEqual([])
    // A link written as the bare address shows the title.
    const project = root.querySelector<HTMLAnchorElement>('a[data-jah-id="project.demo"]')!
    expect(project.classList.contains('is-unresolved')).toBe(true)
  })

  it('shows the title of a found id where the text was the address', async () => {
    const api = createFakeApi({
      instances: [
        { id: 'project.demo', title: 'Demo', type: 'type.project', path: 'projects/demo' },
        { id: 'page.demo-notes', title: 'Demo notes', type: 'type.page', path: 'items/pages/demo-notes.md' },
      ],
    })
    const { handle, root } = open(docView(contextDocument), api)
    await handle.settled()
    const project = root.querySelector<HTMLAnchorElement>('a[data-jah-id="project.demo"]')!
    expect(project.textContent).toBe('Demo')
    expect(project.classList.contains('is-unresolved')).toBe(false)
    const notes = root.querySelector<HTMLAnchorElement>('a[data-jah-id="page.demo-notes"]:not([data-jah-block])')!
    expect(notes.textContent).toBe('the notes')
    expect(notes.title).toBe('Demo notes · page · items/pages/demo-notes.md')
  })

  it('keeps a link live when search fails', async () => {
    const api = createFakeApi()
    api.search = () => Promise.reject(new Error('daemon off'))
    const { handle, root } = open(pageView(fixtures.links, 'page.links'), api)
    await handle.settled()
    expect(root.querySelectorAll('a.jah-link.is-unresolved')).toHaveLength(0)
  })

  it('resolves a relative link in a document to a path address', () => {
    const { root } = open(docView(contextDocument))
    const a = root.querySelector<HTMLAnchorElement>('a[data-jah-id="items/pages/demo-notes.md"]')
    expect(a?.getAttribute('href')).toBe('jah:items/pages/demo-notes.md')
  })

  it('opens web links in a new tab without opener', () => {
    const { root } = open(pageView(fixtures.links, 'page.links'))
    const web = root.querySelector<HTMLAnchorElement>('a[href^="https://example.com/a/b"]')!
    expect(web.target).toBe('_blank')
    expect(web.rel).toBe('noopener noreferrer')
    // A bare URL becomes a link.
    expect(root.querySelector('a[href="https://doelenia.com/notes"]')).not.toBeNull()
  })

  it('draws tables in documents', () => {
    const { root } = open(docView(contextDocument))
    const table = root.querySelector('table')!
    expect(table.querySelectorAll('th')).toHaveLength(3)
    expect(table.querySelectorAll('tbody tr')).toHaveLength(3)
    expect(root.querySelector('h1.reader-title')).toBeNull()
    expect(root.querySelector('.reader-content h1')?.textContent).toBe('Demo')
  })

  it('never makes a dangerous link, image or element live', () => {
    const { root } = open(docView(hostileDocument))
    const bad = /^(?:javascript|vbscript|data|file):/i
    for (const a of root.querySelectorAll('a')) {
      const href = (a.getAttribute('href') ?? '').replace(/[\u0000-\u0020]/g, '')
      expect(href, a.outerHTML).not.toMatch(bad)
      expect(href, a.outerHTML).not.toMatch(/^\/\//)
      expect(href, a.outerHTML).not.toMatch(/^\/api/)
    }
    for (const img of root.querySelectorAll('img')) {
      expect(img.getAttribute('src') ?? '').toMatch(/^https:\/\//)
    }
    expect(root.querySelectorAll('img')).toHaveLength(1)
    expect(root.querySelector('script')).toBeNull()
    expect(root.querySelector('[onerror]')).toBeNull()
    expect(root.querySelector('[onmouseover]')).toBeNull()
    expect(root.querySelectorAll('.link-dead').length).toBeGreaterThanOrEqual(9)
    // The good one survives.
    expect(root.querySelector('a[href="https://example.com/ok"]')).not.toBeNull()
    // Raw HTML shows as text.
    expect(root.textContent).toContain('<script>alert(1)</script>')
  })
})

describe('reader: classifyHref and classifySrc', () => {
  it('sorts hrefs', () => {
    expect(classifyHref('jah:context.ausna')).toEqual({ kind: 'jah', href: 'jah:context.ausna', id: 'context.ausna', block: null })
    expect(classifyHref('jah:page.x#^k3f9')).toMatchObject({ kind: 'jah', id: 'page.x', block: 'k3f9' })
    // Ids in any script, also as some hosts write them.
    expect(classifyHref('jah:person.zoë_张')).toMatchObject({ kind: 'jah', id: 'person.zoë_张' })
    expect(classifyHref('jah:person.zo%C3%AB_%E5%BC%A0#^k3f9')).toEqual({ kind: 'jah', href: 'jah:person.zoë_张#^k3f9', id: 'person.zoë_张', block: 'k3f9' })
    expect(classifyHref('jah:page.50%')).toMatchObject({ id: 'page.50%' })
    expect(classifyHref('jah:%2e%2e/x%20y')).toEqual({ kind: 'none' })
    expect(classifyHref('https://example.com')).toEqual({ kind: 'web', href: 'https://example.com/' })
    expect(classifyHref('mailto:a@example.com')).toMatchObject({ kind: 'web' })
    expect(classifyHref('#^k3f9')).toEqual({ kind: 'anchor', block: 'k3f9' })
    expect(classifyHref('files/2026-12/a.pdf', { page: true, path: 'items/pages/x.md' })).toEqual({ kind: 'file', path: 'files/2026-12/a.pdf' })
    expect(classifyHref('other.md', { path: 'items/pages/x.md' })).toMatchObject({ kind: 'jah', id: 'items/pages/other.md' })
    expect(classifyHref('../../../x.md', { path: 'items/pages/x.md' })).toEqual({ kind: 'none' })
    for (const bad of ['javascript:alert(1)', ' JAVASCRIPT:alert(1)', 'java\tscript:alert(1)', 'java\nscript:x', '\u0001javascript:x', 'data:text/html,x', 'vbscript:x', 'file:///etc', '/abs', '//host/x', 'jah:', 'jah:../x', 'jah:/etc', 'chrome://settings']) {
      expect(classifyHref(bad), JSON.stringify(bad)).toEqual({ kind: 'none' })
    }
  })

  it('knows an instance id in any script from a path', () => {
    for (const id of ['page.x', 'person.zoë_张', 'person.محمد', 'session.demo.2026-12-22-001']) expect(isInstanceId(id), id).toBe(true)
    for (const no of ['projects/demo/context.md', 'page', 'page.', 'page.-x', 'page.a b', '人.x']) expect(isInstanceId(no), no).toBe(false)
  })

  it('sorts image sources', () => {
    expect(classifySrc('files/2026-12/a.png')).toEqual({ kind: 'file', path: 'files/2026-12/a.png' })
    expect(classifySrc('./files/2026-12/a.png')).toEqual({ kind: 'file', path: 'files/2026-12/a.png' })
    expect(classifySrc('https://example.com/a.png')).toMatchObject({ kind: 'web' })
    expect(classifySrc('data:image/png;base64,AAAA')).toMatchObject({ kind: 'web' })
    for (const bad of ['javascript:x', 'data:image/svg+xml,<svg>', 'data:text/html,x', '/api/x', '//host/a.png', 'file:///a.png']) {
      expect(classifySrc(bad), bad).toEqual({ kind: 'none' })
    }
  })

  it('renders a document without a title and a page with one', () => {
    expect(renderMarkdown('# Hi').title).toBeNull()
    expect(renderMarkdown('---\nid: page.x\ntitle: X\n---\n\nbody').title).toBe('X')
  })
})

describe('reader: update and destroy', () => {
  it('redraws on new content and leaves on destroy', () => {
    const { el, handle, root } = open(pageView(fixtures.links, 'page.links'))
    handle.update(pageView(fixtures['now-2026-12-22'], 'page.now-2026-12-22'))
    expect(root.querySelector('h1.reader-title')?.textContent).toBe('2026-12-22')
    handle.destroy()
    mounted.pop()
    expect(el.children).toHaveLength(0)
  })

  it('says when there is no text to read', () => {
    const view = docView('')
    delete view.content
    const { root } = open(view)
    expect(root.querySelector('.reader-empty')?.textContent).toBe('no text to read')
  })
})
