// The navigator: Jah's world as declared (`GET /api/tree`), with today's Now
// pinned on top (`interface-v3.md` §7). Below it the `Now` root (the Now pages),
// then personal, then the projects; under each context its designed parts, then
// the items whose `in` names it, by type. A click opens the item; the triangle
// folds a branch. A virtual node (`Now`, a by-type group) is no instance: a
// click on it folds it too. A page dragged onto a context (anywhere in its
// branch) is placed there. Under today's Now: "+ new page", and whether what is
// shown is live.

import type { Tree, TreeNode } from '../api/types'
import { targetOf } from '../util/address'

export type NavigatorOptions = {
  /** An instance was clicked; `node` is its node in the tree. */
  onOpen(address: string, node?: TreeNode): void
  /** "+ new page" was pressed. */
  onNewPage?(): void
  /** A page was dropped on a context: from the context it was shown under, to that one. */
  onPlace?(page: TreeNode, from: string | null, to: string): void
  /** Where the folded state is kept (default none). */
  storage?: Pick<Storage, 'getItem' | 'setItem'> | null
}

export type Navigator = {
  readonly el: HTMLElement
  setTree(tree: Tree): void
  setActive(address: string | null): void
  /** Whether this browser hears Jah now. */
  setLive(live: boolean): void
  destroy(): void
}

const KEY = 'jah.nav.open'
const NOW_PAGE = /^page\.now-/
/** How far the pointer goes before a press is a drag. */
const DRAG_PX = 5
/** Near the top and bottom edge of the navigator, a drag scrolls it. */
const EDGE_PX = 28

export function mountNavigator(host: HTMLElement, opts: NavigatorOptions): Navigator {
  const el = document.createElement('nav')
  el.className = 'nav jah-chrome'
  el.setAttribute('aria-label', 'Jah')
  host.append(el)

  let tree: Tree | null = null
  let active: string | null = null
  let live = false
  let shown: string | null = null // the active row last scrolled to
  const open = new Set<string>()
  let remembered = false
  try {
    const saved = opts.storage?.getItem(KEY)
    if (saved) {
      for (const a of JSON.parse(saved) as string[]) open.add(a)
      remembered = true
    }
  } catch {
    // nothing kept
  }
  const keep = () => {
    try {
      opts.storage?.setItem(KEY, JSON.stringify([...open]))
    } catch {
      // storage full or refused: the fold is only for this visit
    }
  }

  /** The addresses above `address` in the tree. */
  const ancestors = (address: string): string[] => {
    if (!tree) return []
    const path: string[] = []
    const find = (nodes: TreeNode[]): boolean => {
      for (const n of nodes) {
        if (n.address === address) return true
        path.push(n.address)
        if (n.children && find(n.children)) return true
        path.pop()
      }
      return false
    }
    return find(tree.roots) ? path : []
  }

  /** The nodes drawn, by address, for clicks. */
  let drawn = new Map<string, TreeNode>()

  const item = (label: string, address: string, extra = ''): HTMLButtonElement => {
    const b = document.createElement('button')
    b.type = 'button'
    b.className = `nav-item${extra}`
    b.dataset.address = address
    b.textContent = label
    b.title = address
    return b
  }

  const toggle = (address: string) => {
    if (open.has(address)) open.delete(address)
    else open.add(address)
    keep()
    draw()
  }

  const drawNodes = (nodes: TreeNode[], depth: number, context: string | null = null): HTMLUListElement => {
    const ul = document.createElement('ul')
    ul.className = 'nav-list'
    for (const n of nodes) {
      const li = document.createElement('li')
      const inside = n.kind === 'context' ? n.address : context
      if (n.kind === 'context') li.dataset.context = n.address
      const row = document.createElement('div')
      row.className = 'nav-row'
      row.style.paddingLeft = `${depth * 12}px`
      const kids = n.children ?? []
      if (kids.length) {
        const twisty = document.createElement('button')
        twisty.type = 'button'
        twisty.className = 'nav-twisty'
        const isOpen = open.has(n.address)
        twisty.textContent = isOpen ? '▾' : '▸'
        twisty.setAttribute('aria-label', `${isOpen ? 'fold' : 'unfold'} ${n.title}`)
        twisty.setAttribute('aria-expanded', String(isOpen))
        twisty.addEventListener('click', () => toggle(n.address))
        row.append(twisty)
      } else {
        const space = document.createElement('span')
        space.className = 'nav-twisty-space'
        row.append(space)
      }
      drawn.set(n.address, n)
      const label = item(n.title, n.address, n.virtual ? ' nav-group' : '')
      if (n.virtual) {
        label.dataset.virtual = 'true'
        label.title = n.path
      }
      if (opts.onPlace && n.kind === 'item' && n.type === 'type.page' && !NOW_PAGE.test(n.address)) {
        label.dataset.from = context ?? ''
        label.title = `${n.address}\ndrag it onto a project to place it there`
      }
      row.append(label)
      li.append(row)
      if (kids.length && open.has(n.address)) li.append(drawNodes(kids, depth + 1, inside))
      ul.append(li)
    }
    return ul
  }

  const draw = () => {
    el.replaceChildren()
    drawn = new Map()
    if (!tree) return
    const top = document.createElement('div')
    top.className = 'nav-now'
    const now = item('now', tree.now, ' nav-now-item')
    const date = document.createElement('span')
    date.className = 'nav-now-date'
    date.textContent = tree.now.replace(/^page\.now-/, '')
    now.append(date)
    top.append(now)
    const line = document.createElement('div')
    line.className = 'nav-line'
    if (opts.onNewPage) {
      const make = document.createElement('button')
      make.type = 'button'
      make.className = 'nav-new'
      make.textContent = '+ new page'
      make.title = 'a new page, in the project you are in'
      make.addEventListener('click', () => opts.onNewPage?.())
      line.append(make)
    }
    const state = document.createElement('span')
    state.className = 'nav-live'
    state.dataset.live = String(live)
    state.textContent = live ? '● live' : '○ not connected'
    state.title = live ? 'Connected to Jah: what changes on disk shows here by itself' : 'Jah is not answering this page'
    line.append(state)
    top.append(line)
    el.append(top)

    // `Now` and personal first; then every other context, under "projects".
    const isProject = (r: TreeNode) => r.kind === 'context' && r.type !== 'type.personal'
    const personal = tree.roots.filter((r) => !isProject(r))
    const projects = tree.roots.filter(isProject)
    if (personal.length) el.append(drawNodes(personal, 0))
    if (projects.length) {
      const label = document.createElement('div')
      label.className = 'nav-label'
      label.textContent = 'projects'
      el.append(label, drawNodes(projects, 0))
    }
    mark()
  }

  const mark = () => {
    const target = active ? targetOf(active) : null
    for (const b of el.querySelectorAll<HTMLElement>('.nav-item')) {
      const on = b.dataset.address === target
      b.classList.toggle('is-active', on)
      if (on) b.setAttribute('aria-current', 'page')
      else b.removeAttribute('aria-current')
      if (on && target !== shown) {
        shown = target
        b.scrollIntoView?.({ block: 'nearest' })
      }
    }
  }

  // --- dragging a page onto a context
  //
  // With mouse events rather than the browser's own drag, which does not start on a button everywhere.

  let endDrag: (() => void) | null = null
  el.addEventListener('mousedown', (e) => {
    const label = (e.target as Element).closest<HTMLElement>('.nav-item[data-from]')
    const page = label && drawn.get(label.dataset.address!)
    if (!label || !page || e.button !== 0) return
    const from = label.dataset.from || null
    const start = { x: e.clientX, y: e.clientY }
    let ghost: HTMLElement | null = null
    let over: HTMLElement | null = null
    let y = start.y
    const scroller = el.parentElement
    const roll = setInterval(() => {
      if (!ghost || !scroller) return
      const box = scroller.getBoundingClientRect()
      if (y < box.top + EDGE_PX) scroller.scrollTop -= 8
      else if (y > box.bottom - EDGE_PX) scroller.scrollTop += 8
    }, 16)

    const aim = (li: HTMLElement | null) => {
      if (li === over) return
      over?.classList.remove('is-over')
      over = li
      over?.classList.add('is-over')
    }
    const onMove = (m: MouseEvent) => {
      if (!ghost) {
        if (Math.hypot(m.clientX - start.x, m.clientY - start.y) < DRAG_PX) return
        ghost = document.createElement('div')
        ghost.className = 'nav-ghost jah-chrome'
        ghost.textContent = page.title
        document.body.append(ghost)
        el.classList.add('is-dragging')
      }
      m.preventDefault()
      y = m.clientY
      ghost.style.transform = `translate(${m.clientX + 10}px, ${m.clientY + 8}px)`
      const li = (m.target as Element | null)?.closest?.<HTMLElement>('li[data-context]') ?? null
      aim(li && el.contains(li) && li.dataset.context !== from ? li : null)
    }
    const end = () => {
      clearInterval(roll)
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseup', onUp)
      document.removeEventListener('keydown', onKey, true)
      aim(null)
      ghost?.remove()
      el.classList.remove('is-dragging')
      endDrag = null
    }
    const onUp = () => {
      const to = ghost && over ? over.dataset.context! : null
      end()
      if (to) opts.onPlace?.(page, from, to)
    }
    const onKey = (k: KeyboardEvent) => {
      if (k.key === 'Escape') end()
    }
    endDrag?.()
    endDrag = end
    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup', onUp)
    document.addEventListener('keydown', onKey, true)
  })

  el.addEventListener('click', (e) => {
    const b = (e.target as Element).closest<HTMLElement>('.nav-item')
    if (!b?.dataset.address) return
    const address = b.dataset.address
    if (b.dataset.virtual) {
      toggle(address)
      return
    }
    opts.onOpen(address, drawn.get(address))
  })

  return {
    el,
    setTree(next) {
      const first = !tree
      tree = next
      if (first && !remembered) for (const r of next.roots) open.add(r.address)
      if (active) for (const a of ancestors(targetOf(active))) open.add(a)
      draw()
    },
    setActive(address) {
      active = address
      if (address && tree) {
        const above = ancestors(targetOf(address)).filter((a) => !open.has(a))
        if (above.length) {
          for (const a of above) open.add(a)
          draw()
          return
        }
      }
      mark()
    },
    setLive(next) {
      if (next === live) return
      live = next
      draw()
    },
    destroy() {
      endDrag?.()
      el.remove()
    },
  }
}
