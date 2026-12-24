# Jah

A local-first, AI-native personal OS. Jah turns repeated work into stable, preference-aware automation through typed instances, context compilation, sessions, traces, and local improvement proposals.

The **system** in `system/` is shared and versioned on GitHub. Your **principal** — `users/<id>/` — stays on your machine and private.

Current system version: **0.8.18** (see [system/release/VERSION](system/release/VERSION)).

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
### 0.8.18 (2026-12-24)
- Storage switch, coordinator fixes for step 1: the new-layout test data takes the migration tool's README files and seed wording; starter catalogs head their section with the context id (personal.main); a new principal's items.yaml lists what the seeds link to it.

### 0.8.17 (2026-12-24)
- Storage switch S5: rules, check-write, knowledge, validate-structure and connectors find files through layout.py on both layouts; validate-structure checks the placement rule on the new layout.

### 0.8.16 (2026-12-24)
- Storage switch S3 (web): the web app builds no path; POST /api/pages in the client and the mock (idempotent Now page); tree nodes carry kind, in and virtual; the project of an instance comes from in; mock, fixtures, dev pages and tests on the new layout and session ids

### 0.8.15 (2026-12-24)
- Storage switch S2 (bootstrap and docs): new principals get the new layout (items.seed, setup.seed, registry seed with items, setup, knowledge, act, issue); init_jah.py refuses an existing principal, honours JAH_ROOT and never deletes; every agent doc, interface.md, api.md (tree, POST /api/pages, session ids, daemon.json), READMEs, CLAUDE.md and the Cursor rule describe the new layout

### 0.8.14 (2026-12-24)
- Storage switch S1 (ground): layout.py finds every place through declarations on both layouts; new and changed type schemas (items, setup, knowledge, act, issue; role: context); fixtures root-v0 and root-v1 with old-layout-only markers; list-items and rebuild-links; machine_dir outside the repo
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
