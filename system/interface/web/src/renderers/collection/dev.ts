// The collection's dev page: the homes on the world fixture (tasks as a table
// and a board, pages and sessions as lists), plus a few more made-up items so
// sorting and "show all" have something to do.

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
].map(([id, name, status, priority]) => ({ address: id, id, title: name, type: 'type.task', path: `items/tasks/${id.split('.').pop()!.replace(/_/g, '-')}`, fields: { name, status, priority, scope: 'project', in: ['project.demo'] } }))

const tasks = { ...v('directory.tasks.items'), items: [...v('directory.tasks.items').items!, ...moreTasks] }
const days = ['2026-12-19', '2026-12-20', '2026-12-21'].map((d) => ({ address: `page.now-${d}`, id: `page.now-${d}`, title: d, type: 'type.page', path: `items/pages/now-${d}.md`, fields: { title: d, created: `${d}T09:00-03:00` } }))
const pages = { ...v('directory.pages.items'), items: [...v('directory.pages.items').items!, ...days] }
const bare = { ...v('directory.tasks.items') }
delete bare.items

const cases: DevCase[] = [
  { label: 'tasks · table', view: tasks },
  { label: 'tasks · board by status', view: withOptions(tasks, { layout: 'board', group_by: 'status' }) },
  { label: 'tasks · table, first 3', view: withOptions(tasks, { limit: 3 }) },
  { label: 'pages · list, Now pages among them', view: pages },
  { label: 'sessions · list', view: v('directory.sessions.items') },
  { label: 'rules · empty', view: v('directory.rules.setup') },
  { label: 'items not given', view: bare },
]

devFrame('collection', collection, cases, api)
