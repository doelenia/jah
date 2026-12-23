// What the session renderer reads beyond `RendererApi`. Optional and additive:
// with `sessions.get` (`GET /api/sessions/{id}`) the panel also draws what
// happened before it opened (host, status, pending approvals, this daemon run's
// events); without it, it draws from the view and the live events only.

import type { RendererApi, SessionEvent, SessionsApi } from '../types'

/** `GET /api/sessions/{id}` (`api.md` § Session routes). */
export type SessionState = {
  session_id: string
  host: 'codex' | 'claude-code'
  thread: string
  path?: string
  target?: string
  workflow_id?: string
  status: 'running' | 'idle'
  pending_approvals: { request_id: string; data: Record<string, unknown> }[]
  events: SessionEvent[]
}

export type SessionApi = RendererApi & {
  sessions: SessionsApi & {
    /** `GET /api/sessions/{id}`. */
    get?(id: string): Promise<SessionState>
  }
}
