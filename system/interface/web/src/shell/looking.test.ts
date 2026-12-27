// The looking acts' timing: `open` at once; `view` on leaving after 5 s, never
// for a shorter visit; `select` after 3 s, at once when a chat turn starts.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { isoWithOffset } from '../util/time'
import { Looking, SELECT_AFTER_MS, VIEW_AFTER_MS } from './looking'

const T0 = Date.parse('2026-12-22T18:00:00-03:00')

function setup() {
  const acts: Record<string, unknown>[] = []
  const looking = new Looking({
    act: (fields) => {
      acts.push(fields)
    },
    view: 'mac.main',
    via: 'writer@mac',
    now: () => new Date(),
    iso: (d) => isoWithOffset(d, -180),
  })
  return { acts, looking }
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(T0)
})
afterEach(() => {
  vi.useRealTimers()
})

describe('open and view', () => {
  it('writes open at once, with the pane and the surface', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    expect(acts).toEqual([{ via: 'writer@mac', op: 'open', at: 'page.issue-0-thoughts', view: 'mac.main' }])
  })

  it('writes one view on leaving after 5 s, with from and to', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    vi.advanceTimersByTime(VIEW_AFTER_MS)
    looking.show('page.demo-notes')
    expect(acts.map((a) => a.op)).toEqual(['open', 'view', 'open'])
    expect(acts[1]).toEqual({
      via: 'writer@mac',
      op: 'view',
      at: 'page.issue-0-thoughts',
      from: '2026-12-22T18:00:00-03:00',
      to: '2026-12-22T18:00:05-03:00',
      view: 'mac.main',
    })
  })

  it('writes no view for a visit under 5 s', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    vi.advanceTimersByTime(VIEW_AFTER_MS - 1)
    looking.show('page.demo-notes')
    expect(acts.map((a) => a.op)).toEqual(['open', 'open'])
  })

  it('opening what is already shown writes nothing', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    looking.show('page.issue-0-thoughts')
    expect(acts).toHaveLength(1)
  })

  it('a silent show (the screen restored) writes no open, but its visit still counts', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts', { silent: true })
    vi.advanceTimersByTime(6000)
    looking.close()
    expect(acts.map((a) => a.op)).toEqual(['view', 'close'])
  })

  it('a hidden tab ends the visit; showing again starts a new one without open', () => {
    const { acts, looking } = setup()
    looking.show('page.now-2026-12-22')
    vi.advanceTimersByTime(7000)
    looking.pause()
    vi.advanceTimersByTime(60 * 60_000)
    looking.resume()
    vi.advanceTimersByTime(5000)
    looking.close()
    const views = acts.filter((a) => a.op === 'view')
    expect(views).toHaveLength(2)
    expect(views[0]).toMatchObject({ from: '2026-12-22T18:00:00-03:00', to: '2026-12-22T18:00:07-03:00' })
    expect(views[1]).toMatchObject({ from: '2026-12-22T19:00:07-03:00', to: '2026-12-22T19:00:12-03:00' })
    expect(acts.filter((a) => a.op === 'open')).toHaveLength(1)
  })
})

describe('select', () => {
  const sel = 'page.issue-0-thoughts#^k3f9:2-12'

  it('writes select after the selection lasts 3 s', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    looking.select(sel)
    vi.advanceTimersByTime(SELECT_AFTER_MS - 1)
    expect(acts.filter((a) => a.op === 'select')).toHaveLength(0)
    vi.advanceTimersByTime(1)
    expect(acts.filter((a) => a.op === 'select')).toEqual([{ via: 'writer@mac', op: 'select', at: sel, view: 'mac.main' }])
  })

  it('a selection that changes before 3 s writes only the last one, once', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    looking.select('page.issue-0-thoughts#^k3f9:2-5')
    vi.advanceTimersByTime(2000)
    looking.select(sel)
    vi.advanceTimersByTime(2000)
    expect(acts.filter((a) => a.op === 'select')).toHaveLength(0)
    vi.advanceTimersByTime(1000)
    looking.select(sel)
    vi.advanceTimersByTime(10_000)
    expect(acts.filter((a) => a.op === 'select').map((a) => a.at)).toEqual([sel])
  })

  it('a selection cleared before 3 s writes nothing', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    looking.select(sel)
    vi.advanceTimersByTime(2999)
    looking.select(null)
    vi.advanceTimersByTime(10_000)
    expect(acts.filter((a) => a.op === 'select')).toHaveLength(0)
  })

  it('a chat turn starting while the selection is current writes it at once', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    looking.select(sel)
    vi.advanceTimersByTime(500)
    expect(looking.flushSelection()).toBe(sel)
    expect(acts.filter((a) => a.op === 'select')).toHaveLength(1)
    vi.advanceTimersByTime(10_000)
    expect(acts.filter((a) => a.op === 'select')).toHaveLength(1)
  })

  it('leaving the instance drops its pending selection', () => {
    const { acts, looking } = setup()
    looking.show('page.issue-0-thoughts')
    looking.select(sel)
    looking.show('page.demo-notes')
    vi.advanceTimersByTime(10_000)
    expect(acts.filter((a) => a.op === 'select')).toHaveLength(0)
  })
})
