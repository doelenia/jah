# Interface Layer

Human-facing Jah surfaces: the local daemon, the web app the principal writes in, and the bridges that let chat hosts (Claude Code, Codex) see and act on what the principal is doing.

> **Being built; nothing to run yet.** The parts below are being added one by one. Until they land, the commands here either do not exist yet or answer "not built yet" with exit code 2. Nothing in this folder is a working surface yet.

## The rule

Interface code calls the engines (`system/engines/`, through `cli.py` or by importing their modules). It never copies protocol logic. The daemon is Python for this reason: it imports the engines instead of rewriting them.

Agent guidance stays in `system/agent/`. The protocol this layer follows is `system/agent/interface.md`; the daemon's API is `api.md` here.

## Layer map

| Path | What it is |
|------|------------|
| `daemon/` | `jah serve`: one local process on `127.0.0.1`. Watches the principal's declared files, writes acts, keeps `current.yaml`, serves the web app, the world and session API, and `/ws`. Run as `python3 system/interface/daemon/serve.py` |
| `mcp_server/` | The MCP server, over stdio: `jah_activity` and `jah_act` for Claude Code and Codex; with `--channel`, a Claude Code channel that receives messages from the interface |
| `hooks/` | Chat host hooks: `UserPromptSubmit` adds a note of the principal's recent activity at each prompt; Claude Code's `PostToolUse` attributes Jah's file writes. Sample configs, never installed from here |
| `chat/` | Runners that hold a chat: `codex app-server` and `claude -p --resume`, behind one `Runner` interface |
| `web/` | The web app (TypeScript, Vite, Vitest; no UI framework): the shell, the renderers in `src/renderers/<name>/` (`writer`, `reader`, `collection`, `fields`, `session`), and the page format in `src/markdown/` |
| `api.md` | The daemon's routes, credentials and events |
| `requirements.txt` | The Python packages: `PyYAML`, `aiohttp`, `watchdog`, `mcp` |

The engines this layer calls: `system/engines/activity/`, `addresses/`, `pages/`, `interfaces/`, `permissions/`. No folder here may share a name with an installed Python package (hence `mcp_server/`, not `mcp/`).

## Environment

Python runs in `system/interface/.venv/`, which git ignores. From the repository root:

```bash
python3 -m venv system/interface/.venv
```

```bash
system/interface/.venv/bin/pip install -r system/interface/requirements.txt
```

The web app needs Node 20.11 or newer:

```bash
cd system/interface/web && npm ci
```

Never commit `.venv/`, `node_modules/`, `dist/` or `__pycache__/`. `serve.py` builds `web/dist/` when it is missing.

## Tests

Python tests (`unittest`, beside their modules under `system/engines/` and `system/interface/`), always with the environment's Python:

```bash
system/interface/.venv/bin/python system/tests/run.py
```

Web tests and build:

```bash
cd system/interface/web && npm test && npm run build
```

- Tests run on a copy of the fixture in `system/tests/fixtures/root/`, made by `make_root()` in `system/tests/fixtures.py`, never on a real principal.
- `JAH_ROOT` points the engines at another root (`jah.yaml`, `users/`, `system/agent/` are read from it); `JAH_NOW` fixes "now".
- From a development checkout, run only read-only commands against a real principal's Jah, with `JAH_ROOT` set to it.

## Related docs

- `system/agent/interface.md` — the protocol: activity, addresses, acts, suggestions, interfaces
- `api.md` — the daemon API
- `system/engines/README.md` — the engines and their commands
