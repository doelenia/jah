# Principal Type

A principal is one user's (or organization's) local world at `users/<id>/`.

**Agents:** read this file before creating or modifying a principal namespace. The placement rule and the layout: `system/agent/storage_rules.md`; the model: `system/agent/principal_model.md`.

## Structure

The top level is sorted by role: contexts (`personal/`, `projects/`), the things that pile up (`items/`), and how Jah works for you (`setup/`).

```
users/<id>/
  instance.yaml       # type: principal — system_version; fields personal, projects, items, setup
  personal/           # type: personal (a context) — profile.md, documents/, items.yaml
  projects/           # type: directory, content_type project — one context per project; archive/ (kind: project_archive)
  items/              # type: items — sessions/, tasks/, pages/, sources/, issues/, knowledge/, activity/
  setup/              # type: setup — registry.yaml, types/, interfaces/, workflows/, rules/, preferences/, connectors/, moved.yaml, migrations/
```

`system_version` is the `system/release/VERSION` that `init_jah.py` (or `migrate-storage`) ran with.

## Agent protocol

1. Read `users/<id>/instance.yaml`, then `setup/instance.yaml` and `setup/registry.yaml`.
2. Resolve all types through the registry — see `system/agent/type_system.md`. Registry paths are relative to `setup/`.
3. Never assume types live outside `setup/types/`.
4. Propose principal changes in session `patch.md`; apply only after user approval (L4).

## Active principal

The repo root `jah.yaml` declares `active_principal`. Scripts and agents use it to resolve paths.

Create a principal with `python3 system/release/scripts/init_jah.py <id>`. It refuses when `users/<id>/instance.yaml` exists, and never overwrites or deletes anything.
