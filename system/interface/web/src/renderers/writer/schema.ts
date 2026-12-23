// The writer's content model: exactly the blocks and marks of the page format
// (`types/page/README.md`), plus code blocks, rules and raw markdown so that no
// file loses anything by being opened.

import type { AnyExtension } from '@tiptap/core'
import Code from '@tiptap/extension-code'
import StarterKit from '@tiptap/starter-kit'
import { Callout } from './extensions/callout'
import { PageImage } from './extensions/image'
import { CheckableListItem } from './extensions/list-item'
import { MarkdownAttributes } from './extensions/markdown-attrs'
import { RawBlock } from './extensions/raw-block'

export interface SchemaOptions {
  /** Turns an image path from the page into a URL to show. */
  resolveImageSrc?: (src: string) => string
  /** Keep the editing helpers (undo, drop cursor, trailing paragraph). Off for headless use. */
  editing?: boolean
}

export function pageExtensions(options: SchemaOptions = {}): AnyExtension[] {
  const editing = options.editing ?? true
  return [
    StarterKit.configure({
      heading: { levels: [1, 2, 3, 4, 5, 6] },
      listItem: false,
      code: false,
      underline: false,
      link: {
        openOnClick: false,
        autolink: true,
        linkOnPaste: true,
        // jah: links are allowed as hrefs; they are not autolinked from typed text.
        isAllowedUri: (url, ctx) => /^jah:/i.test(url) || ctx.defaultValidate(url),
        HTMLAttributes: { rel: null, target: null, class: null },
      },
      undoRedo: editing ? {} : false,
      dropcursor: editing ? { color: '#9a9a9a', width: 2 } : false,
      gapcursor: editing ? undefined : false,
      trailingNode: editing ? {} : false,
    }),
    // Inline code may sit inside bold, italic or a link, as markdown allows.
    Code.extend({ excludes: '' }),
    CheckableListItem,
    Callout,
    RawBlock,
    PageImage.configure({ resolveSrc: options.resolveImageSrc ?? ((src: string) => src) }),
    MarkdownAttributes,
  ]
}
