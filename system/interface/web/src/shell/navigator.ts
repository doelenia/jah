// The navigator: Jah's world as declared (`GET /api/tree`), with today's Now
// pinned on top (`interface-v3.md` §7). Below it the `Now` root (the Now pages),
// then personal, then the projects; under each context its designed parts, then
// the items whose `in` names it, by type. A click opens the item; the triangle
// folds a branch. A virtual node (`Now`, a by-type group) is no instance: a
// click on it folds it too.

import type { Tree, TreeNode } from '../api/types'
import { targetOf } from '../util/address'

export type NavigatorOptions = {
  /** An instance was clicked; `node` is its node in the tree. */
  onOpen(address: string, node?: TreeNode): void
  /** Where the folded state is kept (default none). */
  storage?: Pick<Storage, 'getItem' | 'setItem'> | null
}

export type Navigator = {
  readonly el: HTMLElement
  setTree(tree: Tree): void
  setActive(address: string | null): void
  destroy(): void
}

const KEY = 'jah.nav.open'

export function mountNavigator(host: HTMLElement, opts: NavigatorOptions): Navigator {
  const el = document.createElement('nav')
  el.className = 'nav jah-chrome'
  el.setAttribute('aria-label', 'Jah')
  host.append(el)

  let tree: Tree | null = null
  let active: string | null = null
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

  const drawNodes = (nodes: TreeNode[], depth: number): HTMLUListElement => {
    const ul = document.createElement('ul')
    ul.className = 'nav-list'
    for (const n of nodes) {
      const li = document.createElement('li')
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
      row.append(label)
      li.append(row)
      if (kids.length && open.has(n.address)) li.append(drawNodes(kids, depth + 1))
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
    }
  }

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
    destroy() {
      el.remove()
    },
  }
}
