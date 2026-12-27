// @vitest-environment happy-dom
// The writer through the real editor: every fixture opens and comes back
// unchanged without a call to onChange; edits give the right markdown.

import { afterEach, describe, expect, it, vi } from 'vitest'
import { parsePage } from '../../markdown/parse'
import { fixtures } from '../../markdown/fixtures'
import type { PageDoc } from '../../markdown/types'
import { serializePage } from '../../markdown/serialize'
import { createFakeApi } from '../fake-api'
import { renderers } from '../index'
import type { InstanceView } from '../types'
import { turnInto } from './block-menu'
import { insertImageFiles } from './extensions/image-input'
import { insertJahLink } from './extensions/jah-link-search'
import { mountWriter, type WriterHandle } from './index'

const mounted: WriterHandle[] = []
afterEach(() => {
  while (mounted.length) mounted.pop()!.destroy()
  document.body.replaceChildren()
})

function viewOf(text: string): InstanceView {
  const { frontmatter } = parsePage(text)
  const id = String(frontmatter.id ?? 'page.test')
  return {
    address: id,
    id,
    type: 'type.page',
    path: `items/pages/${id.slice(5)}.md`,
    fields: frontmatter,
    content: text,
    interface: { id: 'interface.writer', renderer: 'writer', alternatives: [] },
    actions: [],
  }
}

function open(text: string) {
  const el = document.createElement('div')
  document.body.append(el)
  const api = createFakeApi()
  const onChange = vi.fn<(markdown: string) => void>()
  const handle = mountWriter(el, { view: viewOf(text), api, onChange })
  mounted.push(handle)
  return { el, api, onChange, handle, editor: handle.editor }
}

it('keeps the drag handle out of sight until the pointer is over a block', () => {
  const { el } = open(fixtures['readme-sample'])
  expect(el.querySelector<HTMLElement>('.drag-handle')!.style.visibility).toBe('hidden')
})

/** Position just after the first occurrence of `needle` in the editor's text. */
function after(handle: WriterHandle, needle: string): number {
  let found = -1
  handle.editor.state.doc.descendants((node, pos) => {
    if (found >= 0) return false
    if (node.isText && node.text!.includes(needle)) found = pos + node.text!.indexOf(needle) + needle.length
    return true
  })
  if (found < 0) throw new Error(`not found: ${needle}`)
  return found
}

describe('every fixture through the editor', () => {
  for (const [name, text] of Object.entries(fixtures)) {
    it(`${name}: opens without a change, and the editor's doc writes the file back`, () => {
      const { onChange, editor, handle } = open(text)
      expect(onChange).not.toHaveBeenCalled()
      const { frontmatter } = parsePage(text)
      expect(serializePage(frontmatter, editor.getJSON() as PageDoc)).toBe(text)
      expect(handle.markdown()).toBe(text)
    })
  }
})

describe('markdown from elsewhere', () => {
  it('nested emphasis and bare URLs open in the editor and come back unchanged', () => {
    const text = '---\nid: page.t\n---\n\n*a declining *field* here* and **https://x.com/a**\nnext https://example.com/answer/\\<id>\n'
    const { onChange, editor } = open(text)
    expect(onChange).not.toHaveBeenCalled()
    expect(serializePage(parsePage(text).frontmatter, editor.getJSON() as PageDoc)).toBe(text)
  })
})

describe('editing', () => {
  const sample = fixtures['readme-sample']

  it('typing gives the new markdown, changing only that block', () => {
    const { editor, onChange, handle } = open(sample)
    editor.chain().setTextSelection(after(handle, 'invites everyone')).insertContent(' else').run()
    expect(onChange).toHaveBeenCalledTimes(1)
    expect(onChange.mock.calls[0][0]).toBe(sample.replace("invites everyone's own story", "invites everyone else's own story"))
  })

  it('checking a box', () => {
    const { editor, onChange, handle } = open(sample)
    editor.chain().setTextSelection(after(handle, 'ask about')).toggleChecked().run()
    expect(onChange.mock.lastCall![0]).toBe(sample.replace('- [ ] ask about the date', '- [x] ask about the date'))
  })

  it('clicking a checkbox checks it', () => {
    const { el, onChange } = open(sample)
    const box = el.querySelector<HTMLInputElement>('li[data-checked="false"] input[type="checkbox"]')!
    box.checked = true
    box.dispatchEvent(new Event('change'))
    expect(onChange.mock.lastCall![0]).toBe(sample.replace('- [ ] ask about the date', '- [x] ask about the date'))
  })

  it('Tab nests an item and Shift-Tab brings it back', () => {
    const { editor, onChange, handle } = open(sample)
    editor.commands.setTextSelection(after(handle, 'invites everyone'))
    editor.commands.keyboardShortcut('Tab')
    expect(onChange.mock.lastCall![0]).toContain('- Thesis\n  - a trajectory, not a description ^k3f9\n    - invites everyone\'s own story')
    editor.commands.keyboardShortcut('Shift-Tab')
    expect(onChange.mock.lastCall![0]).toBe(sample)
  })

  it('Tab on a paragraph after a list continues the outline', () => {
    const text = '---\nid: page.t\n---\n\n- one\n\ntwo\n'
    const { editor, onChange, handle } = open(text)
    editor.commands.setTextSelection(after(handle, 'two'))
    editor.commands.keyboardShortcut('Tab')
    expect(onChange.mock.lastCall![0]).toBe('---\nid: page.t\n---\n\n- one\n- two\n')
    editor.commands.keyboardShortcut('Tab')
    expect(onChange.mock.lastCall![0]).toBe('---\nid: page.t\n---\n\n- one\n  - two\n')
  })

  it('[[ inserts a link by id', async () => {
    const { editor, onChange, handle, api } = open(sample)
    const at = after(handle, 'Who the call is for')
    editor.chain().setTextSelection(at).insertContent(' [[ausna').run()
    const hits = await api.search('ausna')
    const hit = hits.find((h) => h.id === 'context.ausna')!
    insertJahLink(editor, { from: at + 1, to: at + 1 + '[[ausna'.length }, hit)
    expect(onChange.mock.lastCall![0]).toContain('# Who the call is for [Ausna context](jah:context.ausna)\n')
  })

  it('typing [[ opens the search, and Enter picks a result', async () => {
    const { editor, onChange, handle, api } = open(sample)
    const at = after(handle, 'Who the call is for')
    editor.commands.setTextSelection(at)
    // Type through the view, as keys would.
    for (const ch of ' [[issue 0') {
      const { from, to } = editor.state.selection
      const handled = editor.view.someProp('handleTextInput', (f) => f(editor.view, from, to, ch, () => editor.state.tr.insertText(ch, from, to)))
      if (!handled) editor.view.dispatch(editor.state.tr.insertText(ch, from, to))
    }
    await vi.waitFor(() => expect(document.querySelector('.link-search-item')).not.toBeNull())
    expect(api.searches.at(-1)).toBe('issue 0')
    editor.view.dom.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await vi.waitFor(() => expect(onChange.mock.lastCall![0]).toContain('# Who the call is for [Issue 0 — thoughts](jah:page.issue-0-thoughts)'))
  })

  it('a pasted image is uploaded and shown through fileUrl', async () => {
    const { editor, onChange, handle, api, el } = open(sample)
    editor.commands.setTextSelection(after(handle, 'earlier draft'))
    const file = new File([new Uint8Array([137, 80, 78, 71])], 'sketch.png', { type: 'image/png' })
    const paths = await insertImageFiles(editor, [file], (f) => api.upload(f, 'page.issue-0-thoughts'))
    expect(paths[0]).toMatch(/^files\/\d{4}-\d{2}\/[0-9a-f]{6}\.png$/)
    const md = onChange.mock.lastCall![0]
    expect(md).toContain(`[the earlier draft](https://example.com/draft).\n\n![sketch](${paths[0]})\n\n![whiteboard`)
    const img = el.querySelector<HTMLImageElement>(`img[data-src="${paths[0]}"]`)!
    expect(img.getAttribute('src')).toBe(api.fileUrl('page.issue-0-thoughts', paths[0]))
  })

  it('the paste handler takes image files', async () => {
    const { editor, onChange, api } = open(sample)
    const file = new File([new Uint8Array([1, 2, 3])], 'image.png', { type: 'image/png' })
    const event = new Event('paste', { bubbles: true, cancelable: true }) as ClipboardEvent
    Object.defineProperty(event, 'clipboardData', { value: { files: [file], getData: () => '', types: ['Files'], items: [] } })
    editor.view.dom.dispatchEvent(event)
    await vi.waitFor(() => expect(api.uploads.size).toBe(1))
    await vi.waitFor(() => expect(onChange.mock.lastCall?.[0]).toMatch(/!\[\]\(files\/\d{4}-\d{2}\/[0-9a-f]{6}\.png\)/))
  })

  it('moving a block (as a drag does) moves its markdown', () => {
    const { editor, onChange } = open(sample)
    const doc = editor.state.doc
    // Move the callout (second block) to after the list (third block).
    let pos = 0
    const starts: number[] = []
    doc.forEach((node, offset) => {
      starts.push(offset)
      pos = offset + node.nodeSize
    })
    const callout = doc.child(1)
    const tr = editor.state.tr
    const listEnd = starts[2] + doc.child(2).nodeSize
    tr.insert(listEnd, callout)
    tr.delete(starts[1], starts[1] + callout.nodeSize)
    editor.view.dispatch(tr)
    const md = onChange.mock.lastCall![0]
    const thesis = md.indexOf('- Thesis')
    const box = md.indexOf('> [!callout] 💡')
    expect(thesis).toBeGreaterThan(0)
    expect(box).toBeGreaterThan(thesis)
    expect(md).toContain('# Who the call is for\n\n- Thesis')
    expect(pos).toBeGreaterThan(0)
  })

  it('turns a block into a callout, a heading, a checklist', () => {
    const { editor, onChange } = open('---\nid: page.t\n---\n\nA line.\n\nAnother.\n')
    turnInto(editor, 0, 'callout')
    expect(onChange.mock.lastCall![0]).toBe('---\nid: page.t\n---\n\n> [!callout] 💡\n> A line.\n\nAnother.\n')
    const second = editor.state.doc.child(0).nodeSize
    turnInto(editor, second, 'h2')
    expect(onChange.mock.lastCall![0]).toContain('\n\n## Another.\n')
    turnInto(editor, second, 'check')
    expect(onChange.mock.lastCall![0]).toContain('\n\n- [ ] Another.\n')
  })

  it('Enter in the title goes to the text at once, but not the Enter of an input method', () => {
    const { el, editor } = open(sample)
    const title = el.querySelector<HTMLElement>('.writer-title')!
    title.tabIndex = 0
    title.focus()
    const enter = (init: KeyboardEventInit) => title.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true, ...init }))
    enter({ isComposing: true })
    enter({ keyCode: 229 }) // Safari's
    expect(document.activeElement).toBe(title)
    enter({})
    expect(document.activeElement).toBe(editor.view.dom)
  })

  it('renaming the title changes only the frontmatter line', () => {
    const { el, onChange } = open(sample)
    const title = el.querySelector<HTMLElement>('.writer-title')!
    expect(title.textContent).toBe('Issue 0 — thoughts')
    title.textContent = 'Issue 0 — who it is for'
    title.dispatchEvent(new Event('input'))
    expect(onChange.mock.lastCall![0]).toBe(sample.replace('title: Issue 0 — thoughts', 'title: Issue 0 — who it is for'))
  })

  it('a Now page shows its date as a fixed title', () => {
    const { el } = open(fixtures['now-2026-12-22'])
    const title = el.querySelector<HTMLElement>('.writer-title')!
    expect(title.textContent).toBe('2026-12-22')
    expect(title.contentEditable).toBe('false')
  })

  it('update() takes a new version of the file without calling onChange', () => {
    const { handle, onChange, editor } = open(sample)
    const next = sample.replace('invites everyone', 'welcomes everyone')
    handle.update({ ...viewOf(next), content: next })
    expect(onChange).not.toHaveBeenCalled()
    expect(handle.markdown()).toBe(next)
    expect(editor.getText()).toContain('welcomes everyone')
  })

  it('⌘-click on a jah: link asks the shell to open it', () => {
    const { el, editor, handle } = open(sample)
    const seen: unknown[] = []
    el.addEventListener('jah:open', (e) => seen.push((e as CustomEvent).detail))
    const pos = after(handle, 'Ausna con') - 1
    editor.view.someProp('handleClick', (f) => f(editor.view, pos, new MouseEvent('click', { metaKey: true })))
    expect(seen).toEqual([{ href: 'jah:context.ausna', id: 'context.ausna', block: null }])
  })
})

describe('the renderer slots', () => {
  it('registers all five, and each of the other four draws something', () => {
    expect(Object.keys(renderers).sort()).toEqual(['collection', 'fields', 'reader', 'session', 'writer'])
    for (const name of ['reader', 'collection', 'fields', 'session']) {
      const el = document.createElement('div')
      const r = renderers[name].mount(el, { view: viewOf(fixtures['readme-sample']), api: createFakeApi(), onChange: () => {} })
      expect(el.childElementCount).toBeGreaterThan(0)
      r.destroy()
      expect(el.textContent).toBe('')
    }
  })
})
