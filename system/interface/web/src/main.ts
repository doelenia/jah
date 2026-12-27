// Jah's web app: the shell around the renderers.
//
// Served by the daemon, it speaks to the daemon's API with the UI cookie. Under
// `npm run dev` it runs on the mock daemon (`src/mock/`) unless `?api=http`;
// the built app always uses the daemon. Dev-only parameters:
//   ?now=2026-12-23T09:00:00-03:00   the mock's clock (a day with no Now page yet)
//   ?demo=0                          no extra suggestions beyond the fixture's
//   ?device=mac                      the device acts name

import './styles/base.css'
import { createHttpApi } from './api/http'
import type { ShellApi } from './api/types'
import { mountShell, type Shell } from './shell/shell'

declare global {
  interface Window {
    __jah?: { shell: Shell; api: ShellApi; mock?: unknown }
  }
}

const app = document.getElementById('app')!
const params = new URLSearchParams(location.search)

async function boot(): Promise<void> {
  if (import.meta.env.DEV && params.get('api') !== 'http') {
    const { mountMockShell } = await import('./dev/mock-shell')
    window.__jah = mountMockShell(app, params)
    return
  }
  const api = createHttpApi()
  const shell = mountShell(app, { api })
  window.__jah = { shell, api }
  await shell.ready
}

boot().catch((error) => console.error('jah: the shell did not start', error))
