// The shell on the mock daemon, for `npm run dev`: the real client over the
// mock's fetch and WebSocket, the fixture's clock and device, and a strip at
// the foot of the navigator to play Jah's side (a suggestion, an open).

import { createHttpApi } from '../api/http'
import type { ShellApi } from '../api/types'
import { createMockDaemon, FIXTURE_DEVICE, FIXTURE_OFFSET, type MockDaemon } from '../mock'
import { mountShell, type Shell } from '../shell/shell'
import { isoWithOffset } from '../util/time'
import './mock-shell.css'

export function mountMockShell(app: HTMLElement, params: URLSearchParams): { shell: Shell; api: ShellApi; mock: MockDaemon } {
  const start = params.get('now') ? Date.parse(params.get('now')!) : NaN
  const made = Date.now()
  const mock = createMockDaemon({
    latency: 40,
    streamDelay: 160,
    demoSuggestions: params.get('demo') !== '0',
    ...(Number.isFinite(start) ? { now: () => new Date(start + (Date.now() - made)) } : {}),
  })
  const api = createHttpApi({ fetch: mock.fetch, WebSocket: mock.WebSocket, fileUrl: mock.fileUrl })
  const device = params.get('device') || FIXTURE_DEVICE
  const shell = mountShell(app, { api, device, now: mock.now, iso: (d) => isoWithOffset(d, FIXTURE_OFFSET) })

  void shell.ready.then(() => {
    const strip = document.createElement('div')
    strip.className = 'dev-strip jah-chrome'
    strip.append(document.createTextNode('mock'))
    const button = (label: string, fn: () => Promise<unknown>) => {
      const b = document.createElement('button')
      b.type = 'button'
      b.className = 'btn btn-sub'
      b.textContent = label
      b.addEventListener('click', () => void fn().catch((e) => console.error('mock:', e)))
      strip.append(b)
    }
    button('jah suggests', async () => {
      const view = shell.main.view
      if (!view?.id || view.type !== 'type.page') return
      const block = /\^([a-z0-9]{4})\s*$/m.exec(view.content ?? '')?.[1]
      await mock.agent.act(
        block
          ? { via: 'claude-code', op: 'suggest', at: `${view.id}#^${block}`, act: { op: 'insert', at: `${view.id}#^${block}`, after: 'a line Jah would add here' }, why: 'From the mock: one more line here.' }
          : { via: 'claude-code', op: 'suggest', at: `${view.id}#title`, act: { op: 'edit', at: `${view.id}#title`, before: view.fields.title ?? null, after: `${String(view.fields.title ?? '')} (renamed)` }, why: 'From the mock: a new title.' },
      )
    })
    button('jah opens context', () => mock.agent.act({ via: 'claude-code', op: 'open', at: 'context.demo', view: `${shell.device}.side` }))
    shell.navigator.el.after(strip)
  })

  return { shell, api, mock }
}
