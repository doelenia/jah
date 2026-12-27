# MCP server

Jah's MCP server over stdio, for Claude Code and Codex. `server.py` speaks MCP (the `mcp` SDK); `tools.py` holds what the tools do, calling the engines. Spec: `system/agent/interface.md` §6 and §7; daemon routes: `system/interface/api.md`.

```bash
system/interface/.venv/bin/python system/interface/mcp_server/server.py --host claude-code [--channel]
system/interface/.venv/bin/python system/interface/mcp_server/server.py --host codex
```

## Tools

| Tool | What it does |
|------|--------------|
| `jah_activity(since?, cap?, format?)` | The prompt note's content in full: the current view and selection, then the acts after `since` (an act id, read as a position; today's without it), grouped by instance. `format: "lines"` gives the record lines. Read-only; never moves `seen`. |
| `jah_act(fields)` | Makes an act as Jah: `actor: jah`, `via` the `--host`. Only `AGENT_OPS` (`open`, `close`, `suggest`, `message`). A change op (`edit`, `insert`, `move`, `delete`, …) on a target where `permissions.requires_approval` is true goes in as a `suggest` of that change, with its `why`; on any other target it is refused (write the file; the write hook attributes it). `accept`, `reject` and `answer` are always refused. `session` defaults to `$JAH_SESSION`. |
| `jah_list_items(context, type?)` | What is linked to a context (`layout.linked_items`). Read-only. |
| `reply(session_id, text)` | With `--channel` only: a `message` act on that session, so the interface sees the answer. |

While the daemon runs, acts go through `POST /api/act` with the agent credential from `daemon.json` (in `env.machine_dir()`); with the daemon off, or a `daemon.json` whose daemon is gone, they are written through the engines (`activity.current.record_act`).

## The Claude Code channel (`--channel`)

- Declares `experimental["claude/channel"]` and never `claude/channel/permission`: the permission relay stays off.
- Serves the MCP handshake era only (`initialize`), because Claude Code does not register a channel server that negotiates revision 2026-07-28. Without `--channel` the server answers both eras.
- After the handshake it connects to the daemon's `/ws?role=channel&host=claude-code` with the agent credential, saying which conversation its window is in (`thread` from `CLAUDE_CODE_SESSION_ID`, which Claude Code sets, and `session` from `JAH_SESSION`), and turns each `deliver` event into one `notifications/claude/channel` (`content` the text, `meta.session_id`). It retries while it runs, since the daemon may start, stop or restart.
- Claude Code loads a development channel only when started with `--dangerously-load-development-channels server:<name>`. A session started without it drops channel notifications silently, while the daemon would still count the server as a channel and send it messages. So keep `--channel` out of `.mcp.json` and load the channel server only for a session started with the flag:

```bash
claude --resume <thread> --mcp-config system/interface/mcp_server/channel.mcp.sample.json --dangerously-load-development-channels server:jah-channel
```

- `<thread>` is the session's conversation: the panel shows it in "continue in Claude Code", and the session's `instance.yaml` keeps it as `host_thread`.
- The window takes the messages of the session it is in and no other: the one whose conversation it resumed, or the one named by `JAH_SESSION` when it was started. A message to any other session runs `claude -p` on that session's own conversation. When two windows are in one session, the newest gets the message.
- The window is known by the conversation it started with. After `/clear`, or a `/resume` of another conversation inside it, it still takes the first one's messages; `--continue` may not be recognized. Close it and start it again with `--resume <thread>`.

- Started this way, Claude Code 2.1.358 prints "server:jah-channel · no MCP server configured with that name", although the channel works: a message sent from the session panel arrives. To check it, look for "Channel notifications registered" in Claude Code's log for the server (macOS: `~/Library/Caches/claude-cli-nodejs/<folder>/mcp-logs-jah-channel/`).
- Claude Code asks before its first `reply`: `jah-channel` is a server of its own, so a rule that allows `mcp__jah` does not cover it. Until the principal answers in that window, the session panel shows no reply. The principal can allow it there for good, or add `mcp__jah-channel__reply` to `permissions.allow`.

## Samples (never installed from here)

| File | For |
|------|-----|
| `mcp.sample.json` | The Jah root's `.mcp.json` (Claude Code): the `jah` server, tools only |
| `channel.mcp.sample.json` | A launch-only config for the channel: `jah-channel`, with `--channel` |
| `codex-config.sample.toml` | `[mcp_servers.jah]` for `~/.codex/config.toml` or a trusted project's `.codex/config.toml`; replace `<JAH_ROOT>` |

## Tests

`test_tools.py` (the tools, daemon off and on), `test_server.py` (the server over stdio as a subprocess, and the channel against the fake daemon), `test_samples.py` (each sample starts the server as its host would). `fake_daemon.py` is the agent's side of `api.md`, built from that file alone.
