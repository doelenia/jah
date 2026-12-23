// What the shell reads and writes through the daemon (`system/interface/api.md`),
// beyond the `RendererApi` the renderers get. The client (`http.ts`) and the
// mock daemon (`../mock`) both speak these shapes.

import type { Act, InstanceView, RendererApi, SessionEvent } from '../renderers/types'

/** A node of `GET /api/tree`. */
export type TreeNode = {
  /** Instance id when it has one, else the path from the principal root. */
  address: string
  title: string
  /** Type id, e.g. `type.page`. */
  type: string
  /** From the principal root. */
  path: string
  /** Declared structure below it; omitted for a leaf. */
  children?: TreeNode[]
}

/** `GET /api/tree`: today's Now page id (even before it exists), then personal and each project. */
export type Tree = { now: string; roots: TreeNode[] }

/** `GET /api/page?id=`. */
export type PageFile = {
  frontmatter: Record<string, unknown>
  /** The whole file, frontmatter included, exactly as on disk. */
  markdown: string
  /** SHA-256 of the file's bytes, in hex. `PUT /api/page` needs it back. */
  hash: string
}

/** `GET /api/document?address=`. */
export type DocumentFile = { address: string; path: string; markdown: string; hash: string }

/** `current.yaml` (`interface.md` §5). */
export type Current = {
  views?: Record<string, { main?: string; side?: string; selection?: string }>
  recent?: string[]
  pinned?: string[]
  open_suggestions?: string[]
  seen?: Record<string, string>
}

/** `GET /api/sessions/{id}`. */
export type SessionState = {
  session_id: string
  host: 'codex' | 'claude-code'
  thread: string
  path: string
  target?: string
  workflow_id?: string
  status: 'running' | 'idle'
  pending_approvals: { request_id: string; data: Record<string, unknown> }[]
  events: SessionEvent[]
}

/** A frame of `/ws?role=ui`. */
export type DaemonEvent =
  | { type: 'act'; act: Act }
  | { type: 'current'; current: Current }
  | { type: 'file'; path: string }
  | { type: 'session'; session_id: string; event: SessionEvent }

/** Not from the daemon: the client's own word on the `/ws` connection. */
export type ConnectionEvent = { type: 'connection'; state: 'open' | 'closed' }

export type ShellEvent = DaemonEvent | ConnectionEvent

/** The error body of every route: `{error}`, plus `issues` (400) or `hash` (409). */
export type ErrorBody = { error: string; issues?: string[]; hash?: string; [key: string]: unknown }

export class ApiError extends Error {
  readonly status: number
  readonly body: ErrorBody

  constructor(status: number, body: ErrorBody) {
    super(`${status}: ${body.error}`)
    this.name = 'ApiError'
    this.status = status
    this.body = body
  }
}

/** The renderers' API plus the routes only the shell uses. */
export type ShellApi = RendererApi & {
  /** `GET /api/tree`. */
  tree(): Promise<Tree>
  /** `GET /api/instance?address=`. */
  instance(address: string): Promise<InstanceView>
  /** `GET /api/page?id=`. */
  page(id: string): Promise<PageFile>
  /**
   * `PUT /api/page`. `baseHash: null` creates the page. A stale hash rejects
   * with an `ApiError` of status 409 whose `body.hash` is the file's current hash.
   */
  savePage(id: string, markdown: string, baseHash: string | null, view?: string): Promise<{ hash: string }>
  /** `GET /api/document?address=`. */
  document(address: string): Promise<DocumentFile>
  /** `GET /api/current`. */
  current(): Promise<Current>
  /** `GET /api/activity?since=`: the acts after `since`, or today's. */
  activity(since?: string): Promise<Act[]>
  /** `GET /api/sessions/{id}`. */
  session(id: string): Promise<SessionState>
  /** Every frame of `/ws?role=ui`, and the connection's state. Returns the function that stops them. */
  subscribe(onEvent: (event: ShellEvent) => void): () => void
  /** Close `/ws` and stop reconnecting. */
  close(): void
}
