// The reader's dev page: every page fixture of src/markdown/fixtures, a document
// with a table and links, and a document of hostile links, on the fake API.

import { fixtures } from '../../markdown/fixtures'
import { createFakeApi, DEFAULT_INSTANCES } from '../fake-api'
import type { InstanceView } from '../types'
import { devFrame, type DevCase } from './dev-frame'
import { contextDocument, hostileDocument } from './fixtures'
import { reader } from './index'

const api = createFakeApi({
  instances: [
    ...DEFAULT_INSTANCES,
    { id: 'page.demo-notes', title: 'Demo notes', type: 'type.page', path: 'projects/demo/pages/demo-notes.md' },
    { id: 'project.demo', title: 'Demo', type: 'type.project', path: 'projects/demo' },
    { id: 'session.2026-12-22-001', title: 'Session 2026-12-22-001', type: 'type.session', path: 'projects/demo/sessions/2026-12-22-001' },
  ],
})

function page(name: string, text: string): InstanceView {
  const id = /^id: (.+)$/m.exec(text)?.[1] ?? `page.${name}`
  return {
    address: name === 'readme-sample' ? `${id}#^k3f9` : id,
    id,
    type: 'type.page',
    path: `personal/pages/${name}.md`,
    fields: {},
    content: text,
    interface: { id: 'interface.reader', renderer: 'reader', alternatives: [{ id: 'interface.writer', renderer: 'writer' }] },
    actions: [],
  }
}

function doc(id: string, path: string, text: string): InstanceView {
  return { address: id, id, type: 'type.context', path, fields: {}, content: text, interface: { id: 'interface.reader', renderer: 'reader', alternatives: [] }, actions: [] }
}

const cases: DevCase[] = [
  { label: 'document · context.demo', view: doc('context.demo', 'projects/demo/context.md', contextDocument) },
  ...Object.entries(fixtures).map(([name, text]) => ({ label: `page · ${name}`, view: page(name, text) })),
  { label: 'document · hostile links', view: doc('context.hostile', 'projects/demo/hostile.md', hostileDocument) },
]

devFrame('reader', reader, cases, api)
