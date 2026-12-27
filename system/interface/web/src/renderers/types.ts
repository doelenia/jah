// The contract between the shell and the renderers (dev plan §1.3, `api.md`
// "The web side"). These names are final for the interface layer: the shell
// (J7) and the other renderers (J8) build on them without editing this file.
// Anything added later is optional.

/** An interface as `resolve_interface` gives it. */
export type InterfaceRef = {
  id: string
  renderer: string
  options?: Record<string, unknown>
}

/** Everything a renderer needs to draw one instance (`GET /api/instance`). */
export type InstanceView = {
  /** The address asked for. */
  address: string
  /** The instance id, or null when the target is a path. */
  id: string | null
  /** The type id. */
  type: string
  /** From the principal root. */
  path: string
  /** A page's frontmatter, otherwise its `instance.yaml` fields. */
  fields: Record<string, unknown>
  /** The text the instance holds: a page's whole file (frontmatter included), a document's text. */
  content?: string
  interface: InterfaceRef & { alternatives: InterfaceRef[] }
  /** Workflows that can run on it. `self`: the instance is this workflow, and it runs on no instance. */
  actions: { id: string; name: string; inputs?: unknown; self?: boolean }[]
  /** For a directory only: its items, from declared structure (pages from their frontmatter). */
  items?: InstanceItem[]
  /** For a directory only: its content type's `type.yaml` `fields`, which the collection uses for columns. */
  item_fields?: Record<string, Record<string, unknown>>
}

/** One item of a directory's `InstanceView` (`api.md`, `GET /api/instance`). */
export type InstanceItem = {
  /** The instance id, else the path from the principal root. */
  address: string
  id?: string | null
  title?: string
  /** The type id (`type.task`). */
  type?: string
  /** From the principal root. */
  path?: string
  /** A page's frontmatter, otherwise its `instance.yaml` fields. */
  fields?: Record<string, unknown>
}

/** One result of `GET /api/search`. */
export type SearchHit = { id: string; title: string; type: string; path: string }

/** An act as the record holds it (`activity-spec.md`). */
export type Act = {
  id: string
  t: string
  actor: string
  via?: string
  op: string
  [field: string]: unknown
}

/**
 * `POST /api/sessions`. The session's context is `context` when given, else
 * `project` (an older name for one), else the first context in the target's
 * `in`, else `personal.main` (dev plan §1.4).
 */
export type SessionStartRequest = {
  host: 'codex' | 'claude-code'
  /** The context id the session belongs to (`project.ausna`, `personal.main`). */
  context?: string
  /** Still accepted as a name for `context`. */
  project?: string
  workflow_id?: string
  target?: string
  prompt: string
}

export type SessionStarted = { session_id: string; thread: string }

/** A chat runner event, as `{kind, thread, data}`. */
export type SessionEvent = {
  /** `message` is a `message` act on the session: `{id, t, actor, via, text, attach?, running?}`. */
  kind: 'text' | 'tool' | 'approval_request' | 'turn_end' | 'error' | 'message'
  thread: string
  data: Record<string, unknown>
}

/** `GET /api/sessions/{id}` (`api.md` § Session routes). */
export type SessionState = {
  session_id: string
  /** null for a session no chat host has run on this machine. */
  host: 'codex' | 'claude-code' | null
  thread: string
  /** The session folder, from the principal root. */
  path: string
  target?: string
  workflow_id?: string
  /** Claude Code only: the command that goes on with this session in a terminal. */
  resume_command?: string
  /** Running while a turn is in progress. */
  status: 'running' | 'idle'
  pending_approvals: { request_id: string; data: Record<string, unknown> }[]
  /** The conversation so far, oldest first: the host's events kept on this machine, and the session's `message` acts. */
  events: SessionEvent[]
}

export type SessionsApi = {
  start(req: SessionStartRequest): Promise<SessionStarted>
  message(id: string, text: string, attach?: string[]): Promise<void>
  stop(id: string): Promise<void>
  answer(id: string, requestId: string, allow: boolean): Promise<void>
  /** Session events for one session; returns the function that stops them. */
  subscribe(id: string, onEvent: (event: SessionEvent) => void): () => void
  /**
   * `GET /api/sessions/{id}`: the session's host, thread, status, pending
   * approvals and conversation so far. Optional: the session panel draws
   * from the view and the live events without it.
   */
  get?(id: string): Promise<SessionState>
}

/** `POST /api/pages`. With `now: true`, today's Now page. `body`: the page's text, in the page format. */
export type NewPage = { title?: string; in?: string[]; now?: boolean; body?: string }

/** What `POST /api/pages` answers: the page, and whether this call made it. */
export type PageCreated = { id: string; path: string; created: boolean }

/** A chat host on this machine (`GET /api/hosts`). */
export type ChatHost = {
  host: SessionStartRequest['host']
  installed: boolean
  /** null: the host does not say. */
  signed_in: boolean | null
  /** Its own sign-in page is open in the browser now. */
  signing_in: boolean
}

export type HostsApi = {
  list(): Promise<ChatHost[]>
  /** `POST /api/hosts/{host}/sign-in`: open the host's own sign-in page in the browser. */
  signIn(host: ChatHost['host']): Promise<void>
}

/** How a renderer reaches the daemon. The shell gives the real one; `fake-api.ts` an in-memory one. */
export type RendererApi = {
  /** `GET /api/search?q=`: Jah instances by title or id. */
  search(q: string): Promise<SearchHit[]>
  /** `POST /api/files`: store a file in the page's `files/YYYY-MM/`; gives the path relative to the page. */
  upload(file: File | Blob, pageId: string): Promise<string>
  /** The URL that shows a file a page links to (`files/2026-12/9f2c1a.png`). */
  fileUrl(pageId: string, relPath: string): string
  /** `POST /api/act`: write an act; gives it back as written. */
  act(fields: Record<string, unknown>): Promise<Act>
  sessions: SessionsApi
  /** `POST /api/pages`. Without it the writer offers no "turn into page". */
  createPage?(page: NewPage): Promise<PageCreated>
  /** `GET /api/document`: the text of a file an address names. */
  document?(address: string): Promise<{ markdown: string }>
  hosts?: HostsApi
}

export type RendererProps = {
  view: InstanceView
  api: RendererApi
  /** The instance's new content (for a page: the whole file). The shell saves it. */
  onChange(content: string): void
}

export type MountedRenderer = {
  /** The same instance, changed (on disk, or by the shell). */
  update(view: InstanceView): void
  destroy(): void
}

export type Renderer = {
  name: string
  mount(el: HTMLElement, props: RendererProps): MountedRenderer
}
