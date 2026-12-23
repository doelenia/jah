// Typing `[[` searches Jah (through `api.search`) and inserts a link by id:
// `[title](jah:<id>)`.

import { Extension, type Editor, type Range } from '@tiptap/core'
import { PluginKey } from '@tiptap/pm/state'
import Suggestion, { type SuggestionKeyDownProps, type SuggestionProps } from '@tiptap/suggestion'
import type { SearchHit } from '../../types'

export interface JahLinkSearchOptions {
  search: (q: string) => Promise<SearchHit[]>
}

export const jahLinkSearchKey = new PluginKey('jahLinkSearch')

/** Replace `range` (the `[[query`) with a link to `hit`. */
export function insertJahLink(editor: Editor, range: Range, hit: Pick<SearchHit, 'id' | 'title'>): boolean {
  return editor
    .chain()
    .focus()
    .insertContentAt(range, [
      { type: 'text', text: hit.title || hit.id, marks: [{ type: 'link', attrs: { href: `jah:${hit.id}` } }] },
      { type: 'text', text: ' ' },
    ])
    .run()
}

function shortType(type: string): string {
  return type.replace(/^type\./, '')
}

function popup() {
  let el: HTMLElement | null = null
  let unmount: (() => void) | null = null
  let items: SearchHit[] = []
  let active = 0
  let current: SuggestionProps<SearchHit, SearchHit> | null = null

  const draw = () => {
    if (!el || !current) return
    el.replaceChildren()
    if (current.loading && !items.length) {
      const row = document.createElement('div')
      row.className = 'link-search-empty'
      row.textContent = 'searching…'
      el.append(row)
      return
    }
    if (!items.length) {
      const row = document.createElement('div')
      row.className = 'link-search-empty'
      row.textContent = current.query ? `nothing for “${current.query}”` : 'type to search Jah'
      el.append(row)
      return
    }
    items.forEach((hit, i) => {
      const row = document.createElement('button')
      row.type = 'button'
      row.className = 'link-search-item' + (i === active ? ' is-active' : '')
      const title = document.createElement('span')
      title.className = 'link-search-title'
      title.textContent = hit.title || hit.id
      const meta = document.createElement('span')
      meta.className = 'link-search-meta'
      meta.textContent = `${shortType(hit.type)} · ${hit.id}`
      row.append(title, meta)
      row.addEventListener('mousedown', (e) => e.preventDefault())
      row.addEventListener('click', () => current?.command(hit))
      el!.append(row)
    })
  }

  return {
    onStart(props: SuggestionProps<SearchHit, SearchHit>) {
      current = props
      items = props.items
      active = 0
      el = document.createElement('div')
      el.className = 'link-search jah-chrome'
      el.setAttribute('role', 'listbox')
      draw()
      unmount = props.mount(el)
    },
    onUpdate(props: SuggestionProps<SearchHit, SearchHit>) {
      current = props
      items = props.items
      if (active >= items.length) active = 0
      draw()
    },
    onKeyDown({ event }: SuggestionKeyDownProps) {
      if (event.key === 'ArrowDown') {
        if (items.length) active = (active + 1) % items.length
        draw()
        return true
      }
      if (event.key === 'ArrowUp') {
        if (items.length) active = (active - 1 + items.length) % items.length
        draw()
        return true
      }
      if (event.key === 'Enter' || event.key === 'Tab') {
        const hit = items[active]
        if (hit && current) {
          current.command(hit)
          return true
        }
        return false
      }
      return false
    },
    onExit() {
      unmount?.()
      unmount = null
      el = null
      current = null
      items = []
    },
  }
}

export const JahLinkSearch = Extension.create<JahLinkSearchOptions>({
  name: 'jahLinkSearch',

  addOptions() {
    return { search: async () => [] }
  },

  addProseMirrorPlugins() {
    const search = this.options.search
    return [
      Suggestion<SearchHit, SearchHit>({
        pluginKey: jahLinkSearchKey,
        editor: this.editor,
        char: '[[',
        allowSpaces: true,
        allowedPrefixes: null,
        decorationClass: 'link-search-query',
        items: async ({ query }) => {
          try {
            return await search(query)
          } catch {
            return []
          }
        },
        command: ({ editor, range, props }) => {
          insertJahLink(editor, range, props)
        },
        render: popup,
      }),
    ]
  },
})
