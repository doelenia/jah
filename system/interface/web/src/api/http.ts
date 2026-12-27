// The client for the daemon API (`system/interface/api.md`): a `RendererApi`
// for the renderers plus the shell's own routes.
//
// - The UI credential is the `jah_ui_<port>` cookie, which `GET /open?key=` set. The
//   browser sends it on every same-origin request and on `/ws`; this client
//   never sees it and never sends an `Authorization` header.
// - `/ws?role=ui` opens with the first subscriber, closes with the last, and
//   reconnects after a drop (500 ms, doubling, at most 10 s). Clients send nothing.
// - Every error rejects with an `ApiError` carrying the status and the body
//   (`{error, issues?, hash?}`).

import type { Act, ChatHost, InstanceView, SearchHit, SessionEvent, SessionStartRequest, SessionStarted } from '../renderers/types'
import {
  ApiError,
  type Current,
  type DocumentFile,
  type ErrorBody,
  type NewPage,
  type PageCreated,
  type PageFile,
  type SessionState,
  type ShellApi,
  type ShellEvent,
  type Tree,
} from './types'

/** The part of a WebSocket the client uses, so tests and the mock can stand in. */
export type WebSocketLike = {
  onopen: ((ev: unknown) => void) | null
  onmessage: ((ev: { data: unknown }) => void) | null
  onclose: ((ev: unknown) => void) | null
  onerror: ((ev: unknown) => void) | null
  close(): void
}

export type WebSocketFactory = new (url: string) => WebSocketLike

export type HttpApiOptions = {
  /** Prefix for every route (default '', the page's own origin, which is the daemon's). */
  base?: string
  /** The fetch to use (default the page's). */
  fetch?: (input: string, init?: RequestInit) => Promise<Response>
  /** The WebSocket to use (default the page's). */
  WebSocket?: WebSocketFactory
  /** The `/ws?role=ui` URL (default from `location`). */
  wsUrl?: string
  /** Override how a page's file is shown (the mock gives object URLs). */
  fileUrl?: (pageId: string, relPath: string) => string
  /** Reconnect delays in ms. */
  reconnect?: { min: number; max: number }
}

const ABSOLUTE_URL = /^(?:[a-z][a-z0-9+.-]*:|\/\/)/i

function defaultWsUrl(base: string): string {
  if (/^https?:/i.test(base)) return `${base.replace(/^http/i, 'ws').replace(/\/$/, '')}/ws?role=ui`
  const loc = globalThis.location
  const proto = loc?.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${loc?.host ?? '127.0.0.1'}${base.replace(/\/$/, '')}/ws?role=ui`
}

function query(params: Record<string, string | number | undefined>): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v))
  const s = q.toString()
  return s ? `?${s}` : ''
}

function fileName(file: File | Blob): string {
  if ('name' in file && typeof file.name === 'string' && file.name) return file.name
  const ext = (file.type.split('/')[1] ?? 'bin').replace(/\+.*$/, '')
  return `pasted.${ext}`
}

export function createHttpApi(options: HttpApiOptions = {}): ShellApi {
  const base = options.base ?? ''
  const doFetch = options.fetch ?? ((input: string, init?: RequestInit) => globalThis.fetch(input, init))
  const Socket = options.WebSocket ?? (globalThis.WebSocket as unknown as WebSocketFactory | undefined)
  const wsUrl = options.wsUrl ?? defaultWsUrl(base)
  const delays = options.reconnect ?? { min: 500, max: 10_000 }

  async function call<T>(method: string, path: string, body?: unknown, extra: RequestInit = {}): Promise<T> {
    const init: RequestInit = { method, credentials: 'same-origin', ...extra }
    if (body !== undefined && !(body instanceof FormData)) {
      init.headers = { 'Content-Type': 'application/json' }
      init.body = JSON.stringify(body)
    } else if (body !== undefined) {
      init.body = body
    }
    const res = await doFetch(`${base}${path}`, init)
    const text = res.status === 204 ? '' : await res.text()
    let data: unknown
    if (text) {
      try {
        data = JSON.parse(text)
      } catch {
        data = undefined
      }
    }
    if (!res.ok) {
      const err: ErrorBody =
        data && typeof data === 'object' && typeof (data as ErrorBody).error === 'string'
          ? (data as ErrorBody)
          : { error: text || res.statusText || 'request failed' }
      throw new ApiError(res.status, err)
    }
    return data as T
  }

  // --- /ws?role=ui

  const listeners = new Set<(event: ShellEvent) => void>()
  let socket: WebSocketLike | null = null
  let retry: ReturnType<typeof setTimeout> | null = null
  let delay = delays.min
  let closed = false

  const dispatch = (event: ShellEvent) => {
    for (const fn of [...listeners]) {
      try {
        fn(event)
      } catch (error) {
        console.error('jah: event listener failed', error)
      }
    }
  }

  const connect = () => {
    if (socket || closed || !Socket || !listeners.size) return
    const ws = new Socket(wsUrl)
    socket = ws
    ws.onopen = () => {
      delay = delays.min
      dispatch({ type: 'connection', state: 'open' })
    }
    ws.onmessage = (ev) => {
      if (typeof ev.data !== 'string') return
      let frame: unknown
      try {
        frame = JSON.parse(ev.data)
      } catch {
        return
      }
      if (frame && typeof frame === 'object' && typeof (frame as { type?: unknown }).type === 'string') dispatch(frame as ShellEvent)
    }
    ws.onerror = () => {}
    ws.onclose = () => {
      if (socket !== ws) return
      socket = null
      dispatch({ type: 'connection', state: 'closed' })
      if (closed || !listeners.size) return
      retry = setTimeout(() => {
        retry = null
        connect()
      }, delay)
      delay = Math.min(delay * 2, delays.max)
    }
  }

  const disconnect = () => {
    if (retry) clearTimeout(retry)
    retry = null
    const ws = socket
    socket = null
    ws?.close()
  }

  const subscribe = (onEvent: (event: ShellEvent) => void) => {
    listeners.add(onEvent)
    connect()
    return () => {
      listeners.delete(onEvent)
      if (!listeners.size) disconnect()
    }
  }

  return {
    // --- RendererApi

    search(q: string) {
      return call<SearchHit[]>('GET', `/api/search${query({ q })}`)
    },

    async upload(file: File | Blob, pageId: string) {
      const form = new FormData()
      form.append('page_id', pageId)
      form.append('file', file, fileName(file))
      const { path } = await call<{ path: string }>('POST', '/api/files', form)
      return path
    },

    fileUrl(pageId: string, relPath: string) {
      if (ABSOLUTE_URL.test(relPath)) return relPath
      if (options.fileUrl) return options.fileUrl(pageId, relPath)
      return `${base}/api/file${query({ page_id: pageId, path: relPath })}`
    },

    act(fields: Record<string, unknown>) {
      // keepalive: a `view` act is often written as the page goes away.
      return call<Act>('POST', '/api/act', { fields }, { keepalive: true })
    },

    sessions: {
      start(req: SessionStartRequest) {
        return call<SessionStarted>('POST', '/api/sessions', req)
      },
      async message(id: string, text: string, attach?: string[]) {
        await call('POST', `/api/sessions/${encodeURIComponent(id)}/messages`, attach ? { text, attach } : { text })
      },
      async stop(id: string) {
        await call('POST', `/api/sessions/${encodeURIComponent(id)}/stop`, {})
      },
      async answer(id: string, requestId: string, allow: boolean) {
        await call('POST', `/api/sessions/${encodeURIComponent(id)}/approvals/${encodeURIComponent(requestId)}`, { allow })
      },
      subscribe(id: string, onEvent: (event: SessionEvent) => void) {
        return subscribe((e) => {
          if (e.type === 'session' && e.session_id === id) onEvent(e.event)
        })
      },
      get(id: string) {
        return call<SessionState>('GET', `/api/sessions/${encodeURIComponent(id)}`)
      },
    },

    hosts: {
      async list() {
        return (await call<{ hosts: ChatHost[] }>('GET', '/api/hosts')).hosts
      },
      async signIn(host: ChatHost['host']) {
        await call('POST', `/api/hosts/${encodeURIComponent(host)}/sign-in`, {})
      },
    },

    // --- the shell's routes

    tree() {
      return call<Tree>('GET', '/api/tree')
    },
    instance(address: string) {
      return call<InstanceView>('GET', `/api/instance${query({ address })}`)
    },
    page(id: string) {
      return call<PageFile>('GET', `/api/page${query({ id })}`)
    },
    savePage(id: string, markdown: string, baseHash: string | null, view?: string) {
      const body = view ? { id, markdown, base_hash: baseHash, view } : { id, markdown, base_hash: baseHash }
      // keepalive lets a save sent as the page closes finish; browsers refuse it above 64 KB.
      const small = new TextEncoder().encode(JSON.stringify(body)).length < 60_000
      return call<{ hash: string }>('PUT', '/api/page', body, { keepalive: small })
    },
    createPage(page: NewPage) {
      return call<PageCreated>('POST', '/api/pages', page)
    },
    document(address: string) {
      return call<DocumentFile>('GET', `/api/document${query({ address })}`)
    },
    current() {
      return call<Current>('GET', '/api/current')
    },
    activity(since?: string) {
      return call<Act[]>('GET', `/api/activity${query({ since })}`)
    },
    session(id: string) {
      // Kept for the shell; the renderers reach the same route as `sessions.get`.
      return call<SessionState>('GET', `/api/sessions/${encodeURIComponent(id)}`)
    },
    subscribe,
    close() {
      closed = true
      listeners.clear()
      disconnect()
    },
  }
}
