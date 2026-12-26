// An in-memory RendererApi for dev pages and tests. Nothing leaves the page.
//
// - search: over a list of instances (a few of Jah's by default).
// - upload: keeps the file in memory and gives `files/YYYY-MM/<random>.<ext>`.
// - fileUrl: an uploaded file's object URL; any other path draws as a labelled placeholder.
// - act: records the act with an id and a time.
// - sessions: a fake host that streams back an echo of each message. Its
//   session ids have the daemon's shape (`session.<slug>.<date>-<NNN>`), but the
//   renderers read nothing into them.
//
// It also exposes what happened (`acts`, `uploads`, `searches`, `messages`) for tests.

import type { Act, RendererApi, SearchHit, SessionEvent, SessionStartRequest } from './types'

export type FakeApiOptions = {
  /** What search finds. */
  instances?: SearchHit[]
  /** The clock, for upload folders and act times. */
  now?: () => Date
  /** Delay in ms before promises resolve (default 0). */
  latency?: number
}

export type FakeRendererApi = RendererApi & {
  acts: Act[]
  uploads: Map<string, { pageId: string; blob: Blob; url: string }>
  searches: string[]
  messages: { sessionId: string; text: string; attach?: string[] }[]
}

/** A few of Jah's instances, in the new layout: contexts in `projects/`, items in their type's home. */
export const DEFAULT_INSTANCES: SearchHit[] = [
  { id: 'context.ausna', title: 'Ausna context', type: 'type.context', path: 'projects/ausna/context.md' },
  { id: 'project.ausna', title: 'Ausna', type: 'type.project', path: 'projects/ausna' },
  { id: 'project.jah', title: 'Jah', type: 'type.project', path: 'projects/jah' },
  { id: 'page.issue-0-thoughts', title: 'Issue 0 — thoughts', type: 'type.page', path: 'items/pages/issue-0-thoughts.md' },
  { id: 'page.now-2026-12-22', title: '2026-12-22', type: 'type.page', path: 'items/pages/now-2026-12-22.md' },
  { id: 'page.interface-v3', title: 'Jah Interface v3', type: 'type.page', path: 'items/pages/interface-v3.md' },
  { id: 'session.jah.2026-12-22-002', title: 'Session 2026-12-22-002', type: 'type.session', path: 'items/sessions/jah.2026-12-22-002' },
  { id: 'workflow.open-call', title: 'Open call', type: 'type.workflow', path: 'setup/workflows/open-call' },
]

const EXT: Record<string, string> = {
  'image/png': 'png',
  'image/jpeg': 'jpg',
  'image/gif': 'gif',
  'image/webp': 'webp',
  'image/svg+xml': 'svg',
}

function pad(n: number, w = 2): string {
  return String(n).padStart(w, '0')
}

function localIso(d: Date): string {
  const off = -d.getTimezoneOffset()
  const sign = off >= 0 ? '+' : '-'
  const a = Math.abs(off)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}${sign}${pad(Math.floor(a / 60))}:${pad(a % 60)}`
}

function escapeXml(s: string): string {
  return s.replace(/[<>&"']/g, (c) => `&#${c.charCodeAt(0)};`)
}

/** A light placeholder image that names the file it stands for. */
export function placeholderImage(label: string): string {
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="480" height="200" viewBox="0 0 480 200">` +
    `<rect width="480" height="200" fill="#ecebe8"/>` +
    `<text x="240" y="104" font-family="ui-monospace, Menlo, monospace" font-size="11" fill="#8a8a8a" text-anchor="middle">${escapeXml(label)}</text>` +
    `</svg>`
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}

export function createFakeApi(options: FakeApiOptions = {}): FakeRendererApi {
  const instances = options.instances ?? DEFAULT_INSTANCES
  const now = options.now ?? (() => new Date())
  const latency = options.latency ?? 0
  const later = <T>(value: T): Promise<T> => new Promise((resolve) => setTimeout(() => resolve(value), latency))

  const acts: Act[] = []
  const uploads: FakeRendererApi['uploads'] = new Map()
  const searches: string[] = []
  const messages: FakeRendererApi['messages'] = []
  const listeners = new Map<string, Set<(e: SessionEvent) => void>>()
  const threads = new Map<string, string>()
  let sessionCount = 0

  const emit = (id: string, event: SessionEvent) => {
    for (const fn of listeners.get(id) ?? []) fn(event)
  }

  return {
    acts,
    uploads,
    searches,
    messages,

    search(q) {
      searches.push(q)
      const needle = q.trim().toLowerCase()
      const hits = instances.filter((i) => !needle || i.title.toLowerCase().includes(needle) || i.id.toLowerCase().includes(needle))
      return later(hits.slice(0, 20))
    },

    upload(file, pageId) {
      const d = now()
      const type = file.type || 'application/octet-stream'
      const named = 'name' in file && typeof file.name === 'string' ? /\.([A-Za-z0-9]+)$/.exec(file.name)?.[1]?.toLowerCase() : undefined
      const ext = EXT[type] ?? named ?? 'bin'
      let name = ''
      do name = Math.floor(Math.random() * 0xffffff).toString(16).padStart(6, '0')
      while ([...uploads.keys()].some((k) => k.endsWith(`/${name}.${ext}`)))
      const path = `files/${d.getFullYear()}-${pad(d.getMonth() + 1)}/${name}.${ext}`
      const url = typeof URL.createObjectURL === 'function' ? URL.createObjectURL(file) : placeholderImage(path)
      uploads.set(`${pageId}\u0000${path}`, { pageId, blob: file, url })
      return later(path)
    },

    fileUrl(pageId, relPath) {
      if (/^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(relPath)) return relPath
      return uploads.get(`${pageId}\u0000${relPath}`)?.url ?? placeholderImage(relPath)
    },

    act(fields) {
      const d = now()
      const day = localIso(d).slice(0, 10)
      const n = acts.filter((a) => a.id.startsWith(`${day}.`)).length + 1
      const act: Act = { actor: 'principal', via: 'writer@dev', ...fields, id: `${day}.${n}`, t: localIso(d), op: String(fields.op ?? 'unknown') }
      acts.push(act)
      return later(act)
    },

    sessions: {
      start(req: SessionStartRequest) {
        sessionCount += 1
        const d = now()
        // As the daemon would name it; the slug stands in for the context's folder name.
        const slug = (req.context ?? req.project ?? 'personal.main').replace(/^[^.]+\./, '')
        const session_id = `session.${slug}.${localIso(d).slice(0, 10)}-${pad(sessionCount, 3)}`
        const thread = `fake-thread-${sessionCount}`
        threads.set(session_id, thread)
        setTimeout(() => {
          emit(session_id, { kind: 'text', thread, data: { text: `(fake ${req.host}) ${req.prompt}` } })
          emit(session_id, { kind: 'turn_end', thread, data: {} })
        }, latency)
        return later({ session_id, thread })
      },
      message(id, text, attach) {
        messages.push({ sessionId: id, text, ...(attach ? { attach } : {}) })
        const thread = threads.get(id) ?? 'fake-thread'
        setTimeout(() => {
          emit(id, { kind: 'text', thread, data: { text: `echo: ${text}` } })
          emit(id, { kind: 'turn_end', thread, data: {} })
        }, latency)
        return later(undefined)
      },
      stop(id) {
        emit(id, { kind: 'turn_end', thread: threads.get(id) ?? 'fake-thread', data: { status: 'interrupted' } })
        return later(undefined)
      },
      answer() {
        return later(undefined)
      },
      subscribe(id, onEvent) {
        const set = listeners.get(id) ?? new Set()
        set.add(onEvent)
        listeners.set(id, set)
        return () => set.delete(onEvent)
      },
    },
  }
}
