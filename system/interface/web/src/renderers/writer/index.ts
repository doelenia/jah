// The writer: a page in blocks. It opens a page file (`view.content`, the whole
// file), lets the principal write with blocks and dragging, and gives back the
// whole file in the page format through `onChange`, only when something changed.
//
// Links: a click with ⌘ (Ctrl elsewhere) opens a link. A `jah:` link is not
// followed here: the writer dispatches a bubbling `jah:open` event on its root
// with `{href, id, block}` for the shell to handle.

import { Editor } from '@tiptap/core'
import { offset } from '@floating-ui/dom'
import DragHandle from '@tiptap/extension-drag-handle'
import { Placeholder } from '@tiptap/extensions'
import { parsePage } from '../../markdown/parse'
import { serializePage } from '../../markdown/serialize'
import { N, type PageDoc, type ParsedPage } from '../../markdown/types'
import { sayJah } from '../reader/links'
import type { InstanceView, MountedRenderer, Renderer, RendererProps } from '../types'
import { composing } from '../../util/keys'
import { createBlockHandle } from './block-menu'
import { ImageInput } from './extensions/image-input'
import { JahLinkSearch } from './extensions/jah-link-search'
import { WriterKeys } from './extensions/writer-keys'
import { pageExtensions } from './schema'
import { turnIntoPage } from './turn-into-page'
import './writer.css'

export type WriterOptions = {
  /** Show the drag handle (default true). */
  dragHandle?: boolean
  /** Editable (default true). */
  editable?: boolean
}

export type WriterHandle = MountedRenderer & {
  editor: Editor
  /** The markdown the writer last gave (or was given). */
  markdown(): string
}

/** Detail of the `jah:open` event. */
export type JahOpenDetail = { href: string; id: string; block: string | null }

const ABSOLUTE = /^(?:[a-z][a-z0-9+.-]*:|\/\/|\/)/i

function pageIdOf(view: InstanceView, page: ParsedPage): string {
  return view.id ?? (typeof page.frontmatter.id === 'string' ? page.frontmatter.id : view.address)
}

function isNowPage(id: string): boolean {
  return /^page\.now-\d{4}-\d{2}-\d{2}$/.test(id)
}

export function mountWriter(el: HTMLElement, props: RendererProps, options: WriterOptions = {}): WriterHandle {
  const { api, onChange, view } = props
  let page = parsePage(view.content ?? '')
  let pageId = pageIdOf(view, page)
  let last = view.content ?? serializePage(page.frontmatter, page.doc)

  const root = document.createElement('div')
  root.className = 'jah-writer'
  root.dataset.renderer = 'writer'
  const title = document.createElement('h1')
  title.className = 'writer-title'
  title.dataset.placeholder = 'Untitled'
  const surface = document.createElement('div')
  surface.className = 'writer-surface'
  root.append(title, surface)
  el.append(root)

  let editor: Editor | null = null
  const create = api.createPage?.bind(api)
  const toPage =
    create &&
    ((ed: Editor, pos: number) => {
      turnIntoPage(ed, pos, page.frontmatter.in, create).catch((e: unknown) => {
        sayJah(root, `The page was not made, and the block is as it was: ${e instanceof Error ? e.message : String(e)}`)
      })
    })
  const handle = options.dragHandle === false ? null : createBlockHandle(() => editor, toPage)

  const emit = () => {
    if (!editor) return
    const markdown = serializePage(page.frontmatter, editor.getJSON() as PageDoc)
    if (markdown === last) return
    last = markdown
    onChange(markdown)
  }

  const drawTitle = () => {
    const now = isNowPage(pageId)
    title.textContent = String(page.frontmatter.title ?? (now ? pageId.slice('page.now-'.length) : ''))
    const editable = options.editable !== false && !now
    title.contentEditable = editable ? 'plaintext-only' : 'false'
    if (editable && title.contentEditable !== 'plaintext-only') title.contentEditable = 'true'
    title.classList.toggle('is-fixed', !editable)
  }
  drawTitle()
  title.addEventListener('input', () => {
    page.frontmatter.title = (title.textContent ?? '').replace(/\s+/g, ' ').trim()
    emit()
  })
  title.addEventListener('keydown', (e) => {
    if (composing(e)) return
    if (e.key === 'Enter' || (e.key === 'ArrowDown' && !e.shiftKey)) {
      e.preventDefault()
      editor?.commands.focus('start')
      editor?.view.focus() // at once: the command waits a frame, and what is typed meanwhile would go into the title
    }
  })
  title.addEventListener('paste', (e) => {
    e.preventDefault()
    const text = (e.clipboardData?.getData('text/plain') ?? '').replace(/\s+/g, ' ')
    document.execCommand('insertText', false, text)
  })

  const openLink = (href: string) => {
    if (href.startsWith('jah:')) {
      const rest = href.slice(4)
      const hash = rest.indexOf('#^')
      const detail: JahOpenDetail = { href, id: hash < 0 ? rest : rest.slice(0, hash), block: hash < 0 ? null : rest.slice(hash + 2) }
      root.dispatchEvent(new CustomEvent<JahOpenDetail>('jah:open', { bubbles: true, detail }))
    } else if (/^(?:https?|mailto):/i.test(href)) {
      window.open(href, '_blank', 'noopener,noreferrer')
    }
  }

  editor = new Editor({
    element: surface,
    editable: options.editable !== false,
    extensions: [
      ...pageExtensions({ resolveImageSrc: (src) => (ABSOLUTE.test(src) ? src : api.fileUrl(pageId, src)) }),
      Placeholder.configure({
        placeholder: ({ node, editor: e }) => {
          if (node.type.name === N.heading) return 'Heading'
          return e.isEmpty ? 'Write. Type [[ to link to anything in Jah.' : ''
        },
      }),
      JahLinkSearch.configure({ search: (q) => api.search(q) }),
      ImageInput.configure({
        upload: (file) => api.upload(file, pageId),
        onError: (error) => console.error('writer: upload failed', error),
      }),
      WriterKeys,
      ...(handle
        ? [
            DragHandle.configure({
              render: () => handle.element,
              // The handle sits clear of bullets and checkboxes.
              // Nested blocks (list items, blocks in a callout) get their own handle. Only the
              // left edge of a block prefers its parent: the default also counts the top 12px,
              // which at this line height is almost half of every line.
              nested: { edgeDetection: { edges: ['left'], threshold: 10 } },
              computePositionConfig: { placement: 'left-start', strategy: 'absolute', middleware: [offset({ mainAxis: 22, crossAxis: 2 })] },
              onNodeChange: handle.onNodeChange,
            }),
          ]
        : []),
    ],
    content: page.doc,
    editorProps: {
      attributes: { class: 'writer-content', spellcheck: 'true' },
      handleClick(v, pos, event) {
        const opening = event.metaKey || event.ctrlKey || !v.editable
        if (!opening) return false
        const $pos = v.state.doc.resolve(pos)
        const marks = [...$pos.marks(), ...($pos.nodeAfter?.marks ?? [])]
        const link = marks.find((m) => m.type.name === 'link')
        if (!link) return false
        event.preventDefault()
        openLink(String(link.attrs.href ?? ''))
        return true
      },
    },
    onUpdate: emit,
  })

  return {
    editor,
    markdown: () => last,
    update(next) {
      if (next.content === undefined || next.content === last) {
        pageId = pageIdOf(next, page)
        return
      }
      page = parsePage(next.content)
      pageId = pageIdOf(next, page)
      last = next.content
      drawTitle()
      if (!editor) return
      const { from, to } = editor.state.selection
      editor.commands.setContent(page.doc, { emitUpdate: false })
      const size = editor.state.doc.content.size
      try {
        editor.commands.setTextSelection({ from: Math.min(from, size), to: Math.min(to, size) })
      } catch {
        // The old selection does not fit the new page; leave the default.
      }
    },
    destroy() {
      handle?.destroy()
      editor?.destroy()
      editor = null
      root.remove()
    },
  }
}

export const writer: Renderer = {
  name: 'writer',
  mount: (el, props) => mountWriter(el, props),
}
