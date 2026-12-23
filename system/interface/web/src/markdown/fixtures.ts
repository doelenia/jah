// The page fixtures (`fixtures/*.md`) and small helpers, for tests and dev pages.

import type { PageDoc, PageNode } from './types'

const raw = import.meta.glob('./fixtures/*.md', { query: '?raw', import: 'default', eager: true }) as Record<string, string>

/** The fixtures, by file name without `.md`. */
export const fixtures: Record<string, string> = Object.fromEntries(
  Object.entries(raw)
    .map(([path, text]) => [path.replace(/^.*\/(.*)\.md$/, '$1'), text] as const)
    .sort(([a], [b]) => a.localeCompare(b)),
)

/** A copy of the doc without the kept sources (`md`), and without attributes left empty. */
export function stripSources<T extends PageDoc | PageNode>(node: T): T {
  const copy = JSON.parse(JSON.stringify(node)) as PageNode
  const walk = (n: PageNode) => {
    if (n.attrs) {
      delete n.attrs.md
      for (const [k, v] of Object.entries(n.attrs)) if (v === null || v === undefined) delete n.attrs[k]
      if (!Object.keys(n.attrs).length) delete n.attrs
    }
    n.content?.forEach(walk)
  }
  walk(copy)
  return copy as T
}

export function find(node: PageNode | PageDoc, pred: (n: PageNode) => boolean): PageNode[] {
  const out: PageNode[] = []
  const walk = (n: PageNode) => {
    if (pred(n)) out.push(n)
    n.content?.forEach(walk)
  }
  walk(node as PageNode)
  return out
}

export function textOf(node: PageNode): string {
  if (node.text !== undefined) return node.text
  return (node.content ?? []).map((n) => (n.type === 'hardBreak' ? '\n' : textOf(n))).join('')
}
