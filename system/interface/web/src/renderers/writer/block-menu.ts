// The drag handle beside each block (list items and blocks inside callouts too),
// and the small menu it opens on click: turn the block into another kind or into
// a page of its own, or delete it. Dragging the handle moves the block.

import type { Editor } from '@tiptap/core'
import type { Node as PMNode } from '@tiptap/pm/model'
import { NodeSelection, TextSelection } from '@tiptap/pm/state'
import { N } from '../../markdown/types'

export type BlockKind = 'paragraph' | 'h1' | 'h2' | 'h3' | 'bullet' | 'ordered' | 'check' | 'callout' | 'delete'

const ITEMS: { kind: BlockKind | 'page'; label: string }[] = [
  { kind: 'paragraph', label: 'text' },
  { kind: 'h1', label: 'heading 1' },
  { kind: 'h2', label: 'heading 2' },
  { kind: 'h3', label: 'heading 3' },
  { kind: 'bullet', label: 'bullet list' },
  { kind: 'ordered', label: 'numbered list' },
  { kind: 'check', label: 'checklist' },
  { kind: 'callout', label: 'callout' },
  { kind: 'page', label: 'page' },
  { kind: 'delete', label: 'delete' },
]

function selectStart(editor: Editor, pos: number) {
  const { doc } = editor.state
  const $pos = doc.resolve(Math.min(pos + 1, doc.content.size))
  editor.view.dispatch(editor.state.tr.setSelection(TextSelection.near($pos)))
}

function inList(editor: Editor): boolean {
  return editor.isActive(N.bulletList) || editor.isActive(N.orderedList)
}

function leaveLists(editor: Editor) {
  for (let i = 0; i < 12 && inList(editor); i++) {
    if (!editor.commands.liftListItem(N.listItem)) break
  }
}

/** Turn the block at `pos` into another kind. */
export function turnInto(editor: Editor, pos: number, kind: BlockKind): boolean {
  const node = editor.state.doc.nodeAt(pos)
  if (!node) return false
  if (kind === 'delete') {
    return editor.chain().focus().deleteRange({ from: pos, to: pos + node.nodeSize }).run()
  }
  if (kind === 'callout') {
    if (node.type.name === N.callout) {
      selectStart(editor, pos)
      return editor.chain().focus().unsetCallout().run()
    }
    editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, pos)))
    return editor.chain().focus().setCallout().run()
  }
  selectStart(editor, pos)
  const chain = () => editor.chain().focus()
  switch (kind) {
    case 'paragraph':
      leaveLists(editor)
      return chain().setParagraph().run()
    case 'h1':
    case 'h2':
    case 'h3':
      leaveLists(editor)
      return chain()
        .setHeading({ level: Number(kind[1]) as 1 | 2 | 3 })
        .run()
    case 'bullet':
      if (editor.isActive(N.listItem, { checked: true }) || editor.isActive(N.listItem, { checked: false })) {
        editor.commands.toggleCheckbox()
        if (editor.isActive(N.bulletList)) return true
      }
      if (editor.isActive(N.bulletList)) return true
      return chain().toggleBulletList().run()
    case 'ordered':
      if (editor.isActive(N.orderedList)) return true
      return chain().toggleOrderedList().run()
    case 'check':
      if (!inList(editor)) chain().setParagraph().toggleBulletList().run()
      if (editor.isActive(N.listItem, { checked: true }) || editor.isActive(N.listItem, { checked: false })) return true
      return editor.commands.toggleCheckbox()
  }
  return false
}

export type BlockHandle = {
  element: HTMLElement
  /** Tiptap's DragHandle passes the hovered block and (at runtime, untyped) its position. */
  onNodeChange: (data: { node: PMNode | null; pos?: number }) => void
  destroy: () => void
}

/**
 * The handle element for Tiptap's DragHandle, with its menu. `getEditor` is read lazily.
 * `onPage` turns the block at a position into a page; without it the menu does not offer that.
 */
export function createBlockHandle(getEditor: () => Editor | null, onPage?: (editor: Editor, pos: number) => void): BlockHandle {
  const element = document.createElement('button')
  element.type = 'button'
  element.className = 'drag-handle jah-chrome'
  element.title = 'Drag to move · click for options'
  element.textContent = '⋮⋮'
  element.setAttribute('aria-label', 'Block options')
  // Hidden until the pointer is over a block: before that it has no place, and would sit on the first line.
  element.style.visibility = 'hidden'

  let target: { node: PMNode; pos: number } | null = null
  let menu: HTMLElement | null = null

  const close = (unlock = true) => {
    const wasOpen = !!menu
    menu?.remove()
    menu = null
    document.removeEventListener('mousedown', onOutside, true)
    document.removeEventListener('keydown', onKey, true)
    const editor = getEditor()
    if (unlock && wasOpen && editor && !editor.isDestroyed) editor.commands.unlockDragHandle()
  }
  const onOutside = (e: MouseEvent) => {
    if (menu && !menu.contains(e.target as Node) && e.target !== element) close()
  }
  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault()
      close()
    }
  }

  element.addEventListener('mousedown', (e) => {
    // Keep the editor's selection; a drag still starts from here.
    if (e.button === 0) e.stopPropagation()
  })
  element.addEventListener('click', (e) => {
    e.preventDefault()
    const editor = getEditor()
    if (!editor || !target) return
    if (menu) return close()
    editor.commands.lockDragHandle()
    const at = target
    menu = document.createElement('div')
    menu.className = 'block-menu jah-chrome'
    menu.setAttribute('role', 'menu')
    for (const item of ITEMS) {
      const { kind } = item
      if (kind === 'page' && !onPage) continue
      const b = document.createElement('button')
      b.type = 'button'
      b.className = 'block-menu-item' + (item.kind === 'delete' ? ' is-danger' : '')
      b.textContent = item.label
      b.addEventListener('mousedown', (ev) => ev.preventDefault())
      b.addEventListener('click', () => {
        close()
        if (kind === 'page') onPage?.(editor, at.pos)
        else turnInto(editor, at.pos, kind)
      })
      menu.append(b)
    }
    const host = element.offsetParent instanceof HTMLElement ? element.offsetParent : document.body
    const r = element.getBoundingClientRect()
    const hr = host.getBoundingClientRect()
    menu.style.left = `${r.left - hr.left}px`
    menu.style.top = `${r.bottom - hr.top + 4}px`
    host.append(menu)
    document.addEventListener('mousedown', onOutside, true)
    document.addEventListener('keydown', onKey, true)
  })

  return {
    element,
    onNodeChange: ({ node, pos }) => {
      target = node && typeof pos === 'number' && pos >= 0 ? { node, pos } : null
    },
    destroy: () => {
      close(false)
      element.remove()
    },
  }
}
