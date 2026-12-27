// @vitest-environment happy-dom
// The session panel: goal, streaming messages, approvals answered only by a
// click, stop, and for Claude Code a refusal with "continue in Claude Code".

import { afterEach, describe, expect, it } from 'vitest'
import { createFakeApi } from '../fake-api'
import { createWorldApi, type WorldApi } from '../fields/world'
import { renderers } from '../index'
import type { InstanceView, RendererApi, SessionEvent } from '../types'
import { claudeResumeCommand, mountSession, session, type SessionHandle } from './index'

const mounted: SessionHandle[] = []
afterEach(() => {
  while (mounted.length) mounted.pop()!.destroy()
  document.body.replaceChildren()
})

const ID = 'session.demo.2026-12-22-001'
const thread = 'thr_demo_0001'
const ev = (kind: SessionEvent['kind'], data: Record<string, unknown> = {}): SessionEvent => ({ kind, thread, data })
const tick = () => new Promise((r) => setTimeout(r, 0))

function open(api: RendererApi = createWorldApi(), view?: InstanceView) {
  const v = view ?? (api as WorldApi).views?.[ID] ?? createWorldApi().views[ID]
  const el = document.createElement('div')
  document.body.append(el)
  const handle = mountSession(el, { view: v, api, onChange: () => {} })
  mounted.push(handle)
  return { el, handle, root: handle.root }
}

describe('session', () => {
  it('is registered under its name', () => {
    expect(renderers.session).toBe(session)
  })

  it('shows the goal, what it is on, its workflow and its files', async () => {
    const { root, handle } = open()
    await handle.settled()
    expect(root.querySelector('.session-goal')?.textContent).toBe('Expand the demo outline into steps')
    expect(root.querySelector('.session-meta')?.textContent).toBe(`codex · idle · ${ID}`)
    const on = [...root.querySelectorAll<HTMLAnchorElement>('.session-on a')].map((a) => [a.textContent, a.getAttribute('href')])
    expect(on).toEqual([
      ['Demo notes #^d1a2', 'jah:page.demo-notes#^d1a2'],
      ['Expand page', 'jah:workflow.demo.expand_page'],
    ])
    const files = [...root.querySelectorAll<HTMLAnchorElement>('.session-files a')].map((a) => [a.textContent, a.getAttribute('href')])
    expect(files).toEqual([
      ['input', 'jah:items/sessions/demo.2026-12-22-001/input.md'],
      ['trace', 'jah:items/sessions/demo.2026-12-22-001/trace.md'],
      ['output', 'jah:items/sessions/demo.2026-12-22-001/output.md'],
    ])
    const seen: unknown[] = []
    root.addEventListener('jah:open', (e) => seen.push((e as CustomEvent).detail))
    root.querySelector<HTMLAnchorElement>('.session-on a')!.click()
    expect(seen).toEqual([{ href: 'jah:page.demo-notes#^d1a2', id: 'page.demo-notes', block: 'd1a2' }])
  })

  it('streams text into one reply, drawn as markdown, until the turn ends', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('text', { text: 'Here is **the' }))
    api.emit(ID, ev('text', { text: ' plan**:\n\n- one\n- two' }))
    expect(root.dataset.status).toBe('running')
    expect(root.querySelector('.session-stop')?.hasAttribute('hidden')).toBe(false)
    const replies = root.querySelectorAll('.msg-agent')
    expect(replies).toHaveLength(1)
    expect(replies[0].querySelector('strong')?.textContent).toBe('the plan')
    expect(replies[0].querySelectorAll('li')).toHaveLength(2)
    expect(replies[0].querySelector('.msg-label')?.textContent).toBe('codex')
    api.emit(ID, ev('tool', { name: 'apply_patch' }))
    api.emit(ID, ev('text', { text: 'Done.' }))
    api.emit(ID, ev('turn_end'))
    expect(root.querySelector('.msg-tool')?.textContent).toBe('tool · apply_patch')
    const after = root.querySelectorAll('.msg-agent')
    expect(after).toHaveLength(2)
    // One label per turn.
    expect(after[1].querySelector('.msg-label')).toBeNull()
    expect(root.dataset.status).toBe('idle')
    expect(root.querySelector('.session-stop')?.hasAttribute('hidden')).toBe(true)
  })

  it('sends the principal’s words and shows the reply', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    const input = root.querySelector<HTMLTextAreaElement>('.session-input')!
    input.value = 'Add a step for timing'
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(root.querySelector('.msg-principal .msg-body')?.textContent).toBe('Add a step for timing')
    expect(root.querySelector('.msg-principal .msg-label')?.textContent).toBe('you')
    expect(input.value).toBe('')
    await handle.settled()
    expect(api.messages).toEqual([{ sessionId: ID, text: 'Add a step for timing' }])
    expect(root.dataset.status).toBe('running')
    await new Promise((r) => setTimeout(r, 400))
    expect(root.querySelector('.msg-agent')?.textContent).toContain('echo: Add a step for timing')
    expect(root.dataset.status).toBe('idle')
  })

  it('keeps Shift-Enter for a new line and sends nothing empty', async () => {
    const api = createWorldApi()
    const { root } = open(api)
    const input = root.querySelector<HTMLTextAreaElement>('.session-input')!
    const shift = new KeyboardEvent('keydown', { key: 'Enter', shiftKey: true, bubbles: true, cancelable: true })
    input.dispatchEvent(shift)
    expect(shift.defaultPrevented).toBe(false)
    input.value = '   '
    root.querySelector<HTMLFormElement>('form')!.requestSubmit()
    expect(api.messages).toEqual([])
  })

  it('is idle when the turn ended before the send was answered', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.sessions.message = async (id) => {
      api.emit(id, ev('text', { text: 'Two tasks.' }))
      api.emit(id, ev('turn_end'))
    }
    root.querySelector('textarea')!.value = 'And the tasks?'
    root.querySelector('form')!.requestSubmit()
    expect(root.dataset.status).toBe('idle')
    await handle.settled()
    await tick()
    expect(root.dataset.status).toBe('idle')
    // Not sent, with nothing heard since: as it was before.
    api.sessions.message = async () => Promise.reject(new Error('daemon off'))
    root.querySelector('textarea')!.value = 'Again?'
    root.querySelector('form')!.requestSubmit()
    expect(root.dataset.status).toBe('running')
    await handle.settled()
    await tick()
    expect(root.dataset.status).toBe('idle')
  })

  it('says why a message was not sent', async () => {
    const api = createWorldApi()
    api.sessions.message = () => Promise.reject(new Error('409 cannot steer'))
    const { root, handle } = open(api)
    await handle.settled()
    root.querySelector<HTMLTextAreaElement>('.session-input')!.value = 'more'
    root.querySelector<HTMLFormElement>('form')!.requestSubmit()
    await handle.settled()
    expect(root.querySelector('.msg-failed')?.textContent).toBe('not sent: codex cannot take a message during a turn; wait for it or stop it')
    // Any other refusal gives its own reason.
    api.sessions.message = () => Promise.reject(new Error('409: this session has no chat'))
    root.querySelector<HTMLTextAreaElement>('.session-input')!.value = 'more'
    root.querySelector<HTMLFormElement>('form')!.requestSubmit()
    await handle.settled()
    expect([...root.querySelectorAll('.msg-failed')].at(-1)?.textContent).toBe('not sent: this session has no chat')
  })

  it('a session with no chat here shows what it was asked and gave, and goes on in a new chat', async () => {
    const api = createWorldApi()
    const read: string[] = []
    api.sessions.get = () => Promise.resolve({ session_id: ID, host: null, thread: '', path: '', status: 'idle', pending_approvals: [], events: [] })
    api.document = (address) => {
      read.push(address)
      const texts: Record<string, string> = { 'input.md': '# Session Input\n\nExpand the outline, and **date** it.\n', 'output.md': '# Steps\n\n- one\n- two\n' }
      return Promise.resolve({ markdown: texts[address.split('/').pop()!] })
    }
    const { root, handle } = open(api)
    await handle.settled()
    expect(read).toEqual(['items/sessions/demo.2026-12-22-001/input.md', 'items/sessions/demo.2026-12-22-001/output.md'])
    expect(root.querySelector('.msg-record-input .msg-body')?.innerHTML).toContain('<strong>date</strong>')
    expect(root.querySelector('.msg-record-input')?.textContent).not.toContain('Session Input')
    expect(root.querySelectorAll('.msg-record-output li')).toHaveLength(2)
    expect(root.querySelector<HTMLElement>('.session-compose')!.hidden).toBe(true)
    const asked: unknown[] = []
    root.addEventListener('jah:chat', (e) => asked.push((e as CustomEvent).detail))
    root.querySelector<HTMLButtonElement>('.session-continue')!.click()
    expect(asked).toEqual([{ address: ID }])
  })

  it('says it when a past session left nothing to read, and does not repeat its goal', async () => {
    const api = createWorldApi()
    api.sessions.get = () => Promise.resolve({ session_id: ID, host: null, thread: '', path: '', status: 'idle', pending_approvals: [], events: [] })
    api.document = (address) => (address.endsWith('input.md') ? Promise.resolve({ markdown: '# Session Input\n\nExpand the demo outline into steps\n' }) : Promise.reject(new Error('404')))
    const { root, handle } = open(api)
    await handle.settled()
    expect(root.querySelector('.msg-record')).toBeNull()
    expect(root.querySelector('.session-empty')?.textContent).toBe('it left no input or output to read')
  })

  it('knows a session by a type that extends it', async () => {
    const base = createWorldApi()
    const { root, handle } = open(base, { ...base.views[ID], type: 'type.thinking_session' })
    await handle.settled()
    expect(root.querySelector('.session-empty')?.textContent).not.toBe('not a session')
  })

  it('a signed-out Claude Code offers its sign-in, not a command; else the command the daemon gives', async () => {
    const api = createWorldApi()
    const command = "cd /jah && '/Apps/claude' --resume thr"
    api.sessions.get = () =>
      Promise.resolve({ session_id: ID, host: 'claude-code', thread: 'thr', path: '', status: 'idle', pending_approvals: [], events: [], resume_command: command })
    let signedIn = false
    const opened: string[] = []
    api.hosts = {
      list: () => Promise.resolve([{ host: 'claude-code', installed: true, signed_in: signedIn, signing_in: !signedIn }]),
      signIn: (host) => {
        opened.push(host)
        return Promise.resolve()
      },
    }
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('error', { message: 'Not logged in · Please run /login', sign_in: true }))
    expect(root.querySelector('.continue-command')).toBeNull()
    expect(root.querySelector('.sign-in')?.textContent).toContain('Claude Code is not signed in on this Mac')
    root.querySelector<HTMLButtonElement>('.sign-in-button')!.click()
    expect(opened).toEqual(['claude-code'])
    signedIn = true
    await new Promise((r) => setTimeout(r, 1700))
    expect(root.querySelector('.msg-error')?.textContent).toContain('Claude Code is signed in.')
    expect(root.querySelector('.msg-error')?.textContent).toContain('Send your message again.')
    api.emit(ID, ev('error', { message: 'something else' }))
    expect(root.querySelector('.continue-command')?.textContent).toBe(command)
  })

  it('answers an approval only on a click, and shows the answer', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('approval_request', { request_id: 'req-1', description: 'Run `npm test` in projects/demo' }))
    api.emit(ID, ev('approval_request', { request_id: 'req-2', description: 'Write to page.demo-notes' }))
    const boxes = root.querySelectorAll<HTMLElement>('.approval')
    expect(boxes).toHaveLength(2)
    expect(boxes[0].querySelector('.approval-text')?.textContent).toBe('Run `npm test` in projects/demo')
    expect(api.answers).toEqual([])
    boxes[0].querySelector<HTMLButtonElement>('.approval-allow')!.click()
    boxes[1].querySelector<HTMLButtonElement>('.approval-deny')!.click()
    await handle.settled()
    expect(api.answers).toEqual([
      { sessionId: ID, requestId: 'req-1', allow: true },
      { sessionId: ID, requestId: 'req-2', allow: false },
    ])
    expect(boxes[0].querySelector('.approval-answer')?.textContent).toBe('allowed')
    expect(boxes[1].querySelector('.approval-answer')?.textContent).toBe('denied')
    expect(boxes[0].querySelector('button')).toBeNull()
  })

  it('shows the reason first and the whole command apart, and says what each tool did', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    const command = `python3 - <<'PY'\n${'x = 1\n'.repeat(400)}PY`
    api.emit(ID, ev('tool', { name: 'commandExecution', detail: "/bin/zsh -lc 'sed -n\n1,20p notes.md'" }))
    api.emit(ID, ev('approval_request', { request_id: 'req-1', description: `Run ${command}: May I save the notes?`, reason: 'May I save the notes?', command, cwd: '/tmp/jah' }))
    expect(root.querySelector('.msg-tool')?.textContent).toBe('tool · sed -n 1,20p notes.md')
    expect(root.querySelector<HTMLElement>('.msg-tool')?.title).toBe("commandExecution: /bin/zsh -lc 'sed -n\n1,20p notes.md'")
    expect(root.querySelector('.approval-text')?.textContent).toBe('May I save the notes?')
    expect(root.querySelector('.approval-command')?.textContent).toBe(command) // nothing of what would run is left out
    expect(root.querySelector('.approval-where')?.textContent).toBe('in /tmp/jah')
    await handle.destroy()
  })

  it('shows all of what a file would get before it is allowed', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    const detail = '- three apples\n+ four apples\n+   and <b>a pear</b>'
    api.emit(ID, ev('approval_request', { request_id: 'req-1', tool: 'Edit', kind: 'fileChange', description: 'Change notes.md', paths: ['/tmp/jah/notes.md'], detail }))
    expect(root.querySelector('.approval-text')?.textContent).toBe('Change notes.md')
    expect(root.querySelector('.approval-command')?.textContent).toBe(detail)
    expect(root.querySelector('.approval-where')).toBeNull()
  })

  it('closes a request nobody answered when its turn ends', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('approval_request', { request_id: 'req-1', description: 'one' }))
    api.emit(ID, ev('approval_request', { request_id: 'req-2', description: 'two' }))
    root.querySelector<HTMLButtonElement>('[data-request="req-1"] .approval-allow')!.click()
    await handle.settled()
    api.emit(ID, ev('turn_end', { status: 'interrupted' }))
    expect([...root.querySelectorAll('.approval-answer')].map((e) => e.textContent)).toEqual(['allowed', 'not answered'])
    expect(root.querySelector('.approval-allow')).toBeNull()
  })

  it('lets an approval be tried again when the answer fails', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('approval_request', { request_id: 'req-1', description: 'x' }))
    const real = api.sessions.answer
    api.sessions.answer = () => Promise.reject(new Error('daemon off'))
    root.querySelector<HTMLButtonElement>('.approval-allow')!.click()
    await handle.settled()
    expect(root.querySelector('.approval-error')?.textContent).toBe('not sent: daemon off')
    expect(root.querySelector<HTMLButtonElement>('.approval-allow')!.disabled).toBe(false)
    api.sessions.answer = real
    root.querySelector<HTMLButtonElement>('.approval-allow')!.click()
    await handle.settled()
    expect(root.querySelector('.approval-answer')?.textContent).toBe('allowed')
  })

  it('stops a running turn', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('text', { text: 'working' }))
    root.querySelector<HTMLButtonElement>('.session-stop')!.click()
    await handle.settled()
    expect(api.stops).toEqual([ID])
    expect(root.querySelector('.msg-stopped')?.textContent).toBe('stopped')
    expect(root.dataset.status).toBe('idle')
  })

  it('shows a Claude Code refusal with "continue in Claude Code" (Q11)', async () => {
    const api = createWorldApi()
    api.setSession({ session_id: ID, host: 'claude-code', thread: '7f9c2b1e-claude', path: 'items/sessions/demo.2026-12-22-001', status: 'running', pending_approvals: [], events: [] })
    const { root, handle } = open(api)
    await handle.settled()
    expect(root.querySelector('.session-meta')?.textContent).toBe(`claude · running · ${ID}`)
    api.emit(ID, { kind: 'error', thread: '7f9c2b1e-claude', data: { message: 'Permission to use Bash was denied.' } })
    const error = root.querySelector('.msg-error')!
    expect(error.querySelector('.msg-error-text')?.textContent).toBe('Permission to use Bash was denied.')
    expect(error.querySelector('.continue-text')?.textContent).toBe('continue in Claude Code')
    expect(error.querySelector('.continue-command')?.textContent).toBe('claude --resume 7f9c2b1e-claude')
    expect(error.querySelector('.approval-allow')).toBeNull()
  })

  it('says each refused tool in a line, and offers Claude Code once, when the turn ends', async () => {
    const api = createWorldApi()
    api.setSession({ session_id: ID, host: 'claude-code', thread: 'abc', path: 'items/sessions/demo.2026-12-22-001', status: 'running', pending_approvals: [], events: [] })
    const { root, handle } = open(api)
    await handle.settled()
    const refuse = (reason: string) => ev('error', { message: `Claude Code refused Bash: ${reason}`, refused: true, tool: 'Bash', reason })
    api.emit(ID, refuse('Brace expansion'))
    api.emit(ID, ev('text', { text: 'Another way, then.' }))
    api.emit(ID, refuse('It changes folder'))
    expect([...root.querySelectorAll('.msg-refused')].map((e) => e.textContent)).toEqual(['refused · Bash: Brace expansion', 'refused · Bash: It changes folder'])
    expect(root.querySelector('.continue')).toBeNull()
    api.emit(ID, ev('turn_end', { status: 'completed' }))
    expect(root.querySelectorAll('.continue')).toHaveLength(1)
    expect(root.querySelector('.msg-error-text')?.textContent).toBe('2 steps were refused by your Claude Code settings.')
    api.emit(ID, ev('text', { text: 'Next turn.' }))
    api.emit(ID, ev('turn_end', { status: 'completed' }))
    expect(root.querySelectorAll('.continue')).toHaveLength(1)
  })

  it('names a file tool and its file, not the whole path', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('tool', { name: 'Write', detail: '/Users/x/My Jah/users/x/items/sessions/demo.001/trace.md' }))
    api.emit(ID, ev('tool', { name: 'Bash', detail: '/usr/local/bin/thing' }))
    const lines = [...root.querySelectorAll<HTMLElement>('.msg-tool')]
    expect(lines.map((e) => e.textContent)).toEqual(['tool · Write demo.001/trace.md', 'tool · /usr/local/bin/thing'])
    expect(lines[0].title).toBe('Write: /Users/x/My Jah/users/x/items/sessions/demo.001/trace.md')
  })

  it('does not offer Claude Code for a Codex error', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('error', { message: 'codex exited' }))
    expect(root.querySelector('.msg-error .continue')).toBeNull()
  })

  it('draws what happened before it opened, without repeating events that came meanwhile', async () => {
    const api = createWorldApi()
    const past = [ev('text', { text: 'Earlier reply.' }), ev('turn_end'), ev('approval_request', { request_id: 'req-old', description: 'old' }), ev('approval_request', { request_id: 'req-open', description: 'still waiting' })]
    api.setSession({
      session_id: ID,
      host: 'codex',
      thread,
      path: 'items/sessions/demo.2026-12-22-001',
      status: 'running',
      pending_approvals: [{ request_id: 'req-open', data: { request_id: 'req-open', description: 'still waiting' } }],
      events: past,
    })
    const realGet = api.sessions.get
    // An event arrives after subscribe and before the state: it is in both.
    api.sessions.get = async (id) => {
      const state = await realGet(id)
      api.emit(ID, ev('text', { text: ' and more' }))
      state.events.push(ev('text', { text: ' and more' }))
      return state
    }
    const { root, handle } = open(api)
    await handle.settled()
    const replies = [...root.querySelectorAll('.msg-agent')].map((r) => r.textContent?.trim())
    expect(replies).toEqual(['codexEarlier reply.', 'and more'])
    expect(root.querySelector('[data-request="req-old"] .approval-answer')?.textContent).toBe('answered')
    expect(root.querySelector('[data-request="req-open"] .approval-allow')).not.toBeNull()
    expect(root.dataset.status).toBe('running')
  })

  const said = (id: string, actor: 'principal' | 'jah', text: string, more: Record<string, unknown> = {}) =>
    ev('message', { id, t: '2026-12-22T21:07:40+08:00', actor, via: actor === 'jah' ? 'claude-code' : 'writer@phone', text, ...more })
  const log = (root: HTMLElement) =>
    [...root.querySelectorAll<HTMLElement>('.session-log > .msg')].map((m) => [
      m.classList.contains('msg-principal') ? 'principal' : 'agent',
      m.querySelector('.msg-body')?.textContent?.trim(),
    ])

  it('draws a channel’s reply and a message sent from elsewhere, each once', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, said('2026-12-22.30', 'principal', 'From my phone', { running: false }))
    api.emit(ID, said('2026-12-22.31', 'jah', 'On it: **two** tasks.', { running: false }))
    api.emit(ID, said('2026-12-22.31', 'jah', 'On it: **two** tasks.', { running: false }))
    expect(log(root)).toEqual([
      ['principal', 'From my phone'],
      ['agent', 'On it: two tasks.'],
    ])
    const reply = root.querySelector('.msg-agent')!
    expect(reply.querySelector('.msg-label')?.textContent).toBe('claude')
    expect(reply.querySelector('strong')?.textContent).toBe('two')
    expect(root.querySelector('.session-empty')).toBeNull()
  })

  it('takes the act of a message sent from here as the one it already drew, and is idle after a channel took it', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.sessions.message = async (id, text) => {
      api.emit(id, said('2026-12-22.40', 'principal', text, { running: false }))
    }
    const say = async (text: string) => {
      root.querySelector('textarea')!.value = text
      root.querySelector('form')!.requestSubmit()
      await handle.settled()
    }
    await say('Which tasks are open?')
    expect(log(root)).toEqual([['principal', 'Which tasks are open?']])
    expect(root.querySelector<HTMLElement>('.msg-principal')!.dataset.act).toBe('2026-12-22.40')
    expect(root.dataset.status).toBe('idle')
    // The same words again, from another device: another message.
    api.emit(ID, said('2026-12-22.41', 'principal', 'Which tasks are open?', { running: true }))
    expect(log(root)).toHaveLength(2)
    expect(root.dataset.status).toBe('running')
  })

  it('draws the conversation from before a restart, in order, and says where a turn was cut short', async () => {
    const api = createWorldApi()
    api.setSession({
      session_id: ID,
      host: 'codex',
      thread,
      path: 'items/sessions/demo.2026-12-22-001',
      status: 'idle',
      pending_approvals: [],
      events: [
        ev('text', { text: 'Read the page.' }),
        ev('turn_end'),
        said('2026-12-22.50', 'principal', 'And the tasks?', { attach: ['page.demo-notes#^d1a2'], running: true }),
        ev('text', { text: 'Two' }),
        ev('turn_end', { status: 'cut_short' }),
      ],
    })
    const { root, handle } = open(api)
    await handle.settled()
    expect(log(root)).toEqual([
      ['agent', 'Read the page.'],
      ['principal', 'And the tasks?'],
      ['agent', 'Two'],
    ])
    // Each turn names who answers.
    expect([...root.querySelectorAll('.msg-agent .msg-label')].map((l) => l.textContent)).toEqual(['codex', 'codex'])
    expect(root.querySelector('.msg-attach a')?.getAttribute('href')).toBe('jah:page.demo-notes#^d1a2')
    expect(root.querySelector('.msg-stopped')?.textContent).toBe('cut short: Jah stopped during this turn')
    expect(root.dataset.status).toBe('idle')
    // The act of an old message comes again on the socket: still once.
    api.emit(ID, said('2026-12-22.50', 'principal', 'And the tasks?'))
    expect(log(root)).toHaveLength(3)
  })

  it('works on an API without sessions.get, from live events only', async () => {
    const api = createFakeApi()
    const view = createWorldApi().views[ID]
    const { root } = open(api, view)
    await api.sessions.message(ID, 'hello')
    await tick()
    expect(root.querySelector('.msg-agent')?.textContent).toContain('echo: hello')
  })

  it('opens jah links in a reply', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('text', { text: 'See [the notes](jah:page.demo-notes).' }))
    api.emit(ID, ev('turn_end'))
    await handle.settled()
    const seen: unknown[] = []
    root.addEventListener('jah:open', (e) => seen.push((e as CustomEvent).detail))
    root.querySelector<HTMLAnchorElement>('.msg-agent a.jah-link')!.click()
    expect(seen).toEqual([{ href: 'jah:page.demo-notes', id: 'page.demo-notes', block: null }])
  })

  it('never draws HTML from a reply', async () => {
    const api = createWorldApi()
    const { root, handle } = open(api)
    await handle.settled()
    api.emit(ID, ev('text', { text: '<img src=x onerror=alert(1)> [x](javascript:alert(1))' }))
    expect(root.querySelector('.msg-agent img')).toBeNull()
    expect(root.querySelector('.msg-agent a')).toBeNull()
  })

  it('switches session on update, and stops listening on destroy', async () => {
    const api = createWorldApi()
    const { el, root, handle } = open(api)
    await handle.settled()
    const other = { ...api.views[ID], address: 'session.demo.2026-12-22-002', id: 'session.demo.2026-12-22-002', fields: { goal: 'Another goal' } }
    handle.update(other)
    await handle.settled()
    expect(root.querySelector('.session-goal')?.textContent).toBe('Another goal')
    api.emit(ID, ev('text', { text: 'for the first one' }))
    expect(root.querySelector('.msg-agent')).toBeNull()
    handle.destroy()
    mounted.pop()
    expect(el.children).toHaveLength(0)
    api.emit('session.demo.2026-12-22-002', ev('text', { text: 'late' }))
  })

  it('does not take another instance for a session', () => {
    const api = createWorldApi()
    const { root } = open(api, api.views['page.demo-notes'])
    expect(root.querySelector('.session-empty')?.textContent).toBe('not a session')
    expect(root.querySelector<HTMLFormElement>('form')!.hidden).toBe(true)
  })

  it('names the resume command', () => {
    expect(claudeResumeCommand('abc')).toBe('claude --resume abc')
    expect(claudeResumeCommand(null)).toBe('claude --continue')
  })
})
