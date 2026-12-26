// The form a workflow button opens in the side pane: which host, the first
// message, and, when the instance lies outside any project (Now, a personal
// page), which context the session belongs to: personal or a project,
// defaulting to the most recent project (dev plan Q10). It is sent as
// `context` (dev plan §1.4); without one the daemon would take the target's
// `in`, which for Now is `personal.main`.

import type { SessionStartRequest } from '../renderers/types'

export type ProjectChoice = { id: string; title: string }

export type SessionFormOptions = {
  workflow: { id: string; name: string }
  /** The address the session works on (the open instance). */
  target: string
  /** The instance's title, for the first message. */
  targetTitle: string
  /** Null when the target lies in a project; otherwise the contexts to choose from (personal, the projects). */
  projects: ProjectChoice[] | null
  defaultProject?: string | null
  defaultHost?: SessionStartRequest['host']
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
  on.textContent = `on ${opts.target}`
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
    note.textContent = 'this lies outside any project'
    row.append(name, project, note)
    form.append(row)
  }

  let host: SessionStartRequest['host'] = opts.defaultHost && HOSTS.includes(opts.defaultHost) ? opts.defaultHost : 'codex'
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
      mark()
    })
    return b
  })
  const mark = () => {
    for (const b of hostButtons) {
      const sel = b.dataset.host === host
      b.classList.toggle('is-current', sel)
      b.setAttribute('aria-checked', String(sel))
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
  form.append(hosts)

  const prompt = document.createElement('textarea')
  prompt.className = 'session-form-prompt'
  prompt.name = 'prompt'
  prompt.rows = 4
  prompt.value = `${opts.workflow.name}: ${opts.targetTitle}.`
  prompt.setAttribute('aria-label', 'first message')
  form.append(prompt)

  const error = document.createElement('div')
  error.className = 'session-form-error'
  error.hidden = true

  const actions = document.createElement('div')
  actions.className = 'session-form-actions'
  const start = document.createElement('button')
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
        workflow_id: opts.workflow.id,
        target: opts.target,
        prompt: text,
        ...(project ? { context: project.value } : {}),
      })
    } catch (err) {
      error.textContent = err instanceof Error ? err.message : String(err)
      error.hidden = false
      start.disabled = false
    }
  })

  queueMicrotask(() => prompt.focus())
  return form
}
