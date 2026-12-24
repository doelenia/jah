// @vitest-environment happy-dom
// The shell on the mock daemon, through the real client and the real writer:
// the screen restores; Now opens from the navigator and takes typing; the
// header switches writer to reader; a chip is accepted; a workflow button on
// Now asks for a project and starts a session in the side pane; Jah's opens
// are followed. The project of an instance comes from its `in`; the shell
// builds no path and reads nothing into a session id.

import { afterEach, describe, expect, it } from 'vitest'
import { createHttpApi } from '../api/http'
import { createMockDaemon, type MockDaemonOptions } from '../mock'
import { isoWithOffset } from '../util/time'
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
  it('from Now: asks for the project, defaulting to the most recent, and opens the session on the side', async () => {
    const { shell, mock, host } = await boot()
    await shell.open('page.now-2026-12-22')
    const button = host.querySelector<HTMLButtonElement>('[data-pane="main"] [data-action="workflow.personal.place_blocks"]')!
    expect(button.textContent).toContain('Place blocks')
    button.click()
    await until(() => !!host.querySelector('[data-pane="side"] .session-form'))
    const form = host.querySelector<HTMLFormElement>('[data-pane="side"] .session-form')!
    const project = form.querySelector<HTMLSelectElement>('select[name="project"]')!
    // Every project, the nested one too.
    expect([...project.options].map((o) => o.value)).toEqual(['project.demo', 'project.club'])
    expect(project.value).toBe('project.demo')
    form.querySelector<HTMLButtonElement>('[data-host="claude-code"]')!.click()
    form.querySelector<HTMLButtonElement>('button[type="submit"]')!.click()
    await until(() => shell.side.address === 'session.demo.2026-12-22-002' && !!shell.side.view)
    expect(mock.state.sessions.get('session.demo.2026-12-22-002')).toMatchObject({ host: 'claude-code', project: 'project.demo', target: 'page.now-2026-12-22', workflow_id: 'workflow.personal.place_blocks' })
    expect(host.querySelector('[data-pane="side"] .pane-content')!.getAttribute('data-renderer')).toBe('session')
    const ops = mock.state.acts.slice(50).map((a) => `${a.op} ${a.at}`)
    expect(ops).toEqual(['open page.now-2026-12-22', 'close context.demo', 'start session.demo.2026-12-22-002', 'open session.demo.2026-12-22-002'])
  })

  it("takes the project from the page's in, a nested project included: no project question", async () => {
    const { shell, api, mock, host } = await boot()
    const page = await api.createPage({ title: 'Club agenda', in: ['project.club'] })
    await shell.open(page.id)
    host.querySelector<HTMLButtonElement>('[data-pane="main"] [data-action="workflow.personal.place_blocks"]')!.click()
    await until(() => !!host.querySelector('[data-pane="side"] .session-form'))
    expect(host.querySelector('[data-pane="side"] select[name="project"]')).toBeNull()
    host.querySelector<HTMLButtonElement>('[data-pane="side"] button[type="submit"]')!.click()
    await until(() => shell.side.address === 'session.club.2026-12-22-001')
    expect(mock.state.sessions.get('session.club.2026-12-22-001')).toMatchObject({ project: 'project.club', target: page.id })
  })

  it('inside a project: no project question', async () => {
    const { shell, host } = await boot()
    await shell.open('page.demo-notes')
    host.querySelector<HTMLButtonElement>('[data-action="workflow.demo.expand_page"]')!.click()
    await until(() => !!host.querySelector('[data-pane="side"] .session-form'))
    expect(host.querySelector('[data-pane="side"] select[name="project"]')).toBeNull()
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
})
