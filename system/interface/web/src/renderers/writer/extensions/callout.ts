// The callout: a tinted box with an icon that holds any blocks (paragraphs,
// headings, lists, checklists, even another callout). In the file it is
// `> [!callout] 💡` followed by its blocks, each line prefixed with `> `.
//
// It is a real container node (`content: 'block+'`), not blocks indented under
// a line, so the box is drawn around its children and dragging it moves them.

import { InputRule, Node, mergeAttributes } from '@tiptap/core'
import type { Node as PMNode } from '@tiptap/pm/model'
import { DEFAULT_CALLOUT_ICON, N } from '../../../markdown/types'

export interface CalloutOptions {
  /** Icons offered when the icon is clicked. */
  icons: string[]
  HTMLAttributes: Record<string, unknown>
}

declare module '@tiptap/core' {
  interface Commands<ReturnType> {
    callout: {
      /** Wrap the selected blocks in a callout. */
      setCallout: (attrs?: { icon?: string }) => ReturnType
      /** Lift the selected blocks out of their callout. */
      unsetCallout: () => ReturnType
      toggleCallout: (attrs?: { icon?: string }) => ReturnType
      /** Change the icon of the callout at `pos` (or around the selection). */
      setCalloutIcon: (icon: string, pos?: number) => ReturnType
    }
  }
}

/** Depth of the nearest callout that is the direct parent of the selection's block, or -1. */
function directCalloutDepth(state: { selection: { $from: import('@tiptap/pm/model').ResolvedPos } }): number {
  const { $from } = state.selection
  const d = $from.depth - 1
  if (d >= 1 && $from.node(d).type.name === N.callout) return d
  return -1
}

export const Callout = Node.create<CalloutOptions>({
  name: N.callout,
  group: 'block',
  content: 'block+',
  defining: true,
  draggable: false,

  addOptions() {
    return {
      icons: ['💡', '📌', '⚠️', '✅', '❓', '🔥', '📝', '💬', '🧭', '⭐'],
      HTMLAttributes: {},
    }
  },

  addAttributes() {
    return {
      icon: {
        default: DEFAULT_CALLOUT_ICON,
        parseHTML: (el) => el.getAttribute('data-icon') ?? DEFAULT_CALLOUT_ICON,
        renderHTML: (attrs) => ({ 'data-icon': attrs.icon }),
      },
    }
  },

  parseHTML() {
    return [{ tag: 'div[data-callout]', contentElement: '.callout-body' }]
  },

  renderHTML({ node, HTMLAttributes }) {
    return [
      'div',
      mergeAttributes(this.options.HTMLAttributes, HTMLAttributes, { 'data-callout': '', class: 'callout' }),
      ['span', { class: 'callout-icon', contenteditable: 'false' }, String(node.attrs.icon ?? '')],
      ['div', { class: 'callout-body' }, 0],
    ]
  },

  addNodeView() {
    const icons = this.options.icons
    return ({ node, editor, getPos }) => {
      let current: PMNode = node
      const dom = document.createElement('div')
      dom.className = 'callout'
      dom.setAttribute('data-callout', '')
      const icon = document.createElement('button')
      icon.type = 'button'
      icon.className = 'callout-icon'
      icon.contentEditable = 'false'
      icon.title = 'Change icon'
      icon.textContent = String(node.attrs.icon ?? '')
      const body = document.createElement('div')
      body.className = 'callout-body'
      dom.append(icon, body)

      let picker: HTMLElement | null = null
      const closePicker = () => {
        picker?.remove()
        picker = null
        document.removeEventListener('mousedown', onOutside, true)
      }
      const onOutside = (e: MouseEvent) => {
        if (picker && !picker.contains(e.target as globalThis.Node) && e.target !== icon) closePicker()
      }
      const choose = (value: string) => {
        const pos = typeof getPos === 'function' ? getPos() : undefined
        if (typeof pos === 'number') editor.chain().focus().setCalloutIcon(value, pos).run()
        closePicker()
      }
      icon.addEventListener('mousedown', (e) => e.preventDefault())
      icon.addEventListener('click', () => {
        if (picker) return closePicker()
        if (!editor.isEditable) return
        picker = document.createElement('div')
        picker.className = 'callout-picker jah-chrome'
        for (const value of icons) {
          const b = document.createElement('button')
          b.type = 'button'
          b.textContent = value
          b.addEventListener('mousedown', (e) => e.preventDefault())
          b.addEventListener('click', () => choose(value))
          picker.append(b)
        }
        const input = document.createElement('input')
        input.placeholder = 'other'
        input.size = 4
        input.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' && input.value.trim()) {
            e.preventDefault()
            choose(input.value.trim())
          } else if (e.key === 'Escape') closePicker()
        })
        picker.append(input)
        dom.append(picker)
        document.addEventListener('mousedown', onOutside, true)
      })

      return {
        dom,
        contentDOM: body,
        update(updated) {
          if (updated.type !== current.type) return false
          current = updated
          icon.textContent = String(updated.attrs.icon ?? '')
          return true
        },
        stopEvent(event) {
          const t = event.target as globalThis.Node | null
          return !!t && (icon.contains(t) || (picker?.contains(t) ?? false))
        },
        ignoreMutation(mutation) {
          const t = mutation.target as globalThis.Node
          if (mutation.type === 'selection') return false
          return icon.contains(t) || (picker?.contains(t) ?? false) || t === dom
        },
        destroy() {
          closePicker()
        },
      }
    }
  },

  addCommands() {
    return {
      setCallout:
        (attrs) =>
        ({ commands }) =>
          commands.wrapIn(this.name, attrs),
      unsetCallout:
        () =>
        ({ commands }) =>
          commands.lift(this.name),
      toggleCallout:
        (attrs) =>
        ({ commands, editor }) =>
          editor.isActive(this.name) ? commands.lift(this.name) : commands.wrapIn(this.name, attrs),
      setCalloutIcon:
        (icon, pos) =>
        ({ tr, state, dispatch }) => {
          let at = pos
          if (at === undefined) {
            const { $from } = state.selection
            for (let d = $from.depth; d > 0; d--) {
              if ($from.node(d).type.name === this.name) {
                at = $from.before(d)
                break
              }
            }
          }
          if (at === undefined) return false
          const target = state.doc.nodeAt(at)
          if (!target || target.type.name !== this.name) return false
          if (dispatch) tr.setNodeMarkup(at, undefined, { ...target.attrs, icon })
          return true
        },
    }
  },

  addKeyboardShortcuts() {
    return {
      // An empty last line in a callout leaves the callout.
      Enter: ({ editor }) => {
        const { state } = editor
        const { $from, empty } = state.selection
        if (!empty || $from.parent.type.name !== N.paragraph || $from.parent.content.size !== 0) return false
        const d = directCalloutDepth(state)
        if (d < 0 || $from.index(d) !== $from.node(d).childCount - 1) return false
        return editor.commands.lift(this.name)
      },
      // Backspace at the start of a callout's first block lifts that block out.
      Backspace: ({ editor }) => {
        const { state } = editor
        const { $from, empty } = state.selection
        if (!empty || $from.parentOffset !== 0 || !$from.parent.isTextblock) return false
        const d = directCalloutDepth(state)
        if (d < 0 || $from.index(d) !== 0) return false
        return editor.commands.lift(this.name)
      },
      // Shift-Tab on a block directly inside a callout lifts it out.
      'Shift-Tab': ({ editor }) => {
        if (directCalloutDepth(editor.state) < 0) return false
        return editor.commands.lift(this.name)
      },
    }
  },

  addInputRules() {
    // Typing the file's own marker, `[!callout] `, at the start of a block makes a callout.
    return [
      new InputRule({
        find: /^\[!callout\]\s$/,
        handler: ({ state, range, chain }) => {
          if (state.selection.$from.parent.type.name !== N.paragraph) return null
          chain().deleteRange(range).wrapIn(this.name, { icon: DEFAULT_CALLOUT_ICON }).run()
        },
      }),
    ]
  },
})
