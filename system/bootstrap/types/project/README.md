# Project Type

A project in memory. Examples: `users/<principal>/projects/jah/`, `users/<principal>/projects/ausna/`.

**Agents:** read this file before creating, reading, or modifying any project. Open structure: `system/agent/open_structure.md`. The placement rule: `system/agent/storage_rules.md`.

## A context, not a container

`type.project` has `role: context`. Its baseline is `context` only. A project declares its own single fields and its **designed parts** (`program/`, `platform/`, `design/`), never a collection of an item type:

> Something declared by an instance lives inside that instance. Everything else lives in its type's home and is linked. A context declares no items.

The project's sessions, tasks, pages, sources and issues live in `items/`; its rules, workflows, preferences and interfaces in `setup/`. Each names the project in `in` (`in: [project.<name>]`). A designed part may declare what it needs, item types included (a course's `readings/` of sources), and that stays inside it.

## Baseline and growth

Every project instance must include the non-optional baseline fields. Instances may **add** grown fields (designed parts) without a new project subtype — `open_fields` defaults true on `type.base`.

When extending a project, use a **project directory** — a tree of typed subdirectories — not a flat file repo.

## Project directory vs file repo

| Pattern | Use when | Shape |
|---------|----------|--------|
| **Project directory** (preferred) | Grown project parts, migrated pages, database rows, domain sections | Each logical unit is its own subdirectory with `instance.yaml` |
| **File repo** (`documents/` dump) | Avoid for project growth | Flat markdown files — belongs on `type.personal`, not default project extension |

**Default for grown fields:** treat each new part as a **subdirectory**, not a file in a shared `documents/` folder.

| Notion / source concept | Local shape |
|-------------------------|-------------|
| Top-level page or section | Grown field → subdir (`program-design/`, `partners/`) with `type.base` + `context.md` |
| Nested page | Subdir under its parent (`program-design/initial-proposal/proposal-v01-en/`) |
| Database / table | `type.directory` container; **one folder per row** (`fellowship/<person>/`, `opportunities/sf-matrix/<entry>/`) |
| Support docs for a database | Markdown files **inside that container** (`fellowship/validating-questions.md`), not at project root |
| External references | `items/sources/`, with `in: [project.<name>]` |
| Repeatable procedures | `setup/workflows/`, with `in: [project.<name>]` |

Do not create a project-level `documents/` folder to hold migrated pages or database exports. That pattern is for `type.personal` reference files, not for living project structure.

## Structure

```
users/<principal>/projects/<project>/
  instance.yaml       # type: project — declares baseline + grown fields
  context.md          # type.context
  items.yaml          # generated: everything linked to this project (derived; never edit by hand)
  program/            # example designed part — type.base or nested tree
    instance.yaml
    context.md
    program-design/
    fellowship/       # type.directory — people pipeline
      index.md
      validating-questions.md
      <person-slug>/  # one folder per database row
  platform/           # example grown part — sibling section
```

## Grown field types

| Grown field role | Typical `type` | Notes |
|------------------|----------------|-------|
| Section / page | `base` | `context.md` + optional nested subdirs |
| Database / catalog | `directory` | Inside a designed part: `content_type: base` (or an item type the part owns); entry folders + `catalog: index.md` |
| Nested project | `project` | Declared by the part it belongs to; a context of its own, which does not inherit this project's rules or workflows |

Register every grown field in the project `instance.yaml` `fields` block with `storage:` pointing at the subdirectory.

## What is linked to a project

`items.yaml` lists every item whose `in` names the project, by type: id, path from the principal root, and title. Jah rebuilds it when a session starts, when an item is created or its `in` changes, on archive, and with `rebuild-links`. It is a list of links, not of items, and no engine decides anything from it.

```bash
python3 system/engines/cli.py list-items <project> [--type <type>]   # live, from the in fields
python3 system/engines/cli.py rebuild-links <project>
```

Everything about a project is its folder plus what links to it.

## Agent protocol

1. Read `setup/types/project/type.yaml` and this README.
2. Read `projects/<project>/instance.yaml` — resolve every field's `type`, `id`, and `storage`. Read `items.yaml` (or run `list-items`) for what is linked to it.
3. Before writing to a directory field, read that directory's **`instance.yaml`** (`type.directory`), then the **content type** README.
4. A new session, task, page, source, issue, rule, workflow, preference or interface for the project goes into its type's home under `items/` or `setup/`, with `in: [project.<name>]`. Never add an item collection to the project.
5. When adding a grown field:
   - Create a **subdirectory** with its own `instance.yaml` (not a loose file in `documents/`).
   - For databases and pipelines: use `type.directory`; one subfolder per entry.
   - For section pages: use `type.base` with `context.md`; nest children as subdirs.
   - Register the field in the parent `instance.yaml` `fields` block.
6. Keep Notion or external URLs as archive links in `context.md` footers — local folders are authoritative.
7. Propose durable type baseline changes in session `patch.md`; apply after user approval.

## Creating a new project

1. Create `projects/<name>/instance.yaml` with `type: project` and id `project.<name>`. The folder name is the project's slug: it names its sessions (`session.<name>.<YYYY-MM-DD>-<NNN>`) and must be unique across all projects, nested ones included.
2. Add `fields.context` pointing to `context.md`; write initial `context.md`.
3. Add grown parts as subdirectories (`design/`, `program/`, …) — project-directory shape from the start — and register each in the `fields` block.
4. Start work with `new-session <name> "Goal"`: the session goes to `items/sessions/` with `in: [project.<name>]`, and the project's `items.yaml` is written.

## Archive

Finished or inactive projects **move** to `projects/archive/` — a directory with `kind: project_archive`, not a project. They are not deleted and do not stay as siblings in `projects/` with only a flag.

```bash
python3 system/engines/cli.py archive-project users/<principal>/projects/<name>
python3 system/engines/cli.py unarchive-project users/<principal>/projects/archive/<name>
```

On archive, the engine sets root keys on `instance.yaml`: `status: archived`, `archived_at`, `archived_from`. Unarchive sets `status: active` and clears the archive keys. The project's linked items stay in their homes: their `in` names the project's id, which does not change. Full protocol: `system/agent/archive.md`.

Do not start new sessions on an archived project unless the user is resuming that work (`unarchive-project`, or `new-session --force` for a historical follow-up).

## Do not

- Default to a top-level `documents/` folder for project pages or migrations
- Add `sessions/`, `rules/`, `workflows/`, `sources/`, `tasks/`, `pages/`, `issues/` or `preferences/` to a project: they live in their homes and link with `in`
- Edit `items.yaml` by hand
- Store database rows only in a single catalog markdown file when each row should be its own instance folder
- Infer field meaning from folder names without reading `instance.yaml`
