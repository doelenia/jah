// Attributes the markdown format needs on Tiptap's own nodes.
//
// - `blockId`: a block's id (`^k3f9`), only on blocks something points at. It is
//   never read from pasted HTML, so copying a block does not copy its id.
// - `md`: where a top-level block came from in the file (see `MdSource`). Never
//   rendered, never split onto a new block.
// - `tight`: whether a list is tight (no blank lines between its items).
// - `soft`: a line break that was a plain newline in the file.

import { Extension } from '@tiptap/core'
import { BLOCK_ID_TYPES, N, SOURCE_TYPES } from '../../../markdown/types'

export const MarkdownAttributes = Extension.create({
  name: 'markdownAttributes',

  addGlobalAttributes() {
    return [
      {
        types: [...BLOCK_ID_TYPES],
        attributes: {
          blockId: {
            default: null,
            keepOnSplit: false,
            parseHTML: () => null,
            renderHTML: (attrs) => (attrs.blockId ? { 'data-block-id': attrs.blockId } : {}),
          },
        },
      },
      {
        types: [...SOURCE_TYPES],
        attributes: {
          md: { default: null, keepOnSplit: false, rendered: false },
        },
      },
      {
        types: [N.bulletList, N.orderedList],
        attributes: {
          tight: {
            default: true,
            parseHTML: (el) => el.getAttribute('data-tight') !== 'false',
            renderHTML: (attrs) => (attrs.tight === false ? { 'data-tight': 'false' } : {}),
          },
        },
      },
      {
        types: [N.hardBreak],
        attributes: {
          soft: { default: false, rendered: false },
        },
      },
    ]
  },
})
