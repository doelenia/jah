// Addresses (`interface.md` §2): `target [#anchor] [:start-end]`, the anchor a
// block (`^k3f9`) or a field (`in`).

const RANGE = /:(\d+)-(\d+)$/

export type AddressParts = { target: string; block: string | null; field: string | null; range: [number, number] | null }

export function splitAddress(address: string): AddressParts {
  let rest = address
  let range: [number, number] | null = null
  const m = RANGE.exec(rest)
  if (m) {
    range = [Number(m[1]), Number(m[2])]
    rest = rest.slice(0, m.index)
  }
  const hash = rest.indexOf('#')
  if (hash < 0) return { target: rest, block: null, field: null, range }
  const anchor = rest.slice(hash + 1)
  return {
    target: rest.slice(0, hash),
    block: anchor.startsWith('^') ? anchor.slice(1) : null,
    field: anchor.startsWith('^') ? null : anchor,
    range,
  }
}

/** The target alone: what to open for an address. */
export function targetOf(address: string): string {
  return splitAddress(address).target
}

/** True for `type.session` and the types that extend it by name (`type.thinking_session`). */
export function isSessionType(type: string): boolean {
  return /(?:^|[._-])session$/.test(type)
}

/**
 * The context ids an `in` value names: a list (`[project.ausna]`), a page's map
 * (`{project.ausna: all}`, its keys), or one id.
 */
export function contextIds(value: unknown): string[] {
  if (Array.isArray(value)) return value.filter((v): v is string => typeof v === 'string')
  if (value && typeof value === 'object') return Object.keys(value)
  return typeof value === 'string' && value ? [value] : []
}
