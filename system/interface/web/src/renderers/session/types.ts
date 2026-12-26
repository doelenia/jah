// What the session renderer reads beyond `RendererApi`. `sessions.get`
// (`GET /api/sessions/{id}`) is now an optional part of `SessionsApi` itself;
// these names stay for the renderers and dev pages that import them. With it
// the panel also draws what happened before it opened (host, status, pending
// approvals, this daemon run's events); without it, it draws from the view and
// the live events only.

import type { RendererApi, SessionsApi, SessionState } from '../types'

/** `GET /api/sessions/{id}` (`api.md` § Session routes). */
export type { SessionState }

export type SessionApi = RendererApi & {
  sessions: SessionsApi & {
    /** `GET /api/sessions/{id}`. */
    get?(id: string): Promise<SessionState>
  }
}
