# Permission Model

Simple permission levels for Jah sessions and agents.

```txt
L0 think
L1 read approved files
L2 write inside session folder
L3 modify existing principal instances and types (auto allowed)
L4 register new types or modify profile (clear request that names the action)
L5 modify system/ via GitHub PR (clear request that names system/)
L6 use external service (clear request that names the service)
L7 publish/send/delete/pay (clear request that names the action)
```

## Session defaults

New sessions set:

- **allowed_write:** session folder; existing principal instances and types
- **standing contracts** (a clear current request that names the action is the approval; pause only for a warning — `agency.md`):
  - modify personal profile
  - register new types in registry
  - modify system/
  - use external services
  - publish, send, delete, or pay

Jah has no ethical permission class. Agent disapproval is not a reason to refuse or to pause.

## Write levels by path

`check-write` gives each target its level from its place, through declarations (`layout.level_for`), never from folder names alone:

| Target | Level |
|--------|-------|
| anything under `system/` | L5 |
| the profile (`users/<id>/personal/profile.md`) and the registry file (`users/<id>/setup/registry.yaml`) | L4 |
| inside the current session folder (`users/<id>/items/sessions/<slug>.<YYYY-MM-DD>-<NNN>/`) | L2 |
| anywhere else under `users/<id>/` | L3 |

```bash
python3 system/engines/cli.py check-write <session-path> --target <path>
```

`check-write` also gives the advisory "lands as a suggestion unless the principal asked for this change" for a target where `requires_approval` is true (every page; `interface.md` § Suggestion by permission).

## Principal auto-update (L3)

Agents may **update existing principal instances and type definitions without asking**, including:

- tasks, context, design docs, rules, preferences, sources, workflows, knowledge entries
- patches to `users/<id>/setup/types/<name>/type.yaml` and README
- principal connectors under `users/<id>/setup/connectors/` (optional)

Record what changed in session `trace.md` with source paths.

**Standing contracts (L4).** A clear current request that names the action is the approval. Do not ask a second time. Pause only for a warning when the intention is unclear:

- `users/<id>/personal/profile.md`
- new entries in `setup/registry.yaml` (registering a type that did not exist)

Type-system writes (L3 patches and L4 registry registration) must follow the review protocol in `type_system.md` and matching principal rules — resolve with `resolve-rules` before acting.

## System boundary (L5)

Changes to `system/` require a current request that names `system/`, and a GitHub PR. A clear request is the approval. Never auto-edit `system/` during ordinary work.

## Proactive capture

Agents gap-fill, capture, and improve during work (`proactive_capture.md`). Apply principal updates directly when the target is an existing instance or type. Profile, a new registry entry, or `system/` proceeds when the current request names that action. When the intention is unclear, warn and wait (`agency.md`).

## Related docs

- `agency.md` — suggestion, warning, and provider block
- `discovery_protocol.md` — active search and discovery log
- `proactive_capture.md` — gap-fill, capture, improve
