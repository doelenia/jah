// @vitest-environment happy-dom
// The collection: a list for pages and sessions, a table whose columns come from
// the content type's fields, a board on request; items open through jah:open.

import { afterEach, describe, expect, it } from 'vitest'
import { createWorldApi } from '../fields/world'
import { renderers } from '../index'
import { collection, columnsOf, layoutOf, mountCollection, type CollectionHandle, type CollectionView } from './index'

const mounted: CollectionHandle[] = []
afterEach(() => {
  while (mounted.length) mounted.pop()!.destroy()
  document.body.replaceChildren()
})

function open(view: CollectionView, api = createWorldApi()) {
  const el = document.createElement('div')
  document.body.append(el)
  const handle = mountCollection(el, { view, api, onChange: () => {} })
  mounted.push(handle)
  return { el, handle, root: handle.root, api }
}

function world(address: string): CollectionView {
  return createWorldApi().views[address] as CollectionView
}

function withOptions(view: CollectionView, options: Record<string, unknown>): CollectionView {
  return { ...view, interface: { ...view.interface, options } }
}

describe('collection', () => {
  it('is registered under its name', () => {
    expect(renderers.collection).toBe(collection)
  })

  it('draws a directory of pages as a list, newest first', () => {
    const view = world('directory.pages.items')
    const more = {
      ...view,
      items: [
        ...view.items!,
        { address: 'page.later', id: 'page.later', title: 'Later notes', type: 'type.page', path: 'items/pages/later.md', fields: { created: '2026-12-23T10:00-03:00' } },
      ],
    }
    const { root } = open(more)
    expect(layoutOf(more)).toBe('list')
    expect(root.dataset.layout).toBe('list')
    const titles = [...root.querySelectorAll('.collection-list .item-title')].map((e) => e.textContent)
    expect(titles).toEqual(['Later notes', '2026-12-22', 'Demo notes'])
    expect(root.querySelector('.item-meta')?.textContent).toBe('2026-12-23')
    expect(root.querySelector('table')).toBeNull()
  })

  it('does not repeat the date of a page called by its date', () => {
    const { root } = open(world('directory.pages.items'))
    const [now, notes] = [...root.querySelectorAll('.collection-list li')]
    expect(now.querySelector('.item-title')?.textContent).toBe('2026-12-22')
    expect(now.querySelector('.item-meta')).toBeNull()
    expect(notes.querySelector('.item-meta')?.textContent).toBe('2026-12-20')
  })

  it('draws sessions as a list by their goal', () => {
    const { root } = open(world('directory.sessions.items'))
    expect(root.querySelector('.item-title')?.textContent).toBe('Expand the demo outline into steps')
    expect(root.querySelector('.item-meta')?.textContent).toBe('in_progress · 2026-12-22')
  })

  it("draws tasks as a table whose columns are the content type's fields", async () => {
    const view = world('directory.tasks.items')
    const { root, handle } = open(view)
    expect(layoutOf(view)).toBe('table')
    // description is kept in its own file, so it is not a column.
    expect(columnsOf(view)).toEqual(['status', 'priority', 'scope', 'in', 'session'])
    const heads = [...root.querySelectorAll('th')].map((th) => th.textContent)
    expect(heads).toEqual(['name', 'status', 'priority', 'scope', 'in', 'session'])
    const rows = [...root.querySelectorAll('tbody tr')]
    expect(rows.map((r) => r.querySelector('.collection-item')?.textContent)).toEqual(['Walk the demo', 'Collect feedback'])
    expect(rows[0].querySelector('[data-field="status"]')?.textContent).toBe('in_progress')
    await handle.settled()
    // Ids in cells become links once search finds them.
    const project = rows[0].querySelector<HTMLAnchorElement>('[data-field="in"] a.value-link')
    expect(project?.textContent).toBe('Demo')
    expect(project?.getAttribute('href')).toBe('jah:project.demo')
    expect(rows[0].querySelector('[data-field="session"] a.value-link')?.textContent).toBe('Session 2026-12-22-001')
  })

  it('takes columns from the items when the content type is not given', () => {
    const view = { ...world('directory.tasks.items') }
    delete view.item_fields
    expect(columnsOf(view)).toEqual(['status', 'scope', 'in', 'priority', 'session'])
  })

  it('takes columns and layout from the interface options', () => {
    const view = withOptions(world('directory.tasks.items'), { columns: ['priority'], layout: 'table' })
    const { root } = open(view)
    expect([...root.querySelectorAll('th')].map((th) => th.textContent)).toEqual(['name', 'priority'])
  })

  it('sorts by a column on a click, in the order the type allows', () => {
    const { root } = open(world('directory.tasks.items'))
    const names = () => [...root.querySelectorAll('tbody .collection-item')].map((a) => a.textContent)
    root.querySelector<HTMLButtonElement>('button[data-sort="priority"]')!.click()
    // low, medium, high
    expect(names()).toEqual(['Collect feedback', 'Walk the demo'])
    expect(root.querySelector('button[data-sort="priority"]')?.textContent).toBe('priority ↑')
    root.querySelector<HTMLButtonElement>('button[data-sort="priority"]')!.click()
    expect(names()).toEqual(['Walk the demo', 'Collect feedback'])
    root.querySelector<HTMLButtonElement>('button[data-sort="priority"]')!.click()
    expect(names()).toEqual(['Walk the demo', 'Collect feedback'])
  })

  it('draws a board grouped by status, with every lane the type allows', () => {
    const view = withOptions(world('directory.tasks.items'), { layout: 'board', group_by: 'status' })
    const { root } = open(view)
    const lanes = [...root.querySelectorAll('.board-lane')]
    expect(lanes.map((l) => l.getAttribute('data-lane'))).toEqual(['pending', 'in_progress', 'done', 'cancelled'])
    expect(lanes[0].querySelector('.item-title')?.textContent).toBe('Collect feedback')
    expect(lanes[1].querySelector('h3')?.textContent).toBe('in_progress · 1')
  })

  it('opens an item through a bubbling jah:open event', () => {
    const { el, root } = open(world('directory.tasks.items'))
    const seen: unknown[] = []
    el.addEventListener('jah:open', (e) => seen.push((e as CustomEvent).detail))
    root.querySelector<HTMLAnchorElement>('.collection-item')!.click()
    expect(seen).toEqual([{ href: 'jah:task.demo.walk_demo', id: 'task.demo.walk_demo', block: null }])
  })

  it('shows the first N and then all of them', () => {
    const view = world('directory.tasks.items')
    const { root } = open(withOptions(view, { limit: 1 }))
    expect(root.querySelectorAll('tbody tr')).toHaveLength(1)
    const more = root.querySelector<HTMLButtonElement>('.collection-more')!
    expect(more.textContent).toBe('show all 2')
    more.click()
    expect(root.querySelectorAll('tbody tr')).toHaveLength(2)
    expect(root.querySelector('.collection-more')).toBeNull()
  })

  it('says when there are no items, and when none were given', () => {
    const { root } = open(world('directory.rules.setup'))
    expect(root.querySelector('.collection-empty')?.textContent).toBe('no items')
    const bare = { ...world('directory.tasks.items') }
    delete bare.items
    const second = open(bare)
    expect(second.root.querySelector('.collection-empty')?.textContent).toBe('items not given')
  })

  it('redraws on update and leaves on destroy', () => {
    const { el, root, handle } = open(world('directory.rules.setup'))
    handle.update(world('directory.pages.items'))
    expect(root.querySelector('.item-title')?.textContent).toBe('2026-12-22')
    handle.destroy()
    mounted.pop()
    expect(el.children).toHaveLength(0)
  })

  it('escapes what items say', () => {
    const view = world('directory.pages.items')
    const { root } = open({ ...view, items: [{ address: 'page.x', title: '<img src=x onerror=alert(1)>', fields: { status: '<b>x</b>' } }] })
    expect(root.querySelector('img')).toBeNull()
    expect(root.querySelector('.item-title')?.textContent).toBe('<img src=x onerror=alert(1)>')
  })
})
