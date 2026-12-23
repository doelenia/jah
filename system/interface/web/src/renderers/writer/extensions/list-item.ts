// A list item that may be a checklist item.
//
// Markdown has one kind of list item, with an optional `[ ]` / `[x]` marker, so
// the writer has one too: `checked` is null for a plain item, false or true for
// a checklist item. Checklists and outlines then mix in one list and nest to any
// depth, and Tab / Shift-Tab work the same on both.

import { InputRule } from '@tiptap/core'
import { ListItem } from '@tiptap/extension-list'
import type { Node as PMNode } from '@tiptap/pm/model'
import { N } from '../../../markdown/types'

declare module '@tiptap/core' {
  interface Commands<ReturnType> {
    checkableListItem: {
      /** Turn the list items in the selection into checklist items, or back. */
      toggleCheckbox: () => ReturnType
      /** Check or uncheck the checklist item around the selection. */
      toggleChecked: () => ReturnType
    }
  }
}

function itemDepth($from: import('@tiptap/pm/model').ResolvedPos): number {
  for (let d = $from.depth; d > 0; d--) if ($from.node(d).type.name === N.listItem) return d
  return -1
}

export const CheckableListItem = ListItem.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      checked: {
        default: null,
        keepOnSplit: true,
        parseHTML: (el) => {
          const v = el.getAttribute('data-checked')
          return v === null ? null : v === 'true'
        },
        renderHTML: (attrs) => (attrs.checked === null || attrs.checked === undefined ? {} : { 'data-checked': String(attrs.checked) }),
      },
    }
  },

  addNodeView() {
    return ({ node, editor, getPos }) => {
      let current: PMNode = node
      const dom = document.createElement('li')
      const body = document.createElement('div')
      body.className = 'li-body'
      let box: HTMLInputElement | null = null
      let label: HTMLElement | null = null

      const render = (n: PMNode) => {
        const checked = n.attrs.checked as boolean | null
        if (checked === null || checked === undefined) {
          dom.removeAttribute('data-checked')
          label?.remove()
          label = null
          box = null
        } else {
          dom.setAttribute('data-checked', String(checked))
          if (!label) {
            label = document.createElement('label')
            label.className = 'li-check'
            label.contentEditable = 'false'
            box = document.createElement('input')
            box.type = 'checkbox'
            box.addEventListener('mousedown', (e) => e.preventDefault())
            box.addEventListener('change', () => {
              if (!editor.isEditable) {
                if (box) box.checked = !!current.attrs.checked
                return
              }
              const pos = typeof getPos === 'function' ? getPos() : undefined
              if (typeof pos !== 'number') return
              editor
                .chain()
                .command(({ tr }) => {
                  const at = tr.doc.nodeAt(pos)
                  if (!at) return false
                  tr.setNodeMarkup(pos, undefined, { ...at.attrs, checked: !!box?.checked })
                  return true
                })
                .run()
            })
            label.append(box)
            dom.insertBefore(label, body)
          }
          if (box) box.checked = checked
        }
        const id = n.attrs.blockId as string | null
        if (id) dom.setAttribute('data-block-id', id)
        else dom.removeAttribute('data-block-id')
      }

      dom.append(body)
      render(node)

      return {
        dom,
        contentDOM: body,
        update(updated) {
          if (updated.type !== current.type) return false
          current = updated
          render(updated)
          return true
        },
        stopEvent(event) {
          return !!label && label.contains(event.target as globalThis.Node)
        },
        ignoreMutation(mutation) {
          if (mutation.type === 'selection') return false
          const t = mutation.target as globalThis.Node
          return t === dom || (!!label && label.contains(t))
        },
      }
    }
  },

  addCommands() {
    return {
      toggleCheckbox:
        () =>
        ({ state, tr, dispatch }) => {
          const { from, to } = state.selection
          const items: { pos: number; node: PMNode }[] = []
          state.doc.nodesBetween(from, to, (node, pos) => {
            if (node.type.name === this.name) items.push({ pos, node })
          })
          // Only the innermost items the selection touches.
          const inner = items.filter((a) => !items.some((b) => b !== a && b.pos > a.pos && b.pos < a.pos + a.node.nodeSize))
          if (!inner.length) return false
          const makeChecklist = inner.some((i) => i.node.attrs.checked === null || i.node.attrs.checked === undefined)
          if (dispatch) {
            for (const { pos, node } of inner) {
              tr.setNodeMarkup(pos, undefined, { ...node.attrs, checked: makeChecklist ? (node.attrs.checked ?? false) : null })
            }
          }
          return true
        },
      toggleChecked:
        () =>
        ({ state, tr, dispatch }) => {
          const d = itemDepth(state.selection.$from)
          if (d < 0) return false
          const node = state.selection.$from.node(d)
          if (node.attrs.checked === null || node.attrs.checked === undefined) return false
          if (dispatch) tr.setNodeMarkup(state.selection.$from.before(d), undefined, { ...node.attrs, checked: !node.attrs.checked })
          return true
        },
    }
  },

  addKeyboardShortcuts() {
    return {
      ...this.parent?.(),
      // A new item after a checklist item is an unchecked checklist item.
      Enter: () => {
        const d = itemDepth(this.editor.state.selection.$from)
        const checked = d < 0 ? null : this.editor.state.selection.$from.node(d).attrs.checked
        return this.editor.commands.splitListItem(this.name, checked === null || checked === undefined ? {} : { checked: false })
      },
      'Mod-Enter': () => this.editor.commands.toggleChecked(),
    }
  },

  addInputRules() {
    return [
      // `[ ] ` or `[x] ` at the start of a list item makes it a checklist item.
      new InputRule({
        find: /^\[( |x|X)?\]\s$/,
        handler: ({ state, range, chain, match }) => {
          const { $from } = state.selection
          const d = itemDepth($from)
          if (d < 0 || $from.depth !== d + 1 || $from.index(d) !== 0) return null
          const checked = (match[1] ?? ' ').toLowerCase() === 'x'
          const pos = $from.before(d)
          chain()
            .deleteRange(range)
            .command(({ tr }) => {
              const at = tr.doc.nodeAt(pos)
              if (!at) return false
              tr.setNodeMarkup(pos, undefined, { ...at.attrs, checked })
              return true
            })
            .run()
        },
      }),
    ]
  },
})
