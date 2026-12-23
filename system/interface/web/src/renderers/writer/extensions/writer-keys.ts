// Keys the writer adds after the lists and the callout have had their turn.
//
// - Tab on a paragraph right after a list makes it the list's last item, so an
//   outline keeps going (Tab again nests it); anywhere else Tab is kept in the
//   editor instead of moving focus away.
// - Shift-Tab is kept in the editor too.

import { Extension } from '@tiptap/core'
import { Fragment } from '@tiptap/pm/model'
import { TextSelection } from '@tiptap/pm/state'
import { N } from '../../../markdown/types'

export const WriterKeys = Extension.create({
  name: 'writerKeys',
  priority: 50,

  addKeyboardShortcuts() {
    return {
      Tab: ({ editor }) => {
        const { state } = editor
        const { $from, empty } = state.selection
        if (!empty || $from.parent.type.name !== N.paragraph) return true
        const d = $from.depth
        const index = $from.index(d - 1)
        if (index === 0) return true
        const container = $from.node(d - 1)
        const prev = container.child(index - 1)
        if (prev.type.name !== N.bulletList && prev.type.name !== N.orderedList) return true
        // Move the paragraph into the list as its last item.
        const paraStart = $from.before(d)
        const paraEnd = $from.after(d)
        const listEnd = paraStart // the list ends where the paragraph starts
        const itemType = state.schema.nodes[N.listItem]
        const item = itemType.create({ checked: null }, Fragment.from($from.parent))
        const offset = $from.parentOffset
        const tr = state.tr.delete(paraStart, paraEnd).insert(listEnd - 1, item)
        // listEnd - 1 is inside the list, after its last item; the paragraph sits at +2.
        tr.setSelection(TextSelection.create(tr.doc, listEnd - 1 + 2 + offset))
        editor.view.dispatch(tr.scrollIntoView())
        return true
      },
      'Shift-Tab': () => true,
    }
  },
})
