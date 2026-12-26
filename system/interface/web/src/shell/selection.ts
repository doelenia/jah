// A selection in a pane, as an address (`interface.md` §2): `<target>#^<block>:<start>-<end>`
// when it lies in the own line of one block that has an id, with offsets in the
// block's text as drawn; otherwise `<target>:<start>-<end>`, with offsets in the page's body,
// from the first word selected to the last: across marks, links and line
// breaks, and across several blocks. A selection that starts in the title is
// named by its part in the body. Offsets count code points, as `pages.lib`
// does, not the DOM's UTF-16 units (`./ranges`). Null when it cannot be named
// (collapsed, outside the pane, in the title alone, or words the body does not
// hold).

import { BLOCK_WITH_ID, blockIdOf, bodyRangeOf, cpOffset, lineOf, NOT_BODY } from './ranges'

export type SelectionTarget = {
  /** The instance id, or the path when there is none. */
  target: string
  /** The whole file, when the instance holds text (a page). */
  content?: string
}

function blockOf(node: Node | null, root: Element): Element | null {
  const el = node instanceof Element ? node : node?.parentElement ?? null
  const block = el?.closest(BLOCK_WITH_ID) ?? null
  return block && root.contains(block) ? block : null
}

/** Whether a point is in the title or in chrome, which the page's body does not hold. */
function offBody(node: Node): boolean {
  return !!(node instanceof Element ? node : node.parentElement)?.closest(NOT_BODY)
}

export function selectionAddress(root: Element, sel: Selection | null, target: SelectionTarget): string | null {
  if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null
  const range = sel.getRangeAt(0)
  if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return null
  if (!range.toString().trim()) return null

  const a = blockOf(range.startContainer, root)
  const b = blockOf(range.endContainer, root)
  if (a && a === b && !offBody(range.startContainer) && !offBody(range.endContainer)) {
    const id = blockIdOf(a)
    // The block's own line only: what is nested inside it is another block.
    const itemOf = (n: Node) => (n instanceof Element ? n : n.parentElement)?.closest('li') ?? null
    const insideNested = a.tagName === 'LI' && (itemOf(range.startContainer) !== a || itemOf(range.endContainer) !== a)
    const line = lineOf(a)
    if (id && line && !insideNested && line.contains(range.startContainer) && line.contains(range.endContainer)) {
      const start = cpOffset(line, range.startContainer, range.startOffset)
      const end = cpOffset(line, range.endContainer, range.endOffset)
      if (end > start) return `${target.target}#^${id}:${start}-${end}`
    }
  }

  if (target.content === undefined) return null
  const found = bodyRangeOf(root, range, target.content)
  return found ? `${target.target}:${found[0]}-${found[1]}` : null
}
