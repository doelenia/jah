# Jah

A local-first, AI-native personal OS. Jah turns repeated work into stable, preference-aware automation through typed instances, context compilation, sessions, traces, and local improvement proposals.

The **system** in `system/` is shared and versioned on GitHub. Your **principal** — `users/<id>/` — stays on your machine and private.

Current system version: **0.8.16** (see [system/release/VERSION](system/release/VERSION)).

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
3. **Install** Python deps: `pip install -r requirements.txt` in a virtualenv.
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
### 0.8.16 (2026-12-24)
- Storage switch S3 (web): the web app builds no path; POST /api/pages in the client and the mock (idempotent Now page); tree nodes carry kind, in and virtual; the project of an instance comes from in; mock, fixtures, dev pages and tests on the new layout and session ids

### 0.8.15 (2026-12-24)
- Storage switch S2 (bootstrap and docs): new principals get the new layout (items.seed, setup.seed, registry seed with items, setup, knowledge, act, issue); init_jah.py refuses an existing principal, honours JAH_ROOT and never deletes; every agent doc, interface.md, api.md (tree, POST /api/pages, session ids, daemon.json), READMEs, CLAUDE.md and the Cursor rule describe the new layout

### 0.8.14 (2026-12-24)
- Storage switch S1 (ground): layout.py finds every place through declarations on both layouts; new and changed type schemas (items, setup, knowledge, act, issue; role: context); fixtures root-v0 and root-v1 with old-layout-only markers; list-items and rebuild-links; machine_dir outside the repo

### 0.8.13 (2026-12-23)
- Interface v1, step 1 integration: sessions addressed by path, ranges in code points, range addresses are content, optional act fields, note cut rule, since as a position, device in /api/current, directory items in /api/instance, only pages saved in v1

### 0.8.12 (2026-12-23)
- Interface v1, J8: the reader (pages and documents, sanitized links and images), collection (list, table, board), fields and session (streamed replies, approvals by click, stop, the Claude Code resume hint) renderers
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
