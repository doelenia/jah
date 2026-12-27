# Interface Layer

Human-facing Jah surfaces: the local daemon, the web app the principal writes in, and the bridges that let chat hosts (Claude Code, Codex) see and act on what the principal is doing.

> **Tested so far** (2026-12-26): on fixture copies, and end to end on a migrated copy of a principal's Jah with a real Codex and a real Claude Code. The hooks and the MCP server come as samples: connecting a host is a step the principal takes (below). Signing a host in is too: the interface opens the host's own sign-in page when it is signed out.

## The rule

Interface code calls the engines (`system/engines/`, through `cli.py` or by importing their modules). It never copies protocol logic. The daemon is Python for this reason: it imports the engines instead of rewriting them.

It never builds a path from folder names either. Where a thing lives comes from declarations, through `system/engines/layout.py` and the id index; the web app sends ids and addresses, and creates pages with `POST /api/pages`.

Agent guidance stays in `system/agent/`. The protocol this layer follows is `system/agent/interface.md`; the daemon's API is `api.md` here.

## Layer map

| Path | What it is |
|------|------------|
| `daemon/` | `jah serve`: one local process on `127.0.0.1`. Watches the principal's declared files, writes acts, keeps `current.yaml`, serves the web app, the world and session API, and `/ws`. Writes `daemon.json` in the machine folder (`env.machine_dir()`), outside the repo. Run as `python3 system/interface/daemon/serve.py` |
| `mcp_server/` | The MCP server, over stdio: `jah_activity`, `jah_act` and `jah_list_items` for Claude Code and Codex; with `--channel`, a Claude Code channel that receives messages from the interface |
| `hooks/` | Chat host hooks: `UserPromptSubmit` adds a note of the principal's recent activity at each prompt; `PostToolUse` attributes Jah's file writes. Sample configs, never installed from here |
| `chat/` | Runners that hold a chat: `codex app-server` and `claude -p --resume`, behind one `Runner` interface; `account.py` asks a host whether it is signed in and starts its own sign-in |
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

## Always on

Once the environment is there, nobody has to start the interface: Jah checks it first and starts it when it is off (`system/agent/interface.md`, Always on).

```bash
python3 system/engines/cli.py check-interface --open
```

says where it is and opens it in the browser, signed in. The first start builds the web app, which takes a moment. The machine folder (`env.machine_dir()`) keeps `serve.log` (what the running one printed) and `interface.json` (its port and the signed-in browsers; delete it with the interface off to sign them all out). `JAH_INTERFACE=off` keeps Jah from starting it, as in the tests.

## Run the daemon by hand

For work on the daemon itself. It runs only on the new layout (`system/agent/storage_rules.md`). Try it on a copy, never on a real principal's files:

```bash
T=$(mktemp -d)/root && cp -R system/tests/fixtures/root-v1 "$T" && ln -s "$PWD/system" "$T/system"
```

```bash
JAH_ROOT="$T" JAH_STATE="$T/.state" system/interface/.venv/bin/python system/interface/daemon/serve.py
```

It prints a one-time link and opens it in the browser; the link sets the web app's cookie once (`api.md`, Credentials). What it does at start, in order:

- checks the environment (it re-runs itself with `.venv`'s Python when the Python it was given lacks the packages), a `jah.yaml` naming a principal, the new layout, and that no daemon already runs for this Jah;
- refuses a real principal checkout (`JAH_ROOT` unset and `jah.yaml` naming a principal whose folder exists) unless `--allow-real-jah` is given;
- builds `web/dist/` when it is missing or from another system version (`--no-build` skips it);
- rebuilds `current.yaml` from the record (keeping `seen`), refreshes every context's `items.yaml`, and watches the declared files;
- writes `daemon.json` (`{port, pid, agent_token, started}`, mode 0600) to the machine folder, `env.machine_dir()`, never under `users/`.

Kill it at any time and nothing is lost: every act is on disk before its answer, and the next start rebuilds from files. Ctrl-C or SIGTERM stops it cleanly and removes `daemon.json`. An open page says that Jah is not answering, keeps what the principal writes, and sends it when Jah is back. A browser stays signed in after a restart. A file changed on disk while the daemon is off is kept, but makes no act.

| Option | What it does |
|--------|--------------|
| `--port N` | listen on `127.0.0.1:N` (default: the port it had last time; the first time 5240, or the next free one). When its own port is taken, it uses another for that run; clients read it from `daemon.json` |
| `--background` | how `check-interface` starts it: print no link, and open one only while no browser is signed in |
| `--no-browser` | print the link without opening it |
| `--allow-real-jah` | serve a real principal checkout |
| `--no-build` | do not build `web/dist/` |
| `--device NAME` | the machine's short name in `writer@<device>` (default: `JAH_DEVICE`, else the host name) |
| `--watch auto\|fsevents\|kqueue\|polling` | how files are watched (default: `JAH_WATCH_OBSERVER`, else `auto`: one recursive FSEvents watch on macOS, one watch per declared folder elsewhere) |
| `--debounce S` | seconds the watcher waits after a change before writing its acts (default 2) |

Inside `daemon/`: `app.py` (the app), `auth.py` (the credentials), `bus.py` (events), `world.py` (the worker thread every engine call runs on, and `record`: an act through `record_act`, then onto the bus), `watcher.py`, `routes_world.py` and `views.py` (the world routes, the tree and instance views), `ws.py` (`/ws`), `static.py` (the web app), `routes_interface.py` (how the interface is, and opening it), `kept.py` (its port and signed-in browsers), `serve.py`; `routes_sessions.py` (the session routes), `sessions.py` (starting, running and stopping a session on its host) and `conversation.py` (what was said in a session, kept in the machine folder across restarts).

## Connect a chat host

By hand, into the Jah root's own config files. Merge each sample into a file that exists; never replace it, since `.mcp.json` and the settings may hold the principal's other servers and permissions. Nothing here touches `~/.claude` or `~/.codex`.

| Host | File in the Jah root | Merge in |
|------|----------------------|----------|
| Claude Code | `.claude/settings.json`, `hooks` | `hooks/claude-settings.sample.json` |
| Claude Code | `.mcp.json`, `mcpServers` | `mcp_server/mcp.sample.json` |
| Codex | `.codex/hooks.json` | `hooks/codex-hooks.sample.json` |
| Codex | `.codex/config.toml` | `mcp_server/codex-config.sample.toml`, with `<JAH_ROOT>` replaced |

Then:

- **Name the server's route** in `users/<id>/setup/connectors/routes.yaml` (service `jah`, one route per host: `.mcp.json#jah`, `.codex/config.toml#jah`), and run `check-connectors`.
- **Let a session keep its thread:** the principal's session type needs the optional fields `host_thread` and `skills`, and their workflow type `skills`, as in `system/bootstrap/types/`. A migrated Jah does not get them by itself.
- **The principal answers the host's own questions:** Claude Code asks to trust the folder and to use the `jah` server; Codex loads a project's `.codex/` only once the principal trusts the project, and asks to trust each hook (`/hooks`).
- **Skills:** `python3 system/engines/cli.py export-skills` links the active skills into `.claude/skills/` and `.agents/skills/`.
- **The channel** belongs to a Claude Code window started with the flag in `mcp_server/README.md`, and takes the messages of the session that window is in. Keep it out of `.mcp.json`.

A session started from the interface runs `codex app-server` or `claude -p` in the Jah root. The programs are found on the `PATH`, else where their installers and desktop apps put them (`chat/find.py`); `JAH_CHAT_COMMAND_CODEX` and `JAH_CHAT_COMMAND_CLAUDE` name other commands.

What a session may do without asking (its requests show in the session panel, and only the principal's click answers them):

- **Claude Code** reads inside the Jah root and writes in the session's own folder. It asks for everything else: any other edit, any command that is not plain reading, the web, other servers' tools. This holds whatever the principal's Claude Code settings allow, and changes none of them: Claude Code outside Jah works as before. Their deny rules, ask rules and hooks still count here. The rule is `chat/approval.py`.
- **Codex** follows its own settings (`approval_policy` and `sandbox_mode` in `~/.codex/config.toml`).
- A Claude Code turn leaves nothing running in the background, since nobody could be asked after it.

## Tests

Python tests (`unittest`, beside their modules under `system/engines/` and `system/interface/`), always with the environment's Python:

```bash
system/interface/.venv/bin/python system/tests/run.py
```

Web tests and build:

```bash
cd system/interface/web && npm test && npm run build
```

- Tests run on a copy of a fixture made by `make_root()` in `system/tests/fixtures.py`, never on a real principal. There are two fixtures: `root-v1/` (the layout of `system/agent/storage_rules.md`) and `root-v0/` (the old layout, kept while the engines read both). `JAH_TEST_LAYOUT` (`v0` or `v1`) picks one; the suite runs under both. Tests reach a fixture only through `make_root()`, never by its folder.
- `JAH_ROOT` points the engines at another root (`jah.yaml`, `users/`, `system/agent/` are read from it); `JAH_NOW` fixes "now"; `JAH_STATE` moves the machine folder (`daemon.json`), which `make_root()` sets to a temporary folder for each test.
- From a development checkout, run only read-only commands against a real principal's Jah, with `JAH_ROOT` set to it.

## Related docs

- `system/agent/interface.md` — the protocol: activity, addresses, acts, suggestions, interfaces
- `api.md` — the daemon API
- `system/engines/README.md` — the engines and their commands
