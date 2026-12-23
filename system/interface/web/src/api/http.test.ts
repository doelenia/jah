// The client against the mock daemon: every route of `api.md` the shell and
// the renderers use, its errors, the credential rules the mock enforces, and
// `/ws?role=ui` (events, reconnecting).

import { describe, expect, it } from 'vitest'
import { createMockDaemon, type MockDaemonOptions } from '../mock'
import type { SessionEvent } from '../renderers/types'
import { createHttpApi } from './http'
import { ApiError, type ShellEvent } from './types'

function setup(options: MockDaemonOptions = {}) {
  const mock = createMockDaemon({ now: () => new Date('2026-12-22T18:00:00-03:00'), ...options })
  const api = createHttpApi({ fetch: mock.fetch, WebSocket: mock.WebSocket, reconnect: { min: 5, max: 20 } })
  return { mock, api }
}

async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

async function until(pred: () => boolean, ms = 1000): Promise<void> {
  const end = Date.now() + ms
  while (!pred()) {
    if (Date.now() > end) throw new Error('timed out')
    await new Promise((r) => setTimeout(r, 2))
  }
}

async function rejection(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p
  } catch (e) {
    if (e instanceof ApiError) return e
    throw e
  }
  throw new Error('expected an ApiError')
}

describe('reading', () => {
  it('tree: Now on top, then personal, then each project', async () => {
    const { api } = setup()
    const tree = await api.tree()
    expect(tree.now).toBe('page.now-2026-12-22')
    expect(tree.roots.map((r) => r.address)).toEqual(['personal.main', 'project.demo'])
    const pages = tree.roots[0].children!.find((c) => c.address === 'directory.pages.personal')!
    expect(pages.children!.map((c) => c.address)).toEqual(['page.issue-0-thoughts'])
  })

  it('instance: an InstanceView with its interface, alternatives and actions', async () => {
    const { api } = setup()
    const view = await api.instance('page.demo-notes')
    expect(view).toMatchObject({ address: 'page.demo-notes', id: 'page.demo-notes', type: 'type.page', path: 'projects/demo/pages/demo-notes.md' })
    expect(view.interface).toMatchObject({ id: 'interface.outline', renderer: 'writer', options: { mode: 'outline' } })
    expect(view.interface.alternatives.map((a) => a.id)).toEqual(['interface.writer', 'interface.reader', 'interface.fields'])
    expect(view.actions.map((a) => a.id)).toEqual(['workflow.demo.expand_page', 'workflow.personal.place_blocks'])
    expect(view.content).toContain('# Demo notes')
    const ctx = await api.instance('context.demo')
    expect(ctx.interface.renderer).toBe('reader')
    const dir = await api.instance('directory.pages.demo')
    expect(dir.interface.renderer).toBe('collection')
  })

  it('instance: an unknown address is a 404', async () => {
    const { api } = setup()
    const e = await rejection(api.instance('page.nowhere'))
    expect(e.status).toBe(404)
    expect(e.body.error).toMatch(/unknown/)
  })

  it('page: the whole file and the SHA-256 of its bytes', async () => {
    const { api } = setup()
    const page = await api.page('page.issue-0-thoughts')
    expect(page.markdown.startsWith('---\nid: page.issue-0-thoughts\n')).toBe(true)
    expect(page.frontmatter).toMatchObject({ id: 'page.issue-0-thoughts', title: 'Issue 0 — thoughts' })
    expect(page.hash).toBe(await sha256(page.markdown))
  })

  it('document, search, current and activity', async () => {
    const { api } = setup()
    const doc = await api.document('context.demo')
    expect(doc).toMatchObject({ address: 'context.demo', path: 'projects/demo/context.md' })
    expect(doc.markdown.startsWith('# Demo')).toBe(true)
    const hits = await api.search('demo')
    expect(hits.map((h) => h.id)).toContain('page.demo-notes')
    expect(hits[0]).toEqual(expect.objectContaining({ id: expect.any(String), title: expect.any(String), type: expect.any(String), path: expect.any(String) }))
    const current = await api.current()
    expect(current.open_suggestions).toEqual(['2026-12-22.8'])
    expect(current.views?.mac?.main).toBe('page.issue-0-thoughts')
    const today = await api.activity()
    expect(today).toHaveLength(23)
    const since = await api.activity('2026-12-22.20')
    expect(since.map((a) => a.id)).toEqual(['2026-12-22.21', '2026-12-22.22', '2026-12-22.23'])
    const fromDayBefore = await api.activity('2026-12-21.999999')
    expect(fromDayBefore[0].id).toBe('2026-12-22.1')
  })

  it('files: served under the page\'s files/ only; fileUrl names the route', async () => {
    const { api, mock } = setup()
    expect(api.fileUrl('page.issue-0-thoughts', 'files/2026-12/9f2c1a.png')).toBe('/api/file?page_id=page.issue-0-thoughts&path=files%2F2026-12%2F9f2c1a.png')
    expect(api.fileUrl('page.x', 'https://example.com/a.png')).toBe('https://example.com/a.png')
    const ok = await mock.fetch(api.fileUrl('page.issue-0-thoughts', 'files/2026-12/9f2c1a.png'))
    expect(ok.status).toBe(200)
    expect(ok.headers.get('Content-Type')).toBe('image/png')
    const outside = await mock.fetch('/api/file?page_id=page.issue-0-thoughts&path=../issue-0-thoughts.md')
    expect(outside.status).toBe(403)
  })
})

describe('writing a page', () => {
  it('PUT with the hash writes the file and one act per changed block', async () => {
    const { api, mock } = setup()
    const page = await api.page('page.now-2026-12-22')
    const markdown = page.markdown.replace('Ask Lin about the demo date', 'Ask Lin about the demo date and time') + '- New line\n'
    const { hash } = await api.savePage('page.now-2026-12-22', markdown, page.hash, 'mac.main')
    expect(hash).toBe(await sha256(markdown))
    expect((await api.page('page.now-2026-12-22')).markdown).toBe(markdown)
    const written = mock.state.acts.slice(-2)
    expect(written.map((a) => [a.op, a.at])).toEqual([
      ['edit', 'page.now-2026-12-22#^n7c1'],
      ['insert', 'page.now-2026-12-22'],
    ])
    expect(written[0]).toMatchObject({ actor: 'principal', via: 'writer@mac', before: 'Ask Lin about the demo date', after: 'Ask Lin about the demo date and time', view: 'mac.main' })
  })

  it('a stale base_hash is a 409 carrying the current hash; nothing is written', async () => {
    const { api } = setup()
    const page = await api.page('page.now-2026-12-22')
    await api.savePage('page.now-2026-12-22', page.markdown + '- one\n', page.hash)
    const e = await rejection(api.savePage('page.now-2026-12-22', page.markdown + '- two\n', page.hash))
    expect(e.status).toBe(409)
    expect(e.body.hash).toBe(await sha256(page.markdown + '- one\n'))
    expect((await api.page('page.now-2026-12-22')).markdown).toBe(page.markdown + '- one\n')
  })

  it('a frontmatter id that differs from id is a 400', async () => {
    const { api } = setup()
    const page = await api.page('page.now-2026-12-22')
    const e = await rejection(api.savePage('page.demo-notes', page.markdown, page.hash))
    expect(e.status).toBe(400)
  })

  it('base_hash null creates today\'s Now page with a create act, and it joins the tree', async () => {
    const { api, mock } = setup({ now: () => new Date('2026-12-23T09:00:00-03:00') })
    const tree = await api.tree()
    expect(tree.now).toBe('page.now-2026-12-23')
    expect((await rejection(api.instance('page.now-2026-12-23'))).status).toBe(404)
    const markdown = '---\nid: page.now-2026-12-23\ntype: page\ntitle: "2026-12-23"\ncreated: 2026-12-23T09:00-03:00\n---\n\n- first thing\n'
    const { hash } = await api.savePage('page.now-2026-12-23', markdown, null, 'mac.main')
    expect(hash).toBe(await sha256(markdown))
    const view = await api.instance('page.now-2026-12-23')
    expect(view.path).toBe('personal/now/2026-12-23.md')
    expect(mock.state.acts.slice(-2).map((a) => [a.id, a.op])).toEqual([
      ['2026-12-23.1', 'create'],
      ['2026-12-23.2', 'insert'],
    ])
    const nowDir = (await api.tree()).roots[0].children!.find((c) => c.address === 'directory.now.personal')!
    expect(nowDir.children!.map((c) => c.address)).toContain('page.now-2026-12-23')
    expect((await rejection(api.savePage('page.now-2026-12-23', markdown, null))).status).toBe(409)
  })

  it('upload stores a file in files/YYYY-MM/ and serves it back', async () => {
    const { api, mock } = setup()
    const blob = new Blob([new Uint8Array([1, 2, 3])], { type: 'image/png' })
    const path = await api.upload(blob, 'page.issue-0-thoughts')
    expect(path).toMatch(/^files\/2026-12\/[0-9a-f]{6}\.png$/)
    const res = await mock.fetch(api.fileUrl('page.issue-0-thoughts', path))
    expect(new Uint8Array(await res.arrayBuffer())).toEqual(new Uint8Array([1, 2, 3]))
  })
})

describe('acts', () => {
  it('a looking act comes back as written, actor set from the credential', async () => {
    const { api } = setup()
    const act = await api.act({ via: 'writer@mac', op: 'open', at: 'page.demo-notes', view: 'mac.main' })
    expect(act).toMatchObject({ id: '2026-12-22.24', t: '2026-12-22T18:00:00-03:00', actor: 'principal', op: 'open', at: 'page.demo-notes' })
    expect((await api.current()).views?.mac?.main).toBe('page.demo-notes')
  })

  it('refuses what the daemon refuses: a missing via, a select with no range, an agent op, answer, a foreign actor', async () => {
    const { api } = setup()
    const noVia = await rejection(api.act({ op: 'open', at: 'page.demo-notes', view: 'mac.main' }))
    expect([noVia.status, noVia.body.issues]).toEqual([400, ['via is required']])
    expect((await rejection(api.act({ via: 'writer@mac', op: 'select', at: 'page.demo-notes', view: 'mac.main' }))).status).toBe(400)
    expect((await rejection(api.act({ via: 'writer@mac', op: 'suggest', at: 'page.demo-notes', act: {}, why: 'x' }))).status).toBe(403)
    expect((await rejection(api.act({ via: 'writer@mac', op: 'answer', ref: 'r1', after: 'allow' }))).status).toBe(400)
    expect((await rejection(api.act({ via: 'writer@mac', op: 'open', at: 'page.demo-notes', view: 'mac.main', actor: 'jah' }))).status).toBe(400)
  })

  it('accept applies the suggestion to the page; again is a 409; an unknown one a 404', async () => {
    const { api } = setup()
    const act = await api.act({ via: 'writer@mac', op: 'accept', ref: '2026-12-22.8' })
    expect(act).toMatchObject({ op: 'accept', ref: '2026-12-22.8', actor: 'principal' })
    const page = await api.page('page.now-2026-12-22')
    expect(page.frontmatter.about).toEqual({ 'project.demo': ['n7c1'] })
    expect(page.markdown).toContain('title: "2026-12-22"')
    expect((await api.current()).open_suggestions).toEqual([])
    expect((await rejection(api.act({ via: 'writer@mac', op: 'accept', ref: '2026-12-22.8' }))).status).toBe(409)
    expect((await rejection(api.act({ via: 'writer@mac', op: 'reject', ref: '2026-12-22.99' }))).status).toBe(404)
  })

  it('the agent may suggest but never accept', async () => {
    const { api, mock } = setup()
    const s = await mock.agent.act({ via: 'claude-code', op: 'suggest', at: 'page.demo-notes#^d1a2', act: { op: 'edit', at: 'page.demo-notes#^d1a2', before: 'Outline the demo flow', after: 'Outline the demo' }, why: 'shorter' })
    expect(s.actor).toBe('jah')
    expect((await api.current()).open_suggestions).toEqual(['2026-12-22.8', s.id])
    const res = await mock.fetch('/api/act', {
      method: 'POST',
      headers: { Authorization: 'Bearer mock-agent-token', 'Content-Type': 'application/json' },
      body: JSON.stringify({ fields: { via: 'claude-code', op: 'accept', ref: s.id } }),
    })
    expect(res.status).toBe(403)
    const bad = await mock.fetch('/api/current', { headers: { Authorization: 'Bearer wrong' } })
    expect(bad.status).toBe(401)
    const put = await mock.fetch('/api/page', { method: 'PUT', headers: { Authorization: 'Bearer mock-agent-token' }, body: '{}' })
    expect(put.status).toBe(403)
  })
})

describe('/ws?role=ui', () => {
  it('delivers act, current and file events, and the connection state', async () => {
    const { api, mock } = setup()
    const events: ShellEvent[] = []
    const stop = api.subscribe((e) => events.push(e))
    await until(() => events.some((e) => e.type === 'connection' && e.state === 'open'))
    await api.act({ via: 'writer@mac', op: 'open', at: 'page.demo-notes', view: 'mac.main' })
    const page = await api.page('page.demo-notes')
    await api.savePage('page.demo-notes', page.markdown + '- more\n', page.hash)
    await until(() => events.some((e) => e.type === 'file'))
    expect(events.find((e) => e.type === 'act')).toMatchObject({ type: 'act', act: { op: 'open', at: 'page.demo-notes' } })
    expect(events.find((e) => e.type === 'current')).toMatchObject({ type: 'current', current: { views: { mac: { main: 'page.demo-notes' } } } })
    expect(events.find((e) => e.type === 'file')).toEqual({ type: 'file', path: 'projects/demo/pages/demo-notes.md' })
    stop()
    await until(() => mock.state.sockets() === 0)
  })

  it('reconnects after the daemon drops the connection', async () => {
    const { api, mock } = setup()
    const states: string[] = []
    api.subscribe((e) => {
      if (e.type === 'connection') states.push(e.state)
    })
    await until(() => states.includes('open'))
    mock.dropConnections()
    await until(() => states.filter((s) => s === 'open').length === 2)
    expect(states).toEqual(['open', 'closed', 'open'])
    expect(mock.state.sockets()).toBe(1)
    api.close()
    await until(() => mock.state.sockets() === 0)
  })
})

describe('sessions', () => {
  it('from Now, start needs a project (Q10); with one it starts, streams and asks for approval', async () => {
    const { api, mock } = setup()
    const req = { host: 'codex' as const, workflow_id: 'workflow.personal.place_blocks', target: 'page.now-2026-12-22', prompt: 'Place blocks: 2026-12-22.' }
    const e = await rejection(api.sessions.start(req))
    expect([e.status, e.body.error]).toEqual([400, 'project is required when the target is outside any project'])
    expect((await rejection(api.sessions.start({ ...req, project: 'project.nowhere' }))).status).toBe(404)

    const started = await api.sessions.start({ ...req, project: 'project.demo' })
    expect(started).toEqual({ session_id: 'session.2026-12-22-002', thread: 'thr_mock_20261222_002' })
    expect(mock.state.acts.at(-1)).toMatchObject({ op: 'start', at: 'session.2026-12-22-002', target: 'page.now-2026-12-22', session: 'session.2026-12-22-002' })

    const events: SessionEvent[] = []
    const stop = api.sessions.subscribe(started.session_id, (ev) => events.push(ev))
    await until(() => events.some((ev) => ev.kind === 'approval_request'))
    expect(events[0]).toMatchObject({ kind: 'tool', thread: started.thread })
    expect(events.filter((ev) => ev.kind === 'text').length).toBeGreaterThan(0)
    const state = await api.session(started.session_id)
    expect(state).toMatchObject({ host: 'codex', status: 'running', path: 'projects/demo/sessions/2026-12-22-002', workflow_id: 'workflow.personal.place_blocks' })
    expect(state.pending_approvals).toHaveLength(1)

    await api.sessions.answer(started.session_id, 'req_1', true)
    await until(() => events.some((ev) => ev.kind === 'turn_end'))
    expect(mock.state.acts.at(-1)).toMatchObject({ op: 'answer', ref: 'req_1', after: 'allow' })
    expect((await rejection(api.sessions.answer(started.session_id, 'req_1', true))).status).toBe(409)
    expect((await api.session(started.session_id)).status).toBe('idle')

    await api.sessions.message(started.session_id, 'and the second block', ['page.now-2026-12-22#^n8d2'])
    expect(mock.state.acts.at(-1)).toMatchObject({ op: 'message', after: 'and the second block', attach: ['page.now-2026-12-22#^n8d2'] })
    await api.sessions.stop(started.session_id)
    expect(mock.state.acts.at(-1)).toMatchObject({ op: 'stop', at: started.session_id })
    stop()

    const instance = await api.instance(started.session_id)
    expect(instance.interface.renderer).toBe('session')
  })

  it('a target inside a project needs no project', async () => {
    const { api } = setup()
    const started = await api.sessions.start({ host: 'claude-code', workflow_id: 'workflow.demo.expand_page', target: 'page.demo-notes', prompt: 'Expand page.' })
    expect(started.session_id).toBe('session.2026-12-22-002')
    expect((await api.session(started.session_id)).host).toBe('claude-code')
  })
})
