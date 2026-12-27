// "Turn into page" (`types/page/README.md`, Placement is promotion): a block that
// grew becomes a page of its own, and a link to it stays in its place.
//
// The block's first line gives the title and the rest is the page's text. A list
// item brings what is nested under it; a heading brings its section, up to the
// next heading of its level. The new page belongs where the block did. It is made
// first and the block replaced after, so no words are lost when it cannot be made.

import type { Editor } from '@tiptap/core'
import type { Node as PMNode } from '@tiptap/pm/model'
import type { Transaction } from '@tiptap/pm/state'
import { serializeBody } from '../../markdown/serialize'
import { M, N, type PageNode } from '../../markdown/types'
import { contextIds } from '../../util/address'
import type { NewPage, PageCreated } from '../types'

const TITLE_MAX = 80

/** What a block becomes, and the range of the document it leaves. Null when there is nothing in it. */
export type Extracted = { title: string; body: string; from: number; to: number }

/** A title of at most `TITLE_MAX` characters: the whole line, its first sentence, or its first words. */
export function titleFrom(line: string): { title: string; whole: boolean } {
  const text = line.replace(/\s+/g, ' ').trim()
  const chars = Array.from(text)
  if (chars.length <= TITLE_MAX) return { title: text, whole: true }
  const sentence = /^.*?[.!?。！？](?=\s|$|[\p{Lo}])/u.exec(text)?.[0]
  if (sentence && Array.from(sentence).length <= TITLE_MAX) return { title: sentence.replace(/[.。]$/, ''), whole: false }
  const cut = chars.slice(0, TITLE_MAX - 1).join('')
  const space = cut.lastIndexOf(' ')
  return { title: `${(space > TITLE_MAX / 2 ? cut.slice(0, space) : cut).trimEnd()}…`, whole: false }
}

/** True when the line holds more than words: a link or an image would be lost in a title. */
function isRich(block: PMNode): boolean {
  let rich = false
  block.descendants((n) => {
    if (n.type.name === N.image || n.marks.some((m) => m.type.name === M.link)) rich = true
    return !rich
  })
  return rich
}

export function extractPage(doc: PMNode, pos: number): Extracted | null {
  const node = doc.nodeAt(pos)
  if (!node) return null
  let to = pos + node.nodeSize
  const blocks: PMNode[] = []
  if (node.type.name === N.listItem || node.type.name === N.callout) node.forEach((child) => blocks.push(child))
  else blocks.push(node)
  if (node.type.name === N.heading) {
    const $pos = doc.resolve(pos)
    for (let i = $pos.index() + 1; i < $pos.parent.childCount; i++) {
      const next = $pos.parent.child(i)
      if (next.type.name === N.heading && Number(next.attrs.level) <= Number(node.attrs.level)) break
      blocks.push(next)
      to += next.nodeSize
    }
  }
  const first = blocks[0]
  if (!first) return null
  const line = first.isTextblock ? first.textBetween(0, first.content.size, ' ', ' ') : first.textBetween(0, first.content.size, '\n', ' ').split('\n').find((l) => l.trim()) ?? ''
  const { title, whole } = titleFrom(line)
  const named = first.isTextblock && first.type.name !== N.codeBlock && whole && !isRich(first)
  // The link takes the block's id with its place, so what points at it still finds it.
  const body = (named ? blocks.slice(1) : blocks).map((b, i) => {
    const json = b.toJSON() as PageNode
    return i === 0 && !named && json.attrs?.blockId ? { ...json, attrs: { ...json.attrs, blockId: null } } : json
  })
  // Without the blank line the block had above it in its old page.
  const text = serializeBody({ content: body }, false).replace(/^\n+|\s+$/g, '')
  const markdown = text ? `${text}\n` : ''
  if (!title && !markdown) return null
  return { title, body: markdown, from: pos, to }
}

/** Where the block belongs: the contexts its page's `in` gives it or a block around it, else the page's own. */
export function blockContexts(in_: unknown, doc: PMNode, pos: number): string[] {
  if (!in_ || typeof in_ !== 'object' || Array.isArray(in_)) return contextIds(in_)
  const ids = new Set<string>()
  const add = (n: PMNode | null | undefined) => {
    if (typeof n?.attrs.blockId === 'string') ids.add(n.attrs.blockId)
  }
  const $pos = doc.resolve(pos)
  for (let d = 1; d <= $pos.depth; d++) add($pos.node(d))
  add(doc.nodeAt(pos))
  const entries = Object.entries(in_ as Record<string, unknown>)
  const own = entries.filter(([, v]) => Array.isArray(v) && v.some((id) => ids.has(String(id)))).map(([k]) => k)
  return own.length ? own : entries.filter(([, v]) => v === 'all').map(([k]) => k)
}

/** Make a page of the block at `pos` and leave a link in its place. Null when the block is empty. */
export async function turnIntoPage(
  editor: Editor,
  pos: number,
  in_: unknown,
  create: (page: NewPage) => Promise<PageCreated>,
): Promise<PageCreated | null> {
  const before = editor.state.doc
  const found = extractPage(before, pos)
  if (!found) return null
  const contexts = blockContexts(in_, before, pos)
  const id = before.nodeAt(pos)!.attrs.blockId ?? null

  // Writing goes on while the page is made: follow the block to where it is by then.
  let { from, to } = found
  const follow = ({ transaction }: { transaction: Transaction }) => {
    from = transaction.mapping.map(from, 1)
    to = transaction.mapping.map(to, -1)
  }
  editor.on('transaction', follow)
  let made: PageCreated
  try {
    made = await create({ title: found.title, body: found.body, ...(contexts.length ? { in: contexts } : {}) })
  } finally {
    editor.off('transaction', follow)
  }
  if (editor.isDestroyed) return made
  const { state } = editor
  // Changed meanwhile: the block stays as it is, beside the page made of it.
  if (!state.doc.slice(from, to).content.eq(before.slice(found.from, found.to).content)) return made
  const { schema } = state
  const text = schema.text(found.title || 'Untitled', [schema.marks[M.link].create({ href: `jah:${made.id}` })])
  const block = state.doc.nodeAt(from)!
  const left =
    block.type.name === N.listItem
      ? block.type.create(block.attrs, schema.nodes[N.paragraph].create(null, text))
      : schema.nodes[N.paragraph].create({ blockId: id }, text)
  editor.view.dispatch(state.tr.replaceWith(from, to, left))
  return made
}
