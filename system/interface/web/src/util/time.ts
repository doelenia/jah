// Time as the record writes it: ISO 8601 with the offset, to the second
// (`2026-12-22T10:02:11-03:00`).

function pad(n: number, w = 2): string {
  return String(n).padStart(w, '0')
}

/**
 * `d` as local ISO 8601 with its offset. `offsetMinutes` (east of UTC, so
 * -180 for -03:00) picks a fixed zone; without it, the machine's zone.
 */
export function isoWithOffset(d: Date, offsetMinutes?: number): string {
  const off = offsetMinutes ?? -d.getTimezoneOffset()
  const shifted = new Date(d.getTime() + off * 60_000)
  const sign = off >= 0 ? '+' : '-'
  const a = Math.abs(off)
  return (
    `${shifted.getUTCFullYear()}-${pad(shifted.getUTCMonth() + 1)}-${pad(shifted.getUTCDate())}` +
    `T${pad(shifted.getUTCHours())}:${pad(shifted.getUTCMinutes())}:${pad(shifted.getUTCSeconds())}` +
    `${sign}${pad(Math.floor(a / 60))}:${pad(a % 60)}`
  )
}

/** The day (`YYYY-MM-DD`) of `d`, in the zone `offsetMinutes` names, or the machine's. */
export function dayOf(d: Date, offsetMinutes?: number): string {
  return isoWithOffset(d, offsetMinutes).slice(0, 10)
}
