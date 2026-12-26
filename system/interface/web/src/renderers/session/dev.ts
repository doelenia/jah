// The session panel's dev page, as it sits on the side: a Codex session and a
// Claude Code session on the world fixture. The bar scripts what a host would
// send (a streamed reply, a tool, an approval request, an error, a turn end);
// typing in the panel sends a message that the fake host echoes.

import { devFrame, type DevCase } from '../reader/dev-frame'
import { createWorldApi } from '../fields/world'
import type { SessionEvent } from '../types'
import { session } from './index'

const ID = 'session.demo.2026-12-22-001'
const codex = createWorldApi({ latency: 60 })
codex.setSession({
  session_id: ID,
  host: 'codex',
  thread: 'thr_demo_0001',
  path: 'items/sessions/demo.2026-12-22-001',
  status: 'idle',
  pending_approvals: [],
  events: [
    { kind: 'text', thread: 'thr_demo_0001', data: { text: 'I read `page.demo-notes` and the outline under **Outline the demo flow**. I will add one step per line, in your words where you wrote them.' } },
    { kind: 'tool', thread: 'thr_demo_0001', data: { name: 'read_file' } },
    { kind: 'turn_end', thread: 'thr_demo_0001', data: {} },
  ],
})
const claude = createWorldApi({ latency: 60 })
claude.setSession({ session_id: ID, host: 'claude-code', thread: '5d0c9a5e-2f1b-4a8e-9b3c-claude', path: 'items/sessions/demo.2026-12-22-001', status: 'idle', pending_approvals: [], events: [] })

const view = codex.views[ID]
const cases: DevCase[] = [
  { label: 'codex session', view, api: codex, side: true },
  { label: 'claude code session', view, api: claude, side: true },
]

const frame = devFrame('session', session, cases, codex)
let n = 0
const emit = (kind: SessionEvent['kind'], data: Record<string, unknown>) => {
  const current = frame.current()
  if (!current) return
  const api = current.api as typeof codex
  api.emit(ID, { kind, thread: 'dev', data })
  frame.log(`event ${kind} ${JSON.stringify(data)}`)
}
const button = (label: string, act: () => void) => {
  const b = document.createElement('button')
  b.type = 'button'
  b.textContent = label
  b.addEventListener('click', act)
  frame.bar.append(b)
}
button('stream a reply', () => {
  const words = 'Added three steps under ^d1a2:\n\n- open a page in the writer\n- accept a suggestion\n- time each step\n\nSee [the notes](jah:page.demo-notes#^d1a2).'.split(/(?<= )/)
  words.forEach((w, i) => setTimeout(() => emit('text', { text: w }), i * 50))
})
button('tool', () => emit('tool', { name: 'apply_patch' }))
button('approval request', () => {
  n += 1
  emit('approval_request', { request_id: `req-${n}`, description: `Run \`npm test\` in projects/demo (request ${n})` })
})
button('error / refusal', () => emit('error', { message: 'Permission to use Bash was denied.' }))
button('turn end', () => emit('turn_end', {}))
