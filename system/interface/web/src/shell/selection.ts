// A selection in a pane, as an address (`interface.md` §2): `<target>#^<block>:<start>-<end>`
// when it lies in one block that has an id, with offsets in the block's text as
// drawn; otherwise `<target>:<start>-<end>`, with offsets in the page's body,
// found by the selected text. Null when it cannot be named (collapsed, outside
// the pane, in the title, or text the body does not hold as written).

import { splitFrontmatter } from '../markdown/frontmatter'

export type SelectionTarget = {
  /** The instance id, or the path when there is none. */
  target: string
  /** The whole file, when the instance holds text (a page). */
  content?: string
}

function textOffset(block: Element, node: Node, offset: number): number {
  const range = document.createRange()
  range.selectNodeContents(block)
  range.setEnd(node, offset)
  return range.toString().length
}

function blockOf(node: Node | null, root: Element): Element | null {
  const el = node instanceof Element ? node : node?.parentElement ?? null
  const block = el?.closest('[data-block-id]') ?? null
  return block && root.contains(block) ? block : null
}

export function selectionAddress(root: Element, sel: Selection | null, target: SelectionTarget): string | null {
  if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null
  const range = sel.getRangeAt(0)
  if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return null
  const startEl = range.startContainer instanceof Element ? range.startContainer : range.startContainer.parentElement
  if (startEl?.closest('.writer-title, [data-no-select-act]')) return null
  const text = range.toString()
  if (!text.trim()) return null

  const a = blockOf(range.startContainer, root)
  const b = blockOf(range.endContainer, root)
  if (a && a === b) {
    const id = a.getAttribute('data-block-id')
    // A list item's own line only: an item nested inside it is another block.
    const itemOf = (n: Node) => (n instanceof Element ? n : n.parentElement)?.closest('li') ?? null
    const insideNested = a.tagName === 'LI' && (itemOf(range.startContainer) !== a || itemOf(range.endContainer) !== a)
    if (id && !insideNested) {
      const start = textOffset(a, range.startContainer, range.startOffset)
      const end = textOffset(a, range.endContainer, range.endOffset)
      if (end > start) return `${target.target}#^${id}:${start}-${end}`
    }
  }

  if (target.content === undefined) return null
  const body = splitFrontmatter(target.content).body
  const at = body.indexOf(text)
  if (at < 0) return null
  return `${target.target}:${at}-${at + text.length}`
}
