# Open Structure

How Jah declares folder meaning — inspectable, growable, and validated.

## Core rule

A living folder's shape is what it declares in **`instance.yaml` → `fields`**, resolved through the registry. Do not infer behavior from folder names alone.

## Where an instance lives

> **Something declared by an instance lives inside that instance. Everything else lives in its type's home and is linked. A context declares no items.**

- **Declared** (named in an instance's `fields`: a single field, a list of instances, or an item in a declared directory) → inside that instance, whatever its type.
- **Not declared by anyone** → in its type's **home**: the one directory field of `items/` or `setup/` whose `content_type` is the type or its nearest ancestor. It names the contexts it belongs to with **`in`** (`in: [project.jah]`; none means personal).
- **A context** (`role: context`: `personal`, each project, at any depth) declares its own single fields and its designed parts, never a collection or list of an item type (sessions, tasks, pages, sources, issues, knowledge, activity, interfaces, workflows, rules, preferences, type packages).
- A new instance goes into the owner the request names, if that owner is not a context; else into its type's home, with `in` naming the context. **Documents have no home**: a document is always declared by its owner.
- Each context declares one derived field, `items` (`items.yaml`), generated from the `in` fields: what is linked to it (`list-items <context>`, `rebuild-links`). It is a list of links, never the truth.

Engines find every place through these declarations (`system/engines/layout.py`). Layout, ids and the old layout: `storage_rules.md`.

## Three layers

| Layer | Role |
|-------|------|
| **`type.base`** | `open_fields: true` by default — instance field growth is normal |
| **Container type `fields`** | Minimal baseline every instance must scaffold from |
| **Instance `fields`** | Baseline + **grown fields** (e.g. jah adds `design/` on top of context/sessions) |

## Default open growth

`open_fields: true` on `type.base` means container instances may declare any registry-resolvable field beyond the type baseline. Opt-out (`open_fields: false`) is rare and must be documented on that type.

## Project directory growth

When extending **`type.project`**, prefer a **project directory** — typed subdirectories — over a flat file repo.

- Each logical section or part → grown field subdirectory (`program/`, `program-design/`) with `instance.yaml`
- Each database row → entry folder under a `type.directory` container (`fellowship/<person>/`)
- Support markdown for a container → files inside that container, not a project-wide `documents/` dump
- Sessions, tasks, pages, sources, issues, workflows and rules are items: they live in their homes under `items/` and `setup/` with `in: [project.<name>]`, never in a project folder

See `system/bootstrap/types/project/README.md` for the full protocol. Do not use `personal/documents/` patterns for project extension.

## Minimal baseline

Container and context types (`principal`, `items`, `setup`, `type_package`; `project`, `personal`) declare **`fields`** as the **minimum structure** — not an exhaustive allow-list.

- Instance **must include** every non-optional baseline field.
- Instance **may omit** baseline fields marked `optional: true`.
- Instance **may add** grown fields without a type migration.
- Instance **must not silently drop** required baseline fields.

## Container vs leaf `fields`

| Type role | `fields` in `type.yaml` means |
|-----------|-------------------------------|
| **Container** (`role: container`) | Minimal baseline for instance structure |
| **Context** (`role: context`) | Minimal baseline (own fields and designed parts only; no item collections) |
| **Leaf** (task, workflow, session, …) | Item schema — not instance field growth |

## Type packages

`types/<name>/` can be a **type package** (`type: type_package`): container + leaf schema + optional templates/workflows. Types and projects use the same machinery. See `system/bootstrap/types/type_package/README.md`.

## Instance → type → instances loop

1. **Instances explore** — add fields, try workflows, refine shape in `instance.yaml`.
2. **Types improve** — durable patterns patch type baseline, README, templates.
3. **Propagation** — other instances adopt via session `patch.md` (review gate).

## Discovery protocol

For any living folder:

1. `ls` — see declared directories
2. Read `instance.yaml` → `type`
3. Resolve type chain via registry
4. For each field in `fields:` → leaf path or `type: directory`
5. Read directory `instance.yaml` → `content_type` → item type README
6. Recurse into nested containers

## Structural parity

Declared structure must match disk. Run:

```bash
python3 system/engines/cli.py validate-structure
```

Checks: baseline present, grown fields valid, storage paths exist, no orphan directories, directory containers have matching `instance.yaml`; on the new layout also the rule above (no context declares an item type, each item type has one home, every `in` names a declared context, every `items.yaml` is current).

**Page folders.** A directory whose `content_type` is page (the pages home, `items/pages/`) holds pages and their images only: at its root, `*.md` pages, `files/` (images, as `files/<YYYY-MM>/…`), `instance.yaml` and `README.md`, nothing else, and no image outside `files/`. Every page but `README.md` starts with frontmatter that has `id` (`page.<name>`), `type: page`, `title` and `created` (ISO 8601), and no two pages share an id. `validate-structure` checks this on both layouts.

A field declaration may say **`derived: true`**: Jah rebuilds that file, nobody edits it by hand, no engine reads it as truth, and the id index and migrations skip it.

## References

- `type_system.md` — registry, resolution, growth operators
- `design_logic.md` — philosophy
- `principal_model.md` — where instances live
- `storage_rules.md` — the layout, `in`, ids, `items.yaml`, sensitivity
