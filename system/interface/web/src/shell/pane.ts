// A pane (main or side): one instance in its interface. The header names the
// alternatives (writer · reader), says whether what is shown can be written in,
// and holds the workflow buttons, quiet until hovered, and "chat", which starts
// one about what is open. The margin holds the chips. The pane fetches the view, mounts the
// renderer the interface names, saves a page's changes, follows changes on
// disk, and tells its `Looking` what it shows and what is selected.

import type { Editor } from '@tiptap/core'
import { ApiError, type ShellApi } from '../api/types'
import { resolveRenderer } from '../renderers'
import type { Act, InstanceView, InterfaceRef, MountedRenderer } from '../renderers/types'
import { isSessionType, splitAddress, targetOf } from '../util/address'
import { ChipLayer } from './chips'
import { Looking } from './looking'
import { menuButton } from './menu'
import { findBlock, locate, markRange } from './ranges'
import { PageSaver, type SaveState } from './saver'
import { selectionAddress } from './selection'

export type PaneName = 'main' | 'side'

export type Action = InstanceView['actions'][number]

/** What a pane needs from the shell. */
export type PaneContext = {
  api: ShellApi
  device: string
  via: string
  now(): Date
  iso(d: Date): string
  idleMs?: number
  /** Savers by page id, shared by both panes so a page open twice saves once. */
  savers: Map<string, PageSaver>
  /** The chips for a view (already at most three). */
  chipsFor(view: InstanceView): Act[]
  accept(s: Act): Promise<void>
  reject(s: Act): Promise<void>
  /** A workflow button was pressed. */
  runAction(action: Action, view: InstanceView, pane: Pane): void
  /** "chat" was pressed, or a session asked to go on in a new one. */
  startChat(view: InstanceView, pane: Pane): void
  /** Something inside the pane has a word for the principal. */
  say(text: string): void
  /** A `jah:` link was followed inside the pane. */
  follow(address: string, block: string | null, pane: Pane): void
  /** The pane now shows `address` (null: nothing). */
  opened(pane: Pane, address: string | null): void
  /** A new page was made on its first save. */
  created(pane: Pane, id: string): void
}

export type OpenOptions = {
  /** Write no `open` act (the screen restored, or Jah already wrote it). */
  silent?: boolean
  /** Scroll to this block once open (a range in the address is scrolled to and marked). */
  block?: string | null
  /** Fetch again even when it is already open. */
  force?: boolean
}

/** Workflow buttons side by side in the header; the rest go into a menu. */
const ACTIONS_SHOWN = 3

const READ_ONLY = 'You can read this here, not write in it. To change it, press chat and ask Jah.'

const NOW_ID = /^page\.now-(\d{4}-\d{2}-\d{2})$/

export function isNowId(id: string): boolean {
  return NOW_ID.test(id)
}

/** The file of a Now page that does not exist yet (`types/page/README.md`). */
export function newNowMarkdown(id: string, created: string): string {
  const date = NOW_ID.exec(id)?.[1] ?? id
  return `---\nid: ${id}\ntype: page\ntitle: "${date}"\ncreated: ${created}\n---\n\n`
}

function labelOf(i: InterfaceRef): string {
  return i.id.replace(/^interface\./, '')
}

function titleOf(view: InstanceView): string {
  const f = view.fields ?? {}
  const t = isSessionType(view.type) ? (f.goal ?? f.name) : (f.title ?? f.name)
  if (typeof t === 'string' && t.trim()) return t
  if (t !== undefined && t !== null) return String(t)
  return view.id ?? view.path ?? view.address
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag)
  e.className = cls
  if (text !== undefined) e.textContent = text
  return e
}

export class Pane {
  readonly name: PaneName
  readonly el: HTMLElement
  readonly looking: Looking
  address: string | null = null
  view: InstanceView | null = null

  private readonly ctx: PaneContext
  private readonly head: HTMLElement
  private readonly titleEl: HTMLElement
  private readonly altsEl: HTMLElement
  private readonly stateEl: HTMLElement
  private readonly actionsEl: HTMLElement
  private readonly chatEl: HTMLButtonElement
  private readonly scroll: HTMLElement
  private readonly content: HTMLElement
  private readonly margin: HTMLElement
  private readonly chips: ChipLayer
  private mounted: MountedRenderer | null = null
  private mountedWith: string | null = null
  private saver: PageSaver | null = null
  private isNew = false
  private seq = 0
  private lastBlock: Element | null = null
  /** The interface chosen in the header, by target, for this visit of the app. */
  private readonly chosen = new Map<string, string>()
  private readonly offSelection: () => void

  constructor(host: HTMLElement, name: PaneName, ctx: PaneContext) {
    this.name = name
    this.ctx = ctx
    this.el = el('section', `pane pane-${name}`)
    this.el.dataset.pane = name
    this.head = el('header', 'pane-head jah-chrome')
    this.titleEl = el('span', 'pane-title')
    this.altsEl = el('nav', 'pane-alts')
    this.altsEl.setAttribute('aria-label', 'views')
    this.stateEl = el('span', 'pane-state')
    this.actionsEl = el('div', 'pane-actions')
    this.chatEl = el('button', 'btn btn-main pane-chat', 'chat')
    this.chatEl.type = 'button'
    this.chatEl.hidden = true
    this.chatEl.addEventListener('click', () => {
      if (this.view) ctx.startChat(this.view, this)
    })
    this.head.append(this.titleEl, this.altsEl, this.stateEl, el('span', 'pane-spacer'), this.actionsEl, this.chatEl)
    if (name === 'side') {
      const close = el('button', 'btn-icon pane-close', '×')
      close.type = 'button'
      close.setAttribute('aria-label', 'close the side pane')
      close.addEventListener('click', () => void this.close())
      this.head.append(close)
    }
    this.scroll = el('div', 'pane-scroll')
    const page = el('div', 'pane-page')
    this.content = el('div', 'pane-content')
    this.margin = el('aside', 'pane-margin')
    this.margin.setAttribute('aria-label', 'suggestions')
    page.append(this.content, this.margin)
    this.scroll.append(page)
    this.el.append(this.head, this.scroll)
    host.append(this.el)

    this.looking = new Looking({
      act: (fields) => ctx.api.act(fields),
      view: `${ctx.device}.${name}`,
      via: ctx.via,
      now: ctx.now,
      iso: ctx.iso,
    })
    this.chips = new ChipLayer({
      margin: this.margin,
      content: this.content,
      onAccept: (s) => ctx.accept(s),
      onReject: (s) => ctx.reject(s),
      source: () => this.view?.content,
      highlight: `jah-chip-${name}`,
    })

    // jah: links. The writer sends `jah:open` on ⌘-click; a plain link outside
    // an editor (the reader) is followed on click. The whole address is
    // followed, so a range in it is scrolled to.
    this.content.addEventListener('jah:open', (e) => {
      const d = (e as CustomEvent<{ href?: string; id: string; block: string | null }>).detail
      if (!d?.id) return
      const href = typeof d.href === 'string' && d.href.startsWith('jah:') ? d.href.slice(4) : ''
      ctx.follow(href && targetOf(href) === d.id ? href : d.id, d.block ?? null, this)
    })
    this.content.addEventListener('click', (e) => {
      if (e.defaultPrevented) return
      const a = (e.target as Element | null)?.closest?.('a[href^="jah:"]')
      if (!a || a.closest('[contenteditable="true"]')) return
      e.preventDefault()
      const address = a.getAttribute('href')!.slice(4)
      ctx.follow(address, splitAddress(address).block, this)
    })

    this.content.addEventListener('jah:chat', () => {
      if (this.view) ctx.startChat(this.view, this)
    })
    this.content.addEventListener('jah:say', (e) => ctx.say((e as CustomEvent<{ text: string }>).detail.text))

    const onSelection = () => this.selectionChanged()
    document.addEventListener('selectionchange', onSelection)
    this.offSelection = () => document.removeEventListener('selectionchange', onSelection)
  }

  /** The page's saver, when a page is open. */
  get pageSaver(): PageSaver | null {
    return this.saver
  }

  get isOpen(): boolean {
    return this.address !== null
  }

  /** Save what is pending; true when what is shown is on disk (a Now page nobody wrote in is not). */
  async onDisk(): Promise<boolean> {
    await this.saver?.flush()
    return !this.isNew || !!this.saver?.exists
  }

  /** Put the cursor in the page, after `text` when some was written before the page was there. */
  focusWriter(text = ''): void {
    const dom = this.content.querySelector<HTMLElement & { editor?: Editor }>('.writer-content')
    const editor = dom?.editor
    if (!editor) return
    const lines = text.replace(/\s+$/, '').split('\n')
    if (text.trim()) {
      editor.commands.insertContentAt(
        { from: 0, to: editor.state.doc.content.size },
        lines.map((line) => ({ type: 'paragraph', ...(line ? { content: [{ type: 'text', text: line }] } : {}) })),
      )
    }
    editor.commands.focus('end')
    editor.view.focus() // at once: the command waits a frame
  }

  /** Show `address` in this pane. */
  async open(address: string, opts: OpenOptions = {}): Promise<void> {
    const target = targetOf(address)
    if (!opts.force && this.address !== null && targetOf(this.address) === target && this.view) {
      this.scrollTo(address, opts.block)
      return
    }
    const seq = ++this.seq
    await this.leave()
    this.address = address
    this.el.classList.remove('is-empty')
    this.el.classList.add('is-loading')
    this.titleEl.textContent = target
    this.ctx.opened(this, address)

    let view: InstanceView
    let hash: string | null = null
    let isNew = false
    try {
      view = await this.ctx.api.instance(address)
      if (view.type === 'type.page' && view.id) {
        const page = await this.ctx.api.page(view.id)
        view = { ...view, content: page.markdown, fields: page.frontmatter }
        hash = page.hash
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 404 && isNowId(target)) {
        isNew = true
        view = this.newNowView(target)
      } else {
        if (seq === this.seq) this.showError(e)
        return
      }
    }
    if (seq !== this.seq) return

    this.isNew = isNew
    if (view.type === 'type.page' && view.id) {
      const saver = this.saverFor(view.id, hash)
      if (saver.unsaved !== null) view = { ...view, content: saver.unsaved }
      else if (hash) saver.setHash(hash)
      this.saver = saver
    } else {
      this.saver = null
    }
    this.mount(view)
    this.looking.show(target, { silent: opts.silent })
    this.scrollTo(address, opts.block)
  }

  /** The file or the instance changed elsewhere: draw it again, unless text is pending here. */
  async reload(): Promise<void> {
    if (!this.address || !this.view) return
    const seq = this.seq
    try {
      let fresh = await this.ctx.api.instance(this.address)
      if (fresh.type === 'type.page' && fresh.id) {
        const saver = this.saver
        await saver?.settled()
        const page = await this.ctx.api.page(fresh.id)
        if (seq !== this.seq) return
        if (saver && page.hash === saver.hash && !this.isNew) {
          // Our own write, or nothing new in the file: only the instance may have moved.
          this.view = { ...fresh, content: this.view.content, fields: page.frontmatter }
          this.drawHead()
          return
        }
        if (saver && saver.unsaved !== null) {
          saver.markConflict(page.hash)
          this.drawState()
          return
        }
        saver?.takeTheirs(page.hash)
        this.isNew = false
        fresh = { ...fresh, content: page.markdown, fields: page.frontmatter }
      }
      if (seq !== this.seq) return
      this.view = fresh
      if (this.mountedWith !== this.currentInterface(fresh).renderer) this.mount(fresh)
      else {
        this.mounted?.update(this.shown(fresh))
        this.drawHead()
        this.refreshChips()
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return
      console.error('jah: reload failed', e)
    }
  }

  /** Switch to another of the instance's interfaces. */
  async choose(iface: InterfaceRef): Promise<void> {
    if (!this.view) return
    await this.saver?.flush()
    this.chosen.set(targetOf(this.view.address), iface.id)
    // A renderer gets the file as it is now, edits included.
    const content = this.saver?.unsaved ?? this.view.content
    this.mount({ ...this.view, content })
  }

  /** Stop showing anything (the side pane's ×): a `close` act, unless `silent`. */
  async close(opts: { silent?: boolean } = {}): Promise<void> {
    ++this.seq
    await this.saver?.flush()
    if (opts.silent) this.looking.dispose()
    else this.looking.close()
    this.unmount()
    this.address = null
    this.view = null
    this.saver = null
    this.el.classList.add('is-empty')
    this.titleEl.textContent = ''
    this.clearHead()
    this.ctx.opened(this, null)
  }

  /** Show a form in place of an instance (the session start); its header names it. */
  async showForm(title: string, form: HTMLElement): Promise<void> {
    ++this.seq
    await this.saver?.flush()
    if (this.address) this.looking.close()
    this.unmount()
    this.address = null
    this.view = null
    this.saver = null
    this.el.classList.remove('is-empty', 'is-loading')
    this.titleEl.textContent = title
    this.clearHead()
    this.chips.set([])
    this.content.replaceChildren(form)
    form.querySelector<HTMLElement>('[data-focus]')?.focus()
    this.ctx.opened(this, null)
  }

  /** Save what is pending now. */
  async flush(): Promise<void> {
    await this.saver?.flush()
  }

  refreshChips(): void {
    this.chips.set(this.view ? this.ctx.chipsFor(this.view) : [])
  }

  get chipCount(): number {
    return this.chips.count
  }

  scrollToBlock(block: string): void {
    findBlock(this.content, block)?.scrollIntoView?.({ block: 'center' })
  }

  /**
   * Scroll to what an address names in the open instance: its range (code
   * points, in a block or in the body), which is also marked, else its block
   * (or `block`). An address with neither leaves the scroll as it is.
   */
  scrollTo(address: string, block?: string | null): void {
    const parts = splitAddress(address)
    markRange(this.highlightName, null)
    if (parts.range) {
      const found = locate(this.content, address, this.view?.content)
      const el = found.block ?? found.range?.startContainer.parentElement ?? null
      if (el) {
        el.scrollIntoView?.({ block: 'center' })
        markRange(this.highlightName, found.range)
        return
      }
    }
    const b = block ?? parts.block
    if (b) this.scrollToBlock(b)
  }

  /** The highlight that marks the range this pane scrolled to (`::highlight()` in `shell.css`). */
  private get highlightName(): string {
    return `jah-target-${this.name}`
  }

  destroy(): void {
    this.offSelection()
    this.looking.dispose()
    this.chips.destroy()
    this.unmount()
    this.el.remove()
  }

  // --- inside

  private async leave(): Promise<void> {
    await this.saver?.flush()
  }

  private saverFor(id: string, hash: string | null): PageSaver {
    let saver = this.ctx.savers.get(id)
    if (!saver) {
      saver = new PageSaver({
        id,
        hash,
        save: async (pid, markdown, base, view) => this.ctx.api.savePage(pid, markdown, base ?? (await this.makePage(pid)), view),
        view: `${this.ctx.device}.${this.name}`,
        idleMs: this.ctx.idleMs,
        onState: (state, s) => this.saverState(state, s),
      })
      this.ctx.savers.set(id, saver)
    }
    return saver
  }

  private saverState(state: SaveState, s: PageSaver): void {
    if (this.saver !== s) return
    this.drawState()
    if (state === 'saved' && this.isNew && s.exists) {
      this.isNew = false
      this.ctx.created(this, s.id)
      void this.reload()
    }
  }

  /**
   * Make the page a first save is for, through `POST /api/pages` (the daemon
   * picks the path), and give the hash to save over. Only today's Now page is
   * made here. If it exists already (another device made it), the save stops
   * as a conflict, with the file's hash, so the principal keeps theirs or takes it.
   */
  private async makePage(id: string): Promise<string> {
    if (!isNowId(id)) throw new Error(`${id} does not exist`)
    const made = await this.ctx.api.createPage({ now: true })
    if (made.id !== id) throw new Error(`today's Now page is ${made.id} now, not ${id}`)
    const { hash } = await this.ctx.api.page(id)
    if (!made.created) throw new ApiError(409, { error: 'this Now page was made elsewhere', hash })
    return hash
  }

  private newNowView(id: string): InstanceView {
    const date = NOW_ID.exec(id)![1]
    const created = this.ctx.iso(this.ctx.now()).replace(/:\d\d(?=[+-]\d\d:\d\d$|Z$)/, '')
    const content = newNowMarkdown(id, created)
    return {
      address: id,
      id,
      type: 'type.page',
      // Not on disk yet: the daemon picks the path when the first save makes it.
      path: '',
      fields: { id, type: 'page', title: date, created },
      content,
      interface: { id: 'interface.writer', renderer: 'writer', alternatives: [] },
      actions: [],
    }
  }

  private interfaces(view: InstanceView): InterfaceRef[] {
    const { alternatives, ...main } = view.interface
    return [main, ...(alternatives ?? []).filter((a) => a.id !== main.id)]
  }

  private currentInterface(view: InstanceView): InterfaceRef {
    const all = this.interfaces(view)
    const id = this.chosen.get(targetOf(view.address))
    return all.find((i) => i.id === id) ?? all[0]
  }

  /** The view as the renderer gets it: `interface` is the one chosen, the rest its alternatives. */
  private shown(view: InstanceView): InstanceView {
    const iface = this.currentInterface(view)
    return { ...view, interface: { ...iface, alternatives: this.interfaces(view).filter((i) => i.id !== iface.id) } }
  }

  private mount(view: InstanceView): void {
    this.unmount()
    this.view = view
    this.el.classList.remove('is-loading', 'is-error')
    const shown = this.shown(view)
    const renderer = resolveRenderer(shown.interface.renderer)
    this.content.dataset.renderer = renderer.name
    this.mountedWith = shown.interface.renderer
    this.mounted = renderer.mount(this.content, {
      view: shown,
      api: this.ctx.api,
      onChange: (content) => this.changed(content),
    })
    this.drawHead()
    this.refreshChips()
  }

  private unmount(): void {
    try {
      this.mounted?.destroy()
    } catch (e) {
      console.error('jah: renderer destroy failed', e)
    }
    this.mounted = null
    this.mountedWith = null
    this.lastBlock = null
    markRange(this.highlightName, null)
    this.content.replaceChildren()
    delete this.content.dataset.renderer
  }

  private changed(content: string): void {
    if (!this.view) return
    this.view = { ...this.view, content }
    if (this.saver) this.saver.change(content)
    else console.warn(`jah: no route saves a ${this.view.type}; the change stays in the page`)
  }

  private selectionChanged(): void {
    if (!this.view) return
    const sel = document.getSelection()
    const inside = !!sel && sel.rangeCount > 0 && this.content.contains(sel.anchorNode)
    if (!inside) {
      // Focus left the pane: its selection is over.
      if (sel && sel.rangeCount > 0 && !sel.isCollapsed) this.looking.select(null)
      return
    }
    // Leaving a block sends its pending change (one act per block per pause).
    const block = this.topBlock(sel!.anchorNode)
    if (block !== this.lastBlock) {
      if (this.lastBlock && this.saver?.unsaved !== null) void this.saver?.flush()
      this.lastBlock = block
    }
    const target = this.view.id ?? targetOf(this.view.address)
    this.looking.select(selectionAddress(this.content, sel, { target, content: this.view.type === 'type.page' ? this.view.content : undefined }))
  }

  private topBlock(node: Node | null): Element | null {
    let e: Element | null = node instanceof Element ? node : node?.parentElement ?? null
    const root = this.content.querySelector('.writer-content, [data-blocks]')
    if (!root) return null
    while (e && e.parentElement && e.parentElement !== root) e = e.parentElement
    return e && e.parentElement === root ? e : null
  }

  private clearHead(): void {
    this.altsEl.replaceChildren()
    this.actionsEl.replaceChildren()
    this.stateEl.replaceChildren()
    delete this.stateEl.dataset.state
    this.stateEl.title = ''
    this.chatEl.hidden = true
  }

  private drawHead(): void {
    const view = this.view
    if (!view) return
    this.titleEl.textContent = titleOf(view)
    this.titleEl.title = view.address
    this.drawAlternatives(view)
    this.drawActions(view)
    this.drawState()
  }

  private drawAlternatives(view: InstanceView): void {
    this.altsEl.replaceChildren()
    const all = this.interfaces(view)
    if (all.length < 2) return
    const currentId = this.currentInterface(view).id
    all.forEach((iface, i) => {
      if (i) this.altsEl.append(el('span', 'pane-sep', '·'))
      const b = el('button', 'pane-alt', labelOf(iface))
      b.type = 'button'
      b.dataset.interface = iface.id
      const on = iface.id === currentId
      b.classList.toggle('is-current', on)
      b.setAttribute('aria-pressed', String(on))
      b.addEventListener('click', () => {
        if (!on) void this.choose(iface)
      })
      this.altsEl.append(b)
    })
  }

  private drawActions(view: InstanceView): void {
    this.actionsEl.replaceChildren()
    // A session has its own box to write in.
    this.chatEl.hidden = this.mountedWith === 'session'
    this.chatEl.title = `start a chat about ${titleOf(view)}`
    const actions = view.actions ?? []
    const shown = actions.length > ACTIONS_SHOWN + 1 ? actions.slice(0, ACTIONS_SHOWN) : actions
    for (const action of shown) {
      const b = el('button', 'btn btn-sub pane-action')
      b.type = 'button'
      b.dataset.action = action.id
      b.title = `start a session: ${action.name}`
      b.append(el('span', 'pane-action-icon', '▸'), document.createTextNode(action.self ? 'run' : action.name))
      b.addEventListener('click', () => this.ctx.runAction(action, view, this))
      this.actionsEl.append(b)
    }
    const rest = actions.slice(shown.length)
    if (rest.length) {
      this.actionsEl.append(
        menuButton(
          `${rest.length} more ▾`,
          rest.map((action) => ({ label: action.name, data: { action: action.id }, run: () => this.ctx.runAction(action, view, this) })),
        ),
      )
    }
  }

  private drawState(): void {
    this.stateEl.replaceChildren()
    this.stateEl.title = ''
    const s = this.saver
    const writing = this.mountedWith === 'writer'
    if (!writing && (!s || s.state === 'saved')) {
      // A session is written to in its own box.
      const readOnly = this.mountedWith !== 'session'
      this.stateEl.dataset.state = readOnly ? 'read-only' : ''
      this.stateEl.textContent = readOnly ? 'read-only' : ''
      if (readOnly) this.stateEl.title = s ? 'Switch to writer to write in this page.' : READ_ONLY
      return
    }
    if (!s) return
    this.stateEl.dataset.state = s.state
    if (s.state === 'saved') {
      this.stateEl.textContent = this.isNew ? 'write to begin' : 'saved'
      this.stateEl.title = 'What you write here is saved by itself.'
    } else if (s.state === 'saving' || s.state === 'pending') this.stateEl.textContent = s.state === 'saving' ? 'saving' : ''
    else if (s.state === 'error') {
      const retry = el('button', 'btn btn-sub', 'not saved · retry')
      retry.type = 'button'
      retry.title = s.error ?? ''
      retry.addEventListener('click', () => void s.flush())
      this.stateEl.append(retry)
    } else if (s.state === 'conflict') {
      this.stateEl.append(el('span', 'pane-conflict', 'changed elsewhere'))
      const mine = el('button', 'btn btn-sub', 'keep mine')
      mine.type = 'button'
      mine.dataset.resolve = 'mine'
      mine.addEventListener('click', () => void s.keepMine())
      const theirs = el('button', 'btn btn-sub', 'take theirs')
      theirs.type = 'button'
      theirs.dataset.resolve = 'theirs'
      theirs.addEventListener('click', () => {
        s.takeTheirs(s.theirs ?? s.hash ?? '')
        // Force a fresh read: the saver's hash is now the file's, so reload would skip.
        if (this.address) void this.open(this.address, { force: true, silent: true })
      })
      this.stateEl.append(mine, theirs)
    }
  }

  private showError(e: unknown): void {
    this.unmount()
    this.view = null
    this.saver = null
    this.isNew = false
    this.chips.set([])
    this.el.classList.remove('is-loading')
    this.el.classList.add('is-error')
    const msg = e instanceof ApiError ? (e.status === 401 ? 'This browser is not signed in to Jah: ask Jah to open the interface' : e.body.error) : String(e)
    this.content.append(el('div', 'pane-error jah-chrome', msg))
    this.clearHead()
  }
}
