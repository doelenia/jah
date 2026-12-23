// The looking acts of one pane (`interface.md` §4):
//
// - `open` when the pane starts showing an address;
// - `view` (one visit, `from` and `to`) when it leaves, if the visit lasted 5 s;
// - `select` when a selection lasts 3 s, or at once when a chat turn starts
//   while it is current (`flushSelection`);
// - `close` when the pane stops showing anything.
//
// It holds no DOM: the pane tells it what it shows and what is selected.

export type LookingOptions = {
  /** Write an act (`POST /api/act`). Errors are logged, never thrown. */
  act(fields: Record<string, unknown>): unknown
  /** The pane, as acts name it: `<device>.main` or `<device>.side`. */
  view: string
  /** `via` for every act (`writer@<device>`). */
  via: string
  /** The clock (default `new Date()`). */
  now?: () => Date
  /** Times as the record writes them (default ISO 8601 with the machine's offset). */
  iso: (d: Date) => string
  /** A visit shorter than this writes no `view` (default 5000 ms). */
  viewAfterMs?: number
  /** A selection becomes an act after this (default 3000 ms). */
  selectAfterMs?: number
}

export const VIEW_AFTER_MS = 5000
export const SELECT_AFTER_MS = 3000

export class Looking {
  private readonly opts: LookingOptions
  private address: string | null = null
  private since: Date | null = null
  private selection: string | null = null
  private selectionWritten = false
  private timer: ReturnType<typeof setTimeout> | null = null

  constructor(opts: LookingOptions) {
    this.opts = opts
  }

  /** What the pane shows now, or null. */
  get showing(): string | null {
    return this.address
  }

  /** The selection that is current (written or not), or null. */
  get selected(): string | null {
    return this.selection
  }

  private now(): Date {
    return this.opts.now ? this.opts.now() : new Date()
  }

  private write(fields: Record<string, unknown>): void {
    try {
      const out = this.opts.act({ via: this.opts.via, ...fields })
      if (out && typeof (out as Promise<unknown>).catch === 'function') {
        ;(out as Promise<unknown>).catch((error) => console.error(`jah: ${String(fields.op)} act failed`, error))
      }
    } catch (error) {
      console.error(`jah: ${String(fields.op)} act failed`, error)
    }
  }

  /**
   * The pane shows `address`. The previous visit ends; an `open` is written
   * unless `silent` (the screen restored as `current.yaml` already has it).
   */
  show(address: string, opts: { silent?: boolean } = {}): void {
    if (address === this.address) return
    this.endVisit()
    this.address = address
    this.since = this.now()
    if (!opts.silent) this.write({ op: 'open', at: address, view: this.opts.view })
  }

  /** The visit ends (the tab hides, the page goes away). `resume` starts a new one. */
  pause(): void {
    this.endVisit(false)
  }

  /** The pane is seen again: a new visit of the same address, with no new `open`. */
  resume(): void {
    if (this.address && !this.since) this.since = this.now()
  }

  /** The pane stops showing anything: the visit ends and a `close` is written. */
  close(): void {
    const address = this.address
    this.endVisit()
    if (address) this.write({ op: 'close', at: address, view: this.opts.view })
  }

  /** The selection in the pane changed (null: nothing selected). */
  select(address: string | null): void {
    if (address === this.selection) return
    this.clearTimer()
    this.selection = address
    this.selectionWritten = false
    if (!address) return
    this.timer = setTimeout(() => {
      this.timer = null
      this.writeSelection()
    }, this.opts.selectAfterMs ?? SELECT_AFTER_MS)
  }

  /** A chat turn starts: the current selection is written now if it was not. Gives it. */
  flushSelection(): string | null {
    if (this.selection && !this.selectionWritten) {
      this.clearTimer()
      this.writeSelection()
    }
    return this.selection
  }

  dispose(): void {
    this.clearTimer()
    this.endVisit()
  }

  private writeSelection(): void {
    if (!this.selection || this.selectionWritten) return
    this.selectionWritten = true
    this.write({ op: 'select', at: this.selection, view: this.opts.view })
  }

  private clearTimer(): void {
    if (this.timer) clearTimeout(this.timer)
    this.timer = null
  }

  private endVisit(forget = true): void {
    if (this.address && this.since) {
      const to = this.now()
      if (to.getTime() - this.since.getTime() >= (this.opts.viewAfterMs ?? VIEW_AFTER_MS)) {
        this.write({ op: 'view', at: this.address, from: this.opts.iso(this.since), to: this.opts.iso(to), view: this.opts.view })
      }
    }
    this.since = null
    if (forget) {
      this.address = null
      this.clearTimer()
      this.selection = null
      this.selectionWritten = false
    }
  }
}
