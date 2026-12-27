// The shell: the screen of `interface-v3.md` §7 around the renderers.
//
//   ┌ navigator ┬ main pane ─────────────────────────┬ side pane ┐
//   │ now       │ title   writer · reader   ▸ action │ session   │
//   │ personal  │ the instance in its interface  ✦   │           │
//   │ projects  │                          (chips)   │           │
//
// It reads the tree and `current.yaml`, restores the screen (`views` of this
// device), follows `/ws` (acts, current, files), opens what Jah opens, keeps
// the open suggestions for the chips, and starts sessions from workflow buttons.

import { readFrontmatter, writeFrontmatter } from '../markdown/frontmatter'
import { serializeBlock } from '../markdown/serialize'
import { ApiError, type Current, type ShellApi, type ShellEvent, type Tree, type TreeNode } from '../api/types'
import type { Act, InstanceView, SessionStartRequest } from '../renderers/types'
import { contextIds, isSessionType, targetOf } from '../util/address'
import { isoWithOffset } from '../util/time'
import { chipsFor } from './chips'
import { mountNavigator, type Navigator } from './navigator'
import { newPageForm } from './new-page'
import { isNowId, Pane, type Action, type OpenOptions, type PaneName } from './pane'
import { movedIn } from './place'
import type { PageSaver } from './saver'
import { sessionForm, type ProjectChoice } from './session-start'
import './shell.css'

export type ShellOptions = {
  api: ShellApi
  /** The device acts name (`<device>.main`). Default: `deviceFrom(current)`. */
  device?: string
  /** The clock (default `new Date()`); the mock passes its own. */
  now?: () => Date
  /** How times are written (default ISO 8601 with the machine's offset). */
  iso?: (d: Date) => string
  /** Idle time before a page is saved (default 2000 ms). */
  idleMs?: number
  /** Keep the main pane's address in `location.hash` (default true). */
  history?: boolean
  /** Where small choices are kept: folds in the navigator, the last host (default `localStorage`). */
  storage?: Pick<Storage, 'getItem' | 'setItem'> | null
}

export type Shell = {
  readonly el: HTMLElement
  readonly main: Pane
  readonly side: Pane
  readonly navigator: Navigator
  readonly device: string
  /** Resolves when the screen is restored. */
  readonly ready: Promise<void>
  tree(): Tree | null
  current(): Current | null
  /** The open suggestions the shell knows, in `current.yaml`'s order. */
  suggestions(): Act[]
  open(address: string, pane?: PaneName, opts?: OpenOptions): Promise<void>
  /** A workflow button: the session form in the side pane. */
  runAction(action: Action, view: InstanceView): void
  /** "chat": the same form with no workflow. */
  startChat(view: InstanceView): void
  /** "+ new page": its title in the main pane, born in the project that is open. */
  newPage(): void
  destroy(): void
}

/**
 * `<device>` for acts: `?device=`, then storage (both set by hand), then the
 * daemon machine's name (`device` in `GET /api/current`), then the guesses:
 * the one device in `current.yaml`, then the platform.
 */
export function deviceFrom(current: Current | null, storage?: Pick<Storage, 'getItem'> | null): string {
  const param = typeof location !== 'undefined' ? new URLSearchParams(location.search).get('device') : null
  const stored = storage?.getItem('jah.device') ?? null
  const daemon = typeof current?.device === 'string' ? current.device.trim() : ''
  const known = Object.keys(current?.views ?? {})
  const platform = typeof navigator !== 'undefined' ? navigator.platform || '' : ''
  const guess = /mac/i.test(platform) ? 'mac' : /win/i.test(platform) ? 'windows' : /linux/i.test(platform) ? 'linux' : 'web'
  const name = param || stored || daemon || (known.length === 1 ? known[0] : '') || guess
  return name.replace(/[^A-Za-z0-9_-]/g, '-') || 'web'
}

/** The act id just before `id`, for `GET /api/activity?since=`. */
export function actIdBefore(id: string): string {
  const dot = id.lastIndexOf('.')
  const day = id.slice(0, dot)
  const n = Number(id.slice(dot + 1))
  if (n > 1) return `${day}.${n - 1}`
  // The first act of a day: after every act of the day before.
  const d = new Date(`${day}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() - 1)
  return `${d.toISOString().slice(0, 10)}.999999`
}

function compareActIds(a: string, b: string): number {
  const [da, na] = [a.slice(0, a.lastIndexOf('.')), Number(a.slice(a.lastIndexOf('.') + 1))]
  const [db, nb] = [b.slice(0, b.lastIndexOf('.')), Number(b.slice(b.lastIndexOf('.') + 1))]
  return da < db ? -1 : da > db ? 1 : na - nb
}

function defaultStorage(): Pick<Storage, 'getItem' | 'setItem'> | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

/** Plain lines as the page format's paragraphs, nothing in them read as markdown. */
function asBlocks(text: string): string {
  return text
    .split('\n')
    .map((line) => (line.trim() ? serializeBlock({ type: 'paragraph', content: [{ type: 'text', text: line.trim() }] }) : ''))
    .filter(Boolean)
    .join('\n\n')
}

export function mountShell(host: HTMLElement, options: ShellOptions): Shell {
  const { api } = options
  const storage = options.storage === undefined ? defaultStorage() : options.storage
  const now = options.now ?? (() => new Date())
  const iso = options.iso ?? ((d: Date) => isoWithOffset(d))
  const useHistory = options.history !== false && typeof history !== 'undefined'

  const el = document.createElement('div')
  el.className = 'jah-shell'
  const navHost = document.createElement('div')
  navHost.className = 'shell-nav'
  const notice = document.createElement('div')
  notice.className = 'shell-notice jah-chrome'
  notice.hidden = true
  el.append(navHost)
  host.append(el)

  let tree: Tree | null = null
  let current: Current | null = null
  const acts = new Map<string, Act>()
  const savers = new Map<string, PageSaver>()
  let device = options.device ?? ''
  let main!: Pane
  let side!: Pane
  let disconnected = false
  let version: string | undefined // the system version this page came from
  let treeTimer: ReturnType<typeof setTimeout> | null = null

  const navigator = mountNavigator(navHost, {
    storage,
    onOpen: (address, node) => void open(address, node && isSessionType(node.type) ? 'side' : 'main'),
    onNewPage: () => newPage(),
    onPlace: (page, from, to) => void place(page.address, page.title, from, to),
  })
  navHost.append(notice)

  let quiet: ReturnType<typeof setTimeout> | null = null
  /** The notice. With `undo`, or for `ms`, it goes away by itself. */
  const say = (text: string | null, more: { undo?: () => void; ms?: number } = {}) => {
    if (quiet) clearTimeout(quiet)
    quiet = null
    notice.textContent = text ?? ''
    notice.hidden = !text
    if (more.undo) {
      const b = document.createElement('button')
      b.type = 'button'
      b.className = 'btn btn-sub'
      b.textContent = 'undo'
      b.addEventListener('click', more.undo)
      notice.append(' ', b)
    }
    if (more.ms) quiet = setTimeout(() => say(null), more.ms)
  }

  // --- the tree and projects
  //
  // The project of an instance is its `in` (the tree node's, which the daemon
  // resolves), never its path. A project is a context other than personal, at any depth.

  const nodes = (): TreeNode[] => {
    const all: TreeNode[] = []
    const visit = (n: TreeNode) => {
      all.push(n)
      for (const c of n.children ?? []) visit(c)
    }
    for (const r of tree?.roots ?? []) visit(r)
    return all
  }
  const nodeOf = (address: string): TreeNode | null => {
    const target = targetOf(address)
    return nodes().find((n) => !n.virtual && n.address === target) ?? null
  }
  const projectNodes = () => nodes().filter((n) => n.kind === 'context' && n.type !== 'type.personal')
  const projectOf = (address: string, fields?: Record<string, unknown>): string | null => {
    const ids = new Set(projectNodes().map((n) => n.address))
    const node = nodeOf(address)
    if (node && ids.has(node.address)) return node.address
    return (node?.in ?? contextIds(fields?.in)).find((id) => ids.has(id)) ?? null
  }
  const projects = (): ProjectChoice[] => projectNodes().map((n) => ({ id: n.address, title: n.title }))
  /** What a session outside any project may belong to: personal, then each project. */
  const contexts = (): ProjectChoice[] => [
    ...nodes()
      .filter((n) => n.kind === 'context' && n.type === 'type.personal')
      .map((n) => ({ id: n.address, title: n.title })),
    ...projects(),
  ]
  /** Sessions open in the side pane. Known by their type, never by the shape of their id. */
  const paneFor = (address: string): PaneName => (isSessionType(nodeOf(address)?.type ?? '') ? 'side' : 'main')
  const recentProject = (): string | null => {
    for (const a of current?.recent ?? []) {
      const p = projectOf(a)
      if (p) return p
    }
    return projects()[0]?.id ?? null
  }

  // --- new pages, and placing one by hand

  const personalId = () => nodes().find((n) => n.kind === 'context' && n.type === 'type.personal')?.address ?? 'personal.main'
  const titleOfContext = (id: string) => (id === personalId() ? 'personal' : (nodeOf(id)?.title ?? id))
  /** A new page is born where you are: the open project, else personal. Now is nobody's project. */
  const birthplace = (): string | null => {
    const address = main?.address
    return address && !isNowId(targetOf(address)) ? projectOf(address, main.view?.fields) : null
  }

  const newPage = () => {
    if (!main) return
    const begun = main.el.querySelector<HTMLElement>('.new-page .writer-title')
    if (begun) return begun.focus()
    const project = birthplace()
    const before = main.address
    const form = newPageForm({
      place: project ? titleOfContext(project) : 'personal',
      create: async (title, written) => {
        const made = await api.createPage({ ...(title ? { title } : {}), ...(project ? { in: [project] } : {}) })
        refreshTreeSoon()
        if (form.isConnected && main.address === null) {
          await open(made.id)
          if (main.address === made.id && main.view) return main.focusWriter(written())
        }
        // Something else was opened meanwhile: the page is kept with its words, and not in the way.
        if (!written().trim()) return
        const page = await api.page(made.id)
        await api.savePage(made.id, `${page.markdown.trimEnd()}\n\n${asBlocks(written())}\n`, page.hash)
      },
      cancel: () => void (before ? open(before) : open(tree!.now)),
    })
    void main.showForm('new page', form)
  }

  const place = async (id: string, title: string, from: string | null, to: string) => {
    try {
      const saver = savers.get(id)
      await saver?.flush()
      if (saver && saver.unsaved !== null) throw new Error('it has changes that are not saved yet')
      const write = async (change: (in_: unknown) => unknown): Promise<unknown> => {
        const page = await api.page(id)
        const { frontmatter, body } = readFrontmatter(page.markdown)
        const was = frontmatter.in
        const next = change(was)
        if (next === undefined) delete frontmatter.in
        else frontmatter.in = next
        await api.savePage(id, writeFrontmatter(frontmatter) + body, page.hash)
        refreshTreeSoon()
        await Promise.all(panesShowing(id).map((p) => p.reload()))
        return was
      }
      const was = await write((in_) => movedIn(in_, from, to, personalId()))
      say(`“${title}” is in ${titleOfContext(to)} now`, {
        ms: 10_000,
        undo: () => {
          write(() => was).then(
            () => say(null),
            (e: unknown) => say(`not undone: ${e instanceof Error ? e.message : String(e)}`, { ms: 10_000 }),
          )
        },
      })
    } catch (e) {
      say(`“${title}” was not moved: ${e instanceof Error ? e.message : String(e)}`, { ms: 10_000 })
    }
  }

  const loadTree = async () => {
    tree = await api.tree()
    navigator.setTree(tree)
  }
  const refreshTreeSoon = () => {
    if (treeTimer) clearTimeout(treeTimer)
    treeTimer = setTimeout(() => {
      treeTimer = null
      loadTree().catch((e) => console.error('jah: tree failed', e))
    }, 150)
  }

  // --- suggestions

  const openIds = () => current?.open_suggestions ?? []
  const suggestions = () => openIds().map((id) => acts.get(id)).filter((a): a is Act => !!a)

  const loadSuggestions = async () => {
    const missing = openIds().filter((id) => !acts.has(id))
    if (!missing.length) return
    const oldest = [...missing].sort(compareActIds)[0]
    try {
      for (const a of await api.activity(actIdBefore(oldest))) if (a.op === 'suggest') acts.set(a.id, a)
    } catch (e) {
      console.error('jah: could not read the open suggestions', e)
    }
  }

  const refreshChips = () => {
    main?.refreshChips()
    side?.refreshChips()
  }

  const dropSuggestion = (id: string) => {
    if (current?.open_suggestions) current.open_suggestions = current.open_suggestions.filter((x) => x !== id)
    refreshChips()
  }

  const panesShowing = (target: string) => [main, side].filter((p) => p.view && (p.view.id === target || targetOf(p.view.address) === target))

  const accept = async (s: Act) => {
    const target = targetOf(String(s.at ?? ''))
    const saver = savers.get(target)
    await saver?.flush()
    if (saver?.state === 'conflict') throw new Error('this page changed elsewhere: keep yours or take theirs first')
    try {
      await api.act({ op: 'accept', ref: s.id, via: `writer@${device}` })
    } catch (e) {
      if (e instanceof ApiError && (e.status === 409 || e.status === 404)) {
        dropSuggestion(s.id)
        return
      }
      throw e
    }
    dropSuggestion(s.id)
    await Promise.all(panesShowing(target).map((p) => p.reload()))
    refreshTreeSoon()
  }

  const reject = async (s: Act) => {
    try {
      await api.act({ op: 'reject', ref: s.id, via: `writer@${device}` })
    } catch (e) {
      if (!(e instanceof ApiError && (e.status === 409 || e.status === 404))) throw e
    }
    dropSuggestion(s.id)
  }

  // --- panes

  const syncLayout = () => {
    el.classList.toggle('has-side', !side.el.classList.contains('is-empty'))
  }

  const ctx = {
    api,
    get device() {
      return device
    },
    get via() {
      return `writer@${device}`
    },
    now,
    iso,
    idleMs: options.idleMs,
    savers,
    chipsFor: (view: InstanceView) => chipsFor(suggestions(), view),
    accept,
    reject,
    runAction: (action: Action, view: InstanceView, pane: Pane) => void startSession(action, view, pane),
    startChat: (view: InstanceView, pane: Pane) => void startSession(null, view, pane),
    say: (text: string) => say(text, { ms: 10_000 }),
    follow: (address: string, block: string | null) => void open(address, paneFor(address), { block }),
    opened: (pane: Pane, address: string | null) => {
      if (pane === main) navigator.setActive(address)
      syncLayout()
    },
    created: () => refreshTreeSoon(),
  }

  // Panes are made once the device is known (their acts name it).
  const makePanes = () => {
    main = new Pane(el, 'main', ctx)
    side = new Pane(el, 'side', ctx)
    side.el.classList.add('is-empty')
    syncLayout()
  }

  let fromHistory = false
  const open = async (address: string, pane: PaneName = 'main', opts: OpenOptions = {}) => {
    const p = pane === 'side' ? side : main
    if (!p) return
    if (p === main && useHistory && !fromHistory) {
      const hash = `#/${encodeURIComponent(targetOf(address))}`
      if (location.hash !== hash) history.pushState(null, '', hash)
    }
    await p.open(address, opts)
  }

  /** The session form: for a workflow on the open instance, for a workflow by itself (`self`), or for a chat. */
  const startSession = async (action: Action | null, view: InstanceView, pane: Pane = main) => {
    const about = view.id ?? targetOf(view.address)
    // A chat turn starts while this selection is current: it counts now.
    main.looking.flushSelection()
    // Today's Now page is on disk only once something is written in it.
    const target = action?.self || !(await pane.onDisk()) ? null : about
    const inProject = projectOf(about, view.fields)
    const before = side.address
    const f = view.fields ?? {}
    const named = isSessionType(view.type) ? (f.goal ?? f.name) : (f.title ?? f.name)
    const form = sessionForm({
      workflow: action,
      target,
      targetTitle: String(named ?? about),
      hosts: api.hosts,
      context: inProject,
      projects: inProject ? null : contexts(),
      defaultProject: action?.self ? personalId() : recentProject(),
      defaultHost: (storage?.getItem('jah.host') as SessionStartRequest['host'] | null) ?? undefined,
      start: async (req) => {
        const { session_id } = await api.sessions.start(req)
        try {
          storage?.setItem('jah.host', req.host)
        } catch {
          // not kept
        }
        refreshTreeSoon()
        await side.open(session_id)
      },
      cancel: () => void (before ? side.open(before) : side.close({ silent: true })),
    })
    await side.showForm(action ? `start · ${action.name}` : 'chat', form)
  }
  const runAction = (action: Action, view: InstanceView) => void startSession(action, view)

  // --- /ws

  const onEvent = (e: ShellEvent) => {
    switch (e.type) {
      case 'connection':
        navigator.setLive(e.state === 'open')
        if (e.state === 'closed') {
          disconnected = true
          void sayWhy()
        } else if (disconnected) {
          disconnected = false
          say(null)
          void resync()
        }
        return
      case 'current':
        current = e.current
        void loadSuggestions().then(refreshChips)
        return
      case 'act': {
        const act = e.act
        acts.set(act.id, act)
        if (act.op === 'suggest') refreshChips()
        if (['create', 'move', 'rename', 'delete', 'start', 'accept'].includes(act.op) && !(act.op !== 'start' && typeof act.at === 'string' && act.at.includes('#'))) refreshTreeSoon()
        if (act.op === 'edit' && typeof act.at === 'string' && act.at.endsWith('#in')) refreshTreeSoon() // placed elsewhere
        // Jah opens or closes something on this device's screen.
        const view = typeof act.view === 'string' ? act.view : ''
        if (act.actor === 'jah' && typeof act.at === 'string' && (view === `${device}.main` || view === `${device}.side`)) {
          const pane = view.endsWith('.side') ? side : main
          if (act.op === 'open') void (pane === main ? open(act.at, 'main', { silent: true }) : side.open(act.at, { silent: true }))
          if (act.op === 'close' && pane.view && targetOf(pane.view.address) === targetOf(act.at)) void pane.close({ silent: true })
        }
        return
      }
      case 'file':
        for (const p of [main, side]) if (p?.view && p.view.path === e.path) void p.reload()
        if (!tree || !JSON.stringify(tree).includes(`"path":"${e.path}"`)) refreshTreeSoon()
        return
      case 'session':
        // The session renderer subscribes for its own session.
        return
    }
  }

  /** Why nothing arrives: Jah is off, or it restarted and this browser has no sign-in for it yet. */
  const sayWhy = async () => {
    const off = 'Jah is not answering; what you write waits here'
    if (notice.hidden) say(off)
    let why = off
    try {
      await api.current()
      why = 'connecting to Jah again'
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) why = 'This browser is not signed in to Jah: ask Jah to open the interface; what you write waits here'
    }
    if (disconnected) say(why)
  }

  const resync = async () => {
    try {
      // What was written while Jah was away goes first: a reload then sees it saved, or as a conflict.
      await Promise.all([...savers.values()].map((s) => s.flush()))
      const [t, c] = await Promise.all([api.tree(), api.current()])
      if (c.version !== version) say('Jah was updated: reload this page when it suits you')
      tree = t
      current = c
      navigator.setTree(t)
      await loadSuggestions()
      await Promise.all([main.reload(), side.reload()])
      refreshChips()
    } catch (e) {
      console.error('jah: resync failed', e)
    }
  }

  // --- the page around the shell

  const onVisibility = () => {
    if (!main) return
    if (document.visibilityState === 'hidden') {
      main.looking.pause()
      side.looking.pause()
      for (const s of savers.values()) void s.flush()
    } else {
      main.looking.resume()
      side.looking.resume()
    }
  }
  const onPageHide = () => {
    if (!main) return
    main.looking.pause()
    side.looking.pause()
    for (const s of savers.values()) void s.flush()
  }
  const onPopState = () => {
    const address = decodeURIComponent(location.hash.replace(/^#\/?/, ''))
    if (!address || !main) return
    fromHistory = true
    void open(address).finally(() => {
      fromHistory = false
    })
  }
  document.addEventListener('visibilitychange', onVisibility)
  window.addEventListener('pagehide', onPageHide)
  if (useHistory) window.addEventListener('popstate', onPopState)

  const unsubscribe = api.subscribe(onEvent)

  const ready = (async () => {
    try {
      const [t, c] = await Promise.all([api.tree(), api.current()])
      tree = t
      current = c
      version = c.version
    } catch (e) {
      say(e instanceof ApiError && e.status === 401 ? 'This browser is not signed in to Jah: ask Jah to open the interface' : `cannot reach the daemon: ${e instanceof Error ? e.message : String(e)}`)
      throw e
    }
    device ||= deviceFrom(current, storage)
    makePanes()
    navigator.setTree(tree)
    await loadSuggestions()

    // Restore the screen: the address in the URL, else this device's views, else Now.
    const views = current.views?.[device] ?? {}
    const fromUrl = useHistory ? decodeURIComponent(location.hash.replace(/^#\/?/, '')) : ''
    const mainAddress = fromUrl || views.main || tree.now
    const tasks: Promise<void>[] = []
    fromHistory = true
    // Silent only when the record already has it on this screen: a first run shows Now, and Jah hears of it.
    tasks.push(open(mainAddress, 'main', { silent: mainAddress === views.main }))
    fromHistory = false
    if (useHistory && !fromUrl) history.replaceState(null, '', `#/${encodeURIComponent(targetOf(mainAddress))}`)
    if (views.side) tasks.push(side.open(views.side, { silent: true }))
    await Promise.all(tasks)
  })()

  return {
    el,
    get main() {
      return main
    },
    get side() {
      return side
    },
    navigator,
    get device() {
      return device
    },
    ready,
    tree: () => tree,
    current: () => current,
    suggestions,
    open,
    runAction,
    startChat: (view) => void startSession(null, view),
    newPage,
    destroy() {
      unsubscribe()
      if (quiet) clearTimeout(quiet)
      if (treeTimer) clearTimeout(treeTimer)
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('pagehide', onPageHide)
      if (useHistory) window.removeEventListener('popstate', onPopState)
      for (const s of savers.values()) s.dispose()
      main?.destroy()
      side?.destroy()
      navigator.destroy()
      el.remove()
    },
  }
}
