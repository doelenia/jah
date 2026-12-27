// @vitest-environment happy-dom
// The shell on the mock daemon, through the real client and the real writer:
// the screen restores; Now opens from the navigator and takes typing; the
// header switches writer to reader; a chip is accepted; a workflow button on
// Now asks for a project and starts a session in the side pane; Jah's opens
// are followed. The project of an instance comes from its `in`; the shell
// builds no path and reads nothing into a session id.

import { afterEach, describe, expect, it } from 'vitest'
import { createHttpApi } from '../api/http'
import { ApiError, type ShellApi } from '../api/types'
import { splitFrontmatter } from '../markdown/frontmatter'
import { createMockDaemon, type MockDaemonOptions } from '../mock'
import { isoWithOffset } from '../util/time'
import { EMOJI_PAGE, PY, fakeHighlights, selectText } from './emoji-page'
import { selectionAddress } from './selection'
import { mountShell, actIdBefore, deviceFrom, type Shell } from './shell'

type PmNode = { isText: boolean; text?: string }
type Ed = {
  commands: { insertContentAt(pos: number, text: string): boolean }
  state: { doc: { content: { size: number }; descendants(fn: (node: PmNode, pos: number) => boolean): void } }
}

/** The writer's editor in a pane. */
function editorIn(host: HTMLElement, pane = 'main'): Ed {
  return (host.querySelector(`[data-pane="${pane}"] .ProseMirror`) as HTMLElement & { editor: Ed }).editor
}

/** The position just after `needle` in the editor's text. */
function after(editor: Ed, needle: string): number {
  let found = -1
  editor.state.doc.descendants((node, pos) => {
    if (found >= 0) return false
    if (node.isText && node.text!.includes(needle)) found = pos + node.text!.indexOf(needle) + needle.length
    return true
  })
  if (found < 0) throw new Error(`not found: ${needle}`)
  return found
}

const shells: Shell[] = []
afterEach(() => {
  while (shells.length) shells.pop()!.destroy()
  document.body.replaceChildren()
})

async function until(pred: () => boolean, ms = 2000): Promise<void> {
  const end = Date.now() + ms
  while (!pred()) {
    if (Date.now() > end) throw new Error('timed out')
    await new Promise((r) => setTimeout(r, 5))
  }
}

async function boot(options: MockDaemonOptions = {}) {
  const mock = createMockDaemon({ now: () => new Date('2026-12-22T18:00:00-03:00'), ...options })
  const api = createHttpApi({ fetch: mock.fetch, WebSocket: mock.WebSocket, fileUrl: mock.fileUrl })
  const host = document.createElement('div')
  document.body.append(host)
  const shell = mountShell(host, { api, device: 'mac', now: mock.now, iso: (d) => isoWithOffset(d, -180), idleMs: 20, history: false, storage: null })
  shells.push(shell)
  await shell.ready
  return { mock, api, shell, host }
}

const opsSince = (mock: ReturnType<typeof createMockDaemon>, n: number) => mock.state.acts.slice(n).map((a) => `${a.op} ${a.at ?? a.ref ?? ''}`.trim())

describe('the screen', () => {
  it('restores this device\'s views from current.yaml without writing open acts', async () => {
    const { shell, mock, host } = await boot()
    expect(shell.main.address).toBe('page.issue-0-thoughts')
    expect(shell.side.address).toBe('context.demo')
    expect(host.querySelector('.jah-shell')!.classList.contains('has-side')).toBe(true)
    expect(host.querySelector('[data-pane="main"] .pane-content')!.getAttribute('data-renderer')).toBe('writer')
    expect(host.querySelector('[data-pane="main"] .writer-title')!.textContent).toBe('Issue 0 — thoughts')
    expect(mock.state.acts).toHaveLength(50)
    expect(host.querySelector('.nav-now-item')!.getAttribute('data-address')).toBe('page.now-2026-12-22')
    expect(host.querySelector('.nav-item.is-active')!.getAttribute('data-address')).toBe('page.issue-0-thoughts')
  })

  it('writes an open for Now when this device has nothing on screen yet, so Jah knows what is shown', async () => {
    const mock = createMockDaemon({ now: () => new Date('2026-12-22T18:00:00-03:00'), device: 'studio' })
    const api = createHttpApi({ fetch: mock.fetch, WebSocket: mock.WebSocket, fileUrl: mock.fileUrl })
    const host = document.createElement('div')
    document.body.append(host)
    const n = mock.state.acts.length
    const shell = mountShell(host, { api, now: mock.now, iso: (d) => isoWithOffset(d, -180), idleMs: 20, history: false, storage: null })
    shells.push(shell)
    await shell.ready
    expect(shell.main.address).toBe('page.now-2026-12-22')
    await until(() => mock.state.acts.length > n)
    expect(mock.state.acts.slice(n).map((a) => [a.op, a.at, a.view])).toEqual([['open', 'page.now-2026-12-22', 'studio.main']])
  })

  it('opens Now from the navigator, writes open, and saves typing after a pause', async () => {
    const { shell, mock, host } = await boot()
    const before = mock.state.acts.length
    host.querySelector<HTMLButtonElement>('.nav-now-item')!.click()
    await until(() => shell.main.view?.id === 'page.now-2026-12-22')
    expect(opsSince(mock, before)).toEqual(['open page.now-2026-12-22'])
    const editor = editorIn(host)
    editor.commands.insertContentAt(after(editor, 'own story'), ' soon')
    await until(() => mock.state.acts.at(-1)!.op === 'edit')
    expect(mock.state.pages.get('page.now-2026-12-22')!.markdown).toContain('own story soon ^n8d2')
    expect(mock.state.acts.at(-1)).toMatchObject({ actor: 'principal', via: 'writer@mac', op: 'edit', at: 'page.now-2026-12-22#^n8d2', after: "Thesis should invite everyone's own story soon" })
    expect(shell.main.pageSaver!.state).toBe('saved')
  })

  it('switches the main pane from the writer to the reader through the header', async () => {
    const { host } = await boot()
    const alts = [...host.querySelectorAll<HTMLButtonElement>('[data-pane="main"] .pane-alt')]
    // The page's `in` names demo, whose outline interface leads.
    expect(alts.map((b) => b.textContent)).toEqual(['outline', 'writer', 'reader', 'fields'])
    alts.find((b) => b.textContent === 'reader')!.click()
    await until(() => host.querySelector('[data-pane="main"] .pane-content')!.getAttribute('data-renderer') === 'reader')
    expect(host.querySelector('[data-pane="main"] [data-renderer="reader"]')).not.toBeNull()
    expect(host.querySelector('[data-pane="main"] .pane-alt.is-current')!.textContent).toBe('reader')
  })

  it('a renderer path or unknown name opens in fields (Q13)', async () => {
    const { shell, api } = await boot()
    const real = api.instance
    api.instance = async (address) => {
      const view = await real(address)
      return address === 'task.demo.walk_demo' ? { ...view, interface: { id: 'interface.search', renderer: 'types/search-interface/build.py', alternatives: [] } } : view
    }
    await shell.open('task.demo.walk_demo')
    expect(shell.main.el.querySelector('.pane-content')!.getAttribute('data-renderer')).toBe('fields')
  })
})

describe('chips', () => {
  it('shows the open suggestion beside Now and accepts it', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('page.now-2026-12-22')
    const chips = host.querySelectorAll('[data-pane="main"] .chip')
    expect(chips).toHaveLength(1)
    expect(chips[0].getAttribute('data-ref')).toBe('2026-12-22.8')
    chips[0].querySelector<HTMLButtonElement>('.chip-label')!.click()
    chips[0].querySelector<HTMLButtonElement>('[data-act="accept"]')!.click()
    await until(() => host.querySelectorAll('[data-pane="main"] .chip').length === 0)
    expect(mock.state.acts.at(-1)).toMatchObject({ actor: 'principal', op: 'accept', ref: '2026-12-22.8' })
    expect(mock.state.pages.get('page.now-2026-12-22')!.markdown).toContain('project.demo:')
    await until(() => (shell.main.view?.fields.in as Record<string, unknown> | undefined)?.['project.demo'] !== undefined)
  })

  it('shows at most three on a page with four, and the fourth after one is rejected', async () => {
    const { shell, host } = await boot({ demoSuggestions: true })
    await until(() => (shell.current()?.open_suggestions ?? []).length === 5)
    await until(() => host.querySelectorAll('[data-pane="main"] .chip').length === 3)
    const first = host.querySelector('[data-pane="main"] .chip')!
    const ids = () => [...host.querySelectorAll('[data-pane="main"] .chip')].map((c) => c.getAttribute('data-ref'))
    const shown = ids()
    first.querySelector<HTMLButtonElement>('[data-act="reject"]')!.click()
    await until(() => !ids().includes(shown[0]) && ids().length === 3)
    expect(ids()).not.toContain(shown[0])
  })

  it('a suggestion from Jah appears live', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('page.demo-notes')
    expect(host.querySelectorAll('[data-pane="main"] .chip')).toHaveLength(0)
    await mock.agent.act({ via: 'claude-code', op: 'suggest', at: 'page.demo-notes#^d1a2', act: { op: 'edit', at: 'page.demo-notes#^d1a2', before: 'Outline the demo flow', after: 'Outline the demo' }, why: 'Shorter.' })
    await until(() => host.querySelectorAll('[data-pane="main"] .chip').length === 1)
  })
})

describe('sessions from a workflow button', () => {
  it('from Now: asks for the context, defaulting to the most recent project, and opens the session on the side', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('page.now-2026-12-22')
    const button = host.querySelector<HTMLButtonElement>('[data-pane="main"] [data-action="workflow.personal.place_blocks"]')!
    expect(button.textContent).toContain('Place blocks')
    button.click()
    await until(() => !!host.querySelector('[data-pane="side"] .session-form'))
    const form = host.querySelector<HTMLFormElement>('[data-pane="side"] .session-form')!
    const context = form.querySelector<HTMLSelectElement>('select[name="context"]')!
    // Personal, then every project, the nested one too.
    expect([...context.options].map((o) => o.value)).toEqual(['personal.main', 'project.demo', 'project.club'])
    expect(context.value).toBe('project.demo')
    form.querySelector<HTMLButtonElement>('[data-host="claude-code"]')!.click()
    form.querySelector<HTMLButtonElement>('button[type="submit"]')!.click()
    await until(() => shell.side.address === 'session.demo.2026-12-22-002' && !!shell.side.view)
    expect(mock.state.sessions.get('session.demo.2026-12-22-002')).toMatchObject({ host: 'claude-code', context: 'project.demo', target: 'page.now-2026-12-22', workflow_id: 'workflow.personal.place_blocks' })
    expect(host.querySelector('[data-pane="side"] .pane-content')!.getAttribute('data-renderer')).toBe('session')
    const ops = mock.state.acts.slice(50).map((a) => `${a.op} ${a.at}`)
    expect(ops).toEqual(['open page.now-2026-12-22', 'close context.demo', 'start session.demo.2026-12-22-002', 'open session.demo.2026-12-22-002'])
  })

  it("takes the context from the page's in, a nested project included: no context question", async () => {
    const { shell, api, mock, host } = await boot()
    const page = await api.createPage({ title: 'Club agenda', in: ['project.club'] })
    await shell.open(page.id)
    host.querySelector<HTMLButtonElement>('[data-pane="main"] [data-action="workflow.personal.place_blocks"]')!.click()
    await until(() => !!host.querySelector('[data-pane="side"] .session-form'))
    expect(host.querySelector('[data-pane="side"] select[name="context"]')).toBeNull()
    host.querySelector<HTMLButtonElement>('[data-pane="side"] button[type="submit"]')!.click()
    await until(() => shell.side.address === 'session.club.2026-12-22-001')
    expect(mock.state.sessions.get('session.club.2026-12-22-001')).toMatchObject({ context: 'project.club', target: page.id })
  })

  it('inside a project: no context question', async () => {
    const { shell, host } = await boot()
    await shell.open('page.demo-notes')
    host.querySelector<HTMLButtonElement>('[data-action="workflow.demo.expand_page"]')!.click()
    await until(() => !!host.querySelector('[data-pane="side"] .session-form'))
    expect(host.querySelector('[data-pane="side"] select[name="context"]')).toBeNull()
  })
})

describe('the navigator', () => {
  it('folds a virtual group on a click and never asks the daemon for it', async () => {
    const { api, host } = await boot()
    const asked: string[] = []
    const real = api.instance
    api.instance = (address) => {
      asked.push(address)
      return real(address)
    }
    const group = () => host.querySelector<HTMLButtonElement>('.nav-item[data-address="project.demo/task"]')!
    expect(group().dataset.virtual).toBe('true')
    const shown = () => !!host.querySelector('.nav-item[data-address="task.demo.walk_demo"]')
    expect(shown()).toBe(false)
    group().click()
    expect(shown()).toBe(true)
    group().click()
    expect(shown()).toBe(false)
    expect(asked).toEqual([])
    // An instance's click does ask.
    group().click()
    host.querySelector<HTMLButtonElement>('.nav-item[data-address="task.demo.walk_demo"]')!.click()
    await until(() => asked.includes('task.demo.walk_demo'))
  })

  it('opens a session from the tree in the side pane, by its type', async () => {
    const { shell, host } = await boot()
    host.querySelector<HTMLButtonElement>('.nav-item[data-address="project.demo/session"]')!.click()
    host.querySelector<HTMLButtonElement>('.nav-item[data-address="session.demo.2026-12-22-001"]')!.click()
    await until(() => shell.side.view?.id === 'session.demo.2026-12-22-001')
    expect(shell.main.address).toBe('page.issue-0-thoughts')
  })

  it("the session panel shows its host and status, from sessions.get (the view's fields do not say)", async () => {
    const { shell, host, api } = await boot()
    const asked: string[] = []
    const get = api.sessions.get
    api.sessions.get = (id) => {
      asked.push(id)
      return get(id)
    }
    const meta = () => host.querySelector('[data-pane="side"] .session-meta')?.textContent ?? ''
    await shell.open('session.demo.2026-12-22-001', 'side')
    expect(shell.side.view!.fields.host).toBeUndefined()
    await until(() => meta().startsWith('codex'))
    expect(meta()).toBe('codex · idle · session.demo.2026-12-22-001')
    expect(asked).toEqual(['session.demo.2026-12-22-001'])
    await shell.open('session.club.2026-12-20-001', 'side')
    await until(() => meta().startsWith('claude'))
    expect(host.querySelector('[data-pane="side"] .jah-session')!.getAttribute('data-host')).toBe('claude-code')
  })

  it('a directory opens as a table of its items, with columns from item_fields', async () => {
    const { shell, host } = await boot()
    await shell.open('directory.tasks.items')
    const table = () => host.querySelector('[data-pane="main"] .collection-table')
    await until(() => !!table())
    expect(host.querySelector('[data-pane="main"] .jah-collection')!.getAttribute('data-layout')).toBe('table')
    const heads = [...table()!.querySelectorAll('th button')].map((b) => b.getAttribute('data-sort'))
    // status, priority, scope, in, session: the declared scalars; description is kept in its own file.
    expect(heads).toEqual(['title', 'status', 'priority', 'scope', 'in', 'session'])
    const rows = [...table()!.querySelectorAll('tbody tr')]
    expect(rows.map((r) => r.getAttribute('data-address'))).toEqual(['task.demo.collect_feedback', 'task.demo.walk_demo'])
    expect(rows[1].querySelector('[data-field="status"]')!.textContent).toBe('in_progress')
    // An item opens on a click, as any jah: link.
    rows[1].querySelector<HTMLAnchorElement>('a.collection-item')!.click()
    await until(() => shell.main.view?.id === 'task.demo.walk_demo')
  })
})

describe('following', () => {
  it('opens what Jah opens on this device', async () => {
    const { shell, mock } = await boot()
    await mock.agent.act({ via: 'claude-code', op: 'open', at: 'page.demo-notes', view: 'mac.side' })
    await until(() => shell.side.view?.id === 'page.demo-notes')
    await mock.agent.act({ via: 'claude-code', op: 'open', at: 'page.demo-notes', view: 'other.main' })
    expect(shell.main.address).toBe('page.issue-0-thoughts')
  })

  it('follows a jah: link from the writer', async () => {
    const { shell, host } = await boot()
    const root = host.querySelector('[data-pane="main"] .jah-writer')!
    root.dispatchEvent(new CustomEvent('jah:open', { bubbles: true, detail: { href: 'jah:page.demo-notes#^d1a2', id: 'page.demo-notes', block: 'd1a2' } }))
    await until(() => shell.main.view?.id === 'page.demo-notes')
  })

  it('reloads a page changed outside, and keeps text that is not saved yet as a conflict', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('page.demo-notes')
    const file = mock.state.pages.get('page.demo-notes')!.markdown
    await mock.editOutside('page.demo-notes', file.replace('Collect feedback after the walk', 'Collect feedback'))
    await until(() => !!shell.main.view?.content?.includes('- Collect feedback ^d3b4'))
    expect(host.querySelector('[data-pane="main"] .ProseMirror')!.textContent).toContain('Collect feedback')
    // Now type, and let the file change before the save.
    const editor = editorIn(host)
    editor.commands.insertContentAt(after(editor, 'time each step'), '!')
    await mock.editOutside('page.demo-notes', mock.state.pages.get('page.demo-notes')!.markdown + '- from vim\n')
    await until(() => shell.main.pageSaver!.state === 'conflict')
    expect(host.querySelector('[data-pane="main"] .pane-conflict')).not.toBeNull()
    host.querySelector<HTMLButtonElement>('[data-pane="main"] [data-resolve="mine"]')!.click()
    await until(() => shell.main.pageSaver!.state === 'saved')
    expect(mock.state.pages.get('page.demo-notes')!.markdown).not.toContain('from vim')
    expect(mock.state.pages.get('page.demo-notes')!.markdown).toContain('time each step! ^e5f6')
  })
})

describe('ranges in code points', () => {
  /** A page whose emojis make UTF-16 offsets and code points differ (`emoji-page.ts`). */
  async function emojiPage(api: ShellApi): Promise<string> {
    const made = await api.createPage({ title: 'Emoji' })
    expect(made.id).toBe('page.emoji')
    const file = await api.page(made.id)
    await api.savePage(made.id, splitFrontmatter(file.markdown).head + splitFrontmatter(EMOJI_PAGE).body, file.hash)
    return made.id
  }

  /** Where scrollIntoView was called. */
  function scrolls(): { seen: Element[]; restore(): void } {
    const proto = HTMLElement.prototype as { scrollIntoView?: (arg?: unknown) => void }
    const before = proto.scrollIntoView
    const seen: Element[] = []
    proto.scrollIntoView = function (this: Element) {
      seen.push(this)
    }
    return {
      seen,
      restore() {
        proto.scrollIntoView = before
      },
    }
  }

  it('opening an address with a range scrolls to it and marks it: in a block, then in the body', async () => {
    const fake = fakeHighlights()
    const scroll = scrolls()
    try {
      const { shell, api, mock, host } = await boot()
      const id = await emojiPage(api)
      const n = mock.state.acts.length
      await shell.open(`${id}#^k3f9:${PY.k3f9Trajectory.join('-')}`)
      expect(fake.marks.get('jah-target-main')!.map((r) => r.toString())).toEqual(['trajectory'])
      expect(scroll.seen.at(-1)!.getAttribute('data-block-id')).toBe('k3f9')
      // The pane shows the page; the open act names the page, not the range.
      expect(opsSince(mock, n)).toEqual(['open page.emoji'])
      // Already open: only the scroll and the mark move.
      await shell.open(`${id}:${PY.bodyAhead.join('-')}`)
      expect(fake.marks.get('jah-target-main')!.map((r) => r.toString())).toEqual(['ahead'])
      expect(scroll.seen.at(-1)!.textContent).toContain('Thesis 🚀 ahead')
      expect(opsSince(mock, n)).toEqual(['open page.emoji'])
      // Another instance clears the mark.
      await shell.open('page.demo-notes')
      expect(fake.marks.has('jah-target-main')).toBe(false)
      expect(host.querySelector('[data-pane="main"] .ProseMirror')).not.toBeNull()
    } finally {
      scroll.restore()
      fake.restore()
    }
  })

  it('follows a jah: link with a range, and what Jah opens at a range', async () => {
    const fake = fakeHighlights()
    try {
      const { shell, api, mock, host } = await boot()
      const id = await emojiPage(api)
      const root = host.querySelector('[data-pane="main"] .jah-writer')!
      root.dispatchEvent(new CustomEvent('jah:open', { bubbles: true, detail: { href: `jah:${id}:${PY.bodyCallLast.join('-')}`, id, block: null } }))
      await until(() => shell.main.view?.id === id && fake.marks.has('jah-target-main'))
      const [call] = fake.marks.get('jah-target-main')!
      expect(call.toString()).toBe('call')
      expect(call.startContainer.parentElement!.closest('li')!.textContent).toBe('the call again')
      await mock.agent.act({ via: 'claude-code', op: 'open', at: `${id}#^k3f9:4-14`, view: 'mac.side' })
      await until(() => shell.side.view?.id === id && fake.marks.has('jah-target-side'))
      expect(fake.marks.get('jah-target-side')!.map((r) => r.toString())).toEqual(['trajectory'])
    } finally {
      fake.restore()
    }
  })

  it('a selection in the writer after emojis is named in code points, as pages.lib counts', async () => {
    const { shell, api, host } = await boot()
    const id = await emojiPage(api)
    await shell.open(id)
    const content = host.querySelector('[data-pane="main"] .pane-content')!
    const target = { target: id, content: shell.main.view!.content }
    expect(selectionAddress(content, selectText(content, 'trajectory'), target)).toBe(`${id}#^k3f9:${PY.k3f9Trajectory.join('-')}`)
    expect(selectionAddress(content, selectText(content, 'ahead'), target)).toBe(`${id}:${PY.bodyAhead.join('-')}`)
    expect(selectionAddress(content, selectText(content, 'call', 1), target)).toBe(`${id}:${PY.bodyCallLast.join('-')}`)
    document.getSelection()!.removeAllRanges()
  })
})

describe('Now that does not exist yet', () => {
  it('opens empty and is created by the first save', async () => {
    const { shell, mock, host } = await boot({ now: () => new Date('2026-12-23T09:30:00-03:00') })
    host.querySelector<HTMLButtonElement>('.nav-now-item')!.click()
    await until(() => shell.main.view?.id === 'page.now-2026-12-23')
    expect(mock.state.pages.has('page.now-2026-12-23')).toBe(false)
    editorIn(host).commands.insertContentAt(1, 'first thing today')
    await until(() => mock.state.pages.has('page.now-2026-12-23'))
    expect(mock.state.pages.get('page.now-2026-12-23')!.markdown).toBe('---\nid: page.now-2026-12-23\ntype: page\ntitle: "2026-12-23"\ncreated: 2026-12-23T09:30-03:00\n---\n\nfirst thing today\n')
    await until(() => (shell.main.view?.actions ?? []).length > 0)
    // The create act refreshes the tree: the new page shows under Now.
    host.querySelector<HTMLButtonElement>('.nav-twisty[aria-label="unfold Now"]')?.click()
    await until(() => !!host.querySelector('.nav-list .nav-item[data-address="page.now-2026-12-23"]'))
  })
})

describe('helpers', () => {
  it('actIdBefore steps back one, across a day', () => {
    expect(actIdBefore('2026-12-22.8')).toBe('2026-12-22.7')
    expect(actIdBefore('2026-12-22.1')).toBe('2026-12-21.999999')
    expect(actIdBefore('2027-01-01.1')).toBe('2026-12-31.999999')
  })

  it('deviceFrom: the one device current.yaml knows', () => {
    expect(deviceFrom({ views: { mac: {} } }, null)).toBe('mac')
  })

  it("deviceFrom: the daemon's device before the guesses, after what was set by hand", () => {
    expect(deviceFrom({ device: 'studio', views: { mac: {} } }, null)).toBe('studio')
    expect(deviceFrom({ device: 'studio' }, null)).toBe('studio')
    expect(deviceFrom({ device: 'studio' }, { getItem: (k) => (k === 'jah.device' ? 'laptop' : null) })).toBe('laptop')
    expect(deviceFrom({ device: 'my mac!' }, null)).toBe('my-mac-')
  })
})

describe('the device', () => {
  it("names this browser's acts after the daemon's machine, from GET /api/current", async () => {
    const mock = createMockDaemon({ now: () => new Date('2026-12-22T18:00:00-03:00'), device: 'studio' })
    const api = createHttpApi({ fetch: mock.fetch, WebSocket: mock.WebSocket, fileUrl: mock.fileUrl })
    // current.yaml's one device is `mac`; the daemon says `studio`.
    expect(Object.keys(mock.state.current.views ?? {})).toEqual(['mac'])
    const host = document.createElement('div')
    document.body.append(host)
    const shell = mountShell(host, { api, now: mock.now, iso: (d) => isoWithOffset(d, -180), idleMs: 20, history: false, storage: null })
    shells.push(shell)
    await shell.ready
    expect(shell.device).toBe('studio')
    const n = mock.state.acts.length
    await shell.open('page.demo-notes')
    expect(mock.state.acts.slice(n).map((a) => [a.op, a.view, a.via])).toEqual([['open', 'studio.main', 'writer@studio']])
  })
})

describe('when Jah goes away and comes back', () => {
  it('says so, keeps what is written, and sends it by itself on the way back', async () => {
    const mock = createMockDaemon({ now: () => new Date('2026-12-22T18:00:00-03:00') })
    const base = createHttpApi({ fetch: mock.fetch, WebSocket: mock.WebSocket, fileUrl: mock.fileUrl })
    let emit: Parameters<ShellApi['subscribe']>[0] = () => {}
    let away: (() => Error) | null = null
    let newVersion = ''
    const through = <A extends unknown[], R>(fn: (...args: A) => Promise<R>) => async (...args: A): Promise<R> => {
      if (away) throw away()
      return fn(...args)
    }
    const api: ShellApi = {
      ...base,
      savePage: through(base.savePage),
      current: through(async () => ({ ...(await base.current()), ...(newVersion ? { version: newVersion } : {}) })),
      subscribe: (fn) => {
        emit = fn
        return base.subscribe(fn)
      },
    }
    const host = document.createElement('div')
    document.body.append(host)
    const shell = mountShell(host, { api, device: 'mac', now: mock.now, iso: (d) => isoWithOffset(d, -180), idleMs: 20, history: false, storage: null })
    shells.push(shell)
    await shell.ready
    const notice = host.querySelector<HTMLElement>('.shell-notice')!
    const page = 'page.issue-0-thoughts'
    const before = (await base.page(page)).markdown
    expect(notice.hidden).toBe(true)

    away = () => new TypeError('Failed to fetch')
    emit({ type: 'connection', state: 'closed' })
    const editor = editorIn(host)
    editor.commands.insertContentAt(after(editor, 'trajectory'), ' kept')
    await until(() => /not saved/.test(host.querySelector('[data-pane="main"] .pane-state')!.textContent ?? ''))
    expect(notice.textContent).toBe('Jah is not answering; what you write waits here')
    expect(host.querySelector('.nav-live')!.textContent).toBe('○ not connected')
    expect((await base.page(page)).markdown).toBe(before)

    away = () => new ApiError(401, { error: 'no credential' })
    emit({ type: 'connection', state: 'closed' })
    await until(() => /not signed in to Jah/.test(notice.textContent ?? ''))

    away = null
    emit({ type: 'connection', state: 'open' })
    await until(() => host.querySelector('[data-pane="main"] .pane-state')!.textContent === 'saved')
    expect((await base.page(page)).markdown).toContain('trajectory kept')
    expect(notice.hidden).toBe(true)
    expect(host.querySelector('.nav-live')!.textContent).toBe('● live')
    expect(host.querySelector('[data-pane="main"] .ProseMirror')!.textContent).toContain('trajectory kept')

    // The next time it is another version: this page is from before the update.
    emit({ type: 'connection', state: 'closed' })
    newVersion = '1.0.1'
    emit({ type: 'connection', state: 'open' })
    await until(() => /Jah was updated: reload/.test(notice.textContent ?? ''))
  })
})

describe('a new page', () => {
  const title = (host: HTMLElement) => host.querySelector<HTMLElement>('[data-pane="main"] .new-page .writer-title')
  const key = (el: HTMLElement, k: string, more: KeyboardEventInit = {}) => el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...more }))

  it('is written title first, made in the open project, and opens ready to write', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('project.demo')
    host.querySelector<HTMLButtonElement>('.nav-new')!.click()
    await until(() => !!title(host))
    expect(host.querySelector('.new-page-hint')!.textContent).toContain('a new page in Demo')
    const pages = mock.state.pages.size
    title(host)!.textContent = 'River notes'
    key(title(host)!, 'Enter', { isComposing: true }) // an input method's own Enter
    expect(mock.state.pages.size).toBe(pages)
    key(title(host)!, 'Enter')
    await until(() => shell.main.address === 'page.river-notes' && !!shell.main.view)
    expect(shell.main.view!.fields.in).toEqual(['project.demo'])
    await until(() => !!host.querySelector('.nav-item[data-address="page.river-notes"]') || !!host.querySelector('.nav-item[data-address="project.demo/page"]'))
  })

  it('keeps what is written while the page is being made, and puts it in the page', async () => {
    const { shell, api, mock, host } = await boot()
    const real = api.createPage
    let go: () => void = () => {}
    api.createPage = async (p) => {
      await new Promise<void>((r) => (go = r))
      return real(p)
    }
    const begin = async (name: string, words: string) => {
      shell.newPage()
      await until(() => document.activeElement === title(host) && !!title(host))
      title(host)!.textContent = name
      key(title(host)!, 'Enter')
      const body = host.querySelector<HTMLTextAreaElement>('.new-page-body')!
      expect(document.activeElement).toBe(body)
      body.value = words
    }
    await begin('Fast', '# not a title\nsecond')
    go()
    await until(() => shell.main.address === 'page.fast' && !!shell.main.view)
    await until(() => /second/.test(mock.state.pages.get('page.fast')!.markdown))
    expect(splitFrontmatter(mock.state.pages.get('page.fast')!.markdown).body).toBe('\n\\# not a title\n\nsecond\n')
    // Left for another page before it was made: the words are in it all the same.
    await begin('Left', 'my words')
    await shell.open('page.demo-notes')
    go()
    await until(() => /my words/.test(mock.state.pages.get('page.left')?.markdown ?? ''))
    expect(shell.main.address).toBe('page.demo-notes')
  })

  it('from Now belongs to personal; Escape makes nothing and goes back', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('page.now-2026-12-22')
    const pages = mock.state.pages.size
    shell.newPage()
    await until(() => !!title(host))
    expect(host.querySelector('.new-page-hint')!.textContent).toContain('a new page in personal')
    title(host)!.textContent = 'never mind'
    key(title(host)!, 'Escape')
    await until(() => shell.main.address === 'page.now-2026-12-22')
    expect(mock.state.pages.size).toBe(pages)
  })

  it('a title left for another page is kept, and does not take the screen back', async () => {
    const { shell, mock, host } = await boot()
    shell.newPage()
    await until(() => !!title(host))
    title(host)!.textContent = 'Kept'
    title(host)!.dispatchEvent(new FocusEvent('blur'))
    await shell.open('page.demo-notes')
    await until(() => mock.state.pages.has('page.kept'))
    await new Promise((r) => setTimeout(r, 30))
    expect(shell.main.address).toBe('page.demo-notes')
  })
})

describe('placing a page by dragging it', () => {
  const at = (el: Element, type: string, x: number, y: number) => el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0 }))

  async function dragged(to: string) {
    const all = await boot()
    const { api, host, mock } = all
    await api.createPage({ title: 'Loose page', body: 'Its words.' })
    await until(() => !!host.querySelector('.nav-item[data-address="page.loose-page"]') || !!host.querySelector('.nav-item[data-address="personal.main/page"]'))
    if (!host.querySelector('.nav-item[data-address="page.loose-page"]')) host.querySelector<HTMLButtonElement>('.nav-item[data-address="personal.main/page"]')!.click()
    const page = host.querySelector('.nav-item[data-address="page.loose-page"]')!
    const target = host.querySelector(`li[data-context="${to}"] .nav-item`)!
    at(page, 'mousedown', 10, 10)
    at(page, 'mousemove', 12, 11) // not a drag yet
    expect(document.querySelector('.nav-ghost')).toBeNull()
    at(target, 'mousemove', 40, 90)
    return { ...all, target, page, text: () => mock.state.pages.get('page.loose-page')!.markdown }
  }

  it('moves it to the project it is dropped on, keeps its words, and can be undone', async () => {
    const { host, target, text } = await dragged('project.demo')
    expect(document.querySelector('.nav-ghost')!.textContent).toBe('Loose page')
    expect(host.querySelector('li.is-over')!.getAttribute('data-context')).toBe('project.demo')
    const before = text()
    at(target, 'mouseup', 40, 90)
    expect(document.querySelector('.nav-ghost')).toBeNull()
    await until(() => /^in:\s*-\s*project\.demo$/m.test(text()))
    expect(text()).toContain('Its words.')
    const notice = host.querySelector<HTMLElement>('.shell-notice')!
    await until(() => !notice.hidden)
    expect(notice.textContent).toContain('“Loose page” is in Demo now')
    notice.querySelector('button')!.click()
    await until(() => text() === before)
    await until(() => notice.hidden)
  })

  it('dropped on its own context, or let go with Escape, stays', async () => {
    const own = await dragged('personal.main')
    expect(own.host.querySelector('li.is-over')).toBeNull()
    const before = own.text()
    at(own.target, 'mouseup', 40, 90)
    expect(own.text()).toBe(before)
    at(own.page, 'mousedown', 10, 10)
    const demo = own.host.querySelector('li[data-context="project.demo"] .nav-item')!
    at(demo, 'mousemove', 40, 90)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    at(demo, 'mouseup', 40, 90)
    await new Promise((r) => setTimeout(r, 20))
    expect(own.text()).toBe(before)
  })
})

describe('starting a chat', () => {
  const form = (host: HTMLElement) => host.querySelector<HTMLFormElement>('[data-pane="side"] .session-form')
  const chat = (host: HTMLElement, pane = 'main') => host.querySelector<HTMLButtonElement>(`[data-pane="${pane}"] .pane-chat`)!

  it('from anything that is open, about it, in its project', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('task.demo.walk_demo')
    expect(chat(host).hidden).toBe(false)
    chat(host).click()
    await until(() => !!form(host))
    expect(form(host)!.querySelector('select')).toBeNull()
    const prompt = form(host)!.querySelector('textarea')!
    expect(prompt.value).toBe('')
    prompt.value = 'What is left here?'
    form(host)!.requestSubmit()
    await until(() => !!shell.side.view)
    expect(mock.state.sessions.get(shell.side.address!)).toMatchObject({ target: 'task.demo.walk_demo', context: 'project.demo' })
    expect(mock.state.sessions.get(shell.side.address!)!.workflow_id).toBeUndefined()
    // A session has its own box to write in.
    expect(chat(host, 'side').hidden).toBe(true)
  })

  it('from a Now page nobody wrote in: no target, since there is no file yet', async () => {
    const { shell, mock, host } = await boot({ now: () => new Date('2026-12-23T09:00:00-03:00') })
    await shell.open('page.now-2026-12-23')
    chat(host).click()
    await until(() => !!form(host))
    form(host)!.querySelector('textarea')!.value = 'Hello'
    form(host)!.querySelector('select')!.value = 'personal.main'
    form(host)!.requestSubmit()
    await until(() => !!shell.side.view)
    const s = mock.state.sessions.get(shell.side.address!)!
    expect(s.target).toBeUndefined()
    expect(s.context).toBe('personal.main')
  })

  it('a workflow that names nothing to work on is offered on its project, the rest behind "more"', async () => {
    const { shell, host } = await boot()
    await shell.open('project.demo')
    const head = host.querySelector('[data-pane="main"] .pane-actions')!
    expect([...head.querySelectorAll('.pane-action')].map((b) => b.textContent)).toEqual(['▸Weekly review', '▸Invite people', '▸Write the report'])
    const more = head.querySelector<HTMLButtonElement>('.menu-wrap > button')!
    expect(more.textContent).toBe('2 more ▾')
    more.click()
    head.querySelector<HTMLButtonElement>('.menu-item[data-action="workflow.demo.budget"]')!.click()
    expect(head.querySelector('.menu')).toBeNull()
    await until(() => !!form(host))
    expect(form(host)!.querySelector('textarea')!.value).toBe('Check the budget: Demo.')
  })

  it('a workflow page runs its workflow, in its own project, on nothing', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('workflow.demo.weekly')
    const run = host.querySelector<HTMLButtonElement>('[data-pane="main"] .pane-action')!
    expect(run.textContent).toBe('▸run')
    run.click()
    await until(() => !!form(host))
    form(host)!.requestSubmit()
    await until(() => !!shell.side.view)
    const s = mock.state.sessions.get(shell.side.address!)!
    expect(s).toMatchObject({ workflow_id: 'workflow.demo.weekly', context: 'project.demo' })
    expect(s.target).toBeUndefined()
  })

  it('a signed-out host offers its sign-in, and starts once it is signed in', async () => {
    const { shell, mock, host } = await boot()
    mock.setSignedIn('claude-code', false)
    await shell.open('page.demo-notes')
    chat(host).click()
    await until(() => !!form(host))
    const claude = form(host)!.querySelector<HTMLButtonElement>('[data-host="claude-code"]')!
    await new Promise((r) => setTimeout(r, 20))
    claude.click()
    const start = form(host)!.querySelector<HTMLButtonElement>('button[type="submit"]')!
    expect(start.disabled).toBe(true)
    const line = form(host)!.querySelector('.sign-in')!
    expect(line.textContent).toContain('Claude Code is not signed in on this Mac.')
    line.querySelector('button')!.click()
    await until(() => /Finish signing in/.test(line.textContent ?? ''))
    mock.setSignedIn('claude-code', true)
    await until(() => !start.disabled, 3000)
    expect(line.textContent).toBe('Claude Code is signed in.')
  })
})

describe('live and read-only', () => {
  it('says what can be written in', async () => {
    const { shell, host } = await boot()
    const state = () => host.querySelector('[data-pane="main"] .pane-state')!.textContent
    expect(host.querySelector('.nav-live')!.textContent).toBe('● live')
    await shell.open('page.demo-notes')
    expect(state()).toBe('saved')
    await shell.open('project.demo')
    expect(state()).toBe('read-only')
    await shell.open('page.demo-notes')
    host.querySelector<HTMLButtonElement>('[data-pane="main"] [data-interface="interface.reader"], [data-pane="main"] .pane-alts button:last-of-type')!.click()
    await until(() => state() === 'read-only')
  })
})
