// What the shell reads and writes through the daemon (`system/interface/api.md`),
// beyond the `RendererApi` the renderers get. The client (`http.ts`) and the
// mock daemon (`../mock`) both speak these shapes.

import type { Act, InstanceView, RendererApi, SessionEvent, SessionsApi, SessionState } from '../renderers/types'

export type { SessionState }

/** What a node of `GET /api/tree` is: a context, a designed part, a collection of items, or an item. */
export type TreeNodeKind = 'context' | 'part' | 'collection' | 'item'

/** A node of `GET /api/tree`. */
export type TreeNode = {
  /**
   * Instance id when it has one, else the path from the principal root. A
   * virtual node's address is `now` or `<context id>/<type key>`: no instance.
   */
  address: string
  title: string
  /** Type id, e.g. `type.page`. A virtual group's is the type it groups. */
  type: string
  /** From the principal root. A virtual node's is its type's home. */
  path: string
  kind: TreeNodeKind
  /**
   * The contexts it belongs to, as context ids: an item's membership (a page's
   * map reduced to its keys; none gives `personal.main`), the owner of a part or
   * a collection, the context around a nested context (`[]` at the top).
   */
  in: string[]
  /** The `Now` root and the by-type groups: no instance stands behind them, so they only fold. */
  virtual?: boolean
  /** Declared structure below it, then linked items by type; omitted for a leaf. */
  children?: TreeNode[]
}

/**
 * `GET /api/tree`. `now`: today's Now page id (even before it exists). `roots`:
 * `Now` (the Now pages, newest first), then the top-level contexts, personal first.
 */
export type Tree = { now: string; roots: TreeNode[] }

/** `POST /api/pages`. With `now: true`, today's Now page. */
export type NewPage = { title?: string; in?: string[]; now?: boolean }

/** What `POST /api/pages` answers: the page, and whether this call made it. */
export type PageCreated = { id: string; path: string; created: boolean }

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

/** `current.yaml` (`interface.md` §5), as `GET /api/current` gives it. */
export type Current = {
  views?: Record<string, { main?: string; side?: string; selection?: string }>
  recent?: string[]
  pinned?: string[]
  open_suggestions?: string[]
  seen?: Record<string, string>
  /**
   * `GET /api/current` only: the daemon machine's short name, so the browser
   * can name its device. Not in `current.yaml`, so a `current` event lacks it.
   */
  device?: string
  /** `GET /api/current` only: the system version the daemon runs. */
  version?: string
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
  /** The session routes, with `get` always given (`GET /api/sessions/{id}`). */
  sessions: SessionsApi & { get(id: string): Promise<SessionState> }
  /** `GET /api/tree`. */
  tree(): Promise<Tree>
  /** `GET /api/instance?address=`. */
  instance(address: string): Promise<InstanceView>
  /** `GET /api/page?id=`. */
  page(id: string): Promise<PageFile>
  /**
   * `PUT /api/page`: saves a page that exists. A stale hash, or a null one,
   * rejects with an `ApiError` of status 409 whose `body.hash` is the file's
   * current hash; an unknown id, with 404. It never creates a page.
   */
  savePage(id: string, markdown: string, baseHash: string | null, view?: string): Promise<{ hash: string }>
  /**
   * `POST /api/pages`: make a page; the daemon picks its id and path. With
   * `now: true`, today's Now page, made only if it is missing (`created` says which).
   */
  createPage(page: NewPage): Promise<PageCreated>
  /** `GET /api/document?address=`. */
  document(address: string): Promise<DocumentFile>
  /** `GET /api/current`. */
  current(): Promise<Current>
  /** `GET /api/activity?since=`: the acts after `since`, or today's. */
  activity(since?: string): Promise<Act[]>
  /** `GET /api/sessions/{id}`; the same as `sessions.get(id)`. */
  session(id: string): Promise<SessionState>
  /** Every frame of `/ws?role=ui`, and the connection's state. Returns the function that stops them. */
  subscribe(onEvent: (event: ShellEvent) => void): () => void
  /** Close `/ws` and stop reconnecting. */
  close(): void
}
