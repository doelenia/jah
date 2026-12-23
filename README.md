# Jah

A local-first, AI-native personal OS. Jah turns repeated work into stable, preference-aware automation through typed instances, context compilation, sessions, traces, and local improvement proposals.

The **system** in `system/` is shared and versioned on GitHub. Your **principal** — `users/<id>/` — stays on your machine and private.

Current system version: **0.8.3** (see [system/release/VERSION](system/release/VERSION)).

## What you get from GitHub

- `system/` — declared layers: agent protocol, bootstrap, engines, release (`system/instance.yaml`)
- `LICENSE` — MIT license
- `CONTRIBUTING.md` — issues and pull requests
- `.gitignore` — keeps principals local
- This `README.md`

## Quick start

1. **Clone** this repository.
2. **Bootstrap** a principal:
   ```bash
   python3 system/release/scripts/init_jah.py <your-id>
   ```
   Init scaffolds types, registry, personal scope, and `knowledge-base/` automatically.
3. **Install** Python deps: `pip install -r requirements.txt` in a virtualenv.
4. **Read** [system/agent/protocol.md](system/agent/protocol.md) and [system/bootstrap/SETUP.md](system/bootstrap/SETUP.md).

## How to use Jah

Every task runs in a **session** under a project.

```bash
# Create a session
python3 system/engines/cli.py new-session users/<id>/projects/<project> "Your goal"

# Compile context
python3 system/engines/cli.py compile-context users/<id>/projects/<project>/sessions/YYYY-MM-DD-NNN
```

Work inside the session folder. End with `output.md`, `evaluation.md`, `trace.md`, and `patch.md`.

Full workflow: [system/agent/protocol.md](system/agent/protocol.md) · Session lifecycle: [system/agent/session_lifecycle.md](system/agent/session_lifecycle.md)

## Recent updates

<!-- recent-updates:start -->
### 0.8.3 (2026-12-23)
- Interface v1, J2: shared names (activity, addresses, pages, interfaces, permissions engines; daemon app, bus, auth; chat runner contract), JAH_ROOT and JAH_NOW, the test fixture and runner; stubs answer not built yet

### 0.8.2 (2026-12-23)
- Interface v1, J1: the interface protocol (system/agent/interface.md) and the daemon API (system/interface/api.md), marked being built

### 0.8.1 (2026-10-19)
- Feedback is diagnose-and-propose: one Decision bullet on the agent adapters; make the change only when the turn asks for it or the fix is too small to confirm

### 0.8.0 (2026-10-15)
- Agency contract: the principal's current intention outranks task files, rules, and agent judgment
- Suggestion versus warning: an ordinary intention mismatch is done and noted; a hard-to-undo or low-confidence mismatch waits once
- Decision bullets are injected verbatim into the Cursor rule, CLAUDE.md, compiled context, and resolve-rules
- A provider refusal is reported as a provider block and is not retried; a clear request that names a standing contract is the approval

### 0.7.3 (2026-10-11)
- Connector route map: users/<id>/connectors/routes.yaml records every route per service and host (repo MCP, user MCP, host connector, native CLI, direct API, browser) with preferred_on, discover, and auth hints
- Availability rule: agents check the route map and try the preferred route for their host before reporting a service unavailable; a host auth notice about one MCP server name is not the service
- New engine command check-connectors: validates the route map and flags drift against .mcp.json, .cursor/mcp.json, ~/.cursor/mcp.json; compiled context renders a Connector Routes table
- Versioning: patch by default; minor/major only on the principal's explicit instruction (bump_release.py requires --principal-approved)
<!-- recent-updates:end -->

Full history: [system/release/CHANGELOG.md](system/release/CHANGELOG.md).

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

System changes live in `system/` and ship via GitHub pull request.

**Before every commit** that changes tracked public files, bump the version and add a changelog entry:

```bash
python3 system/release/scripts/bump_release.py --bump patch -m "Short summary of the change"
python3 system/release/scripts/check_release.py   # optional guard
```

Details: [system/release/versioning.md](system/release/versioning.md) · Improvement path: [system/agent/improvement_protocol.md](system/agent/improvement_protocol.md)

## License

[MIT](LICENSE). Copyright (c) 2026 Allen Chen.

The license covers the files in this repository. A principal under `users/<id>/` stays on your machine and is not part of this public tree.
