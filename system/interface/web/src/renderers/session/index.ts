// The session panel: a Jah session held by the interface, on the side.
//
// - The goal, what it is on (its target) and its workflow.
// - The conversation: the host's reply streaming in through
//   `api.sessions.subscribe` (`text` pieces appended and drawn as markdown,
//   `tool` lines, `turn_end`), and every `message` act on the session (the
//   principal's words from here or elsewhere, and what Jah wrote to it, such as
//   a channel's reply). An act is drawn once, by its id; words sent from here
//   show at once and wait for theirs.
// - Approval requests with allow and deny: only the principal's click answers
//   (`api.sessions.answer`). One still open when its turn ends is closed.
// - For a Claude Code session, a tool its settings refuse outright arrives as an
//   `error` event with `refused`: Claude usually goes on another way, so it is a
//   line among the tool lines, and the turn ends with one "continue in Claude
//   Code" and the command that resumes the session there.
// - Stop, while a turn runs.
// - A host that is signed out: its sign-in, in place of the command.
// - A session no chat host here can take a message for (it ran before the
//   interface, or on another machine): what it was asked and what came of it,
//   from its files, and "continue in a new chat" (`jah:chat`) in place of the
//   box to write in.
//
// With `api.sessions.get` (optional, `SessionApi`) the panel first draws what
// the daemon already has for the session (host, status, pending approvals, the
// conversation so far, also from before a restart); otherwise it starts from the view and the live events.

import { handleLinkClick, resolveLinks } from '../reader'
import { renderMarkdown } from '../reader/render'
import { isSessionType } from '../../util/address'
import { signInLine } from '../../util/hosts'
import { composing } from '../../util/keys'
import { chatJah, dirOf, isInstanceId, jahDetail, joinPath, openJah, resolveId, splitAddress } from '../reader/links'
import type { InstanceView, MountedRenderer, Renderer, RendererProps, SessionEvent } from '../types'
import type { SessionApi, SessionState } from './types'
import './session.css'

export type { SessionApi, SessionState } from './types'

export type SessionHandle = MountedRenderer & {
  root: HTMLElement
  /** Resolves when the first state is drawn and pending answers are back. */
  settled(): Promise<void>
}

type Host = 'codex' | 'claude-code'

const HOST_NAMES: Record<string, string> = { codex: 'codex', 'claude-code': 'claude' }

function hostOf(view: InstanceView): Host | null {
  for (const v of [view.fields.host, (view.interface.options ?? {}).host]) if (v === 'codex' || v === 'claude-code') return v
  return null
}

const words = (v: unknown): string => (typeof v === 'string' ? v.trim() : '')

/** What the agent asks, in words, then all of it (the command as it would run, or what a file would get) in a box that scrolls. */
function asked(requestId: string, data: Record<string, unknown>): HTMLElement[] {
  const command = words(data.command)
  const out: HTMLElement[] = [el('p', 'approval-text', command ? words(data.reason) || 'Run this command?' : words(data.description) || requestId)]
  const whole = command || (typeof data.detail === 'string' ? data.detail : '')
  if (!whole) return out
  const box = el('pre', 'approval-command jah-chrome', whole)
  box.tabIndex = 0
  out.push(box)
  if (!command) return out
  if (words(data.cwd)) out.push(el('p', 'approval-where jah-chrome', `in ${words(data.cwd)}`))
  return out
}

/** One line for a tool the agent used: what it did when the host says, and all of it on hover. */
function toolLine(data: Record<string, unknown>): HTMLElement {
  const name = String(data.name ?? 'unknown')
  const detail = typeof data.detail === 'string' ? data.detail : data.detail ? JSON.stringify(data.detail) : ''
  const run = /^(?:\/bin\/)?(?:zsh|bash|sh) -l?c (['"])([\s\S]*)\1$/.exec(detail)?.[2] ?? detail // the shell around it says nothing
  // A file is named by its folder and name, with what was done to it; a command says that itself.
  const file = /^\/(?:[^/\n]+\/)*([^/\n]+\/[^/\n]+)$/.exec(run)?.[1]
  const what = file && !/^(?:Bash|commandExecution)$/.test(name) ? `${name} ${file}` : run
  const line = el('p', 'msg-tool jah-chrome', `tool · ${what ? what.replace(/\s+/g, ' ').slice(0, 300) : name}`)
  line.title = detail ? `${name}: ${detail.slice(0, 2000)}` : name
  return line
}

/** The session id, or null when the view is not a session. Known by the type: the id is opaque. */
function sessionIdOf(view: InstanceView): string | null {
  return isSessionType(view.type) ? view.id ?? view.address : null
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className: string, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag)
  e.className = className
  if (text !== undefined) e.textContent = text
  return e
}

function ghostLink(address: string, text: string): HTMLAnchorElement {
  const a = el('a', 'ghost-link jah-chrome', text)
  a.href = `jah:${address}`
  a.title = address
  a.addEventListener('click', (e) => {
    e.preventDefault()
    openJah(a, jahDetail(address))
  })
  return a
}

/** The command that resumes a Claude Code session in the terminal, when the daemon does not give one. */
export function claudeResumeCommand(thread: string | null | undefined): string {
  return thread ? `claude --resume ${thread}` : 'claude --continue'
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function eventKey(e: SessionEvent): string {
  return JSON.stringify([e.kind, e.thread, e.data])
}

export function mountSession(elRoot: HTMLElement, props: RendererProps): SessionHandle {
  const api = props.api as SessionApi
  let view = props.view
  const root = el('div', 'jah-session')
  root.dataset.renderer = 'session'
  elRoot.append(root)

  let sessionId = sessionIdOf(view)
  let host: Host | null = hostOf(view)
  let thread: string | null = typeof view.fields.host_thread === 'string' ? view.fields.host_thread : null
  let resume: string | null = null
  let status: 'running' | 'idle' = 'idle'
  let unsubscribe: (() => void) | null = null
  let reply: { el: HTMLElement; body: HTMLElement; text: string } | null = null
  let turnOpen = false
  const approvals = new Map<string, HTMLElement>()
  const drawn = new Set<string>() // `message` acts already in the log
  let unconfirmed: { text: string; box: HTMLElement }[] = [] // sent from here, their act not heard yet
  let pending: Promise<unknown>[] = []
  let generation = 0
  const track = (p: Promise<unknown>) => {
    pending.push(p)
  }

  const head = el('header', 'session-head')
  const meta = el('p', 'session-meta jah-chrome')
  const goal = el('p', 'session-goal')
  const on = el('p', 'session-on jah-chrome')
  head.append(meta, goal, on)
  const log = el('div', 'session-log')
  log.setAttribute('role', 'log')
  log.setAttribute('aria-live', 'polite')
  const empty = el('p', 'session-empty jah-chrome', 'no messages yet')
  const form = el('form', 'session-compose')
  const input = el('textarea', 'session-input')
  input.rows = 3
  const actions = el('div', 'session-actions jah-chrome')
  const note = el('span', 'session-note')
  const stop = el('button', 'session-stop', 'stop')
  stop.type = 'button'
  const send = el('button', 'session-send', 'send')
  send.type = 'submit'
  actions.append(note, stop, send)
  form.append(input, actions)
  const past = el('div', 'session-past jah-chrome')
  const goOn = el('button', 'session-continue', 'continue in a new chat')
  goOn.type = 'button'
  goOn.addEventListener('click', () => chatJah(root, sessionId ?? view.address))
  past.append(el('span', 'session-past-text', 'This chat is not open on this Mac, so it takes no more messages.'), goOn)
  past.hidden = true
  const files = el('footer', 'session-files jah-chrome')
  root.append(head, log, form, past, files)

  const drawHead = () => {
    meta.textContent = [host ? HOST_NAMES[host] : 'session', status === 'running' ? 'running' : 'idle', sessionId ?? view.address].join(' · ')
    root.dataset.status = status
    if (host) root.dataset.host = host
    const g = view.fields.goal
    goal.textContent = typeof g === 'string' && g.trim() ? g.trim() : ''
    goal.hidden = !goal.textContent
    on.replaceChildren()
    const target = view.fields.target
    if (typeof target === 'string' && target) on.append('on ', named(ghostLink(target, target), target))
    const workflow = view.fields.workflow_id
    if (typeof workflow === 'string' && workflow) on.append(on.childNodes.length ? ' · ' : '', 'workflow ', named(ghostLink(workflow, workflow), workflow))
    on.hidden = !on.childNodes.length
    stop.hidden = status !== 'running'
    input.placeholder = `Write to ${host ? HOST_NAMES[host] : 'the session'}…`
    // The session's files: what it was asked, its trace and its output.
    files.replaceChildren()
    for (const name of ['input', 'trace', 'output']) {
      const path = fileOf(name)
      if (path) files.append(ghostLink(path, name))
    }
    files.hidden = !files.childNodes.length
  }

  /** Where one of the session's declared files is, from the principal root. */
  const fileOf = (name: string): string | null => {
    const declared = view.fields.fields
    if (!declared || typeof declared !== 'object' || Array.isArray(declared)) return null
    const storage = (declared as Record<string, { storage?: unknown }>)[name]?.storage
    const base = /\.ya?ml$/.test(view.path) ? dirOf(view.path) : view.path
    return typeof storage === 'string' ? joinPath(base, storage) : null
  }

  /** What the session's own files say it was asked and gave, when nothing of its conversation is kept here. */
  const drawRecord = async (mine: number) => {
    if (!api.document) return
    const base = /\.ya?ml$/.test(view.path) ? dirOf(view.path) : view.path
    const read = (name: string) =>
      api.document!(fileOf(name) ?? `${base}/${name}.md`).then(
        // Past the template's own heading ("# Session Input").
        (d) => d.markdown.replace(/^\s*#\s+(?:session\s+)?(?:input|output)\s*\n/i, '').trim(),
        () => '',
      )
    const [input, output] = await Promise.all([read('input'), read('output')])
    if (mine !== generation || log.contains(empty) === false) return
    const same = (a: string, b: string) => a.replace(/\s+/g, ' ').trim() === b.replace(/\s+/g, ' ').trim()
    for (const [name, text] of [['asked', input], ['what came of it', output]] as const) {
      if (!text || (name === 'asked' && same(text, words(view.fields.goal)))) continue
      const box = el('div', `msg msg-record msg-record-${name === 'asked' ? 'input' : 'output'}`)
      const body = el('div', 'msg-body reader-content')
      body.innerHTML = markdown(text)
      box.append(label(name), body)
      append(box)
      track(resolveLinks(body, api).catch(() => {}))
    }
    if (log.contains(empty)) empty.textContent = 'it left no input or output to read'
    log.scrollTop = 0
  }

  /** A session no host here can take a message for shows a way on instead of the box to write in. */
  const drawReach = (reachable: boolean) => {
    form.hidden = !reachable
    past.hidden = reachable
  }

  /** Once search finds the address, the link shows its title (the address stays on hover). */
  const named = (a: HTMLAnchorElement, address: string): HTMLAnchorElement => {
    const { id, block } = splitAddress(address)
    if (isInstanceId(id)) {
      track(
        resolveId(api, id).then((hit) => {
          if (hit) a.textContent = block ? `${hit.title} #^${block}` : hit.title
        }),
      )
    }
    return a
  }

  const nearBottom = () => log.scrollHeight - log.scrollTop - log.clientHeight < 48
  const append = (node: HTMLElement) => {
    const stick = nearBottom()
    empty.remove()
    log.append(node)
    if (stick) log.scrollTop = log.scrollHeight
  }

  const label = (text: string) => el('span', 'msg-label jah-chrome', text)

  const closeReply = () => {
    if (reply) {
      const body = reply.body
      track(resolveLinks(body, api).catch(() => {}))
    }
    reply = null
  }

  const setStatus = (next: 'running' | 'idle') => {
    status = next
    drawHead()
  }

  const markdown = (text: string) => renderMarkdown(text, { page: false, path: view.path, fileUrl: (rel) => api.fileUrl(sessionId ?? view.address, rel) }).html

  const drawText = (text: string) => {
    if (!reply) {
      const box = el('div', 'msg msg-agent')
      if (!turnOpen) box.append(label(host ? HOST_NAMES[host] : 'agent'))
      const body = el('div', 'msg-body reader-content')
      box.append(body)
      reply = { el: box, body, text: '' }
      append(box)
    }
    turnOpen = true
    const stick = nearBottom()
    reply.text += text
    reply.body.innerHTML = markdown(reply.text)
    if (stick) log.scrollTop = log.scrollHeight
  }

  const drawPrincipal = (text: string): HTMLElement => {
    closeReply()
    turnOpen = false
    const box = el('div', 'msg msg-principal')
    box.append(label('you'), el('p', 'msg-body msg-plain', text))
    append(box)
    return box
  }

  /** A `message` act: the principal's words, or Jah's, from anywhere. */
  const drawMessage = (data: Record<string, unknown>) => {
    const id = typeof data.id === 'string' ? data.id : ''
    if (id && drawn.has(id)) return
    if (id) drawn.add(id)
    const text = typeof data.text === 'string' ? data.text : ''
    let box: HTMLElement
    if (data.actor === 'jah') {
      closeReply()
      turnOpen = false
      box = el('div', 'msg msg-agent')
      const body = el('div', 'msg-body reader-content')
      body.innerHTML = markdown(text)
      box.append(label(HOST_NAMES[String(data.via)] ?? (host ? HOST_NAMES[host] : 'jah')), body)
      append(box)
      track(resolveLinks(body, api).catch(() => {}))
    } else {
      const at = unconfirmed.findIndex((m) => m.text === text)
      box = at < 0 ? drawPrincipal(text) : unconfirmed.splice(at, 1)[0].box
    }
    if (id) box.dataset.act = id
    const attach = Array.isArray(data.attach) ? data.attach.filter((a): a is string => typeof a === 'string') : []
    if (attach.length && !box.querySelector('.msg-attach')) {
      const row = el('p', 'msg-attach jah-chrome')
      attach.forEach((a, i) => row.append(i ? ' · ' : 'with ', named(ghostLink(a, a), a)))
      box.append(row)
    }
  }

  const drawApproval = (requestId: string, data: Record<string, unknown>, answered: boolean) => {
    if (approvals.has(requestId)) return
    const box = el('div', 'approval')
    box.dataset.request = requestId
    box.append(label('asks'), ...asked(requestId, data))
    const row = el('div', 'approval-actions jah-chrome')
    if (answered) row.append(el('span', 'approval-answer', 'answered'))
    else {
      const allow = el('button', 'approval-allow', 'allow')
      const deny = el('button', 'approval-deny', 'deny')
      allow.type = deny.type = 'button'
      const answer = (yes: boolean) => {
        if (!sessionId) return
        allow.disabled = deny.disabled = true
        row.querySelector('.approval-error')?.remove()
        const p = api.sessions.answer(sessionId, requestId, yes).then(
          () => {
            row.replaceChildren(el('span', 'approval-answer', yes ? 'allowed' : 'denied'))
            box.classList.add('is-answered')
          },
          (error: unknown) => {
            const text = errorText(error)
            if (/409|already/i.test(text)) {
              row.replaceChildren(el('span', 'approval-answer', 'already answered'))
              box.classList.add('is-answered')
              return
            }
            allow.disabled = deny.disabled = false
            row.append(el('span', 'approval-error', `not sent: ${text}`))
          },
        )
        track(p)
      }
      allow.addEventListener('click', () => answer(true))
      deny.addEventListener('click', () => answer(false))
      row.append(allow, deny)
    }
    box.append(row)
    approvals.set(requestId, box)
    append(box)
  }

  // The turn is over: what nobody answered no longer waits.
  const closeApprovals = () => {
    for (const box of approvals.values()) {
      if (!box.querySelector('.approval-allow')) continue
      box.querySelector('.approval-actions')!.replaceChildren(el('span', 'approval-answer', 'not answered'))
      box.classList.add('is-answered')
    }
  }

  let refused = 0 // tools refused in the turn under way
  const drawRefusal = (data: Record<string, unknown>) => {
    refused++
    const reason = typeof data.reason === 'string' && data.reason ? `: ${data.reason}` : ''
    const line = el('p', 'msg-tool msg-refused jah-chrome', `refused · ${String(data.tool ?? 'a tool')}${reason}`)
    line.title = String(data.message ?? line.textContent)
    append(line)
  }

  const drawError = (message: string, name = 'error', signIn = false) => {
    const box = el('div', 'msg msg-error')
    if (signIn && host && api.hosts) {
      box.append(
        label(name),
        signInLine(host, api.hosts, () => box.append(el('p', 'msg-error-text jah-chrome', 'Send your message again.'))),
      )
      append(box)
      return
    }
    box.append(label(name), el('p', 'msg-error-text jah-chrome', message || 'the host reported an error'))
    if (host === 'claude-code') {
      const cont = el('div', 'continue jah-chrome')
      const command = resume ?? claudeResumeCommand(thread)
      const code = el('code', 'continue-command', command)
      const copy = el('button', 'continue-copy', 'copy')
      copy.type = 'button'
      copy.addEventListener('click', () => {
        const done = () => {
          copy.textContent = 'copied'
        }
        if (navigator.clipboard?.writeText) navigator.clipboard.writeText(command).then(done, () => selectText(code))
        else selectText(code)
      })
      cont.append(el('span', 'continue-text', 'continue in Claude Code'), code, copy)
      box.append(cont)
    }
    append(box)
  }

  let heard = 0 // events since the panel opened, so a send can tell whether the turn already moved on
  const handle = (e: SessionEvent, history = false) => {
    heard++
    switch (e.kind) {
      case 'text':
        drawText(typeof e.data.text === 'string' ? e.data.text : String(e.data.text ?? ''))
        if (!history && status !== 'running') setStatus('running')
        break
      case 'tool':
        closeReply()
        turnOpen = true
        append(toolLine(e.data))
        break
      case 'approval_request':
        closeReply()
        turnOpen = true
        drawApproval(String(e.data.request_id ?? ''), e.data, history)
        break
      case 'turn_end':
        closeReply()
        closeApprovals()
        turnOpen = false
        if (e.data.status === 'interrupted') append(el('p', 'msg-stopped jah-chrome', 'stopped'))
        else if (e.data.status === 'cut_short') append(el('p', 'msg-stopped jah-chrome', 'cut short: Jah stopped during this turn'))
        if (refused) drawError(`${refused === 1 ? '1 step was' : `${refused} steps were`} refused by your Claude Code settings.`, 'refused')
        refused = 0
        if (!history) setStatus('idle')
        break
      case 'message':
        drawMessage(e.data)
        // A message a channel took starts no turn here, so nothing else would say it is idle.
        if (!history && typeof e.data.running === 'boolean') setStatus(e.data.running ? 'running' : 'idle')
        break
      case 'error':
        closeReply()
        if (e.data.refused === true) drawRefusal(e.data)
        else drawError(String(e.data.message ?? ''), 'error', !history && e.data.sign_in === true)
        break
    }
  }

  const start = () => {
    generation += 1
    const mine = generation
    unsubscribe?.()
    unsubscribe = null
    reply = null
    turnOpen = false
    refused = 0
    approvals.clear()
    drawn.clear()
    unconfirmed = []
    pending = []
    log.replaceChildren(empty)
    drawHead()
    if (!sessionId) {
      empty.textContent = 'not a session'
      form.hidden = true
      past.hidden = true
      return
    }
    empty.textContent = 'no messages yet'
    drawReach(true)
    const id = sessionId
    const buffer: SessionEvent[] = []
    let ready = !api.sessions.get
    unsubscribe = api.sessions.subscribe(id, (e) => {
      if (mine !== generation) return
      if (ready) handle(e)
      else buffer.push(e)
    })
    if (!api.sessions.get) return
    const first = api.sessions.get(id).then(
      (state: SessionState) => {
        if (mine !== generation) return
        if (state.host === 'codex' || state.host === 'claude-code') host = state.host
        if (state.thread) thread = state.thread
        resume = state.resume_command ?? null
        const stillPending = new Set(state.pending_approvals.map((p) => p.request_id))
        for (const e of state.events) {
          if (e.kind === 'approval_request' && stillPending.has(String(e.data.request_id))) handle(e)
          else handle(e, true)
        }
        for (const p of state.pending_approvals) {
          if (!approvals.has(p.request_id)) drawApproval(p.request_id, p.data, false)
        }
        // Events that came while the state was on its way may be in both: skip the overlap.
        const keys = state.events.map(eventKey)
        let overlap = 0
        for (let k = Math.min(buffer.length, keys.length); k > 0; k--) {
          if (buffer.slice(0, k).every((e, i) => eventKey(e) === keys[keys.length - k + i])) {
            overlap = k
            break
          }
        }
        status = state.status === 'running' ? 'running' : 'idle'
        drawHead()
        drawReach(!!state.host && !!state.thread)
        if (!state.events.length && !buffer.length && status === 'idle') track(drawRecord(mine))
        ready = true
        for (const e of buffer.slice(overlap)) handle(e)
      },
      () => {
        if (mine !== generation) return
        ready = true
        for (const e of buffer) handle(e)
      },
    )
    track(first)
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault()
    const text = input.value.trim()
    if (!text || !sessionId) return
    const sent = { text, box: drawPrincipal(text) }
    unconfirmed.push(sent)
    input.value = ''
    send.disabled = true
    note.textContent = ''
    // Running from the send, not from its answer: a short turn can end before the answer arrives.
    const before = status
    const at = heard
    setStatus('running')
    const p = api.sessions.message(sessionId, text).then(
      () => {
        send.disabled = false
      },
      (error: unknown) => {
        send.disabled = false
        if (heard === at) setStatus(before)
        const msg = errorText(error)
        unconfirmed = unconfirmed.filter((m) => m !== sent)
        const during = /409/.test(msg) && (before === 'running' || /\b(?:turn|steer)\b/.test(msg))
        sent.box.append(el('p', 'msg-failed jah-chrome', during ? `not sent: ${host ? HOST_NAMES[host] : 'the host'} cannot take a message during a turn; wait for it or stop it` : `not sent: ${msg.replace(/^\d{3}: /, '')}`))
      },
    )
    track(p)
  })

  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !composing(e)) {
      e.preventDefault()
      form.requestSubmit()
    }
  })

  stop.addEventListener('click', () => {
    if (!sessionId) return
    stop.disabled = true
    const p = api.sessions.stop(sessionId).then(
      () => {
        stop.disabled = false
      },
      (error: unknown) => {
        stop.disabled = false
        note.textContent = `could not stop: ${errorText(error)}`
      },
    )
    track(p)
  })

  const onClick = (event: MouseEvent) => {
    handleLinkClick(log, event)
  }
  log.addEventListener('click', onClick)
  start()

  return {
    root,
    settled: async () => {
      let seen = 0
      while (seen < pending.length) {
        const batch = pending.slice(seen)
        seen = pending.length
        await Promise.all(batch)
      }
    },
    update(next) {
      const nextId = sessionIdOf(next)
      view = next
      if (nextId !== sessionId) {
        sessionId = nextId
        host = hostOf(next)
        thread = typeof next.fields.host_thread === 'string' ? next.fields.host_thread : null
        status = 'idle'
        start()
        return
      }
      if (typeof next.fields.host_thread === 'string') thread = next.fields.host_thread
      host = hostOf(next) ?? host
      drawHead()
    },
    destroy() {
      generation += 1
      unsubscribe?.()
      unsubscribe = null
      log.removeEventListener('click', onClick)
      root.remove()
    },
  }
}

function selectText(node: Node): void {
  const range = document.createRange()
  range.selectNodeContents(node)
  const selection = window.getSelection()
  selection?.removeAllRanges()
  selection?.addRange(range)
}


export const session: Renderer = {
  name: 'session',
  mount(el, props) {
    return mountSession(el, props)
  },
}
