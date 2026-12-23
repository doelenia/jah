// The shared test fixture (`system/tests/fixtures/root/users/test/`), as the
// mock daemon serves it. The pages, documents, activity and `current.yaml` in
// `fixture/` are copies of the fixture's files; the tree and the instance views
// below are what `GET /api/tree` and `GET /api/instance` would give on it.
//
// Beyond the fixture (mock only): one personal workflow, `workflow.personal.place_blocks`.
// The fixture's only workflow is in the demo project, so Now would have no
// button, and the shell's "which project?" question (dev plan Q10) could not be walked.

import { parse } from 'yaml'
import type { Act, InterfaceRef } from '../renderers/types'
import type { Current, TreeNode } from '../api/types'
import day20 from './fixture/activity/2026-12-20.jsonl?raw'
import day21 from './fixture/activity/2026-12-21.jsonl?raw'
import day22 from './fixture/activity/2026-12-22.jsonl?raw'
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

export const INTERFACES = {
  writer: { id: 'interface.writer', renderer: 'writer' },
  outline: { id: 'interface.outline', renderer: 'writer', options: { mode: 'outline' } },
  reader: { id: 'interface.reader', renderer: 'reader' },
  fields: { id: 'interface.fields', renderer: 'fields' },
  collection: { id: 'interface.collection', renderer: 'collection' },
  session: { id: 'interface.session', renderer: 'session' },
} satisfies Record<string, InterfaceRef>

export type WorkflowDecl = { id: string; name: string; inputs?: string[]; scope: 'personal' | string; operates_on: string }

export const WORKFLOWS: WorkflowDecl[] = [
  { id: 'workflow.demo.expand_page', name: 'Expand page', inputs: ['target'], scope: 'project.demo', operates_on: 'type.page' },
  // Mock only (see the top of this file).
  { id: 'workflow.personal.place_blocks', name: 'Place blocks', inputs: ['target'], scope: 'personal', operates_on: 'type.page' },
]

/** Pages by id: path and file. */
export const PAGES: { id: string; path: string; markdown: string }[] = [
  { id: 'page.now-2026-12-22', path: 'personal/now/2026-12-22.md', markdown: now22 },
  { id: 'page.issue-0-thoughts', path: 'personal/pages/issue-0-thoughts.md', markdown: issue0 },
  { id: 'page.demo-notes', path: 'projects/demo/pages/demo-notes.md', markdown: demoNotes },
]

/** Document files the reader opens (`GET /api/document`), by address. */
export const DOCUMENTS: { address: string; id: string | null; type: string; path: string; markdown: string; fields: Record<string, unknown> }[] = [
  { address: 'context.demo', id: 'context.demo', type: 'type.context', path: 'projects/demo/context.md', markdown: contextDemo, fields: { storage: 'context.md' } },
  { address: 'profile.main', id: 'profile.main', type: 'type.profile', path: 'personal/profile.md', markdown: profile, fields: { storage: 'profile.md' } },
  {
    address: 'personal/documents/insurance.md',
    id: null,
    type: 'type.document',
    path: 'personal/documents/insurance.md',
    markdown: insurance,
    fields: {},
  },
]

/** Every other instance: type, path and fields as its `instance.yaml` gives them. */
export const OTHERS: { id: string; type: string; path: string; fields: Record<string, unknown> }[] = [
  { id: 'personal.main', type: 'type.personal', path: 'personal', fields: { name: 'Personal' } },
  { id: 'directory.now.personal', type: 'type.directory', path: 'personal/now', fields: { name: 'Now', role: 'container', content_type: 'page', instances: '<YYYY-MM-DD>.md', requires_approval: true } },
  { id: 'directory.pages.personal', type: 'type.directory', path: 'personal/pages', fields: { name: 'Personal Pages', role: 'container', content_type: 'page', instances: '<slug>.md', requires_approval: true } },
  { id: 'directory.documents.personal', type: 'type.directory', path: 'personal/documents', fields: { name: 'Personal Documents', role: 'container', content_type: 'document', instances: '<name>.<ext>', requires_approval: true } },
  { id: 'directory.interfaces.personal', type: 'type.directory', path: 'personal/interfaces', fields: { name: 'Personal Interfaces', role: 'container', content_type: 'interface' } },
  { id: 'preference.health', type: 'type.preference', path: 'personal/preferences/health', fields: { name: 'Health', sensitivity: 'high' } },
  { id: 'workflow.personal.place_blocks', type: 'type.workflow', path: 'personal/workflows/place-blocks', fields: { name: 'Place blocks', description: 'Mock only: suggest where the blocks of a page belong.', operates_on: 'type.page', inputs: ['target'], status: 'active' } },
  { id: 'project.demo', type: 'type.project', path: 'projects/demo', fields: { name: 'Demo' } },
  { id: 'directory.pages.demo', type: 'type.directory', path: 'projects/demo/pages', fields: { name: 'Demo Pages', role: 'container', content_type: 'page', instances: '<slug>.md', requires_approval: true } },
  { id: 'directory.tasks.demo', type: 'type.directory', path: 'projects/demo/tasks', fields: { content_type: 'task', catalog: 'index.md' } },
  { id: 'directory.sessions.demo', type: 'type.directory', path: 'projects/demo/sessions', fields: { content_type: 'session' } },
  { id: 'directory.interfaces.demo', type: 'type.directory', path: 'projects/demo/interfaces', fields: { name: 'Demo Interfaces', role: 'container', content_type: 'interface' } },
  { id: 'task.demo.walk_demo', type: 'type.task', path: 'projects/demo/tasks/walk-demo', fields: { name: 'Walk the demo', status: 'in_progress', scope: 'project', project: 'project.demo', priority: 'high', session: 'session.2026-12-22-001' } },
  { id: 'task.demo.collect_feedback', type: 'type.task', path: 'projects/demo/tasks/collect-feedback', fields: { name: 'Collect feedback', status: 'pending', scope: 'project', project: 'project.demo', priority: 'medium' } },
  { id: 'workflow.demo.expand_page', type: 'type.workflow', path: 'projects/demo/workflows/expand-page', fields: { name: 'Expand page', description: "Turn a page's outline into steps, writing into the page only where the principal asked.", operates_on: 'type.page', inputs: ['target'], outputs: ['page'], status: 'active' } },
  { id: 'interface.outline', type: 'type.interface', path: 'projects/demo/interfaces/outline', fields: { name: 'Outline', shows: ['type.page'], renderer: 'writer', options: { mode: 'outline' }, status: 'active' } },
  {
    id: 'session.2026-12-22-001',
    type: 'type.session',
    path: 'projects/demo/sessions/2026-12-22-001',
    fields: {
      name: 'Session 2026-12-22-001',
      status: 'in_progress',
      task_id: 'task.demo.walk_demo',
      goal: 'Expand the demo outline into steps',
      workflow_id: 'workflow.demo.expand_page',
      target: 'page.demo-notes#^d1a2',
      host_thread: 'thr_demo_0001',
      created_at: '2026-12-22T13:00:00+00:00',
    },
  },
]

/** The fixture's one session, as `GET /api/sessions/{id}` gives it after a restart (no events yet). */
export const SESSIONS = [
  {
    session_id: 'session.2026-12-22-001',
    host: 'codex' as const,
    thread: 'thr_demo_0001',
    path: 'projects/demo/sessions/2026-12-22-001',
    target: 'page.demo-notes#^d1a2',
    workflow_id: 'workflow.demo.expand_page',
    project: 'project.demo',
  },
]

const leaf = (address: string, title: string, type: string, path: string): TreeNode => ({ address, title, type, path })

/** `GET /api/tree`'s roots on the fixture: personal, then each project. */
export function fixtureTree(): TreeNode[] {
  return [
    {
      ...leaf('personal.main', 'Personal', 'type.personal', 'personal'),
      children: [
        { ...leaf('directory.now.personal', 'Now', 'type.directory', 'personal/now'), children: [leaf('page.now-2026-12-22', '2026-12-22', 'type.page', 'personal/now/2026-12-22.md')] },
        {
          ...leaf('directory.pages.personal', 'Personal Pages', 'type.directory', 'personal/pages'),
          children: [leaf('page.issue-0-thoughts', 'Issue 0 — thoughts', 'type.page', 'personal/pages/issue-0-thoughts.md')],
        },
        {
          ...leaf('directory.documents.personal', 'Personal Documents', 'type.directory', 'personal/documents'),
          children: [leaf('personal/documents/insurance.md', 'insurance.md', 'type.document', 'personal/documents/insurance.md')],
        },
        leaf('profile.main', 'Profile', 'type.profile', 'personal/profile.md'),
        leaf('preference.health', 'Health', 'type.preference', 'personal/preferences/health'),
        leaf('workflow.personal.place_blocks', 'Place blocks', 'type.workflow', 'personal/workflows/place-blocks'),
        leaf('directory.interfaces.personal', 'Personal Interfaces', 'type.directory', 'personal/interfaces'),
      ],
    },
    {
      ...leaf('project.demo', 'Demo', 'type.project', 'projects/demo'),
      children: [
        leaf('context.demo', 'Demo context', 'type.context', 'projects/demo/context.md'),
        { ...leaf('directory.pages.demo', 'Demo Pages', 'type.directory', 'projects/demo/pages'), children: [leaf('page.demo-notes', 'Demo notes', 'type.page', 'projects/demo/pages/demo-notes.md')] },
        {
          ...leaf('directory.tasks.demo', 'Tasks', 'type.directory', 'projects/demo/tasks'),
          children: [
            leaf('task.demo.walk_demo', 'Walk the demo', 'type.task', 'projects/demo/tasks/walk-demo'),
            leaf('task.demo.collect_feedback', 'Collect feedback', 'type.task', 'projects/demo/tasks/collect-feedback'),
          ],
        },
        leaf('workflow.demo.expand_page', 'Expand page', 'type.workflow', 'projects/demo/workflows/expand-page'),
        {
          ...leaf('directory.sessions.demo', 'Sessions', 'type.directory', 'projects/demo/sessions'),
          children: [leaf('session.2026-12-22-001', 'Session 2026-12-22-001', 'type.session', 'projects/demo/sessions/2026-12-22-001')],
        },
        { ...leaf('directory.interfaces.demo', 'Demo Interfaces', 'type.directory', 'projects/demo/interfaces'), children: [leaf('interface.outline', 'Outline', 'type.interface', 'projects/demo/interfaces/outline')] },
      ],
    },
  ]
}

function jsonl(text: string): Act[] {
  return text
    .split('\n')
    .filter((line) => line.trim())
    .map((line) => JSON.parse(line) as Act)
}

/** The record: 50 acts over 2026-12-20 to 2026-12-22. */
export function fixtureActs(): Act[] {
  return [...jsonl(day20), ...jsonl(day21), ...jsonl(day22)]
}

export function fixtureCurrent(): Current {
  return parse(currentYaml) as Current
}

/** The fixture's page image (`personal/pages/files/2026-12/9f2c1a.png`, one pixel). */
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
    at: 'page.issue-0-thoughts',
    act: { op: 'move', at: 'page.issue-0-thoughts', before: 'personal/pages/issue-0-thoughts.md', after: 'projects/demo/pages/issue-0-thoughts.md' },
    why: 'Its about names only the demo project.',
  },
  {
    via: 'codex',
    op: 'suggest',
    at: 'page.issue-0-thoughts#^k3f9',
    act: { op: 'insert', at: 'page.issue-0-thoughts#^k3f9', after: 'not a subject' },
    why: 'A fourth, to show the limit of three.',
  },
]
