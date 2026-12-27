// @vitest-environment happy-dom
// The callout first (plan Q9): a container node that holds any blocks.

import { Editor } from '@tiptap/core'
import { afterEach, describe, expect, it } from 'vitest'
import type { PageDoc } from '../../markdown/types'
import { pageExtensions } from './schema'

let editor: Editor | null = null
afterEach(() => {
  editor?.destroy()
  editor = null
})

function make(content: object) {
  editor = new Editor({ element: document.createElement('div'), extensions: pageExtensions(), content })
  return editor
}

const text = (t: string) => ({ type: 'text', text: t })
const para = (t: string) => ({ type: 'paragraph', content: t ? [text(t)] : [] })
const item = (t: string, checked: boolean | null = null, children: object[] = []) => ({
  type: 'listItem',
  attrs: { checked },
  content: [para(t), ...children],
})

describe('callout', () => {
  it('holds a heading, a paragraph, a checklist and a nested outline', () => {
    const callout = {
      type: 'callout',
      attrs: { icon: '⚠️' },
      content: [
        { type: 'heading', attrs: { level: 2 }, content: [text('Before the call')] },
        para('The call is for people who already act on a conviction.'),
        {
          type: 'bulletList',
          content: [item('ask about the date', false), item('draft the thesis line', true, [{ type: 'bulletList', content: [item('a sub point')] }])],
        },
      ],
    }
    const e = make({ type: 'doc', content: [callout, para('after')] })
    const json = (e.getJSON() as PageDoc)
    const got = json.content![0]
    expect(got.type).toBe('callout')
    expect(got.attrs!.icon).toBe('⚠️')
    expect(got.content!.map((n) => n.type)).toEqual(['heading', 'paragraph', 'bulletList'])
    const list = got.content![2]
    expect(list.content!.map((n) => n.attrs!.checked)).toEqual([false, true])
    expect(list.content![1].content![1].type).toBe('bulletList')
    // Drawn as a box around its children, with the icon outside the editable text.
    const dom = e.view.dom.querySelector('.callout')!
    expect(dom.querySelector('.callout-icon')!.textContent).toBe('⚠️')
    expect(dom.querySelector('.callout-body h2')!.textContent).toBe('Before the call')
    expect(dom.querySelectorAll('.callout-body li[data-checked]').length).toBe(2)
  })

  it('wraps selected blocks, and lifts them back out', () => {
    const e = make({ type: 'doc', content: [para('one'), para('two'), para('three')] })
    // Select from inside "one" to inside "two".
    e.commands.setTextSelection({ from: 2, to: 7 })
    expect(e.commands.setCallout({ icon: '📌' })).toBe(true)
    let json = (e.getJSON() as PageDoc)
    expect(json.content!.map((n) => n.type)).toEqual(['callout', 'paragraph'])
    expect(json.content![0].content!.length).toBe(2)
    expect(json.content![0].attrs!.icon).toBe('📌')
    e.commands.unsetCallout()
    json = (e.getJSON() as PageDoc)
    expect(json.content!.map((n) => n.type)).toEqual(['paragraph', 'paragraph', 'paragraph'])
  })

  it('accepts lists typed inside it, and an empty last line leaves it', () => {
    const e = make({ type: 'doc', content: [{ type: 'callout', attrs: { icon: '💡' }, content: [para('note')] }] })
    // Cursor at the end of "note": positions are doc(0) callout(1) paragraph(2) "note" 3..6
    e.commands.setTextSelection(6)
    e.commands.enter()
    e.commands.insertContent('- ')
    // Typing "- " through the input rule needs real key events; use the command instead.
    e.commands.deleteRange({ from: e.state.selection.from - 2, to: e.state.selection.from })
    e.commands.toggleBulletList()
    e.commands.insertContent('inside')
    let json = (e.getJSON() as PageDoc)
    expect(json.content![0].content!.map((n) => n.type)).toEqual(['paragraph', 'bulletList'])
    // Enter twice: the empty item leaves the list, then the empty line leaves the callout.
    e.commands.enter()
    e.commands.keyboardShortcut('Enter')
    e.commands.keyboardShortcut('Enter')
    json = (e.getJSON() as PageDoc)
    // The doc had a trailing empty paragraph (the editor keeps one after a last callout);
    // the lifted line now sits between the callout and it.
    expect(json.content!.map((n) => n.type)).toEqual(['callout', 'paragraph', 'paragraph'])
    expect(json.content![0].content!.map((n) => n.type)).toEqual(['paragraph', 'bulletList'])
    const { $from } = e.state.selection
    expect($from.depth).toBe(1)
    expect($from.index(0)).toBe(1)
  })

  it('changes its icon', () => {
    const e = make({ type: 'doc', content: [{ type: 'callout', attrs: { icon: '💡' }, content: [para('x')] }] })
    e.commands.setTextSelection(3)
    expect(e.commands.setCalloutIcon('🔥')).toBe(true)
    expect((e.getJSON() as PageDoc).content![0].attrs!.icon).toBe('🔥')
  })
})
