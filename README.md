# Jah

A local-first, AI-native personal OS. Jah turns repeated work into stable, preference-aware automation through typed instances, context compilation, sessions, traces, and local improvement proposals.

The **system** in `system/` is shared and versioned on GitHub. Your **principal** — `users/<id>/` — stays on your machine and private.

Current system version: **0.8.38** (see [system/release/VERSION](system/release/VERSION)).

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
   Init writes `users/<your-id>/`: `personal/` and `projects/` (your contexts), `items/` (sessions, tasks, pages, sources, issues, knowledge, activity) and `setup/` (registry, types, interfaces, workflows, rules, preferences, connectors). It refuses if the principal already exists.
3. **Install** Python deps: `pip install -r requirements.txt` in a virtualenv. For the interface, which is on whenever Jah runs, also (with Node 20.11 or newer):
   ```bash
   python3 -m venv system/interface/.venv && system/interface/.venv/bin/pip install -r system/interface/requirements.txt
   ```
   Then `python3 system/engines/cli.py check-interface --open` opens it. To connect Claude Code or Codex: [system/interface/README.md](system/interface/README.md).
4. **Read** [system/agent/protocol.md](system/agent/protocol.md) and [system/bootstrap/SETUP.md](system/bootstrap/SETUP.md).

## How to use Jah

Every task runs in a **session** in one context: a project, or personal. Sessions live in `items/sessions/` and name their context with `in`.

```bash
# Create a session (a project name, a context id such as personal.main, or a project path)
python3 system/engines/cli.py new-session <project> "Your goal"

# Compile context
python3 system/engines/cli.py compile-context users/<id>/items/sessions/<project>.YYYY-MM-DD-NNN

# Everything linked to a context
python3 system/engines/cli.py list-items <project>
```

Where things live: something declared by an instance lives inside it; everything else lives in its type's home under `items/` or `setup/` and is linked with `in`. See [system/agent/storage_rules.md](system/agent/storage_rules.md).

Work inside the session folder. End with `output.md`, `evaluation.md`, `trace.md`, and `patch.md`.

Full workflow: [system/agent/protocol.md](system/agent/protocol.md) · Session lifecycle: [system/agent/session_lifecycle.md](system/agent/session_lifecycle.md)

## Recent updates

<!-- recent-updates:start -->
### 0.8.38 (2026-12-27)
- migrate-storage keeps files lying loose in a project's sources folder in that project's own group (items/sources/files/<slug>/), with its sensitivity mark, instead of putting them in the folder every context shares; plan counts them.

### 0.8.37 (2026-12-27)
- The interface is always on while Jah runs: checking it, and starting it when it is off, is the first thing Jah does; it keeps one address and stays signed in

### 0.8.36 (2026-12-26)
- Claude Code sessions started from the interface ask before they act, whatever the principal's Claude Code settings allow, and a message goes only to the Claude Code window that is in that session.

### 0.8.35 (2026-12-26)
- The interface works end to end with a real Codex and a real Claude Code: the session panel keeps the whole conversation, every selection in a page has an address, a placement suggestion files its line; docs as built

### 0.8.34 (2026-12-26)
- Matched Knowledge is short: summaries cut at about 1,200 characters, the session's own context first, other contexts' entries only when the goal names them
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
