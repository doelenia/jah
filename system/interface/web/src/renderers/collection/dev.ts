// The collection's dev page: the demo project's directories on the world fixture
// (tasks as a table and a board, pages and sessions as lists), plus a few more
// made-up items so sorting and "show all" have something to do.

import { devFrame, type DevCase } from '../reader/dev-frame'
import { createWorldApi } from '../fields/world'
import { collection, type CollectionItem, type CollectionView } from './index'

const api = createWorldApi()
const v = (address: string) => api.views[address] as CollectionView
const withOptions = (view: CollectionView, options: Record<string, unknown>): CollectionView => ({ ...view, interface: { ...view.interface, options } })

const moreTasks: CollectionItem[] = [
  ['task.demo.write_script', 'Write the walk script', 'done', 'low'],
  ['task.demo.print_agenda', 'Print the agenda', 'pending', 'low'],
  ['task.demo.book_room', 'Book the room', 'cancelled', 'medium'],
  ['task.demo.time_steps', 'Time each step', 'in_progress', 'medium'],
].map(([id, name, status, priority]) => ({ address: id, id, title: name, type: 'type.task', path: `projects/demo/tasks/${id.split('.').pop()}`, fields: { name, status, priority, scope: 'project', project: 'project.demo' } }))

const tasks = { ...v('directory.tasks.demo'), items: [...v('directory.tasks.demo').items!, ...moreTasks] }
const days = ['2026-12-19', '2026-12-20', '2026-12-21'].map((d) => ({ address: `page.now-${d}`, id: `page.now-${d}`, title: d, type: 'type.page', path: `personal/now/${d}.md`, fields: { title: d, created: `${d}T09:00-03:00` } }))
const now = { ...v('directory.now.personal'), items: [...v('directory.now.personal').items!, ...days] }
const bare = { ...v('directory.tasks.demo') }
delete bare.items

const cases: DevCase[] = [
  { label: 'tasks · table', view: tasks },
  { label: 'tasks · board by status', view: withOptions(tasks, { layout: 'board', group_by: 'status' }) },
  { label: 'tasks · table, first 3', view: withOptions(tasks, { limit: 3 }) },
  { label: 'now · list', view: now },
  { label: 'demo pages · list', view: v('directory.pages.demo') },
  { label: 'demo sessions · list', view: v('directory.sessions.demo') },
  { label: 'demo rules · empty', view: v('directory.rules.demo') },
  { label: 'items not given', view: bare },
]

devFrame('collection', collection, cases, api)
