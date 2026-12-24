# Jah

A local-first, AI-native personal OS. Jah turns repeated work into stable, preference-aware automation through typed instances, context compilation, sessions, traces, and local improvement proposals.

The **system** in `system/` is shared and versioned on GitHub. Your **principal** — `users/<id>/` — stays on your machine and private.

Current system version: **0.8.22** (see [system/release/VERSION](system/release/VERSION)).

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
### 0.8.22 (2026-12-24)
- Storage switch, step 1 integrated: tests run on the new layout by default (the old one still with JAH_TEST_LAYOUT=v0); layout.py reads YAML with libyaml and reuses its walk while nothing it read has changed (compile-context on a large Jah 5.8 s to 1.7 s); acts on a sensitive path written from the Jah root carry no content.

### 0.8.21 (2026-12-24)
- Storage switch S7: migrate-storage plan, apply and reverse move a Jah from the old layout to the new one and back; starter-type prose is updated only where it is still the old starter text.

### 0.8.20 (2026-12-24)
- Storage switch S6: the id index, pages, interfaces, permissions, activity and the daemon find files through layout.py on both layouts; sensitivity comes from layout.is_sensitive and daemon.json lives in the machine folder.

### 0.8.19 (2026-12-24)
- Storage switch S4: new-session, compile-context, archive and instances find files through layout.py on both layouts; sessions get ids per context on the new layout; personal type-scoped workflows are offered only for their type or by id.

### 0.8.18 (2026-12-24)
- Storage switch, coordinator fixes for step 1: the new-layout test data takes the migration tool's README files and seed wording; starter catalogs head their section with the context id (personal.main); a new principal's items.yaml lists what the seeds link to it.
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
