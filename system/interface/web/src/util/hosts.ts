// The chat hosts' names, and the line that signs one in. The host signs in by
// itself, in the browser: Jah opens its page and waits, and never sees a password.

import type { ChatHost, HostsApi } from '../renderers/types'

export const HOST_TITLES: Record<ChatHost['host'], string> = { codex: 'Codex', 'claude-code': 'Claude Code' }

export const SIGN_IN_POLL_MS = 1500

/**
 * "Claude Code is not signed in on this Mac · sign in". The button opens the
 * host's sign-in page; the line follows it, and calls `done` once it is signed in.
 */
export function signInLine(host: ChatHost['host'], hosts: HostsApi, done: () => void, pollMs = SIGN_IN_POLL_MS): HTMLElement {
  const line = document.createElement('div')
  line.className = 'sign-in jah-chrome'
  const text = document.createElement('span')
  const button = document.createElement('button')
  button.type = 'button'
  button.className = 'btn btn-main sign-in-button'
  line.append(text, button)
  const say = (words: string, press: string) => {
    text.textContent = words
    button.textContent = press
    button.disabled = false
  }
  say(`${HOST_TITLES[host]} is not signed in on this Mac.`, 'sign in')

  let turn = 0
  const follow = async (mine: number) => {
    let left = false // drawn once, then taken away: nobody waits any more
    while (mine === turn && !left) {
      await new Promise((r) => setTimeout(r, pollMs))
      left = !line.isConnected
      if (left || mine !== turn) return
      const now = (await hosts.list().catch(() => [])).find((h) => h.host === host)
      if (mine !== turn || !now) continue
      if (now.signed_in) {
        turn++
        line.replaceChildren(text)
        text.textContent = `${HOST_TITLES[host]} is signed in.`
        done()
        return
      }
      if (!now.signing_in) {
        turn++
        say(`${HOST_TITLES[host]} is still not signed in.`, 'try again')
      }
    }
  }
  button.addEventListener('click', () => {
    const mine = ++turn
    button.disabled = true
    hosts.signIn(host).then(
      () => {
        if (mine !== turn) return
        say(`Finish signing in on the page that opened in your browser. This line changes when it is done.`, 'open it again')
        void follow(mine)
      },
      (e: unknown) => say(`The sign-in page did not open: ${e instanceof Error ? e.message : String(e)}`, 'try again'),
    )
  })
  return line
}
