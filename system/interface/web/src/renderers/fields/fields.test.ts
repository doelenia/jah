// @vitest-environment happy-dom
// The fields view: values drawn by what they are, parts in their own interface,
// and an interface whose renderer is a path shown with that path (Q13).

import { afterEach, describe, expect, it } from 'vitest'
import { createFakeApi } from '../fake-api'
import { renderers } from '../index'
import type { InstanceView } from '../types'
import { fields, isRendererPath, mountFields, type FieldsHandle } from './index'
import { drawValue } from './values'
import { createWorldApi, type WorldApi } from './world'

const mounted: FieldsHandle[] = []
afterEach(() => {
  while (mounted.length) mounted.pop()!.destroy()
  document.body.replaceChildren()
})

function open(view: InstanceView, api: WorldApi | ReturnType<typeof createFakeApi> = createWorldApi()) {
  const el = document.createElement('div')
  document.body.append(el)
  const handle = mountFields(el, { view, api, onChange: () => {} })
  mounted.push(handle)
  return { el, handle, root: handle.root }
}

const field = (root: HTMLElement, name: string) => root.querySelector<HTMLElement>(`.field[data-field="${name}"] .field-value`)

describe('fields', () => {
  it('is registered under its name', () => {
    expect(renderers.fields).toBe(fields)
  })

  it("draws a task's fields, its ids as links once found", async () => {
    const api = createWorldApi()
    const { root, handle } = open(api.views['task.demo.walk_demo'], api)
    expect(root.querySelector('h1.fields-title')?.textContent).toBe('Walk the demo')
    expect(root.querySelector('.fields-meta')?.textContent).toBe('task · task.demo.walk_demo · items/tasks/walk-demo')
    expect(field(root, 'status')?.textContent).toBe('in_progress')
    expect(root.querySelector('.field[data-field="id"]')).toBeNull()
    expect(root.querySelector('.field[data-field="name"]')).toBeNull()
    await handle.settled()
    const project = field(root, 'in')!.querySelector<HTMLAnchorElement>('a')!
    expect(project.textContent).toBe('Demo')
    const seen: unknown[] = []
    root.addEventListener('jah:open', (e) => seen.push((e as CustomEvent).detail))
    project.click()
    expect(seen).toEqual([{ href: 'jah:project.demo', id: 'project.demo', block: null }])
  })

  it("draws a task's description in the reader, under its own heading", async () => {
    const api = createWorldApi()
    const { root, handle } = open(api.views['task.demo.walk_demo'], api)
    await handle.settled()
    const part = root.querySelector<HTMLElement>('.fields-part[data-field="description"]')!
    expect(part.querySelector('.part-head a')?.textContent).toBe('description')
    expect(part.querySelector('.part-head .part-meta')?.textContent).toBe('description.md')
    expect(part.querySelector('.jah-reader .reader-content h1')?.textContent).toBe('Walk the demo')
  })

  it('opens a project as its own parts: its context in the reader, its designed part, its derived items as a link', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api.views['project.demo'], api)
    await handle.settled()
    const part = (name: string) => root.querySelector<HTMLElement>(`.fields-part[data-field="${name}"]`)!
    expect(part('context').querySelector('.jah-reader')).not.toBeNull()
    expect(part('context').textContent).toContain('A small project for Jah')
    // A part drawn in the fields view is a link to it, not a view inside a view.
    expect(part('program').classList.contains('is-link-only')).toBe(true)
    expect(part('program').querySelector('.part-head a')?.getAttribute('href')).toBe('jah:base.demo.program')
    expect(part('items').querySelector('.part-head a')?.getAttribute('href')).toBe('jah:projects/demo/items.yaml')
    expect(part('items').querySelector('.part-body')).toBeNull()
    // A context declares no tasks or sessions: they live in the homes.
    expect(root.querySelector('.fields-part[data-field="tasks"]')).toBeNull()
  })

  it('opens the items home as its parts: tasks as a table, sessions and pages as lists', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api.views['items.test'], api)
    await handle.settled()
    const part = (name: string) => root.querySelector<HTMLElement>(`.fields-part[data-field="${name}"]`)!
    expect(part('tasks').querySelector('.jah-collection[data-layout="table"] tbody tr')).not.toBeNull()
    expect(part('sessions').querySelector('.jah-collection[data-layout="list"] .item-title')?.textContent).toBe('Expand the demo outline into steps')
    expect(part('pages').querySelector('.jah-collection[data-layout="list"]')).not.toBeNull()
    const setup = open(api.views['setup.test'], api)
    await setup.handle.settled()
    expect(setup.root.querySelector('.fields-part[data-field="rules"] .collection-empty')?.textContent).toBe('no items')
    // The part's heading opens it.
    const seen: unknown[] = []
    root.addEventListener('jah:open', (e) => seen.push((e as CustomEvent).detail))
    part('tasks').querySelector<HTMLAnchorElement>('.part-head a')!.click()
    expect(seen).toEqual([{ href: 'jah:directory.tasks.items', id: 'directory.tasks.items', block: null }])
  })

  it('draws a list of parts as a list of links', () => {
    const api = createWorldApi()
    const program = structuredClone(api.views['base.demo.program'])
    ;(program.fields.fields as Record<string, unknown>).guides = [
      { id: 'context.demo', type: 'context', storage: 'guide.md' },
      { id: 'page.demo-notes', type: 'page' },
    ]
    const { root } = open(program, api)
    const links = [...root.querySelectorAll('.fields-part[data-field="guides"] .part-entries a')].map((a) => a.textContent)
    expect(links).toEqual(['context.demo', 'page.demo-notes'])
  })

  it('limits a directory part to its first rows', async () => {
    const api = createWorldApi()
    const tasks = api.views['directory.tasks.items'] as InstanceView & { items: unknown[] }
    tasks.items = Array.from({ length: 12 }, (_, i) => ({ address: `task.demo.t${i}`, title: `Task ${i}`, fields: { status: 'pending' } }))
    const { root, handle } = open(api.views['items.test'], api)
    await handle.settled()
    const part = root.querySelector<HTMLElement>('.fields-part[data-field="tasks"]')!
    expect(part.querySelectorAll('tbody tr')).toHaveLength(8)
    expect(part.querySelector('.collection-more')?.textContent).toBe('show all 12')
  })

  it('shows parts as links when the API cannot fetch other instances', () => {
    const api = createFakeApi()
    const { root } = open(createWorldApi().views['project.demo'], api)
    const part = root.querySelector<HTMLElement>('.fields-part[data-field="context"]')!
    expect(part.querySelector('.part-head a')?.getAttribute('href')).toBe('jah:context.demo')
    expect(part.querySelector('.part-body')).toBeNull()
  })

  it('says when a part cannot be opened', async () => {
    const api = createWorldApi()
    api.instance = () => Promise.reject(new Error('404'))
    const { root, handle } = open(api.views['task.demo.walk_demo'], api)
    await handle.settled()
    expect(root.querySelector('.part-error')?.textContent).toBe('could not open: 404')
  })

  it('shows the path of an interface whose renderer is its own code (Q13)', () => {
    const api = createWorldApi()
    const view = api.views['search-interface.demo-glossary']
    expect(isRendererPath(view.interface.renderer)).toBe(true)
    const { root } = open(view, api)
    expect(root.querySelector('.fields-notice code')?.textContent).toBe('types/search-interface/build.py')
    expect(root.querySelector('h1.fields-title')?.textContent).toBe('Demo · Terms')
    // A scalar declared with a value shows; a bare declaration does not.
    expect(field(root, 'published_url')?.querySelector('a')?.getAttribute('href')).toBe('https://example.com/glossary')
    // Parts that are not markdown or folders are links only.
    const records = root.querySelector<HTMLElement>('.fields-part[data-field="records"]')!
    expect(records.querySelector('.part-head a')?.getAttribute('href')).toBe('jah:projects/demo/glossary-search/records.json')
    expect(records.querySelector('.part-body')).toBeNull()
  })

  it("shows an interface instance's own renderer field as a path when it is one", () => {
    const api = createWorldApi()
    const view = structuredClone(api.views['interface.outline'])
    view.fields.renderer = 'setup/interfaces/outline/build.py'
    const { root } = open(view, api)
    expect(field(root, 'renderer')?.querySelector('code.value-path')?.textContent).toBe('setup/interfaces/outline/build.py')
    // A built-in one is a plain value, and no notice shows.
    const second = open(api.views['interface.outline'], api)
    expect(field(second.root, 'renderer')?.textContent).toBe('writer')
    expect(second.root.querySelector('.fields-notice')).toBeNull()
  })

  it("draws a page's frontmatter: its in map with ids as keys", async () => {
    const api = createWorldApi()
    const view = { ...api.views['page.demo-notes'], interface: { id: 'interface.fields', renderer: 'fields', alternatives: [] } }
    const { root, handle } = open(view, api)
    await handle.settled()
    expect(root.querySelector('h1.fields-title')?.textContent).toBe('Demo notes')
    const inMap = field(root, 'in')!
    expect(inMap.querySelector('dl.value-map dt a')?.textContent).toBe('Demo')
    expect(inMap.querySelector('dl.value-map dd')?.textContent).toBe('all')
    // The page's text is not drawn here.
    expect(root.textContent).not.toContain('Collect feedback after the walk')
  })

  it('draws a Now page by its date', () => {
    const view: InstanceView = {
      address: 'page.now-2026-12-22',
      id: 'page.now-2026-12-22',
      type: 'type.page',
      path: 'items/pages/now-2026-12-22.md',
      fields: { id: 'page.now-2026-12-22', type: 'page', created: '2026-12-22T09:12-03:00' },
      interface: { id: 'interface.fields', renderer: 'fields', alternatives: [] },
      actions: [],
    }
    const { root } = open(view)
    expect(root.querySelector('h1.fields-title')?.textContent).toBe('2026-12-22')
  })

  it('escapes values and never links a dangerous URL', () => {
    const api = createWorldApi()
    const view = structuredClone(api.views['interface.outline'])
    view.fields.description = '<img src=x onerror=alert(1)>'
    view.fields.link = 'javascript:alert(1)'
    const { root } = open(view, api)
    expect(root.querySelector('img')).toBeNull()
    expect(field(root, 'link')?.querySelector('a')).toBeNull()
    expect(field(root, 'description')?.textContent).toBe('<img src=x onerror=alert(1)>')
  })

  it('redraws on update and leaves on destroy, with its parts', async () => {
    const api = createWorldApi()
    const { el, root, handle } = open(api.views['items.test'], api)
    await handle.settled()
    handle.update(api.views['task.demo.collect_feedback'])
    expect(root.querySelector('h1.fields-title')?.textContent).toBe('Collect feedback')
    expect(root.querySelector('.fields-part[data-field="tasks"]')).toBeNull()
    handle.destroy()
    mounted.pop()
    expect(el.children).toHaveLength(0)
  })
})

describe('drawValue', () => {
  const api = createWorldApi()
  const text = (v: unknown, inline = false) => (drawValue(v, { api, inline }) as Node).textContent

  it('draws plain values as text', () => {
    expect(text('hello')).toBe('hello')
    expect(text(3)).toBe('3')
    expect(text(true)).toBe('yes')
    expect(text(null)).toBe('')
    expect(text(['a', 'b'])).toBe('a, b')
    expect(text({ a: 1, b: 'x' }, true)).toBe('a: 1, b: x')
  })

  it('leaves an id it cannot find as text', async () => {
    const pending: Promise<unknown>[] = []
    const node = drawValue('project.nowhere', { api, track: (p) => pending.push(p) }) as HTMLElement
    await Promise.all(pending)
    expect(node.querySelector('a')).toBeNull()
    expect(node.textContent).toBe('project.nowhere')
  })

  it('links a block address by its title and block', async () => {
    const pending: Promise<unknown>[] = []
    const node = drawValue('page.demo-notes#^d1a2', { api, track: (p) => pending.push(p) }) as HTMLElement
    await Promise.all(pending)
    expect(node.querySelector('a')?.textContent).toBe('Demo notes #^d1a2')
    expect(node.querySelector('a')?.getAttribute('href')).toBe('jah:page.demo-notes#^d1a2')
  })
})
