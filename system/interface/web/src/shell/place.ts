// Placing a page by hand: dropping it on a context changes its `in`
// (`types/page/README.md`): a list of context ids, or a map of context id to
// `all` or to block ids. No `in` means personal.

/** `in` after a page is moved from one context to another. `undefined`: no `in`, which means personal. */
export function movedIn(in_: unknown, from: string | null, to: string, personal: string): unknown {
  if (in_ && typeof in_ === 'object' && !Array.isArray(in_)) {
    const map = { ...(in_ as Record<string, unknown>) }
    // Blocks placed on their own stay where they are; only the whole page moves.
    if (from && map[from] === 'all') delete map[from]
    if (to !== personal || Object.values(map).includes('all')) map[to] = 'all'
    return Object.keys(map).length ? map : undefined
  }
  const ids = (Array.isArray(in_) ? in_ : in_ ? [in_] : []).map(String).filter((id) => id !== from && id !== to)
  if (to !== personal || ids.length) ids.push(to)
  return ids.length ? ids : undefined
}
