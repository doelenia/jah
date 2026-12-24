# Directory Type

Directory **containers** at stable memory boundaries: the homes under `items/` and `setup/` (`items/sessions/`, `setup/rules/`, …), `projects/`, `personal/documents/`, and the collections a designed part declares (a course's `readings/`).

**Agents:** read `instance.yaml` in the directory before writing anything there. Schema: `setup/types/directory/type.yaml`. Scaffolds: `setup/types/directory/scaffold/`. The placement rule: `system/agent/storage_rules.md`.

## Container vs content type

| Layer | Type | Example |
|-------|------|---------|
| Container | `directory` | `items/sources/instance.yaml` |
| Item | `source`, `rule`, `preference`, `workflow`, `session`, `task`, `document`, … | Catalog entry in `items/sources/index.md`, `setup/rules/writing/foo.yaml`, `setup/workflows/blog/`, `items/sessions/jah.2026-06-09-001/`, `items/tasks/my-task/` |

The container declares **what** is stored (`content_type`) and **how** (`catalog`, `binaries`, `instances`). **Item layout is owned by the content type README** — resolve `content_type` via the registry before write.

`content_type` is any registered type — not a closed enum. `content_type_layouts` in `type.yaml` are **defaults/reference** only.

## Homes

A directory field of `items` or `setup` is the **home** of its `content_type` (and of that type's subtypes that have no home of their own). A type with a home is an **item type**. Only folders directly under `items/` and `setup/` are homes, and a type has at most one.

| Home | content_type |
|------|--------------|
| `items/sessions/` | `session` |
| `items/tasks/` | `task` |
| `items/pages/` | `page` |
| `items/sources/` | `source` |
| `items/issues/` | `issue` |
| `items/knowledge/` | `knowledge` |
| `items/activity/` | `act` |
| `setup/types/` | `type_package` |
| `setup/interfaces/` | `interface` |
| `setup/workflows/` | `workflow` |
| `setup/rules/` | `rule` |
| `setup/preferences/` | `preference` |

A **context** (`personal`, a project) never declares a directory of an item type. A designed part may (a course's `readings/` with `content_type: source`): what an instance declares lives inside it. Documents have no home; a `documents/` directory always belongs to its owner.

## Container instance format

```yaml
id: directory.sources.items
type: directory
name: Sources
description: "Reusable references (files and links), each with an entry in index.md."
role: container
content_type: source
catalog: index.md
binaries: files/
requires_approval: true
```

Optional keys: `kind`, `sensitivity`, `protocol` (a pointer to the content type's README; the type's README is found through the registry without it).

`kind: project_archive` (optional) marks a directory that **holds** projects but **is not** a project. `projects/archive/` uses this. Engines and agents must read `instance.yaml` — never treat a `kind: project_archive` folder as `type: project`.

`sensitivity: high` marks everything under the directory as sensitive (`personal/documents/` carries it): an act on it records no content.

**Reference layouts** (see content type README for authoritative rules):

| content_type | Typical container fields | See |
|--------------|--------------------------|-----|
| `source` | `catalog`, `binaries` | `types/source/README.md` |
| `rule` | `instances` | `types/rule/README.md` |
| `preference` | `instances` | `types/preference/README.md` |
| `workflow` | `catalog`, `instances` | `types/workflow/README.md` |
| `session` | `instances` | `types/session/README.md` — `<slug>.<YYYY-MM-DD>-<NNN>/` |
| `task` | `catalog`, `instances` | `types/task/README.md` |
| `document` | `instances` | `types/document/README.md` |
| `page` | `instances`, `binaries` | `types/page/README.md` — `items/pages/` |
| `interface` | `instances` | `types/interface/README.md` — `setup/interfaces/` and each type package's `interfaces/` |
| `project` | `instances` | `types/project/README.md` — used by `projects/` and `projects/archive/` (`kind: project_archive`) |

Defaults in `setup/types/directory/type.yaml` under `content_type_layouts` supplement READMEs — they do not restrict which `content_type` values are valid.

## Agent protocol

1. **Read** the directory's `instance.yaml`.
2. **Resolve** `content_type` through `setup/registry.yaml` → read that type's README.
3. **Follow** layout rules — never store item files at the container root unless permitted.
4. **Ask** for approval in a default session (L3–L4) before writing.
5. **Link, do not file:** an item put in a home names its contexts with `in`; it is not registered in the context's `instance.yaml`.

## Scaffolding a new container

Homes exist from the start (`init_jah.py` creates them). Scaffold a new container only for a designed part's own collection, a `documents/` folder, or `projects/archive/`.

1. Create the directory inside its owner (the designed part, or the project for `documents/`).
2. Copy the matching template from `setup/types/directory/scaffold/<content_type>-container.yaml`.
3. Set `id`, `name`, `description`, and paths.
4. Create initial layout (`index.md`, `files/`, etc.) per content type.
5. Register in the owner's `instance.yaml` with `type: directory` and matching `content_type`.

## Do not

- Store item content at the directory root when `forbidden_at_root` applies
- Use `type: source` (or other item types) on the container `instance.yaml`
- Skip reading `instance.yaml` before writing to a directory path
- Add a directory of an item type to a context, or a second home for a type
- Auto-write without user approval in a default session
