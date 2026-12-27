// An in-memory daemon: every route of `system/interface/api.md` and every
// `/ws` event, on the shared fixture's pages and record, in the new layout
// (storage switch plan §1.2, §1.5). It answers through a
// `fetch` and a `WebSocket` of its own, so the real client (`../api/http.ts`)
// runs against it unchanged:
//
//   const mock = createMockDaemon()
//   const api = createHttpApi({ fetch: mock.fetch, WebSocket: mock.WebSocket, fileUrl: mock.fileUrl })
//
// Credentials: a request with `Authorization: Bearer <agentToken>` is the
// agent; any other is the UI (the browser's cookie is assumed). The route
// table and the op lists follow `api.md`, so the client's mistakes show here
// as they would on the daemon. Content is diffed and applied by line, which is
// coarser than `pages.diff_blocks` and `pages.apply_act`; it is enough for the shell.
//
// The tree is built on every read, as the daemon builds it from the index: the
// declared structure (`STRUCTURE`), with each context's linked items grouped by
// type under it (items whose `in` names it; no `in` means `personal.main`), and
// the Now pages in a `Now` root of their own. Like the daemon, the mock alone
// picks paths and ids (`POST /api/pages`, `POST /api/sessions`).
//
// A directory's `InstanceView` carries its `items` (the instances directly
// inside it, from the declared structure; pages from their frontmatter) and
// its content type's `item_fields`. `GET /api/current` adds `device`, the
// daemon machine's name. A session's context is `context`, else `project`,
// else the first context in the target's `in`, else `personal.main` (dev plan §1.4).

import { readFrontmatter, splitFrontmatter, writeFrontmatter } from '../markdown/frontmatter'
import { placeholderImage } from '../renderers/fake-api'
import type { Act, InstanceItem, InstanceView, InterfaceRef, SearchHit, SessionEvent } from '../renderers/types'
import type { Current, ErrorBody, PageCreated, SessionState, Tree, TreeNode } from '../api/types'
import type { WebSocketLike } from '../api/http'
import { contextIds, splitAddress } from '../util/address'
import { dayOf, isoWithOffset } from '../util/time'
import {
  DEMO_SUGGESTIONS,
  DOCUMENTS,
  FIXTURE_DEVICE,
  FIXTURE_IMAGE,
  FIXTURE_NOW,
  FIXTURE_OFFSET,
  HOMES,
  INTERFACES,
  OTHERS,
  PAGES,
  SESSIONS,
  STRUCTURE,
  TYPE_FIELDS,
  WORKFLOWS,
  fixtureActs,
  fixtureCurrent,
  type Decl,
} from './fixture'

export type MockDaemonOptions = {
  /** The clock. Default: the fixture's (2026-12-22T18:00-03:00), running from when the mock was made. */
  now?: () => Date
  /** The zone of the record, minutes east of UTC (default the fixture's, -180). */
  offsetMinutes?: number
  /** Milliseconds before each answer (default 0). */
  latency?: number
  /** Milliseconds between a fake chat host's events (default 0). */
  streamDelay?: number
  /** The daemon machine's name, for writes without `view` (default `mac`). */
  device?: string
  /** The agent credential (default `mock-agent-token`). */
  agentToken?: string
  /** Add the dev page's extra suggestions (`DEMO_SUGGESTIONS`). */
  demoSuggestions?: boolean
}

type Credential = 'ui' | 'agent'

type PageRecord = { id: string; path: string; markdown: string; hash: string }

type SessionRecord = SessionState & {
  /** The context the session belongs to (`project.demo`, `personal.main`). */
  context: string
  turn: number
  answered: Set<string>
  steps: ReturnType<typeof setTimeout>[]
}

export type MockDaemon = {
  fetch(input: string | URL | Request, init?: RequestInit): Promise<Response>
  WebSocket: new (url: string) => WebSocketLike
  /** An object URL for an uploaded file; a labelled placeholder for the fixture's image. */
  fileUrl(pageId: string, relPath: string): string
  /** The agent's side, for tests and the dev page: what `jah_act` would send. */
  agent: {
    act(fields: Record<string, unknown>): Promise<Act>
  }
  /** Change a page as an editor outside Jah would: an `external` edit and a `file` event. */
  editOutside(id: string, markdown: string): Promise<void>
  /** A host's sign-in on this machine: out, or in (which ends an open sign-in page). */
  setSignedIn(host: 'codex' | 'claude-code', signedIn: boolean): void
  /** Close every `/ws` connection from the daemon's side. */
  dropConnections(): void
  /** Inspection, for tests and the dev page. */
  state: {
    acts: Act[]
    current: Current
    pages: Map<string, PageRecord>
    sessions: Map<string, SessionRecord>
    files: Map<string, Blob>
    sockets(): number
  }
  /** The mock's clock, for the shell's own times. */
  now(): Date
  /** Settle pending hashes (setup is asynchronous). */
  ready: Promise<void>
}

class HttpError extends Error {
  constructor(
    readonly status: number,
    readonly body: ErrorBody,
  ) {
    super(body.error)
  }
}

const fail = (status: number, error: string, extra: Record<string, unknown> = {}): never => {
  throw new HttpError(status, { error, ...extra })
}

// Op lists and required fields (`activity/model.py`, `api.md`).
const LOOKING = new Set(['open', 'select', 'view', 'close', 'pin', 'unpin'])
const PRINCIPAL = new Set(['accept', 'reject', 'answer'])
const AGENT = new Set(['open', 'close', 'suggest', 'message'])
const REQUIRED: Record<string, string[]> = {
  open: ['at', 'view'],
  select: ['at', 'view'],
  view: ['at', 'from', 'to'],
  close: ['at', 'view'],
  pin: ['at'],
  unpin: ['at'],
  suggest: ['at', 'act', 'why'],
  accept: ['ref'],
  reject: ['ref'],
  message: ['at', 'after'],
}
const ACT_ID = /^\d{4}-\d{2}-\d{2}\.[1-9]\d*$/
const RANGE = /:(\d+)-(\d+)$/
const VIEW = /^[^.\s]+(?:\.[^.\s]+)*\.(main|side)$/

async function sha256(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text)
  const digest = await crypto.subtle.digest('SHA-256', bytes)
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

function json(status: number, body: unknown): Response {
  if (status === 204) return new Response(null, { status })
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

export { splitAddress }

function slug(id: string): string {
  return id.replace(/^page\./, '')
}

const NOW_PAGE = /^page\.now-/

/** An item's membership: its `in`, or `personal.main` when it names none. */
function membership(fields: Record<string, unknown>): string[] {
  const ids = contextIds(fields.in)
  return ids.length ? ids : ['personal.main']
}

/** A page file's slug for a title: lower case, words joined by `-`. */
function titleSlug(title: string): string {
  return title
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60)
}

// A block, for the line diff: one non-empty line of the body, without its list
// marker, checkbox, quote marker and block id.
const MARKER = /^\s*(?:>\s?)*(?:(?:[-*+]|\d+[.)])\s+)?(?:\[[ xX]\]\s+)?/
const LINE_ID = /\s+\^([a-z0-9]{4})\s*$/

function lineText(line: string): string {
  return line.replace(LINE_ID, '').replace(MARKER, '').trim()
}

function lineId(line: string): string | null {
  return LINE_ID.exec(line)?.[1] ?? null
}

function bodyLines(markdown: string): string[] {
  return splitFrontmatter(markdown)
    .body.split('\n')
    .map((l) => l.replace(/\s+$/, ''))
    .filter((l) => l.trim() !== '')
}

/** Act fields for each changed line: `insert`, `edit`, `delete` (a coarse `pages.diff_blocks`). */
export function diffLines(pageId: string, before: string, after: string): Record<string, unknown>[] {
  const a = before ? bodyLines(before) : []
  const b = bodyLines(after)
  const n = a.length
  const m = b.length
  const lcs: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1])
  const out: Record<string, unknown>[] = []
  const at = (line: string) => (lineId(line) ? `${pageId}#^${lineId(line)}` : pageId)
  let removed: string[] = []
  let added: string[] = []
  const flush = () => {
    const pairs = Math.min(removed.length, added.length)
    for (let k = 0; k < pairs; k++) out.push({ op: 'edit', at: at(added[k]), before: lineText(removed[k]), after: lineText(added[k]) })
    for (const line of removed.slice(pairs)) out.push({ op: 'delete', at: at(line), before: lineText(line) })
    for (const line of added.slice(pairs)) out.push({ op: 'insert', at: at(line), after: lineText(line) })
    removed = []
    added = []
  }
  let i = 0
  let j = 0
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) {
      flush()
      i++
      j++
    } else if (j < m && (i >= n || lcs[i][j + 1] >= lcs[i + 1][j])) added.push(b[j++])
    else removed.push(a[i++])
  }
  flush()
  return out
}

export function createMockDaemon(options: MockDaemonOptions = {}): MockDaemon {
  const offset = options.offsetMinutes ?? FIXTURE_OFFSET
  const started = Date.now()
  const fixtureStart = Date.parse(FIXTURE_NOW)
  const now = options.now ?? (() => new Date(fixtureStart + (Date.now() - started)))
  const latency = options.latency ?? 0
  const streamDelay = options.streamDelay ?? 0
  const device = options.device ?? FIXTURE_DEVICE
  const agentToken = options.agentToken ?? 'mock-agent-token'

  const iso = (d = now()) => isoWithOffset(d, offset)
  const today = () => dayOf(now(), offset)

  // --- state

  const pages = new Map<string, PageRecord>()
  const documents = new Map(DOCUMENTS.map((d) => [d.address, { ...d }]))
  const others = new Map(OTHERS.map((o) => [o.id, { ...o, fields: { ...o.fields } }]))
  const acts: Act[] = fixtureActs()
  const current: Current = fixtureCurrent()
  const sessions = new Map<string, SessionRecord>()
  /** Which hosts are signed in; `signIn` in the tests changes it. */
  const signedIn: Record<string, boolean> = { codex: true, 'claude-code': true }
  const signingIn = new Set<string>()
  const files = new Map<string, Blob>()
  const fileUrls = new Map<string, string>()

  for (const s of SESSIONS) sessions.set(s.session_id, { ...s, status: 'idle', pending_approvals: [], events: [], turn: 0, answered: new Set(), steps: [] })

  const bytes = Uint8Array.from(atob(FIXTURE_IMAGE.base64), (c) => c.charCodeAt(0))
  files.set(`${FIXTURE_IMAGE.pageId}\u0000${FIXTURE_IMAGE.path}`, new Blob([bytes], { type: 'image/png' }))

  const ready = (async () => {
    for (const p of PAGES) pages.set(p.id, { ...p, hash: await sha256(p.markdown) })
  })()

  // --- /ws

  const sockets = new Set<MockSocket>()

  class MockSocket implements WebSocketLike {
    onopen: WebSocketLike['onopen'] = null
    onmessage: WebSocketLike['onmessage'] = null
    onclose: WebSocketLike['onclose'] = null
    onerror: WebSocketLike['onerror'] = null
    readyState = 0
    readonly role: string | null
    readonly host: string | null

    constructor(url: string) {
      const u = new URL(url, 'ws://127.0.0.1')
      this.role = u.searchParams.get('role')
      this.host = u.searchParams.get('host')
      queueMicrotask(() => {
        if (this.readyState !== 0) return
        // Only the UI role is open to this mock's (cookie) credential.
        if (this.role !== 'ui') {
          this.readyState = 3
          this.onclose?.({ code: 1008, reason: 'role=ui only' })
          return
        }
        this.readyState = 1
        sockets.add(this)
        this.onopen?.({})
      })
    }

    send(): void {
      // Clients send nothing; a frame from a client is ignored.
    }

    close(): void {
      if (this.readyState === 3) return
      this.readyState = 3
      sockets.delete(this)
      queueMicrotask(() => this.onclose?.({ code: 1000 }))
    }

    push(frame: string): void {
      if (this.readyState === 1) this.onmessage?.({ data: frame })
    }
  }

  const publish = (event: Record<string, unknown>) => {
    const frame = JSON.stringify(event)
    queueMicrotask(() => {
      for (const s of [...sockets]) s.push(frame)
    })
  }

  // --- the tree

  const home = (typeKey: string) => HOMES.find((h) => h.type === typeKey)!

  /** Every instance of an item type, with its membership. */
  const linkedItems = (): (TreeNode & { kind: 'item' })[] => {
    const items: (TreeNode & { kind: 'item' })[] = []
    for (const p of pages.values()) {
      const fm = readFrontmatter(p.markdown).frontmatter
      items.push({ address: p.id, title: titleOf(p.markdown, p.id), type: 'type.page', path: p.path, kind: 'item', in: membership(fm) })
    }
    for (const o of others.values()) {
      if (!HOMES.some((h) => `type.${h.type}` === o.type) || o.type === 'type.page') continue
      const name = o.fields.title ?? o.fields.name
      items.push({ address: o.id, title: typeof name === 'string' ? name : o.id, type: o.type, path: o.path, kind: 'item', in: membership(o.fields) })
    }
    items.sort((a, b) => (a.address < b.address ? -1 : a.address > b.address ? 1 : 0))
    // Sessions newest first, called by their goal.
    const past = items.filter((i) => i.type === 'type.session').sort((a, b) => (a.address.slice(-14) < b.address.slice(-14) ? 1 : -1))
    for (const s of past) s.title = String(others.get(s.address)?.fields.goal ?? s.title)
    return [...items.filter((i) => i.type !== 'type.session'), ...past]
  }

  /** `GET /api/tree`'s roots: `Now`, then each top-level context with its parts and its linked items by type. */
  const buildTree = (): TreeNode[] => {
    const items = linkedItems()
    const leaf = ({ children: _c, ...node }: TreeNode): TreeNode => node
    const nowPages = items.filter((i) => NOW_PAGE.test(i.address)).sort((a, b) => (a.address < b.address ? 1 : -1))
    const nowRoot: TreeNode = { address: 'now', title: 'Now', type: 'type.page', path: home('page').path, kind: 'collection', in: [], virtual: true, children: nowPages.map(leaf) }
    const build = (d: Decl, context: string | null): TreeNode => {
      const node: TreeNode = { address: d.address, title: d.title, type: d.type, path: d.path, kind: d.kind, in: context ? [context] : [] }
      const own = d.kind === 'context' ? d.address : context
      const children = (d.children ?? []).map((c) => build(c, own))
      if (d.kind === 'context') {
        const order = (t: string) => (t === 'page' ? 0 : t === 'session' ? 2 : 1)
        for (const h of [...HOMES].sort((a, b) => order(a.type) - order(b.type))) {
          const list = items.filter((i) => i.type === `type.${h.type}` && !NOW_PAGE.test(i.address) && i.in.includes(d.address))
          if (list.length) children.push({ address: `${d.address}/${h.type}`, title: h.title, type: `type.${h.type}`, path: h.path, kind: 'collection', in: [d.address], virtual: true, children: list.map(leaf) })
        }
      }
      return children.length ? { ...node, children } : node
    }
    return [nowRoot, ...STRUCTURE.map((d) => build(d, null))]
  }

  const walk = (fn: (node: TreeNode, parent: TreeNode | null) => boolean | void, roots = buildTree()) => {
    const visit = (node: TreeNode, parent: TreeNode | null): boolean => {
      if (fn(node, parent)) return true
      return (node.children ?? []).some((c) => visit(c, node))
    }
    roots.some((r) => visit(r, null))
  }

  /** The node of an instance (never a virtual one). */
  const findNode = (address: string): TreeNode | null => {
    let found: TreeNode | null = null
    walk((node) => {
      if (node.virtual || node.address !== address) return false
      found = node
      return true
    })
    return found
  }

  const contexts = (): TreeNode[] => {
    const list: TreeNode[] = []
    walk((node) => {
      if (node.kind === 'context') list.push(node)
    })
    return list
  }
  const isContext = (id: string) => contexts().some((c) => c.address === id)
  /** A project is a context other than personal, at any depth. */
  const projectIds = () => new Set(contexts().filter((c) => c.type !== 'type.personal').map((c) => c.address))

  /** The project an address belongs to, from its node's `in` (null: personal, or unknown). */
  const projectOf = (address: string | undefined): string | null => {
    if (!address) return null
    const node = findNode(splitAddress(address).target)
    if (!node) return null
    const projects = projectIds()
    if (projects.has(node.address)) return node.address
    return node.in.find((id) => projects.has(id)) ?? null
  }

  /**
   * The context of an address, as `POST /api/sessions` takes it when none is
   * given: a context itself, else the first context in its node's `in`.
   */
  const contextOf = (address: string | undefined): string | null => {
    if (!address) return null
    const node = findNode(splitAddress(address).target)
    if (!node) return null
    return node.kind === 'context' ? node.address : (node.in[0] ?? null)
  }

  /** The folder name of a context: the `<slug>` of the session ids born in it. */
  const contextSlug = (id: string): string => {
    const node = contexts().find((c) => c.address === id)
    return node ? node.path.split('/').filter(Boolean).pop()! : id.replace(/^[^.]+\./, '')
  }

  // --- instance views

  const interfaceFor = (type: string, address: string): InstanceView['interface'] => {
    const { writer, outline, reader, fields, collection, session } = INTERFACES
    const make = (main: InterfaceRef, alternatives: InterfaceRef[]) => ({ ...main, alternatives })
    if (type === 'type.page') {
      // The outline interface applies to the pages of the contexts its `in` names.
      const outlineIn = contextIds(others.get(outline.id)?.fields.in)
      const pageIn = findNode(splitAddress(address).target)?.in ?? []
      return pageIn.some((c) => outlineIn.includes(c)) ? make(outline, [writer, reader, fields]) : make(writer, [reader, fields])
    }
    if (['type.document', 'type.context', 'type.profile', 'type.session_artifact'].includes(type)) return make(reader, [fields])
    if (type === 'type.directory') return make(collection, [fields])
    if (type === 'type.session') return make(session, [fields])
    return make(fields, [])
  }

  const actionsFor = (type: string, address: string): InstanceView['actions'] => {
    const project = projectOf(address)
    // A personal workflow (no `in`, or `personal.main`) applies everywhere; a project's, to its own.
    const applies = (w: (typeof WORKFLOWS)[number]) => !w.in.length || w.in.includes('personal.main') || (!!project && w.in.includes(project))
    const offered = (w: (typeof WORKFLOWS)[number]) =>
      w.id === address || (w.operates_on ? w.operates_on === type && applies(w) : (w.in.length ? w.in : ['personal.main']).includes(address))
    return WORKFLOWS.filter(offered).map((w) => ({
      id: w.id,
      name: w.name,
      ...(w.inputs ? { inputs: w.inputs } : {}),
      ...(w.id === address ? { self: true } : {}),
    }))
  }

  const pageView = (address: string, p: PageRecord): InstanceView => ({
    address,
    id: p.id,
    type: 'type.page',
    path: p.path,
    fields: readFrontmatter(p.markdown).frontmatter,
    content: p.markdown,
    interface: interfaceFor('type.page', p.id),
    actions: actionsFor('type.page', p.id),
  })

  /** A directory's items: the instances directly inside its folder, in the order a listing gives them. */
  const directoryItems = (path: string): InstanceItem[] => {
    const inside = (p: string) => p.startsWith(`${path}/`) && !p.slice(path.length + 1).includes('/')
    const out: InstanceItem[] = []
    for (const p of pages.values()) {
      if (inside(p.path)) out.push({ address: p.id, id: p.id, title: titleOf(p.markdown, p.id), type: 'type.page', path: p.path, fields: readFrontmatter(p.markdown).frontmatter })
    }
    for (const d of documents.values()) {
      if (!inside(d.path)) continue
      out.push({ address: d.address, ...(d.id ? { id: d.id } : {}), title: d.path.split('/').pop()!, type: d.type, path: d.path, fields: d.fields })
    }
    for (const o of others.values()) {
      if (!inside(o.path)) continue
      const name = o.fields.title ?? o.fields.name
      out.push({ address: o.id, id: o.id, title: typeof name === 'string' ? name : o.id, type: o.type, path: o.path, fields: o.fields })
    }
    return out.sort((a, b) => (a.path! < b.path! ? -1 : a.path! > b.path! ? 1 : 0))
  }

  /** What a directory's view adds: its items, and its content type's fields when the fixture declares them. */
  const directoryParts = (type: string, path: string, fields: Record<string, unknown>): Pick<InstanceView, 'items' | 'item_fields'> => {
    if (type !== 'type.directory') return {}
    const declared = TYPE_FIELDS[String(fields.content_type ?? '').replace(/^type\./, '')]
    return { items: directoryItems(path), ...(declared ? { item_fields: JSON.parse(JSON.stringify(declared)) } : {}) }
  }

  const instanceView = (address: string): InstanceView => {
    const { target } = splitAddress(address)
    const page = pages.get(target)
    if (page) return pageView(address, page)
    const doc = documents.get(target)
    if (doc) {
      return {
        address,
        id: doc.id,
        type: doc.type,
        path: doc.path,
        fields: doc.fields,
        content: doc.markdown,
        interface: interfaceFor(doc.type, doc.address),
        actions: actionsFor(doc.type, doc.address),
      }
    }
    const other = others.get(target)
    if (other) {
      return {
        address,
        id: other.id,
        type: other.type,
        path: other.path,
        fields: other.fields,
        interface: interfaceFor(other.type, other.id),
        actions: actionsFor(other.type, other.id),
        ...directoryParts(other.type, other.path, other.fields),
      }
    }
    return fail(404, `unknown address: ${address}`)
  }

  const searchHits = (): SearchHit[] => {
    const hits: SearchHit[] = []
    walk((node) => {
      if (!node.virtual && !node.address.includes('/')) hits.push({ id: node.address, title: node.title, type: node.type, path: node.path })
    })
    return hits
  }

  // --- acts and current

  const nextActId = () => {
    const day = today()
    let n = 0
    for (const a of acts) if (a.id.startsWith(`${day}.`)) n = Math.max(n, Number(a.id.slice(day.length + 1)))
    return `${day}.${n + 1}`
  }

  const pushRecent = (address: string) => {
    const target = splitAddress(address).target
    const recent = (current.recent ?? []).filter((a) => a !== target)
    recent.unshift(target)
    current.recent = recent.slice(0, 20)
  }

  const applyCurrent = (act: Act) => {
    const before = JSON.stringify(current)
    const at = typeof act.at === 'string' ? act.at : ''
    const view = typeof act.view === 'string' ? act.view : ''
    const dot = view.lastIndexOf('.')
    const dev = dot > 0 ? view.slice(0, dot) : ''
    const pane = dot > 0 ? (view.slice(dot + 1) as 'main' | 'side') : null
    const views = (current.views ??= {})
    switch (act.op) {
      case 'open':
        if (dev && pane) (views[dev] ??= {})[pane] = at
        pushRecent(at)
        break
      case 'close':
        if (dev && pane && views[dev]?.[pane] === at) delete views[dev][pane]
        break
      case 'select':
        if (dev) (views[dev] ??= {}).selection = at
        break
      case 'view':
        pushRecent(at)
        break
      case 'pin':
        current.pinned = [...(current.pinned ?? []).filter((a) => a !== at), at]
        break
      case 'unpin':
        current.pinned = (current.pinned ?? []).filter((a) => a !== at)
        break
      case 'suggest':
        current.open_suggestions = [...(current.open_suggestions ?? []), act.id]
        break
      case 'accept':
      case 'reject':
        current.open_suggestions = (current.open_suggestions ?? []).filter((id) => id !== act.ref)
        break
    }
    if (JSON.stringify(current) !== before) publish({ type: 'current', current: JSON.parse(JSON.stringify(current)) })
  }

  const writeAct = (actor: string, fields: Record<string, unknown>): Act => {
    const { op, via, ...rest } = fields
    const act: Act = { id: nextActId(), t: iso(), actor, via: String(via ?? `writer@${device}`), op: String(op), ...rest }
    acts.push(act)
    publish({ type: 'act', act })
    applyCurrent(act)
    return act
  }

  // --- pages

  /** Where a new page goes: its type's home, under its id without `page.` (the daemon asks `layout`). */
  const pagePathFor = (id: string) => `${home('page').path}/${slug(id)}.md`

  /** A new page's file: frontmatter, and the text it was born with. */
  const newPageMarkdown = (id: string, title: string, created: string, inIds: string[], text = '') =>
    `---\nid: ${id}\ntype: page\ntitle: ${JSON.stringify(title)}\ncreated: ${created}\n${inIds.length ? `in:\n${inIds.map((c) => `  - ${c}\n`).join('')}` : ''}---\n\n${text ? `${text.replace(/^\n+|\s+$/g, '')}\n` : ''}`

  const writePage = async (p: PageRecord, markdown: string) => {
    p.markdown = markdown
    p.hash = await sha256(markdown)
    publish({ type: 'file', path: p.path })
  }

  const titleOf = (markdown: string, id: string) => {
    const t = readFrontmatter(markdown).frontmatter.title
    return t === undefined || t === null ? slug(id) : String(t)
  }

  /** Apply an accepted act to a page (a coarse `pages.apply_act`). */
  const applyToPage = async (act: Record<string, unknown>) => {
    const at = String(act.at ?? '')
    const { target, block, field } = splitAddress(at)
    const p = pages.get(target) ?? fail(400, `the mock applies acts to pages only: ${at}`)
    const op = String(act.op)
    if (op === 'move' && !block) {
      const to = String(act.after ?? '')
      if (!/\.md$/.test(to)) fail(400, `move needs a path: ${to}`)
      p.path = to
      publish({ type: 'file', path: to })
      return
    }
    if (field) {
      if (op !== 'edit') fail(400, `the mock applies only edit to a field: ${at}`)
      const { frontmatter, body } = readFrontmatter(p.markdown)
      frontmatter[field] = act.after
      await writePage(p, writeFrontmatter(frontmatter) + body)
      return
    }
    const lines = p.markdown.split('\n')
    const index = block ? lines.findIndex((l) => lineId(l) === block) : -1
    if (index < 0) fail(400, `block not found: ${at}`)
    const line = lines[index]
    if (op === 'edit') {
      const beforeText = typeof act.before === 'string' ? act.before : lineText(line)
      if (!line.includes(beforeText)) fail(409, `the block changed since the suggestion: ${at}`)
      lines[index] = line.replace(beforeText, String(act.after ?? ''))
    } else if (op === 'insert') {
      const marker = /^(\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?)/.exec(line)?.[1] ?? ''
      lines.splice(index + 1, 0, `${marker.replace(/\[[xX]\]/, '[ ]')}${String(act.after ?? '')}`)
    } else if (op === 'delete') {
      lines.splice(index, 1)
    } else {
      fail(400, `the mock cannot apply ${op} to a block`)
    }
    await writePage(p, lines.join('\n'))
  }

  // --- sessions (a fake chat host)

  const emit = (s: SessionRecord, event: SessionEvent) => {
    s.events.push(event)
    publish({ type: 'session', session_id: s.session_id, event })
  }

  /** A `message` act on a session, as an event of its conversation. */
  const emitMessage = (s: SessionRecord, act: Act, running = s.status === 'running') => {
    const attach = act.attach ? { attach: act.attach } : {}
    emit(s, { kind: 'message', thread: s.thread, data: { id: act.id, t: act.t, actor: act.actor, via: act.via, text: act.after ?? '', ...attach, running } })
  }

  const later = (s: SessionRecord, steps: (() => void)[]) => {
    steps.forEach((step, i) => s.steps.push(setTimeout(step, streamDelay * (i + 1))))
  }

  const endTurn = (s: SessionRecord, data: Record<string, unknown> = {}) => {
    s.status = 'idle'
    emit(s, { kind: 'turn_end', thread: s.thread, data })
  }

  const runTurn = (s: SessionRecord, text: string, first: boolean) => {
    s.status = 'running'
    s.turn += 1
    const name = s.host === 'codex' ? 'codex' : 'claude'
    const words = (first ? `(mock ${name}) Reading ${s.target ?? s.context} and the session's context. ` : `(mock ${name}) On it: ${text} `).split(/(?<= )/)
    const steps: (() => void)[] = [() => emit(s, { kind: 'tool', thread: s.thread, data: { name: first ? 'compile-context' : 'read' } })]
    for (const w of words) steps.push(() => emit(s, { kind: 'text', thread: s.thread, data: { text: w } }))
    if (first && s.host === 'codex' && s.workflow_id) {
      // Codex asks before writing into a page; the turn waits for the answer.
      const request_id = `req_${s.turn}`
      steps.push(() => {
        const data = { request_id, description: `Write the expanded steps into ${s.target ?? 'the page'}` }
        s.pending_approvals.push({ request_id, data })
        emit(s, { kind: 'approval_request', thread: s.thread, data })
      })
    } else {
      steps.push(() => endTurn(s))
    }
    later(s, steps)
  }

  // --- routes

  const ui = (cred: Credential) => {
    if (cred !== 'ui') fail(403, 'this route needs the UI credential')
  }
  const agentOnly = (cred: Credential) => {
    if (cred !== 'agent') fail(403, 'this route needs the agent credential')
  }

  const readJson = (body: unknown): Record<string, unknown> => {
    if (typeof body !== 'string') return fail(400, 'expected a JSON body')
    try {
      const value = JSON.parse(body)
      if (value && typeof value === 'object' && !Array.isArray(value)) return value as Record<string, unknown>
    } catch {
      // fall through
    }
    return fail(400, 'expected a JSON object')
  }

  const postAct = async (cred: Credential, fields: Record<string, unknown>): Promise<Act> => {
    if (!fields || typeof fields !== 'object') fail(400, 'fields must be an object')
    for (const k of ['id', 't']) if (k in fields) fail(400, `fields may not carry ${k}`)
    const actor = cred === 'ui' ? 'principal' : 'jah'
    if ('actor' in fields && fields.actor !== actor) fail(400, `actor is set from the credential (${actor})`)
    const op = String(fields.op ?? '')
    if (op === 'answer') fail(400, 'answer goes through the approval route')
    const allowed = cred === 'ui' ? LOOKING.has(op) || PRINCIPAL.has(op) : AGENT.has(op)
    if (!allowed) fail(403, `the ${cred} credential may not send ${op || 'this op'}`)
    const issues: string[] = []
    if (typeof fields.via !== 'string' || !fields.via) issues.push('via is required')
    for (const k of REQUIRED[op] ?? []) if (fields[k] === undefined || fields[k] === null || fields[k] === '') issues.push(`${op} needs ${k}`)
    if (typeof fields.view === 'string' && !VIEW.test(fields.view)) issues.push("view must be '<device>.main' or '<device>.side'")
    if (op === 'select' && typeof fields.at === 'string' && !RANGE.test(fields.at)) issues.push('select needs a range in at (…:start-end)')
    if ((op === 'accept' || op === 'reject') && typeof fields.ref === 'string' && !ACT_ID.test(fields.ref)) issues.push('ref must be an act id')
    if (issues.length) fail(400, 'invalid act', { issues })
    const { actor: _actor, ...rest } = fields
    void _actor
    if (op === 'accept' || op === 'reject') {
      const ref = String(fields.ref)
      const suggestion = acts.find((a) => a.id === ref)
      if (!suggestion) fail(404, `unknown act: ${ref}`)
      if (!(current.open_suggestions ?? []).includes(ref)) fail(409, `not an open suggestion: ${ref}`)
      if (op === 'accept') await applyToPage(suggestion!.act as Record<string, unknown>)
    }
    const written = writeAct(actor, rest)
    const on = op === 'message' ? sessions.get(String(rest.at)) : undefined
    if (on) emitMessage(on, written)
    return written
  }

  const route = async (method: string, url: URL, body: unknown, cred: Credential): Promise<Response> => {
    const path = url.pathname
    const q = (name: string) => url.searchParams.get(name)
    const need = (name: string) => q(name) ?? fail(400, `missing ${name}`)

    if (method === 'GET' && path === '/api/tree') {
      const tree: Tree = { now: `page.now-${today()}`, roots: buildTree() }
      return json(200, tree)
    }
    if (method === 'GET' && path === '/api/instance') return json(200, instanceView(need('address')))
    if (method === 'GET' && path === '/api/page') {
      const p = pages.get(need('id')) ?? fail(404, `unknown page: ${q('id')}`)
      return json(200, { frontmatter: readFrontmatter(p.markdown).frontmatter, markdown: p.markdown, hash: p.hash })
    }
    if (method === 'GET' && path === '/api/document') {
      const address = need('address')
      const doc = documents.get(splitAddress(address).target) ?? fail(404, `unknown document: ${address}`)
      return json(200, { address, path: doc.path, markdown: doc.markdown, hash: await sha256(doc.markdown) })
    }
    if (method === 'GET' && path === '/api/file') {
      const pageId = need('page_id')
      const rel = need('path')
      if (!pages.has(pageId)) fail(404, `unknown page: ${pageId}`)
      if (!/^files\//.test(rel) || rel.split('/').includes('..') || rel.startsWith('/')) fail(403, "only files under the page's files/ are served")
      const blob = files.get(`${pageId}\u0000${rel}`) ?? fail(404, `no such file: ${rel}`)
      return new Response(blob, { status: 200, headers: { 'Content-Type': blob.type || 'application/octet-stream' } })
    }
    if (method === 'GET' && path === '/api/search') {
      const needle = (q('q') ?? '').trim().toLowerCase()
      const limit = Number(q('limit') ?? 20) || 20
      const hits = searchHits().filter((h) => !needle || h.title.toLowerCase().includes(needle) || h.id.toLowerCase().includes(needle))
      return json(200, hits.slice(0, limit))
    }
    // `device` is the daemon machine's name, `version` what it runs; neither is part of `current.yaml`.
    if (method === 'GET' && path === '/api/current') return json(200, { ...JSON.parse(JSON.stringify(current)), device, version: '1.0.0' })
    if (method === 'GET' && path === '/api/activity') {
      const since = q('since')
      if (!since) return json(200, acts.filter((a) => a.id.startsWith(`${today()}.`)))
      if (!ACT_ID.test(since)) fail(400, `since must be an act id: ${since}`)
      const key = (id: string) => {
        const dot = id.lastIndexOf('.')
        return [id.slice(0, dot), Number(id.slice(dot + 1))] as const
      }
      const [sd, sn] = key(since)
      return json(
        200,
        acts.filter((a) => {
          const [d, n] = key(a.id)
          return d > sd || (d === sd && n > sn)
        }),
      )
    }

    if (method === 'PUT' && path === '/api/page') {
      ui(cred)
      const b = readJson(body)
      const id = typeof b.id === 'string' ? b.id : fail(400, 'missing id')
      const markdown = typeof b.markdown === 'string' ? b.markdown : fail(400, 'missing markdown')
      if (!('base_hash' in b)) fail(400, 'missing base_hash')
      if (readFrontmatter(markdown).frontmatter.id !== id) fail(400, "the frontmatter id must equal id")
      const view = typeof b.view === 'string' ? b.view : `${device}.main`
      const via = `writer@${view.slice(0, view.lastIndexOf('.')) || device}`
      // Only a page that exists is saved here; pages are made by `POST /api/pages`.
      const p = pages.get(id) ?? fail(404, `unknown page: ${id}`)
      if (b.base_hash === null) fail(409, 'the page exists: read it first', { hash: p.hash })
      if (b.base_hash !== p.hash) fail(409, 'the page changed since you read it', { hash: p.hash })
      const before = p.markdown
      if (markdown === before) return json(200, { hash: p.hash })
      const t0 = titleOf(before, id)
      const t1 = titleOf(markdown, id)
      await writePage(p, markdown)
      if (t0 !== t1) {
        writeAct('principal', { via, op: 'rename', at: id, before: t0, after: t1, view })
      }
      for (const f of diffLines(id, before, markdown)) writeAct('principal', { via, ...f, view })
      return json(200, { hash: p.hash })
    }

    if (method === 'POST' && path === '/api/pages') {
      ui(cred)
      const b = readJson(body)
      if (b.title !== undefined && typeof b.title !== 'string') fail(400, 'title must be a string')
      if (b.in !== undefined && !(Array.isArray(b.in) && b.in.every((c) => typeof c === 'string'))) fail(400, 'in must be a list of context ids')
      if (b.now !== undefined && typeof b.now !== 'boolean') fail(400, 'now must be true or false')
      if (b.body !== undefined && typeof b.body !== 'string') fail(400, 'body must be markdown text')
      if (b.now && b.body) fail(400, 'a Now page is made empty')
      const inIds = (b.in as string[] | undefined) ?? []
      for (const c of inIds) if (!isContext(c)) fail(404, `unknown context: ${c}`)
      let id: string
      let title: string
      if (b.now) {
        // Today's Now page: made only if it is missing.
        title = today()
        id = `page.now-${title}`
        const existing = pages.get(id)
        if (existing) return json(200, { id, path: existing.path, created: false } satisfies PageCreated)
      } else {
        // A free slug from the title; never a Now id.
        title = (typeof b.title === 'string' && b.title.trim()) || 'Untitled'
        let base = titleSlug(title) || 'untitled'
        if (NOW_PAGE.test(`page.${base}`)) base = `page-${base}`
        let name = base
        for (let n = 2; pages.has(`page.${name}`); n++) name = `${base}-${n}`
        id = `page.${name}`
      }
      const created = iso().replace(/:\d\d(?=[+-]\d\d:\d\d$|Z$)/, '')
      const p: PageRecord = { id, path: pagePathFor(id), markdown: newPageMarkdown(id, title, created, inIds, b.body as string | undefined), hash: '' }
      p.hash = await sha256(p.markdown)
      pages.set(id, p)
      writeAct('principal', { via: `writer@${device}`, op: 'create', at: id, after: { type: 'page', title, created, ...(inIds.length ? { in: inIds } : {}) } })
      publish({ type: 'file', path: p.path })
      return json(200, { id, path: p.path, created: true } satisfies PageCreated)
    }

    if (method === 'POST' && path === '/api/files') {
      ui(cred)
      if (!(body instanceof FormData)) fail(400, 'expected multipart form data')
      const form = body as FormData
      const pageId = String(form.get('page_id') ?? '')
      const file = form.get('file')
      if (!pages.has(pageId)) fail(404, `unknown page: ${pageId}`)
      if (!(file instanceof Blob)) fail(400, 'missing file')
      const blob = file as Blob
      const named = 'name' in blob && typeof blob.name === 'string' ? /\.([A-Za-z0-9]+)$/.exec(blob.name)?.[1]?.toLowerCase() : undefined
      const ext = named ?? (blob.type.split('/')[1] ?? 'bin').replace(/\+.*$/, '')
      const d = now()
      let name = ''
      do name = Math.floor(Math.random() * 0xffffff).toString(16).padStart(6, '0')
      while (files.has(`${pageId}\u0000files/${dayOf(d, offset).slice(0, 7)}/${name}.${ext}`))
      const rel = `files/${dayOf(d, offset).slice(0, 7)}/${name}.${ext}`
      files.set(`${pageId}\u0000${rel}`, blob)
      return json(200, { path: rel })
    }

    if (method === 'POST' && path === '/api/act') {
      const b = readJson(body)
      const fields = b.fields
      if (!fields || typeof fields !== 'object' || Array.isArray(fields)) fail(400, 'missing fields')
      return json(200, await postAct(cred, fields as Record<string, unknown>))
    }

    if (method === 'POST' && path === '/api/seen') {
      agentOnly(cred)
      const b = readJson(body)
      const host = String(b.host ?? '')
      const actId = String(b.act_id ?? '')
      if (!host || !ACT_ID.test(actId)) fail(400, 'host and act_id are required')
      if (!acts.some((a) => a.id === actId)) fail(404, `unknown act: ${actId}`)
      const seen = (current.seen ??= {})
      const old = seen[host]
      const order = (id: string) => [id.slice(0, id.lastIndexOf('.')), Number(id.slice(id.lastIndexOf('.') + 1))] as const
      if (!old || order(actId)[0] > order(old)[0] || (order(actId)[0] === order(old)[0] && order(actId)[1] > order(old)[1])) seen[host] = actId
      return json(200, { seen: { ...seen } })
    }

    if (method === 'POST' && path === '/api/attribute') {
      agentOnly(cred)
      const b = readJson(body)
      if (typeof b.path !== 'string' || typeof b.via !== 'string') fail(400, 'path and via are required')
      return json(204, null)
    }

    if (path === '/api/sessions' && method === 'POST') {
      ui(cred)
      const b = readJson(body)
      const host = b.host
      if (host !== 'codex' && host !== 'claude-code') fail(400, 'host must be codex or claude-code')
      if (typeof b.prompt !== 'string' || !b.prompt.trim()) fail(400, 'missing prompt')
      if (!signedIn[String(host)]) fail(409, `${host} is not signed in on this Mac`, { sign_in: true })
      const target = typeof b.target === 'string' ? b.target : undefined
      if (b.context !== undefined && typeof b.context !== 'string') fail(400, 'context must be a context id')
      if (b.project !== undefined && typeof b.project !== 'string') fail(400, 'project must be a context id')
      // `context`, else `project` (a name for one), else the target's `in`, else personal.
      const given = (b.context as string | undefined) ?? (b.project as string | undefined)
      if (given !== undefined && !isContext(given)) fail(404, `unknown context: ${given}`)
      const context = given ?? contextOf(target) ?? 'personal.main'
      const workflow = typeof b.workflow_id === 'string' ? b.workflow_id : undefined
      if (workflow && !WORKFLOWS.some((w) => w.id === workflow)) fail(404, `unknown workflow: ${workflow}`)
      // `session.<slug>.<YYYY-MM-DD>-<NNN>`, numbered per slug and day (§1.3).
      const day = today()
      const contextSlugName = contextSlug(context)
      const prefix = `session.${contextSlugName}.${day}-`
      let n = 0
      for (const id of others.keys()) if (id.startsWith(prefix)) n = Math.max(n, Number(id.slice(prefix.length)))
      const num = String(n + 1).padStart(3, '0')
      const session_id = `${prefix}${num}`
      const s: SessionRecord = {
        session_id,
        host: host as 'codex' | 'claude-code',
        thread: `${host === 'codex' ? 'thr' : 'cc'}_mock_${contextSlugName}_${day.replace(/-/g, '')}_${num}`,
        path: `${home('session').path}/${contextSlugName}.${day}-${num}`,
        ...(target ? { target } : {}),
        ...(workflow ? { workflow_id: workflow } : {}),
        status: 'idle',
        pending_approvals: [],
        events: [],
        context,
        turn: 0,
        answered: new Set(),
        steps: [],
      }
      sessions.set(session_id, s)
      const goal = String(b.prompt).split('\n')[0]
      others.set(session_id, {
        id: session_id,
        type: 'type.session',
        path: s.path,
        fields: { name: `Session ${day}-${num}`, status: 'in_progress', in: [context], goal, ...(workflow ? { workflow_id: workflow } : {}), ...(target ? { target } : {}), host_thread: s.thread, created_at: iso() },
      })
      writeAct('principal', { via: `writer@${device}`, op: 'start', at: session_id, ...(target ? { target } : {}), session: session_id })
      runTurn(s, String(b.prompt), true)
      return json(200, { session_id, thread: s.thread })
    }

    if (method === 'GET' && path === '/api/hosts') {
      return json(200, { hosts: ['codex', 'claude-code'].map((host) => ({ host, installed: true, signed_in: signedIn[host], signing_in: signingIn.has(host) })) })
    }
    const hm = /^\/api\/hosts\/([^/]+)\/sign-in$/.exec(path)
    if (hm && method === 'POST') {
      ui(cred)
      if (!(hm[1] in signedIn)) fail(404, `unknown host: ${hm[1]}`)
      signingIn.add(hm[1])
      return json(202, {})
    }

    const sm = /^\/api\/sessions\/([^/]+)(?:\/(messages|stop|approvals\/([^/]+)))?$/.exec(path)
    if (sm) {
      const id = decodeURIComponent(sm[1])
      const s = sessions.get(id) ?? fail(404, `unknown session: ${id}`)
      const action = sm[2]
      if (method === 'GET' && !action) {
        const { context: _p, turn: _t, answered: _a, steps: _s, ...state } = s
        void _p, void _t, void _a, void _s
        return json(200, JSON.parse(JSON.stringify(state)))
      }
      if (method !== 'POST' || !action) fail(404, `no route: ${method} ${path}`)
      ui(cred)
      const b = readJson(body)
      if (action === 'messages') {
        if (typeof b.text !== 'string' || !b.text.trim()) fail(400, 'missing text')
        const attach = Array.isArray(b.attach) ? (b.attach as string[]) : undefined
        if (s.status === 'running' && s.host === 'claude-code') fail(409, 'claude-code cannot take a message while a turn runs')
        const written = writeAct('principal', { via: `writer@${device}`, op: 'message', at: id, after: b.text, ...(attach ? { attach } : {}), session: id })
        emitMessage(s, written, true)
        if (s.status === 'running') later(s, [() => emit(s, { kind: 'text', thread: s.thread, data: { text: `(steered: ${b.text}) ` } })])
        else runTurn(s, String(b.text), false)
        return json(202, {})
      }
      if (action === 'stop') {
        s.steps.forEach(clearTimeout)
        s.steps = []
        writeAct('principal', { via: `writer@${device}`, op: 'stop', at: id, session: id })
        if (s.status === 'running') endTurn(s, { status: 'interrupted' })
        return json(202, {})
      }
      const requestId = decodeURIComponent(sm[3])
      if (typeof b.allow !== 'boolean') fail(400, 'allow must be true or false')
      if (s.answered.has(requestId)) fail(409, `already answered: ${requestId}`)
      const pending = s.pending_approvals.find((r) => r.request_id === requestId) ?? fail(404, `unknown request: ${requestId}`)
      s.pending_approvals = s.pending_approvals.filter((r) => r !== pending)
      s.answered.add(requestId)
      writeAct('principal', { via: `writer@${device}`, op: 'answer', ref: requestId, after: b.allow ? 'allow' : 'deny', session: id })
      later(s, [() => emit(s, { kind: 'text', thread: s.thread, data: { text: b.allow ? 'Allowed; writing. Done.' : 'Denied; nothing written.' } }), () => endTurn(s)])
      return json(200, {})
    }

    return fail(404, `no route: ${method} ${path}`)
  }

  const credentialOf = (headers: HeadersInit | undefined): Credential | 'bad' => {
    const auth = new Headers(headers).get('Authorization')
    if (!auth) return 'ui'
    return auth === `Bearer ${agentToken}` ? 'agent' : 'bad'
  }

  const mockFetch = async (input: string | URL | Request, init: RequestInit = {}): Promise<Response> => {
    await ready
    if (latency) await new Promise((r) => setTimeout(r, latency))
    const href = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const url = new URL(href, 'http://127.0.0.1:8765')
    const method = (init.method ?? (input instanceof Request ? input.method : 'GET')).toUpperCase()
    const cred = credentialOf(init.headers)
    if (cred === 'bad') return json(401, { error: 'bad agent credential' })
    try {
      return await route(method, url, init.body, cred)
    } catch (error) {
      if (error instanceof HttpError) return json(error.status, error.body)
      return json(500, { error: String(error) })
    }
  }

  if (options.demoSuggestions) {
    void ready.then(() => {
      for (const s of DEMO_SUGGESTIONS) writeAct('jah', s)
    })
  }

  return {
    fetch: mockFetch,
    WebSocket: MockSocket,
    fileUrl(pageId, relPath) {
      const key = `${pageId}\u0000${relPath}`
      if (pageId === FIXTURE_IMAGE.pageId && relPath === FIXTURE_IMAGE.path) return placeholderImage(relPath)
      const blob = files.get(key)
      if (!blob || typeof URL.createObjectURL !== 'function') return placeholderImage(relPath)
      let url = fileUrls.get(key)
      if (!url) {
        url = URL.createObjectURL(blob)
        fileUrls.set(key, url)
      }
      return url
    },
    agent: {
      async act(fields) {
        await ready
        return postAct('agent', fields)
      },
    },
    async editOutside(id, markdown) {
      await ready
      const p = pages.get(id) ?? fail(404, `unknown page: ${id}`)
      const before = p.markdown
      await writePage(p, markdown)
      for (const f of diffLines(id, before, markdown)) writeAct('external', { via: 'file', ...f })
    },
    setSignedIn(host, is) {
      signedIn[host] = is
      signingIn.delete(host)
    },
    dropConnections() {
      for (const s of [...sockets]) s.close()
    },
    state: {
      acts,
      current,
      pages,
      sessions,
      files,
      sockets: () => sockets.size,
    },
    now,
    ready,
  }
}
