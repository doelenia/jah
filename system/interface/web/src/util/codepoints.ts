// Ranges in addresses count Unicode code points (`interface.md` §2), as
// Python's `len` does in `pages.lib`. JavaScript strings and the DOM count
// UTF-16 units, which differ after any character outside the BMP (💡, 🚀).
// These convert between the two; every range the web app reads or writes
// goes through them.

/** The code points in `s`. A lone surrogate counts as one. */
export function cpLength(s: string): number {
  let n = 0
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i)
    if (c >= 0xd800 && c <= 0xdbff && i + 1 < s.length) {
      const d = s.charCodeAt(i + 1)
      if (d >= 0xdc00 && d <= 0xdfff) i++
    }
    n++
  }
  return n
}

/**
 * The code-point offset of the UTF-16 offset `utf16` in `s`. An offset that
 * falls inside a surrogate pair counts that character as before it.
 */
export function toCodePoints(s: string, utf16: number): number {
  return cpLength(s.slice(0, Math.max(0, Math.min(utf16, s.length))))
}

/** The UTF-16 offset of the code-point offset `cp` in `s`, at most the end of `s`. */
export function toUtf16(s: string, cp: number): number {
  let i = 0
  for (let n = 0; n < cp && i < s.length; n++) {
    const c = s.charCodeAt(i)
    const d = s.charCodeAt(i + 1)
    i += c >= 0xd800 && c <= 0xdbff && d >= 0xdc00 && d <= 0xdfff ? 2 : 1
  }
  return i
}
