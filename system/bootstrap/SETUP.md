# Bootstrap Setup

Initialize a fresh Jah repo after clone.

## Detect uninitialized repo

The repo is **uninitialized** when:

- No `jah.yaml` at repo root, or
- No `users/<id>/instance.yaml` for the active principal

## Init steps (agents or human)

```bash
python3 system/release/scripts/init_jah.py <principal-id>
```

Example:

```bash
python3 system/release/scripts/init_jah.py katakuchi
```

The script writes `users/<id>/`:

```
users/<id>/
  instance.yaml       type principal, system_version (from system/release/VERSION)
  personal/           instance.yaml, profile.md, documents/ (sensitivity: high), items.yaml (generated)
  projects/           instance.yaml (no projects yet)
  items/              instance.yaml; sessions/, tasks/, pages/, sources/, issues/, knowledge/, activity/ — each with its instance.yaml
  setup/              instance.yaml, registry.yaml, types/ (the starter type packages), interfaces/, workflows/, skills/,
                      rules/ (the type-coherence rule), preferences/, connectors/, moved.yaml, migrations/
```

Then, if there is no `jah.yaml`, it writes one with `active_principal: <id>`. An existing `jah.yaml` is left as it is.

**Safety.** The script refuses when `users/<id>/instance.yaml` exists, so it never changes a principal. It writes only files that are missing and never overwrites or deletes anything. It writes the principal's `instance.yaml` last, so a run that was cut short can simply be run again. `JAH_ROOT`, when set, names the Jah root to write into (the seeds always come from the `system/` the script belongs to).

Protocol engines live in `system/engines/` — **not copied** to the principal.

A Jah in the layout from before 1.0.0 is moved with `migrate-storage`, not with this script.

## Post-init verification

```bash
python3 system/engines/cli.py list-instances
python3 system/engines/cli.py validate-registry
python3 system/engines/cli.py validate-structure
python3 system/engines/cli.py validate-knowledge
python3 system/engines/cli.py new-session personal.main "Smoke test goal"
python3 system/engines/cli.py compile-context users/<id>/items/sessions/personal.YYYY-MM-DD-NNN
python3 system/engines/cli.py list-items personal.main
```

New projects scaffold **baseline fields** from `type.project` `fields` in `type.yaml` (a `context.md`), then add designed parts in `instance.yaml` as needed (`system/agent/open_structure.md`). A project's sessions, tasks, rules and workflows go to their homes under `items/` and `setup/` with `in: [project.<name>]`.

## Agent protocol on first load

1. Read `system/agent/protocol.md` and this file.
2. Run `python3 system/engines/cli.py check-interface`: once a principal exists, the interface is on before anything else (`system/agent/interface.md`, Always on).
3. If uninitialized, run `init_jah.py` or ask the user for a principal id.
4. Read `jah.yaml` → resolve `users/<active_principal>/`.
5. Read `setup/registry.yaml` before working with any instance type.

## Growing types after bootstrap

All types under `setup/types/` are user-owned. To add a type:

1. Register it in `setup/registry.yaml` (`path: types/<name>`, relative to `setup/`)
2. Create `setup/types/<name>/type.yaml` and `README.md`
3. If its instances pile up, give it a home: a directory field of `items` (or `setup`) with `content_type: <name>`
4. Propose via session `patch.md`; apply after approval

Users may patch even starter types (`base`, `project`, etc.) — bootstrap is not runtime authority.
