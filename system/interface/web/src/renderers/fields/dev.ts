// The fields view's dev page on the world fixture: a project with its own parts,
// the items home with its directories in their own interfaces, a task, a
// workflow, an interface, a page's frontmatter, and an interface whose renderer
// is its own code (Q13).

import { createFakeApi } from '../fake-api'
import { devFrame, type DevCase } from '../reader/dev-frame'
import { fields } from './index'
import { createWorldApi } from './world'

const api = createWorldApi({ latency: 120 })
const v = (address: string) => api.views[address]
const asFields = (address: string) => ({ ...v(address), interface: { id: 'interface.fields', renderer: 'fields', alternatives: [] } })

const cases: DevCase[] = [
  { label: 'project.demo', view: v('project.demo') },
  { label: 'items · the homes of tasks, sessions, pages', view: v('items.test') },
  { label: 'task · walk the demo', view: v('task.demo.walk_demo') },
  { label: 'workflow · expand page', view: v('workflow.demo.expand_page') },
  { label: 'interface · outline', view: v('interface.outline') },
  { label: 'search-interface · renderer is a path (Q13)', view: v('search-interface.demo-glossary') },
  { label: 'page · demo notes, as fields', view: asFields('page.demo-notes') },
  { label: 'session, as fields', view: asFields('session.demo.2026-12-22-001') },
  { label: 'project.demo · API without instance()', view: v('project.demo'), api: createFakeApi() },
]

devFrame('fields', fields, cases, api)
