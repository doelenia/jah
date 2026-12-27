// Markdown the page format does not cover (a table, say), kept as it was
// written and shown as plain text, so opening and saving a page never loses it.

import { Node, mergeAttributes } from '@tiptap/core'
import { N } from '../../../markdown/types'

export const RawBlock = Node.create({
  name: N.rawBlock,
  group: 'block',
  content: 'text*',
  marks: '',
  code: true,
  defining: true,

  parseHTML() {
    return [{ tag: 'pre[data-raw]', preserveWhitespace: 'full' }]
  },

  renderHTML({ HTMLAttributes }) {
    return ['pre', mergeAttributes(HTMLAttributes, { 'data-raw': '', class: 'raw-block', title: 'Markdown kept as written' }), ['code', 0]]
  },
})
