// A small Jah for the dev pages and tests of the collection, fields and session
// renderers: the demo project of the shared test fixture in the new layout
// (`system/tests/fixtures/root-v1/users/test/`, storage switch plan §1.2), as
// `GET /api/instance` would give it, plus what these renderers read beyond
// `InstanceView` (a directory's `items` and `item_fields`; `api.instance`;
// `api.sessions.get`). Demo declares its context and its designed part; its
// tasks, pages and sessions live in the homes under `items/` and name it in `in`.
//
// `createWorldApi()` is the fake API (`createFakeApi`) with those added, and a
// session host the page or test can script (`emit`).

import { createFakeApi, type FakeRendererApi } from '../fake-api'
import type { CollectionItem, CollectionView, FieldDecl } from '../collection/types'
import type { SessionState } from '../session/types'
import type { InstanceView, InterfaceRef, SearchHit, SessionEvent, SessionStartRequest } from '../types'

export type { SessionState }

const ref = (renderer: string, id = `interface.${renderer}`, options?: Record<string, unknown>): InterfaceRef => ({ id, renderer, ...(options ? { options } : {}) })

function view(v: Partial<InstanceView> & Pick<InstanceView, 'address' | 'type' | 'path'>, renderer: string, alternatives: InterfaceRef[] = []): InstanceView {
  return {
    id: v.address.includes('/') ? null : v.address,
    fields: {},
    actions: [],
    ...v,
    interface: { ...ref(renderer), alternatives, ...(v.interface ?? {}) },
  } as InstanceView
}

// ---------------------------------------------------------------- type fields

export const TASK_FIELDS: Record<string, FieldDecl> = {
  status: { type: 'scalar', cardinality: 'one', allowed_values: ['pending', 'in_progress', 'done', 'cancelled'] },
  priority: { type: 'scalar', cardinality: 'one', optional: true, allowed_values: ['low', 'medium', 'high'] },
  scope: { type: 'scalar', cardinality: 'one', allowed_values: ['project', 'personal'] },
  in: { type: 'scalar', cardinality: 'many', optional: true },
  session: { type: 'scalar', cardinality: 'one', optional: true },
  description: { type: 'type.document', cardinality: 'one', storage: 'description.md' },
}

export const PAGE_FIELDS: Record<string, FieldDecl> = {
  title: { type: 'scalar', cardinality: 'one' },
  created: { type: 'scalar', cardinality: 'one' },
  in: { type: 'scalar', cardinality: 'many', optional: true },
  content: { type: 'scalar', cardinality: 'one', storage: '{slug}.md' },
}

export const SESSION_FIELDS: Record<string, FieldDecl> = {
  goal: { type: 'scalar', cardinality: 'one' },
  status: { type: 'scalar', cardinality: 'one', allowed_values: ['created', 'in_progress', 'completed'] },
  workflow_id: { type: 'scalar', cardinality: 'one', optional: true },
  target: { type: 'scalar', cardinality: 'one', optional: true },
  host_thread: { type: 'scalar', cardinality: 'one', optional: true },
}

// ---------------------------------------------------------------- texts

export const CONTEXT_DEMO = `# Demo

A small project for Jah's tests: one page of notes, an outline interface, two tasks, one workflow and one session.

## Goals

- Walk the interface end to end on test data.
`

export const DEMO_NOTES = `---
id: page.demo-notes
type: page
title: Demo notes
created: 2026-12-20T15:30-03:00
in:
  project.demo: all
---

# Demo notes

- Collect feedback after the walk ^d3b4
- Outline the demo flow ^d1a2
  - open a page in the writer
  - accept a suggestion
  - time each step ^e5f6
`

export const WALK_DEMO_DESCRIPTION = `# Walk the demo

Open a page in the writer, accept a suggestion, start a session from a workflow button.
`

// ---------------------------------------------------------------- instances

const walkDemo = {
  id: 'task.demo.walk_demo',
  type: 'task',
  name: 'Walk the demo',
  status: 'in_progress',
  scope: 'project',
  in: ['project.demo'],
  priority: 'high',
  session: 'session.demo.2026-12-22-001',
  fields: { description: { type: 'document', storage: 'description.md' } },
}

const collectFeedback = {
  id: 'task.demo.collect_feedback',
  type: 'task',
  name: 'Collect feedback',
  status: 'pending',
  scope: 'project',
  in: ['project.demo'],
  priority: 'medium',
  fields: { description: { type: 'document', storage: 'description.md' } },
}

const demoSession = {
  id: 'session.demo.2026-12-22-001',
  type: 'session',
  name: 'Session 2026-12-22-001',
  status: 'in_progress',
  task_id: 'task.demo.walk_demo',
  in: ['project.demo'],
  goal: 'Expand the demo outline into steps',
  workflow_id: 'workflow.demo.expand_page',
  target: 'page.demo-notes#^d1a2',
  host_thread: 'thr_demo_0001',
  created_at: '2026-12-22T13:00:00+00:00',
  fields: {
    input: { type: 'session_artifact', storage: 'input.md' },
    output: { type: 'session_artifact', storage: 'output.md' },
    trace: { type: 'session_artifact', storage: 'trace.md' },
  },
}

const items = {
  tasks: [
    { address: 'task.demo.walk_demo', id: 'task.demo.walk_demo', title: 'Walk the demo', type: 'type.task', path: 'items/tasks/walk-demo', fields: walkDemo },
    { address: 'task.demo.collect_feedback', id: 'task.demo.collect_feedback', title: 'Collect feedback', type: 'type.task', path: 'items/tasks/collect-feedback', fields: collectFeedback },
  ] satisfies CollectionItem[],
  pages: [
    {
      address: 'page.demo-notes',
      id: 'page.demo-notes',
      title: 'Demo notes',
      type: 'type.page',
      path: 'items/pages/demo-notes.md',
      fields: { id: 'page.demo-notes', type: 'page', title: 'Demo notes', created: '2026-12-20T15:30-03:00', in: { 'project.demo': 'all' } },
    },
  ] satisfies CollectionItem[],
  sessions: [
    { address: 'session.demo.2026-12-22-001', id: 'session.demo.2026-12-22-001', title: 'Session 2026-12-22-001', type: 'type.session', path: 'items/sessions/demo.2026-12-22-001', fields: demoSession },
  ] satisfies CollectionItem[],
  /** Today's Now page: a page like any other, in the same home. */
  now: [
    {
      address: 'page.now-2026-12-22',
      id: 'page.now-2026-12-22',
      title: '2026-12-22',
      type: 'type.page',
      path: 'items/pages/now-2026-12-22.md',
      fields: { id: 'page.now-2026-12-22', type: 'page', title: '2026-12-22', created: '2026-12-22T09:12-03:00' },
    },
  ] satisfies CollectionItem[],
}

const dir = (id: string, contentType: string, storage: string, extra: Record<string, unknown> = {}) => ({ id, type: 'directory', content_type: contentType, storage, ...extra })

function directory(id: string, path: string, name: string, contentType: string, list: CollectionItem[] | undefined, itemFields?: Record<string, FieldDecl>, description = ''): CollectionView {
  return {
    ...view({ address: id, type: 'type.directory', path, fields: { id, type: 'directory', name, description, role: 'container', content_type: contentType } }, 'collection'),
    ...(list ? { items: list } : {}),
    ...(itemFields ? { item_fields: itemFields } : {}),
  }
}

/** Every view of the world, by address. */
export function worldViews(): Record<string, InstanceView> {
  const views: InstanceView[] = [
    view(
      {
        address: 'project.demo',
        type: 'type.project',
        path: 'projects/demo',
        fields: {
          id: 'project.demo',
          type: 'project',
          name: 'Demo',
          // A context declares its own parts only (§1.1); `items.yaml` lists what is linked to it.
          fields: {
            context: { id: 'context.demo', type: 'context', storage: 'context.md' },
            program: { id: 'base.demo.program', type: 'base', storage: 'program/' },
            items: { storage: 'items.yaml', derived: true },
          },
        },
        actions: [{ id: 'workflow.demo.expand_page', name: 'Expand page', inputs: ['target'] }],
      },
      'fields',
    ),
    view({ address: 'context.demo', type: 'type.context', path: 'projects/demo/context.md', content: CONTEXT_DEMO }, 'reader'),
    view(
      {
        address: 'base.demo.program',
        type: 'type.base',
        path: 'projects/demo/program',
        fields: {
          id: 'base.demo.program',
          type: 'base',
          name: 'Program',
          fields: {
            readings: dir('directory.readings.program', 'source', 'readings/'),
            projects: dir('directory.projects.program', 'project', 'projects/'),
          },
        },
      },
      'fields',
    ),
    // The homes: `items` and `setup` declare one directory per item type.
    view(
      {
        address: 'items.test',
        type: 'type.items',
        path: 'items',
        fields: {
          id: 'items.test',
          type: 'items',
          name: 'Items',
          fields: {
            sessions: dir('directory.sessions.items', 'session', 'sessions/'),
            tasks: dir('directory.tasks.items', 'task', 'tasks/', { catalog: 'index.md' }),
            pages: dir('directory.pages.items', 'page', 'pages/'),
          },
        },
      },
      'fields',
    ),
    view({ address: 'setup.test', type: 'type.setup', path: 'setup', fields: { id: 'setup.test', type: 'setup', name: 'Setup', fields: { rules: dir('directory.rules.setup', 'rule', 'rules/') } } }, 'fields'),
    directory('directory.rules.setup', 'setup/rules', 'Rules', 'rule', []),
    directory('directory.tasks.items', 'items/tasks', 'Tasks', 'task', items.tasks, TASK_FIELDS, 'Planned work, each task naming its context in `in`.'),
    directory('directory.sessions.items', 'items/sessions', 'Sessions', 'session', items.sessions, SESSION_FIELDS),
    directory('directory.pages.items', 'items/pages', 'Pages', 'page', [...items.pages, ...items.now], PAGE_FIELDS),
    view({ address: 'task.demo.walk_demo', type: 'type.task', path: 'items/tasks/walk-demo', fields: walkDemo }, 'fields'),
    view({ address: 'task.demo.collect_feedback', type: 'type.task', path: 'items/tasks/collect-feedback', fields: collectFeedback }, 'fields'),
    view({ address: 'items/tasks/walk-demo/description.md', type: 'type.document', path: 'items/tasks/walk-demo/description.md', content: WALK_DEMO_DESCRIPTION }, 'reader'),
    view(
      {
        address: 'workflow.demo.expand_page',
        type: 'type.workflow',
        path: 'setup/workflows/expand-page',
        fields: {
          id: 'workflow.demo.expand_page',
          type: 'workflow',
          name: 'Expand page',
          description: "Turn a page's outline into steps, writing into the page only where the principal asked.",
          scope: 'project',
          in: ['project.demo'],
          operates_on: 'type.page',
          inputs: ['target'],
          outputs: ['page'],
          status: 'active',
          fields: { workflow: { type: 'document', storage: 'workflow.md' } },
        },
      },
      'fields',
    ),
    view({ address: 'session.demo.2026-12-22-001', type: 'type.session', path: 'items/sessions/demo.2026-12-22-001', fields: demoSession }, 'session', [ref('fields')]),
    view({ address: 'page.demo-notes', type: 'type.page', path: 'items/pages/demo-notes.md', fields: items.pages[0].fields, content: DEMO_NOTES }, 'writer', [ref('reader'), ref('fields')]),
    view(
      {
        address: 'interface.outline',
        type: 'type.interface',
        path: 'setup/interfaces/outline',
        fields: {
          id: 'interface.outline',
          type: 'interface',
          name: 'Outline',
          in: ['project.demo'],
          description: "The demo project's pages as outlines: nested lists in the writer.",
          shows: ['type.page'],
          renderer: 'writer',
          options: { mode: 'outline' },
          status: 'active',
        },
      },
      'fields',
    ),
    // Q13: an interface whose renderer is its own code opens in the fields view, with the path shown.
    {
      ...view(
        {
          address: 'search-interface.demo-glossary',
          type: 'type.search-interface',
          path: 'projects/demo/glossary-search',
          fields: {
            id: 'search-interface.demo-glossary',
            type: 'search-interface',
            name: 'Demo glossary',
            title: 'Demo · Terms',
            description: 'Terms from the demo sessions. Search names, abbreviations or topics.',
            status: 'active',
            fields: {
              records: { type: 'type.document', storage: 'records.json' },
              viewer: { type: 'type.document', storage: 'viewer.html' },
              title: { type: 'scalar' },
              published_url: { type: 'scalar', value: 'https://example.com/glossary' },
            },
          },
        },
        'fields',
      ),
      interface: { id: 'search-interface.demo-glossary', renderer: 'types/search-interface/build.py', alternatives: [ref('fields')] },
    },
  ]
  return Object.fromEntries(views.map((v) => [v.address, v]))
}

/** What search finds in this world. */
export function worldHits(views = worldViews()): SearchHit[] {
  return Object.values(views)
    .filter((v) => v.id)
    .map((v) => ({ id: v.id!, title: String(v.fields.title ?? v.fields.name ?? v.id), type: v.type, path: v.path }))
}

export type WorldApi = FakeRendererApi & {
  views: Record<string, InstanceView>
  /** `GET /api/instance?address=`. */
  instance(address: string): Promise<InstanceView>
  sessions: FakeRendererApi['sessions'] & { get(id: string): Promise<SessionState> }
  /** Send a session event to subscribers, as the daemon would on `/ws`. */
  emit(sessionId: string, event: SessionEvent): void
  /** Set a session's state (host, status, past events). */
  setSession(state: SessionState): void
  answers: { sessionId: string; requestId: string; allow: boolean }[]
  stops: string[]
}

export function createWorldApi(options: { latency?: number; extraHits?: SearchHit[] } = {}): WorldApi {
  const views = worldViews()
  const fake = createFakeApi({ instances: [...worldHits(views), ...(options.extraHits ?? [])], latency: options.latency })
  const latency = options.latency ?? 0
  const later = <T>(value: T): Promise<T> => new Promise((resolve) => setTimeout(() => resolve(value), latency))
  const listeners = new Map<string, Set<(e: SessionEvent) => void>>()
  const states = new Map<string, SessionState>()
  const answers: WorldApi['answers'] = []
  const stops: string[] = []

  const stateOf = (id: string): SessionState => {
    let s = states.get(id)
    if (!s) {
      const v = views[id]
      s = {
        session_id: id,
        host: 'codex',
        thread: String(v?.fields.host_thread ?? 'fake-thread'),
        path: v?.path ?? '',
        status: 'idle',
        pending_approvals: [],
        events: [],
      }
      states.set(id, s)
    }
    return s
  }

  const emit = (id: string, event: SessionEvent) => {
    const s = stateOf(id)
    s.events.push(event)
    if (event.kind === 'approval_request') s.pending_approvals.push({ request_id: String(event.data.request_id), data: event.data })
    if (event.kind === 'text' || event.kind === 'tool' || event.kind === 'approval_request') s.status = 'running'
    if (event.kind === 'turn_end') s.status = 'idle'
    for (const fn of listeners.get(id) ?? []) fn(event)
  }

  const reply = (id: string, text: string) => {
    const thread = stateOf(id).thread
    const words = `(${stateOf(id).host}) ${text}`.split(/(?<= )/)
    words.forEach((w, i) => setTimeout(() => emit(id, { kind: 'text', thread, data: { text: w } }), latency + i * 40))
    setTimeout(() => emit(id, { kind: 'turn_end', thread, data: {} }), latency + words.length * 40 + 20)
  }

  const api: WorldApi = {
    ...fake,
    views,
    answers,
    stops,
    emit,
    setSession(state) {
      states.set(state.session_id, state)
    },
    instance(address) {
      const v = views[address] ?? Object.values(views).find((x) => x.path === address)
      return v ? later(structuredClone(v)) : Promise.reject(new Error(`404 unknown address: ${address}`))
    },
    sessions: {
      ...fake.sessions,
      start(req: SessionStartRequest) {
        return fake.sessions.start(req)
      },
      message(id, text, attach) {
        fake.messages.push({ sessionId: id, text, ...(attach ? { attach } : {}) })
        stateOf(id).status = 'running'
        reply(id, `echo: ${text}`)
        return later(undefined)
      },
      stop(id) {
        stops.push(id)
        emit(id, { kind: 'turn_end', thread: stateOf(id).thread, data: { status: 'interrupted' } })
        return later(undefined)
      },
      answer(id, requestId, allow) {
        const s = stateOf(id)
        const i = s.pending_approvals.findIndex((p) => p.request_id === requestId)
        if (i < 0) return Promise.reject(new Error('409 already answered'))
        s.pending_approvals.splice(i, 1)
        answers.push({ sessionId: id, requestId, allow })
        return later(undefined)
      },
      subscribe(id, onEvent) {
        const set = listeners.get(id) ?? new Set()
        set.add(onEvent)
        listeners.set(id, set)
        return () => set.delete(onEvent)
      },
      get(id) {
        return later(structuredClone(stateOf(id)))
      },
    },
  }
  return api
}
