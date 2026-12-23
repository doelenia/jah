// Saving one page through `PUT /api/page`. The writer gives the whole file on
// every change; the saver sends it after 2 s without a change, or at once on
// `flush` (leaving the block, the page or the tab), so the daemon writes one act
// per block per pause (`interface.md` §4). One request at a time, always with
// the hash it last read or wrote. A 409 means the file changed elsewhere: the
// saver keeps the principal's text and waits for keep-mine or take-theirs.

import { ApiError } from '../api/types'

export type SaveState = 'saved' | 'pending' | 'saving' | 'conflict' | 'error'

export type PageSaverOptions = {
  id: string
  /** The hash last read; null when the page does not exist yet (the first save creates it). */
  hash: string | null
  save(id: string, markdown: string, baseHash: string | null, view?: string): Promise<{ hash: string }>
  /** `<device>.main`, sent as `view`. */
  view?: string
  /** Idle time before a save (default 2000 ms). */
  idleMs?: number
  onState?(state: SaveState, saver: PageSaver): void
}

export const SAVE_IDLE_MS = 2000

export class PageSaver {
  readonly id: string
  hash: string | null
  state: SaveState = 'saved'
  /** On a conflict: the file's hash now. */
  theirs: string | null = null
  error: string | null = null
  private readonly opts: PageSaverOptions
  private pending: string | null = null
  private inflight: Promise<void> | null = null
  private timer: ReturnType<typeof setTimeout> | null = null

  constructor(opts: PageSaverOptions) {
    this.opts = opts
    this.id = opts.id
    this.hash = opts.hash
  }

  /** The text not yet on disk, or null. */
  get unsaved(): string | null {
    return this.pending
  }

  /** True once the page exists on disk. */
  get exists(): boolean {
    return this.hash !== null
  }

  private set(state: SaveState): void {
    if (state === this.state) return
    this.state = state
    this.opts.onState?.(state, this)
  }

  private clearTimer(): void {
    if (this.timer) clearTimeout(this.timer)
    this.timer = null
  }

  /** The page's whole new file. */
  change(markdown: string): void {
    this.pending = markdown
    if (this.state === 'conflict') return
    if (this.state !== 'saving') this.set('pending')
    this.clearTimer()
    this.timer = setTimeout(() => {
      this.timer = null
      void this.flush()
    }, this.opts.idleMs ?? SAVE_IDLE_MS)
  }

  /** Send what is pending now; resolves when nothing is in flight. Never rejects. */
  async flush(): Promise<void> {
    this.clearTimer()
    while (this.inflight) await this.inflight
    if (this.pending === null || this.state === 'conflict') return
    const markdown = this.pending
    this.pending = null
    this.set('saving')
    this.inflight = (async () => {
      try {
        const { hash } = await this.opts.save(this.id, markdown, this.hash, this.opts.view)
        this.hash = hash
        this.error = null
        this.set(this.pending !== null ? 'pending' : 'saved')
      } catch (e) {
        if (this.pending === null) this.pending = markdown
        if (e instanceof ApiError && e.status === 409) {
          this.theirs = typeof e.body.hash === 'string' ? e.body.hash : null
          this.set('conflict')
        } else {
          this.error = e instanceof Error ? e.message : String(e)
          this.set('error')
        }
      } finally {
        this.inflight = null
      }
    })()
    await this.inflight
    if (this.pending !== null && this.state === 'pending' && !this.timer) {
      this.timer = setTimeout(() => {
        this.timer = null
        void this.flush()
      }, this.opts.idleMs ?? SAVE_IDLE_MS)
    }
  }

  /** Resolves when no save is in flight. */
  async settled(): Promise<void> {
    while (this.inflight) await this.inflight
  }

  /** The file changed elsewhere while text is pending here. */
  markConflict(theirs: string): void {
    this.clearTimer()
    this.theirs = theirs
    this.set('conflict')
  }

  /** Keep the principal's text: save it over the file as it is now. */
  async keepMine(): Promise<void> {
    if (this.state !== 'conflict') return
    this.hash = this.theirs
    this.theirs = null
    this.set(this.pending !== null ? 'pending' : 'saved')
    await this.flush()
  }

  /** Drop the pending text; the file as it is now (`hash`) wins. */
  takeTheirs(hash: string): void {
    this.clearTimer()
    this.pending = null
    this.theirs = null
    this.error = null
    this.hash = hash
    this.set('saved')
  }

  /** The file was read again and nothing is pending: its hash is the base now. */
  setHash(hash: string): void {
    if (this.pending === null && this.state !== 'saving') this.hash = hash
  }

  dispose(): void {
    this.clearTimer()
  }
}
