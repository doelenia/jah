// Images, inline as in markdown (`![alt](files/2026-12/9f2c1a.png)`). The node
// keeps the path the page writes; `resolveSrc` turns it into a URL to show
// (the renderer passes `api.fileUrl` for paths relative to the page).

import Image from '@tiptap/extension-image'

export interface PageImageOptions {
  resolveSrc: (src: string) => string
}

export const PageImage = Image.extend<PageImageOptions & Record<string, unknown>>({
  addOptions() {
    return {
      ...this.parent?.(),
      inline: true,
      allowBase64: false,
      resolveSrc: (src: string) => src,
    }
  },

  addNodeView() {
    const resolve = this.options.resolveSrc as (src: string) => string
    return ({ node }) => {
      let current = node
      const img = document.createElement('img')
      img.className = 'page-image'
      img.draggable = false
      const set = () => {
        const src = String(current.attrs.src ?? '')
        img.src = src ? resolve(src) : ''
        img.alt = String(current.attrs.alt ?? '')
        if (current.attrs.title) img.title = String(current.attrs.title)
        else img.removeAttribute('title')
        img.setAttribute('data-src', src)
      }
      set()
      return {
        dom: img,
        update(updated) {
          if (updated.type !== current.type) return false
          current = updated
          set()
          return true
        },
      }
    }
  },
})
