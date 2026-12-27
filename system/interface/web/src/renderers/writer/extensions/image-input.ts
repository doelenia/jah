// Pasting or dropping an image stores it through `api.upload` (in the page's
// `files/YYYY-MM/`) and puts `![alt](files/…)` in its own paragraph.

import { Extension, type Editor } from '@tiptap/core'
import { Plugin, PluginKey } from '@tiptap/pm/state'
import { N } from '../../../markdown/types'

export interface ImageInputOptions {
  /** Store the file; give the path relative to the page. */
  upload: ((file: File) => Promise<string>) | null
  /** Told when an upload fails. */
  onError?: (error: unknown, file: File) => void
}

function imageFiles(data: DataTransfer | null): File[] {
  if (!data) return []
  return Array.from(data.files ?? []).filter((f) => f.type.startsWith('image/'))
}

function altFor(file: File): string {
  const stem = (file.name || '').replace(/\.[^.]+$/, '').trim()
  return stem && stem.toLowerCase() !== 'image' ? stem : ''
}

/**
 * Upload each file and insert it near `at` (default: the selection): into an
 * empty paragraph there, or as a new paragraph after the block there.
 */
export async function insertImageFiles(
  editor: Editor,
  files: File[],
  upload: (file: File) => Promise<string>,
  at?: number,
  onError?: (error: unknown, file: File) => void,
): Promise<string[]> {
  const paths: string[] = []
  let pos = at ?? editor.state.selection.from
  for (const file of files) {
    let src: string
    try {
      src = await upload(file)
    } catch (error) {
      onError?.(error, file)
      continue
    }
    if (editor.isDestroyed) break
    paths.push(src)
    const image = { type: N.image, attrs: { src, alt: altFor(file), title: null } }
    const { doc } = editor.state
    const $pos = doc.resolve(Math.max(0, Math.min(pos, doc.content.size)))
    const parent = $pos.parent
    if (parent.type.name === N.paragraph && parent.content.size === 0) {
      editor.chain().insertContentAt($pos.pos, image).run()
      pos = $pos.after()
    } else {
      const depth = parent.isTextblock ? $pos.depth : $pos.depth + 1
      const after = depth > 0 ? $pos.after(depth) : doc.content.size
      editor.chain().insertContentAt(after, { type: N.paragraph, content: [image] }).run()
      pos = Math.min(editor.state.doc.content.size, after + 3)
    }
  }
  return paths
}

export const ImageInput = Extension.create<ImageInputOptions>({
  name: 'imageInput',

  addOptions() {
    return { upload: null, onError: undefined }
  },

  addProseMirrorPlugins() {
    const editor = this.editor
    const { upload, onError } = this.options
    return [
      new Plugin({
        key: new PluginKey('imageInput'),
        props: {
          handlePaste(view, event) {
            const files = imageFiles(event.clipboardData)
            if (!files.length || !upload) return false
            event.preventDefault()
            void insertImageFiles(editor, files, upload, view.state.selection.from, onError)
            return true
          },
          handleDrop(view, event, _slice, moved) {
            if (moved || !upload) return false
            const files = imageFiles(event.dataTransfer)
            if (!files.length) return false
            event.preventDefault()
            const at = view.posAtCoords({ left: event.clientX, top: event.clientY })?.pos ?? view.state.selection.from
            void insertImageFiles(editor, files, upload, at, onError)
            return true
          },
        },
      }),
    ]
  },
})
