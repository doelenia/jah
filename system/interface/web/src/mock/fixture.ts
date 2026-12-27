// The shared test fixture in the new layout (`system/tests/fixtures/root-v1/users/test/`,
// storage switch plan §1.2, §1.3, §1.6), as the mock daemon serves it. The
// pages, documents, activity and `current.yaml` in `fixture/` are its files;
// the declared structure and the instances below are what the daemon reads
// from its declarations. The mock builds `GET /api/tree` from them (`daemon.ts`).
//
// - Items live in their type's home (`items/…`, `setup/…`) and name the context
//   they belong to in `in`. An item with no `in` belongs to `personal.main`.
// - A context declares only its own parts. Demo's designed part `program/`
//   declares a `readings/` collection and the nested project `club`.
// - Session ids carry the slug of the context they were born in:
//   `session.<slug>.<YYYY-MM-DD>-<NNN>`, kept in `items/sessions/<slug>.<date>-<NNN>/`.
//
// Left out, because the shell does not use them: rules, knowledge, connectors,
// the demo issue, `items.yaml` (derived) and the registry. Of the types, only
// the `type.yaml` of each content type a directory here holds
// (`fixture/types/`, copied from the fixture), for a directory's `item_fields`.
//
// Beyond the fixture (mock only): the personal workflow is `workflow.personal.place_blocks`,
// a page workflow, so that Now has a button and the shell's "which project?"
// question (dev plan Q10) can be walked.

import { parse } from 'yaml'
import type { Act, InterfaceRef } from '../renderers/types'
import type { Current, TreeNodeKind } from '../api/types'
import currentYaml from './fixture/current.yaml?raw'
import contextDemo from './fixture/context-demo.md?raw'
import demoNotes from './fixture/demo-notes.md?raw'
import insurance from './fixture/insurance.md?raw'
import issue0 from './fixture/issue-0-thoughts.md?raw'
import now22 from './fixture/now-2026-12-22.md?raw'
import profile from './fixture/profile.md?raw'

/** The fixture's clock (`JAH_NOW`). */
export const FIXTURE_NOW = '2026-12-22T18:00:00-03:00'
/** The fixture's zone, minutes east of UTC. */
export const FIXTURE_OFFSET = -180
/** The device the fixture's acts name. */
export const FIXTURE_DEVICE = 'mac'
/** The principal's id. */
export const FIXTURE_PRINCIPAL = 'test'

export const INTERFACES = {
  writer: { id: 'interface.writer', renderer: 'writer' },
  outline: { id: 'interface.outline', renderer: 'writer', options: { mode: 'outline' } },
  reader: { id: 'interface.reader', renderer: 'reader' },
  fields: { id: 'interface.fields', renderer: 'fields' },
  collection: { id: 'interface.collection', renderer: 'collection' },
  session: { id: 'interface.session', renderer: 'session' },
} satisfies Record<string, InterfaceRef>

/** A workflow: `in` empty applies everywhere; a project's applies to what belongs to that project. */
export type WorkflowDecl = { id: string; name: string; inputs?: string[]; in: string[]; operates_on?: string }

export const WORKFLOWS: WorkflowDecl[] = [
  { id: 'workflow.demo.expand_page', name: 'Expand page', inputs: ['target'], in: ['project.demo'], operates_on: 'type.page' },
  // Mock only (see the top of this file).
  { id: 'workflow.personal.place_blocks', name: 'Place blocks', inputs: ['target'], in: [], operates_on: 'type.page' },
  // They work on their context as a whole: offered on it, and on their own page as "run".
  { id: 'workflow.demo.weekly', name: 'Weekly review', in: ['project.demo'] },
  { id: 'workflow.demo.invite', name: 'Invite people', in: ['project.demo'] },
  { id: 'workflow.demo.report', name: 'Write the report', in: ['project.demo'] },
  { id: 'workflow.demo.archive', name: 'Archive what is done', in: ['project.demo'] },
  { id: 'workflow.demo.budget', name: 'Check the budget', in: ['project.demo'] },
]

/** Pages by id: path and file. Their `in` is in their frontmatter. */
export const PAGES: { id: string; path: string; markdown: string }[] = [
  { id: 'page.now-2026-12-22', path: 'items/pages/now-2026-12-22.md', markdown: now22 },
  { id: 'page.issue-0-thoughts', path: 'items/pages/issue-0-thoughts.md', markdown: issue0 },
  { id: 'page.demo-notes', path: 'items/pages/demo-notes.md', markdown: demoNotes },
]

const FIRST_READING = `# A first reading

The one source in the program's readings: declared by the program, so it lives inside it.
`

/** Document files the reader opens (`GET /api/document`), by address. */
export const DOCUMENTS: { address: string; id: string | null; type: string; path: string; markdown: string; fields: Record<string, unknown> }[] = [
  { address: 'context.demo', id: 'context.demo', type: 'type.context', path: 'projects/demo/context.md', markdown: contextDemo, fields: { storage: 'context.md' } },
  { address: 'profile.main', id: 'profile.main', type: 'type.profile', path: 'personal/profile.md', markdown: profile, fields: { storage: 'profile.md' } },
  { address: 'personal/documents/insurance.md', id: null, type: 'type.document', path: 'personal/documents/insurance.md', markdown: insurance, fields: {} },
  {
    address: 'projects/demo/program/readings/first-reading.md',
    id: null,
    type: 'type.document',
    path: 'projects/demo/program/readings/first-reading.md',
    markdown: FIRST_READING,
    fields: {},
  },
]

/** Every other instance: type, path and fields as its `instance.yaml` gives them. */
export const OTHERS: { id: string; type: string; path: string; fields: Record<string, unknown> }[] = [
  // Contexts and what they declare.
  { id: 'personal.main', type: 'type.personal', path: 'personal', fields: { name: 'Personal' } },
  { id: 'directory.documents.personal', type: 'type.directory', path: 'personal/documents', fields: { name: 'Personal Documents', role: 'container', content_type: 'document', instances: '<name>.<ext>', sensitivity: 'high', requires_approval: true } },
  { id: 'directory.projects.test', type: 'type.directory', path: 'projects', fields: { name: 'Projects', role: 'container', content_type: 'project' } },
  { id: 'project.demo', type: 'type.project', path: 'projects/demo', fields: { name: 'Demo' } },
  { id: 'base.demo.program', type: 'type.base', path: 'projects/demo/program', fields: { name: 'Program', description: "Demo's designed part: its readings and the club it runs." } },
  { id: 'directory.readings.program', type: 'type.directory', path: 'projects/demo/program/readings', fields: { name: 'Readings', role: 'container', content_type: 'source' } },
  { id: 'directory.projects.program', type: 'type.directory', path: 'projects/demo/program/projects', fields: { name: 'Program Projects', role: 'container', content_type: 'project' } },
  { id: 'project.club', type: 'type.project', path: 'projects/demo/program/projects/club', fields: { name: 'Club' } },
  // The containers and the homes.
  { id: 'items.test', type: 'type.items', path: 'items', fields: { name: 'Items', role: 'container' } },
  { id: 'setup.test', type: 'type.setup', path: 'setup', fields: { name: 'Setup', role: 'container' } },
  { id: 'directory.sessions.items', type: 'type.directory', path: 'items/sessions', fields: { name: 'Sessions', role: 'container', content_type: 'session', instances: '<slug>.<YYYY-MM-DD>-<NNN>/' } },
  { id: 'directory.tasks.items', type: 'type.directory', path: 'items/tasks', fields: { name: 'Tasks', role: 'container', content_type: 'task', catalog: 'index.md' } },
  { id: 'directory.pages.items', type: 'type.directory', path: 'items/pages', fields: { name: 'Pages', role: 'container', content_type: 'page', instances: '<id without "page.">.md', requires_approval: true } },
  { id: 'directory.interfaces.setup', type: 'type.directory', path: 'setup/interfaces', fields: { name: 'Interfaces', role: 'container', content_type: 'interface' } },
  { id: 'directory.workflows.setup', type: 'type.directory', path: 'setup/workflows', fields: { name: 'Workflows', role: 'container', content_type: 'workflow', catalog: 'index.md' } },
  { id: 'directory.preferences.setup', type: 'type.directory', path: 'setup/preferences', fields: { name: 'Preferences', role: 'container', content_type: 'preference' } },
  // Items.
  { id: 'preference.health', type: 'type.preference', path: 'setup/preferences/health', fields: { name: 'Health', sensitivity: 'high' } },
  { id: 'workflow.personal.place_blocks', type: 'type.workflow', path: 'setup/workflows/place-blocks', fields: { name: 'Place blocks', description: 'Mock only: suggest where the blocks of a page belong.', operates_on: 'type.page', inputs: ['target'], status: 'active' } },
  { id: 'task.demo.walk_demo', type: 'type.task', path: 'items/tasks/walk-demo', fields: { name: 'Walk the demo', status: 'in_progress', scope: 'project', in: ['project.demo'], priority: 'high', session: 'session.demo.2026-12-22-001' } },
  { id: 'task.demo.collect_feedback', type: 'type.task', path: 'items/tasks/collect-feedback', fields: { name: 'Collect feedback', status: 'pending', scope: 'project', in: ['project.demo'], priority: 'medium' } },
  { id: 'workflow.demo.weekly', type: 'type.workflow', path: 'setup/workflows/weekly', fields: { name: 'Weekly review', description: 'Look at the week: what moved, what waits.', in: ['project.demo'], status: 'active' } },
  { id: 'workflow.demo.expand_page', type: 'type.workflow', path: 'setup/workflows/expand-page', fields: { name: 'Expand page', description: "Turn a page's outline into steps, writing into the page only where the principal asked.", in: ['project.demo'], operates_on: 'type.page', inputs: ['target'], outputs: ['page'], status: 'active' } },
  { id: 'interface.outline', type: 'type.interface', path: 'setup/interfaces/outline', fields: { name: 'Outline', in: ['project.demo'], shows: ['type.page'], renderer: 'writer', options: { mode: 'outline' }, status: 'active' } },
  {
    id: 'session.demo.2026-12-22-001',
    type: 'type.session',
    path: 'items/sessions/demo.2026-12-22-001',
    fields: {
      name: 'Session 2026-12-22-001',
      status: 'in_progress',
      in: ['project.demo'],
      task_id: 'task.demo.walk_demo',
      goal: 'Expand the demo outline into steps',
      workflow_id: 'workflow.demo.expand_page',
      target: 'page.demo-notes#^d1a2',
      host_thread: 'thr_demo_0001',
      created_at: '2026-12-22T13:00:00+00:00',
    },
  },
  {
    id: 'session.club.2026-12-20-001',
    type: 'type.session',
    path: 'items/sessions/club.2026-12-20-001',
    fields: { name: 'Session 2026-12-20-001', status: 'completed', in: ['project.club'], goal: 'Plan the first club meeting', host_thread: 'thr_club_0001', created_at: '2026-12-20T14:00:00+00:00' },
  },
]

/** The fixture's sessions, as `GET /api/sessions/{id}` gives them after a restart (no events yet). */
export const SESSIONS = [
  {
    session_id: 'session.demo.2026-12-22-001',
    host: 'codex' as const,
    thread: 'thr_demo_0001',
    path: 'items/sessions/demo.2026-12-22-001',
    target: 'page.demo-notes#^d1a2',
    workflow_id: 'workflow.demo.expand_page',
    context: 'project.demo',
  },
  {
    session_id: 'session.club.2026-12-20-001',
    host: 'claude-code' as const,
    thread: 'thr_club_0001',
    path: 'items/sessions/club.2026-12-20-001',
    context: 'project.club',
  },
]

/**
 * Declared structure, from the contexts' and parts' `fields`: each top-level
 * context with its designed parts, a nested context where the part that
 * declares it puts it. Linked items are not here: the mock groups them under
 * the contexts their `in` names.
 */
export type Decl = { address: string; title: string; type: string; path: string; kind: TreeNodeKind; children?: Decl[] }

const decl = (address: string, title: string, type: string, path: string, kind: TreeNodeKind, children?: Decl[]): Decl => ({
  address,
  title,
  type,
  path,
  kind,
  ...(children ? { children } : {}),
})

export const STRUCTURE: Decl[] = [
  decl('personal.main', 'Personal', 'type.personal', 'personal', 'context', [
    decl('profile.main', 'Profile', 'type.profile', 'personal/profile.md', 'part'),
    decl('directory.documents.personal', 'Personal Documents', 'type.directory', 'personal/documents', 'collection', [
      decl('personal/documents/insurance.md', 'insurance.md', 'type.document', 'personal/documents/insurance.md', 'item'),
    ]),
  ]),
  decl('project.demo', 'Demo', 'type.project', 'projects/demo', 'context', [
    decl('context.demo', 'Demo context', 'type.context', 'projects/demo/context.md', 'part'),
    decl('base.demo.program', 'Program', 'type.base', 'projects/demo/program', 'part', [
      decl('directory.readings.program', 'Readings', 'type.directory', 'projects/demo/program/readings', 'collection', [
        decl('projects/demo/program/readings/first-reading.md', 'first-reading.md', 'type.document', 'projects/demo/program/readings/first-reading.md', 'item'),
      ]),
      decl('directory.projects.program', 'Program Projects', 'type.directory', 'projects/demo/program/projects', 'collection', [
        decl('project.club', 'Club', 'type.project', 'projects/demo/program/projects/club', 'context'),
      ]),
    ]),
  ]),
]

/**
 * The homes (§1.2): item type key → the directory field of `items` or `setup`
 * that holds it, in the order of those fields. Linked items are grouped in this order.
 */
export const HOMES: { type: string; id: string; title: string; path: string }[] = [
  { type: 'session', id: 'directory.sessions.items', title: 'Sessions', path: 'items/sessions' },
  { type: 'task', id: 'directory.tasks.items', title: 'Tasks', path: 'items/tasks' },
  { type: 'page', id: 'directory.pages.items', title: 'Pages', path: 'items/pages' },
  { type: 'interface', id: 'directory.interfaces.setup', title: 'Interfaces', path: 'setup/interfaces' },
  { type: 'workflow', id: 'directory.workflows.setup', title: 'Workflows', path: 'setup/workflows' },
  { type: 'preference', id: 'directory.preferences.setup', title: 'Preferences', path: 'setup/preferences' },
]

/** The content types' `type.yaml` (`fixture/types/<type key>.yaml`), by file name. */
const TYPE_FILES = import.meta.glob<string>('./fixture/types/*.yaml', { query: '?raw', import: 'default', eager: true })

/**
 * Each content type's `fields`, as its `type.yaml` declares them, by type key
 * (`task`): what a directory's `InstanceView` gives as `item_fields`. `source`
 * is not registered in the fixture, so the readings have none.
 */
export const TYPE_FIELDS: Record<string, Record<string, Record<string, unknown>>> = Object.fromEntries(
  Object.entries(TYPE_FILES).map(([name, text]) => {
    const key = name.replace(/^.*\/|\.yaml$/g, '')
    const doc = (parse(text) ?? {}) as { fields?: Record<string, Record<string, unknown>> }
    return [key, doc.fields ?? {}]
  }),
)

/** The record's day files, one per day as in the activity home, by file name. */
const DAYS = import.meta.glob<string>('./fixture/activity/*.jsonl', { query: '?raw', import: 'default', eager: true })

function jsonl(text: string): Act[] {
  return text
    .split('\n')
    .filter((line) => line.trim())
    .map((line) => JSON.parse(line) as Act)
}

/** The record: 50 acts over 2026-12-20 to 2026-12-22. */
export function fixtureActs(): Act[] {
  return Object.keys(DAYS)
    .sort()
    .flatMap((name) => jsonl(DAYS[name]))
}

export function fixtureCurrent(): Current {
  return parse(currentYaml) as Current
}

/** The fixture's page image (`items/pages/files/2026-12/9f2c1a.png`, one pixel). */
export const FIXTURE_IMAGE = {
  pageId: 'page.issue-0-thoughts',
  path: 'files/2026-12/9f2c1a.png',
  base64: 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M/wDwAE/wH+p8fo6AAAAABJRU5ErkJggg==',
}

/**
 * Suggestions for the dev page only (`demoSuggestions`), so that a page holds
 * more than three and the limit shows. Fields of `suggest` acts from Jah.
 */
export const DEMO_SUGGESTIONS: Record<string, unknown>[] = [
  {
    via: 'claude-code',
    op: 'suggest',
    at: 'page.issue-0-thoughts#^k3f9',
    act: { op: 'edit', at: 'page.issue-0-thoughts#^k3f9', before: 'a trajectory, not a description', after: 'a trajectory, not a description of the work' },
    why: 'Says what it would describe.',
  },
  {
    via: 'claude-code',
    op: 'suggest',
    at: 'page.issue-0-thoughts#title',
    act: { op: 'edit', at: 'page.issue-0-thoughts#title', before: 'Issue 0 — thoughts', after: 'Issue 0 — who the call is for' },
    why: 'The page is about who the call is for.',
  },
  {
    via: 'claude-code',
    op: 'suggest',
    at: 'page.issue-0-thoughts#in',
    act: { op: 'edit', at: 'page.issue-0-thoughts#in', before: { 'project.demo': ['k3f9'] }, after: { 'project.demo': 'all' } },
    why: 'The whole page is about the demo project, not one line.',
  },
  {
    via: 'codex',
    op: 'suggest',
    at: 'page.issue-0-thoughts#^k3f9',
    act: { op: 'insert', at: 'page.issue-0-thoughts#^k3f9', after: 'not a subject' },
    why: 'A fourth, to show the limit of three.',
  },
]
