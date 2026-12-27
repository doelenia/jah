// A new page starts as its title, where the page will be: write it, press Enter,
// and go on writing. The daemon makes the page then, so its id comes from the
// title. That takes a moment: what is written meanwhile goes into a plain field
// under the title and from there into the page. A title left without Enter is
// kept as a page too; Escape drops it.

import { composing } from '../util/keys'

export type NewPageOptions = {
  /** Where it will belong, in words: "Ausna", "personal". */
  place: string
  /** Make the page. Rejects when it cannot be made. `written`: what was written under the title until now. */
  create(title: string, written: () => string): Promise<void>
  cancel(): void
}

export function newPageForm(opts: NewPageOptions): HTMLElement {
  const root = document.createElement('div')
  root.className = 'jah-writer new-page'
  const title = document.createElement('h1')
  title.className = 'writer-title'
  title.dataset.placeholder = 'Title'
  title.setAttribute('role', 'textbox')
  title.setAttribute('aria-label', 'title of the new page')
  title.contentEditable = 'plaintext-only'
  if (title.contentEditable !== 'plaintext-only') title.contentEditable = 'true'
  const hint = document.createElement('p')
  hint.className = 'new-page-hint jah-chrome'
  const usual = `a new page in ${opts.place} · enter to write it · esc to leave`
  hint.textContent = usual
  const body = document.createElement('textarea')
  body.className = 'new-page-body'
  body.setAttribute('aria-label', 'text of the new page')
  body.hidden = true
  body.addEventListener('input', () => {
    body.style.height = 'auto'
    body.style.height = `${body.scrollHeight}px`
  })
  root.append(title, hint, body)

  const text = () => (title.textContent ?? '').replace(/\s+/g, ' ').trim()
  let over = false
  const make = async (goOn: boolean) => {
    if (over) return
    over = true
    title.contentEditable = 'false'
    if (goOn) {
      hint.hidden = true
      body.hidden = false
      body.focus()
    }
    try {
      await opts.create(text(), () => body.value)
    } catch (e) {
      over = false
      title.contentEditable = 'true'
      hint.hidden = false
      hint.textContent = `not made: ${e instanceof Error ? e.message : String(e)} · enter to try again`
      title.focus()
    }
  }
  title.addEventListener('keydown', (e) => {
    if (composing(e)) return
    if (e.key === 'Enter') {
      e.preventDefault()
      void make(true)
    } else if (e.key === 'Escape') {
      e.preventDefault()
      over = true
      opts.cancel()
    }
  })
  title.addEventListener('paste', (e) => {
    e.preventDefault()
    document.execCommand('insertText', false, (e.clipboardData?.getData('text/plain') ?? '').replace(/\s+/g, ' '))
  })
  title.addEventListener('blur', () => {
    if (text()) void make(false)
  })
  title.dataset.focus = ''
  return root
}
