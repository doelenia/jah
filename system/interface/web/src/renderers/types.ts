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
  /** Workflows that can run on it. */
  actions: { id: string; name: string; inputs?: unknown }[]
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

/** `POST /api/sessions`. */
export type SessionStartRequest = {
  host: 'codex' | 'claude-code'
  project?: string
  workflow_id?: string
  target?: string
  prompt: string
}

export type SessionStarted = { session_id: string; thread: string }

/** A chat runner event, as `{kind, thread, data}`. */
export type SessionEvent = {
  kind: 'text' | 'tool' | 'approval_request' | 'turn_end' | 'error'
  thread: string
  data: Record<string, unknown>
}

export type SessionsApi = {
  start(req: SessionStartRequest): Promise<SessionStarted>
  message(id: string, text: string, attach?: string[]): Promise<void>
  stop(id: string): Promise<void>
  answer(id: string, requestId: string, allow: boolean): Promise<void>
  /** Session events for one session; returns the function that stops them. */
  subscribe(id: string, onEvent: (event: SessionEvent) => void): () => void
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
