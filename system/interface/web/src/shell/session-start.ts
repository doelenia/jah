// The form "chat" or a workflow button opens in the side pane: which host (and
// its sign-in, when it is signed out), the first message, and, when the instance
// lies outside any project (Now, a personal page), which context the session
// belongs to: personal or a project, defaulting to the most recent project (dev
// plan Q10). It is sent as `context` (dev plan §1.4); without one the daemon
// would take the target's `in`, which for Now is `personal.main`.

import type { ChatHost, HostsApi, SessionStartRequest } from '../renderers/types'
import { HOST_TITLES, signInLine } from '../util/hosts'
import { composing } from '../util/keys'

export type ProjectChoice = { id: string; title: string }

export type SessionFormOptions = {
  /** Null for a plain chat. */
  workflow: { id: string; name: string } | null
  /** The address the session works on (the open instance). Null: none, as for a workflow run by itself. */
  target: string | null
  /** The instance's title, for the first message. */
  targetTitle: string
  /** Where the session belongs when there is no target to say it and nothing to choose. */
  context?: string | null
  /** Null when the target lies in a project; otherwise the contexts to choose from (personal, the projects). */
  projects: ProjectChoice[] | null
  defaultProject?: string | null
  defaultHost?: SessionStartRequest['host']
  /** The hosts here: whether each is installed and signed in. */
  hosts?: HostsApi
  start(req: SessionStartRequest): Promise<void>
  cancel(): void
}

const HOSTS: SessionStartRequest['host'][] = ['codex', 'claude-code']

export function sessionForm(opts: SessionFormOptions): HTMLElement {
  const form = document.createElement('form')
  form.className = 'session-form jah-chrome'
  form.noValidate = true

  const on = document.createElement('div')
  on.className = 'session-form-on'
  on.textContent = opts.target ? `about ${opts.targetTitle}` : opts.workflow ? `runs ${opts.workflow.name}` : 'about nothing in particular'
  if (opts.target) on.title = opts.target
  form.append(on)

  let project: HTMLSelectElement | null = null
  if (opts.projects) {
    const row = document.createElement('label')
    row.className = 'session-form-row'
    const name = document.createElement('span')
    name.textContent = 'context'
    project = document.createElement('select')
    project.name = 'context'
    for (const p of opts.projects) {
      const option = document.createElement('option')
      option.value = p.id
      option.textContent = p.title
      option.selected = p.id === opts.defaultProject
      project.append(option)
    }
    const note = document.createElement('span')
    note.className = 'session-form-note'
    note.textContent = 'which project this chat belongs to'
    row.append(name, project, note)
    form.append(row)
  }

  let host: SessionStartRequest['host'] = opts.defaultHost && HOSTS.includes(opts.defaultHost) ? opts.defaultHost : 'codex'
  let chosen = false // by a click, not by default
  let known: ChatHost[] = []
  const hosts = document.createElement('div')
  hosts.className = 'session-form-row'
  hosts.setAttribute('role', 'radiogroup')
  hosts.setAttribute('aria-label', 'host')
  const hostLabel = document.createElement('span')
  hostLabel.textContent = 'host'
  hosts.append(hostLabel)
  const hostButtons = HOSTS.map((h) => {
    const b = document.createElement('button')
    b.type = 'button'
    b.className = 'pane-alt'
    b.dataset.host = h
    b.setAttribute('role', 'radio')
    b.textContent = h
    b.addEventListener('click', () => {
      host = h
      chosen = true
      mark()
    })
    return b
  })
  const account = document.createElement('div')
  account.className = 'session-form-account'
  const start = document.createElement('button')
  const usable = (h: SessionStartRequest['host']) => {
    const found = known.find((k) => k.host === h)
    return !found || (found.installed && found.signed_in !== false)
  }
  const mark = () => {
    for (const b of hostButtons) {
      const sel = b.dataset.host === host
      b.classList.toggle('is-current', sel)
      b.setAttribute('aria-checked', String(sel))
    }
    start.disabled = !usable(host)
    account.replaceChildren()
    const now = known.find((k) => k.host === host)
    if (now && !now.installed) account.textContent = `${HOST_TITLES[host]} is not installed on this Mac.`
    else if (now && now.signed_in === false && opts.hosts) {
      account.append(
        signInLine(host, opts.hosts, () => {
          now.signed_in = true
          start.disabled = !usable(host)
        }),
      )
    }
  }
  hostButtons.forEach((b, i) => {
    if (i) {
      const sep = document.createElement('span')
      sep.className = 'pane-sep'
      sep.textContent = '·'
      hosts.append(sep)
    }
    hosts.append(b)
  })
  mark()
  form.append(hosts, account)
  opts.hosts?.list().then(
    (list) => {
      known = list
      const other = HOSTS.find((h) => usable(h))
      if (!chosen && !usable(host) && other) host = other
      mark()
    },
    () => {}, // unknown: the start itself will say
  )

  const prompt = document.createElement('textarea')
  prompt.className = 'session-form-prompt'
  prompt.name = 'prompt'
  prompt.rows = 4
  prompt.value = opts.workflow ? (opts.target ? `${opts.workflow.name}: ${opts.targetTitle}.` : `${opts.workflow.name}.`) : ''
  prompt.placeholder = 'What should Jah do?'
  prompt.setAttribute('aria-label', 'first message')
  prompt.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !composing(e)) {
      e.preventDefault()
      form.requestSubmit(start.disabled ? null : start)
    }
  })
  form.append(prompt)

  const error = document.createElement('div')
  error.className = 'session-form-error'
  error.hidden = true

  const actions = document.createElement('div')
  actions.className = 'session-form-actions'
  start.type = 'submit'
  start.className = 'btn btn-main'
  start.textContent = 'start'
  const cancel = document.createElement('button')
  cancel.type = 'button'
  cancel.className = 'btn btn-sub'
  cancel.textContent = 'cancel'
  cancel.addEventListener('click', () => opts.cancel())
  actions.append(start, cancel)
  form.append(actions, error)

  form.addEventListener('submit', async (e) => {
    e.preventDefault()
    if (start.disabled) return
    const text = prompt.value.trim()
    if (!text) {
      error.textContent = 'write the first message'
      error.hidden = false
      return
    }
    start.disabled = true
    error.hidden = true
    try {
      await opts.start({
        host,
        ...(opts.workflow ? { workflow_id: opts.workflow.id } : {}),
        ...(opts.target ? { target: opts.target } : {}),
        prompt: text,
        ...(project ? { context: project.value } : !opts.target && opts.context ? { context: opts.context } : {}),
      })
    } catch (err) {
      error.textContent = err instanceof Error ? err.message : String(err)
      error.hidden = false
      start.disabled = !usable(host)
    }
  })

  prompt.dataset.focus = ''
  return form
}
