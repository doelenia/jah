# Bootstrap Layer

Copy-once starter kit for new principals. Contains **data scaffolds only** — no Python runtime.

## Contents

Each seed mirrors the folder it becomes. Where it goes is read from the declarations: `<field>.seed/` becomes the folder the principal's `<field>` declares.

| Path | Becomes | Purpose |
|------|---------|---------|
| `principal.seed/instance.yaml` | `users/<id>/instance.yaml` | The principal: `system_version`, fields `personal`, `projects`, `items`, `setup` |
| `personal.seed/` | `personal/` | The personal context: `instance.yaml`, `profile.md`, `documents/` (sensitive) |
| `projects.seed/` | `projects/` | The projects directory, empty |
| `items.seed/` | `items/` | One home per item type: `sessions/`, `tasks/`, `pages/`, `sources/`, `issues/`, `knowledge/`, `activity/` |
| `setup.seed/` | `setup/` | `interfaces/`, `workflows/`, `skills/`, `rules/` (with the type-coherence rule), `preferences/`, `connectors/`, `moved.yaml`, `migrations/` |
| `registry.seed.yaml` | `setup/registry.yaml` | Starter registry; entry paths are relative to `setup/` |
| `types/` | `setup/types/` | Starter type packages; `base`, `document`, `page`, `directory` and `session` carry the starter interfaces |

`.gitkeep` files mark empty folders in git; init creates the folder and does not copy the file. `init_jah.py` also writes `personal/items.yaml`, the generated list of what is linked to personal (empty at first).

The layout and the placement rule: `system/agent/storage_rules.md`.

## Init

```bash
python3 system/release/scripts/init_jah.py <principal-id>
```

It refuses when the principal exists, and never overwrites or deletes anything. After init, the principal owns all copied types and data. Bootstrap is not runtime authority.

Protocol engines live in `system/engines/` — never copied to `users/<id>/`.
