// Code points against UTF-16 units. The expected numbers are what Python's
// `len` (and so `pages.lib`) gives for the same strings.

import { describe, expect, it } from 'vitest'
import { cpLength, toCodePoints, toUtf16 } from './codepoints'

describe('code points', () => {
  it('counts an emoji as one, where UTF-16 counts two', () => {
    expect('💡 a trajectory'.length).toBe(15)
    expect(cpLength('💡 a trajectory')).toBe(14)
    expect(cpLength('Who 💡 the call 🚀')).toBe(16)
    expect(cpLength('')).toBe(0)
    expect(cpLength('plain')).toBe(5)
  })

  it('converts offsets both ways around an emoji', () => {
    const s = '💡 a trajectory, not a description'
    // Python: s.index("trajectory") == 4
    expect(s.indexOf('trajectory')).toBe(5)
    expect(toCodePoints(s, 5)).toBe(4)
    expect(toUtf16(s, 4)).toBe(5)
    expect(s.slice(toUtf16(s, 4), toUtf16(s, 14))).toBe('trajectory')
    for (let cp = 0; cp <= cpLength(s); cp++) expect(toCodePoints(s, toUtf16(s, cp))).toBe(cp)
  })

  it('keeps ASCII offsets as they are, and clamps past the end', () => {
    expect(toCodePoints('abc', 2)).toBe(2)
    expect(toUtf16('abc', 2)).toBe(2)
    expect(toUtf16('a💡', 9)).toBe(3)
    expect(toCodePoints('a💡', 9)).toBe(2)
  })

  it('a lone surrogate counts as one character', () => {
    expect(cpLength('a\ud83d')).toBe(2)
    expect(toUtf16('\ud83db', 1)).toBe(1)
  })
})
