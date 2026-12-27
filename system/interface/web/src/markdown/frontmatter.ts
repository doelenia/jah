// Frontmatter: the YAML between the first two `---` lines.
//
// `parsePage` returns it as a plain object and remembers the text it came from.
// `serializePage` writes that text back untouched when the object is unchanged
// (the writer changes it in place, e.g. the title), and otherwise edits only the
// keys that changed, so comments and the order of the rest survive.

import { parse, parseDocument, stringify } from 'yaml'
import type { Frontmatter } from './types'

type Source = { head: string; yaml: string | null; snapshot: string }

const sources = new WeakMap<object, Source>()

const FRONTMATTER_RE = /^---[ \t]*\r?\n((?:[\s\S]*?\r?\n)?)---[ \t]*(?:\r?\n|$)/

/** Split a file into its frontmatter block (with both fences) and its body. */
export function splitFrontmatter(text: string): { head: string; yaml: string | null; body: string } {
  const m = FRONTMATTER_RE.exec(text)
  if (!m) return { head: '', yaml: null, body: text }
  return { head: m[0], yaml: m[1], body: text.slice(m[0].length) }
}

/** Key-sorted JSON, so that key order alone does not count as a change. */
export function stableJson(value: unknown): string {
  return JSON.stringify(value, (_k, v) => {
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      return Object.fromEntries(Object.keys(v).sort().map((k) => [k, (v as Record<string, unknown>)[k]]))
    }
    return v
  })
}

export function readFrontmatter(text: string): { frontmatter: Frontmatter; body: string } {
  const { head, yaml, body } = splitFrontmatter(text)
  let frontmatter: Frontmatter = {}
  if (yaml !== null) {
    try {
      const value = parse(yaml)
      if (value && typeof value === 'object' && !Array.isArray(value)) frontmatter = value as Frontmatter
    } catch {
      // Unreadable YAML: keep the text as it is; the object stays empty.
    }
  }
  sources.set(frontmatter, { head, yaml, snapshot: stableJson(frontmatter) })
  return { frontmatter, body }
}

export function writeFrontmatter(frontmatter: Frontmatter): string {
  const source = sources.get(frontmatter)
  const now = stableJson(frontmatter)
  if (source && now === source.snapshot) return source.head
  if (source && source.yaml !== null) {
    try {
      const doc = parseDocument(source.yaml)
      const before = JSON.parse(source.snapshot) as Frontmatter
      for (const key of Object.keys(before)) if (!(key in frontmatter)) doc.delete(key)
      for (const [key, value] of Object.entries(frontmatter)) {
        if (stableJson(value) !== stableJson(before[key])) doc.set(key, value)
      }
      return `---\n${doc.toString({ lineWidth: 0 })}---\n`
    } catch {
      // Fall through to a fresh dump.
    }
  }
  if (Object.keys(frontmatter).length === 0) return ''
  return `---\n${stringify(frontmatter, { lineWidth: 0 })}---\n`
}
