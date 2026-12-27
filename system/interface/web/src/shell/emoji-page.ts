// A page with characters outside the BMP before what tests select, so that
// UTF-16 offsets and code points differ. `PY` holds what Python's
// `pages.lib` gives for it (`page_from_text`, `Block.text`, `_block_at`,
// `diff_blocks`), computed read-only from `system/engines/pages/lib.py`.
// Test data only.

export const EMOJI_PAGE =
  '---\nid: page.emoji\ntype: page\ntitle: Emoji\n---\n\n' +
  '> [!callout] 💡\n> Ideas 🚀 first\n\n' +
  '# Who 💡 the call is for\n\n' +
  '- Thesis 🚀 ahead\n' +
  '  - 💡 a trajectory, not a description ^k3f9\n' +
  '- the call again\n'

export const PY = {
  /** `"trajectory"` in block `k3f9`'s text, `💡 a trajectory, not a description`. */
  k3f9Trajectory: [4, 14],
  /** `"ahead"` in the body (UTF-16 would start at 73). */
  bodyAhead: [69, 74],
  /** The heading's `"call"`, not the one inside `[!callout]` (5-9). */
  bodyCallHeading: [45, 49],
  /** The last item's `"call"`: the second drawn one. */
  bodyCallLast: [125, 129],
  /** The heading's span, as `diff_blocks` addresses a block without an id. */
  headingAt: 'page.emoji:33-56',
  /** `diff_blocks` for `the call again` → `the call, again`: its span in the new body. */
  lastEditAt: 'page.emoji:119-136',
} as const

/** The page after the edit `PY.lastEditAt` comes from. */
export const EMOJI_PAGE_EDITED = EMOJI_PAGE.replace('the call again', 'the call, again')

/** The body as the writer draws it (title, callout, heading, nested list), with `attr` on the block with an id. */
export function emojiDom(attr: 'data-block-id' | 'data-block' = 'data-block-id', last = 'the call again'): HTMLElement {
  const root = document.createElement('div')
  root.innerHTML =
    '<h1 class="writer-title">Emoji</h1>' +
    '<div class="writer-content">' +
    '<div class="callout"><span class="callout-icon">💡</span><div class="callout-body"><p>Ideas 🚀 first</p></div></div>' +
    '<h1>Who 💡 the call is for</h1>' +
    '<ul><li><div class="li-body"><p>Thesis 🚀 ahead</p></div>' +
    `<ul><li ${attr}="k3f9"><div class="li-body"><p>💡 a <strong>trajectory</strong>, not a description</p></div></li></ul></li>` +
    `<li><div class="li-body"><p>${last}</p></div></li></ul>` +
    '</div>'
  document.body.append(root)
  return root
}

/** The text node holding `needle` (the `n`-th match, from 0) and the UTF-16 offset of `needle` in it. */
export function textAt(root: Node, needle: string, n = 0): { node: Text; offset: number } {
  const walker = document.createTreeWalker(root, 4)
  let seen = 0
  for (let t = walker.nextNode() as Text | null; t; t = walker.nextNode() as Text | null) {
    let i = t.data.indexOf(needle)
    while (i >= 0) {
      if (seen === n) return { node: t, offset: i }
      seen++
      i = t.data.indexOf(needle, i + 1)
    }
  }
  throw new Error(`not drawn: ${needle} #${n}`)
}

/** Select `needle` (the `n`-th match) in `root`. */
export function selectText(root: Node, needle: string, n = 0): Selection {
  const { node, offset } = textAt(root, needle, n)
  const sel = document.getSelection()!
  const range = document.createRange()
  range.setStart(node, offset)
  range.setEnd(node, offset + needle.length)
  sel.removeAllRanges()
  sel.addRange(range)
  return sel
}

/** A stand-in for the CSS Custom Highlight API, which happy-dom lacks: names → the ranges marked. */
export function fakeHighlights(): { marks: Map<string, Range[]>; restore(): void } {
  const g = globalThis as { CSS?: unknown; Highlight?: unknown }
  const before = { CSS: g.CSS, Highlight: g.Highlight }
  const marks = new Map<string, Range[]>()
  g.Highlight = class {
    ranges: Range[]
    constructor(...ranges: Range[]) {
      this.ranges = ranges
    }
  }
  g.CSS = {
    highlights: {
      set: (name: string, h: { ranges: Range[] }) => marks.set(name, h.ranges),
      delete: (name: string) => marks.delete(name),
    },
  }
  return {
    marks,
    restore() {
      g.CSS = before.CSS
      g.Highlight = before.Highlight
    },
  }
}
