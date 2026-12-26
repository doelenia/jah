# Jah

A local-first, AI-native personal OS. Jah turns repeated work into stable, preference-aware automation through typed instances, context compilation, sessions, traces, and local improvement proposals.

The **system** in `system/` is shared and versioned on GitHub. Your **principal** — `users/<id>/` — stays on your machine and private.

Current system version: **0.8.32** (see [system/release/VERSION](system/release/VERSION)).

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
### 0.8.32 (2026-12-26)
- Interface: Jah gets the exact words the principal selected. A range in a block counts its text as drawn, on both sides, so bold text or a link before a selection no longer shifts it; the prompt note also shows the words selected in a block without an id. The docs describe the daemon as built.

### 0.8.31 (2026-12-26)
- Interface: the web app meets the daemon. Sessions load their state, selections and suggestions count characters as the engines do, links scroll to and mark their range, a directory shows its items, and a session started outside a project asks for its context.

### 0.8.30 (2026-12-26)
- Interface: Claude Code and Codex hear what the principal did. A prompt hook adds the activity note, a write hook marks Jah's own edits, and an MCP server offers `jah_activity`, `jah_act` and `jah_list_items`, with an optional Claude Code channel. Samples only; nothing is installed.

### 0.8.29 (2026-12-26)
- New type `skill`: a reusable way of doing a kind of work, kept in `setup/skills/` in the Agent Skills format. `resolve-skill`, `validate-skills` and `export-skills` read, check and link them; workflows and sessions can name the skills they use.

### 0.8.28 (2026-12-26)
- Sessions read what the principal just did: `compile-context` gains Recent Activity, Related Pages, Resolved Skills and Available Skills, and `--stdout`; `validate-structure` checks page folders; `check-write` says when a change lands as a suggestion.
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
