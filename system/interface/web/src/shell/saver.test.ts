// Saving a page: one request per pause, the hash carried forward, a 409 kept
// as a conflict with the principal's text, and keep-mine saving over it.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/types'
import { PageSaver, SAVE_IDLE_MS } from './saver'

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

function setup(save: (id: string, md: string, base: string | null) => Promise<{ hash: string }>) {
  const calls: [string, string | null][] = []
  const saver = new PageSaver({
    id: 'page.now-2026-12-22',
    hash: 'h0',
    view: 'mac.main',
    save: (id, md, base) => {
      calls.push([md, base])
      return save(id, md, base)
    },
  })
  return { saver, calls }
}

describe('PageSaver', () => {
  it('sends one request for changes within the pause, the last text, with the hash it read', async () => {
    let n = 0
    const { saver, calls } = setup(async () => ({ hash: `h${++n}` }))
    saver.change('a')
    vi.advanceTimersByTime(1000)
    saver.change('ab')
    vi.advanceTimersByTime(1000)
    saver.change('abc')
    expect(calls).toHaveLength(0)
    await vi.advanceTimersByTimeAsync(SAVE_IDLE_MS)
    expect(calls).toEqual([['abc', 'h0']])
    expect(saver.hash).toBe('h1')
    expect(saver.state).toBe('saved')
    saver.change('abcd')
    await saver.flush()
    expect(calls[1]).toEqual(['abcd', 'h1'])
  })

  it('a 409 keeps the text as a conflict; keep mine saves over the file as it is now', async () => {
    let fail = true
    const { saver, calls } = setup(async (_id, _md, base) => {
      if (fail) {
        fail = false
        throw new ApiError(409, { error: 'stale', hash: 'theirs' })
      }
      return { hash: `after-${base}` }
    })
    saver.change('mine')
    await saver.flush()
    expect(saver.state).toBe('conflict')
    expect(saver.unsaved).toBe('mine')
    expect(saver.theirs).toBe('theirs')
    saver.change('mine, more')
    await vi.advanceTimersByTimeAsync(SAVE_IDLE_MS * 2)
    expect(calls).toHaveLength(1)
    await saver.keepMine()
    expect(calls[1]).toEqual(['mine, more', 'theirs'])
    expect(saver.state).toBe('saved')
    expect(saver.hash).toBe('after-theirs')
  })

  it('take theirs drops the pending text', async () => {
    const { saver } = setup(async () => {
      throw new ApiError(409, { error: 'stale', hash: 'theirs' })
    })
    saver.change('mine')
    await saver.flush()
    saver.takeTheirs('theirs')
    expect([saver.state, saver.unsaved, saver.hash]).toEqual(['saved', null, 'theirs'])
  })

  it('another error keeps the text and tries again on the next flush', async () => {
    let fail = true
    const { saver, calls } = setup(async () => {
      if (fail) {
        fail = false
        throw new Error('offline')
      }
      return { hash: 'h1' }
    })
    saver.change('x')
    await saver.flush()
    expect([saver.state, saver.unsaved]).toEqual(['error', 'x'])
    await saver.flush()
    expect(calls).toHaveLength(2)
    expect(saver.state).toBe('saved')
  })
})
