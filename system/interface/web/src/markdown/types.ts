// The document model shared by the markdown code and the writer.
//
// A page's body is held as ProseMirror JSON whose node and mark names are the
// writer's (Tiptap) schema, so `parsePage` output goes straight into the editor
// and `editor.getJSON()` goes straight back into `serializePage`.

export type Mark = { type: string; attrs?: Record<string, unknown> }

export type PageNode = {
  type: string
  attrs?: Record<string, unknown>
  content?: PageNode[]
  text?: string
  marks?: Mark[]
}

export type PageDoc = { type: 'doc'; content: PageNode[] }

export type Frontmatter = Record<string, unknown>

export type ParsedPage = { frontmatter: Frontmatter; doc: PageDoc }

/**
 * Where a top-level block came from, kept in its `md` attribute so that a block
 * nobody edited is written back byte for byte.
 *
 * - `src`: the block's text in the file.
 * - `c`: the block as `serializePage` would write it at parse time. When the
 *   block still serializes to `c`, it is unchanged and `src` is written.
 * - `pos`: its index among the top-level blocks of the file.
 * - `sep`: the text between the previous block (or the frontmatter) and this one.
 * - `last` / `trail`: set on the last block; `trail` is the text after it.
 * - `body`: set on the placeholder paragraph of an empty body; the body as it was.
 */
export type MdSource = {
  src: string
  c: string
  pos: number
  sep: string
  last?: boolean
  trail?: string
  body?: string
}

/** Node names (Tiptap's where Tiptap has one). */
export const N = {
  doc: 'doc',
  paragraph: 'paragraph',
  heading: 'heading',
  bulletList: 'bulletList',
  orderedList: 'orderedList',
  listItem: 'listItem',
  blockquote: 'blockquote',
  callout: 'callout',
  codeBlock: 'codeBlock',
  horizontalRule: 'horizontalRule',
  rawBlock: 'rawBlock',
  image: 'image',
  hardBreak: 'hardBreak',
  text: 'text',
} as const

/** Mark names. */
export const M = {
  bold: 'bold',
  italic: 'italic',
  strike: 'strike',
  code: 'code',
  link: 'link',
} as const

/** Block types that may carry a block id (`^k3f9`). */
export const BLOCK_ID_TYPES = [N.paragraph, N.heading, N.listItem, N.callout] as const

/** Block types that may sit at the top level and so carry an `md` source. */
export const SOURCE_TYPES = [
  N.paragraph,
  N.heading,
  N.bulletList,
  N.orderedList,
  N.blockquote,
  N.callout,
  N.codeBlock,
  N.horizontalRule,
  N.rawBlock,
] as const

/** A block id: four lowercase letters or digits (`types/page/README.md`). */
export const BLOCK_ID_RE = /^[a-z0-9]{4}$/

/** The callout's default icon. */
export const DEFAULT_CALLOUT_ICON = '💡'
