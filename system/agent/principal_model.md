# Principal Model

Where living instances live in Jah.

## The rule

> **Something declared by an instance lives inside that instance. Everything else lives in its type's home and is linked. A context declares no items.**

The protocol, with the definitions of declared, home and context: `storage_rules.md`. How declarations are read: `open_structure.md`.

Jah holds three kinds of things, and the top of the principal folder is sorted by that role:

| Kind | Examples | Where |
|------|----------|-------|
| **Contexts**: the places you work in | `personal` (you), each project | `personal/`, `projects/<slug>/` |
| **Items**: the things that pile up | sessions, tasks, pages, sources, issues, knowledge, activity | `items/` |
| **Setup**: how Jah works for you | registry, types, interfaces, workflows, rules, preferences, connectors | `setup/` |

## Structure

```
users/<id>/
  instance.yaml       # type: principal · system_version · fields: personal, projects, items, setup
  personal/           # type: personal (role: context)
    instance.yaml
    profile.md
    items.yaml        # generated: what is linked to personal
    documents/        # sensitivity: high
    <designed parts>
  projects/           # type: directory, content_type: project
    instance.yaml     # fields.archive → archive/ (kind: project_archive; not a project)
    <slug>/           # type: project (role: context)
      instance.yaml
      context.md
      items.yaml      # generated: what is linked to this project
      <designed parts>   # program/, platform/, design/ …; a nested project sits inside the part that declares it
    archive/          # optional — archived projects (`archive.md`)
      instance.yaml   # type: directory, kind: project_archive
      <slug>/
        instance.yaml   # type: project, status: archived
  items/              # type: items (role: container)
    instance.yaml
    sessions/         # content_type: session    <slug>.<YYYY-MM-DD>-<NNN>/
    tasks/            # content_type: task       <name>/, catalog index.md
    pages/            # content_type: page       <id without "page.">.md, files/<YYYY-MM>/
    sources/          # content_type: source     catalog index.md, files/<context-slug>/…
    issues/           # content_type: issue      <name>/
    knowledge/        # content_type: knowledge  index.yaml, topics.yaml, entries/
    activity/         # content_type: act        <YYYY-MM-DD>.jsonl, current.yaml
  setup/              # type: setup (role: container)
    instance.yaml
    registry.yaml     # type registry; entry paths are relative to setup/ (path: types/<name>)
    types/            # content_type: type_package
    interfaces/       # content_type: interface
    workflows/        # content_type: workflow, catalog index.md
    rules/            # content_type: rule       <group>/<name>.yaml
    preferences/      # content_type: preference
    connectors/       # external services, devices, MCP, custom glue (`connectors.md`)
    moved.yaml        # old path → new path; retired directory id → new id
    migrations/       # one manifest per migration
```

Every field of `items` and `setup` is required: `init_jah.py` creates each one, empty if need be, with its `instance.yaml`. Their directory fields have ids `directory.<field>.items` and `directory.<field>.setup`; the instances themselves are `items.<id>` and `setup.<id>`.

`system_version` on `users/<id>/instance.yaml` is the `system/release/VERSION` that `init_jah.py` or the migration ran with.

Before 1.0.0 (the old layout), setup and items lived inside `personal/`, each project and the principal root; `migrate-storage` moves a Jah to this layout. Engines find every file through declarations (`system/engines/layout.py`), so they read either layout.

## Instance rule

Every folder representing a living instance contains `instance.yaml`:

```yaml
id: <unique-id>
type: <type-name>
name: <human name>
```

Container instances declare typed child fields in a `fields:` block — **baseline + grown fields** (`open_structure.md`). The type declares a minimal baseline; the instance is authoritative for shape. Resolve each field's type through `setup/registry.yaml` — see `type_system.md`.

## Contexts, items, designed parts

- **Context**: an instance whose type has `role: context` (`project`, `personal`), at any depth, archived ones included. A context is a hub, not a container: it declares its own single fields (`context.md`, `profile.md`) and its **designed parts** (the parts you built into it, such as a program, a platform, a course), never an instance of an item type, neither as a collection nor as a list.
- **Item**: an instance of an **item type**, a type that has a home. Its **home** is the one directory field of `items` or `setup` whose `content_type` is the type or its nearest ancestor. Item types under `items/`: session, task, page, source, issue, knowledge, act. Under `setup/`: type_package, interface, workflow, skill, rule, preference.
- **Declared first.** What an owner declares lives inside it, whatever its type: a course's readings, a designed part's `readings/` collection, a session's files. Everything else goes to its type's home. A new instance goes into the owner the request names, if that owner is not a context; otherwise into its type's home, with `in` naming the context.
- **Documents have no home.** A document is always declared by its owner (`personal/documents/` stays in `personal/`; a project's `design/` stays in the project).

## `in`: what an item belongs to

`in` is the one "belongs to" field: a list of context ids (`in: [project.ausna]`). A page may use a map (`{project.ausna: all}` or `{project.ausna: [k3f9]}`). It replaces the old `main_instance` (sessions), `project` (tasks, workflows) and `about` (pages). Other relations stay as they are: `applies_to` (relevant to any id), `task_id` and `session` (links between items), `parent`.

- Context ids are declared instance ids (`project.ausna`, `personal.main`), never derived from folder names.
- An item with no `in` belongs to `personal.main`.
- A session has exactly one context in `in`.

### What "personal" means for setup items

A rule, workflow, skill, preference or interface whose `in` is empty or `personal.main` applies everywhere, unless its `applies_to` narrows it. One with a project's id applies to that project's sessions only. **Nested contexts do not inherit** their parent's rules or workflows: a session sees its own context's and the personal ones.

### `items.yaml`: what is linked to a context

Each context has one derived field, `items` (`items.yaml` in its folder), generated from the `in` fields: one key per item type that has an item, each entry `{id, path, title}`, paths from the principal root. For `personal`, it lists items with no `in` or with `personal.main`. It lists links, not items, so it does not break "a context declares no items".

- Jah rebuilds it (`new-session`, page writes, `archive`, `migrate-storage`, `compile-context` for the session's context, the daemon). Never edit it by hand. No engine decides anything from it; the truth stays in `in`.
- `python3 system/engines/cli.py list-items <context> [--type <type>]` lists the same, live from the `in` fields.
- `python3 system/engines/cli.py rebuild-links [<context>]` rewrites `items.yaml` for one context, or all.
- `validate-structure` reports an `items.yaml` that is out of date.

## Personal

`personal/` is you as a context:

- **Profile** — stable personal facts (`profile.md`)
- **Documents** — reference files about you (`documents/`, `sensitivity: high`)
- **Designed parts** — anything else you build into `personal`

Your preferences, rules, workflows, skills and interfaces live in `setup/` with no `in` (they apply everywhere); your sources, pages, tasks and sessions live in `items/` with no `in` or `in: [personal.main]`. `personal/items.yaml` lists them.

### Profile

`users/<id>/personal/profile.md` is the canonical store for **stable personal facts**.

**Update protocol:**

1. Context compilation includes the current profile.
2. Agents **must propose** profile updates in session `patch.md` — not write `profile.md` directly.
3. Apply profile changes manually after review (L4).

## Projects

`projects/<slug>/` is a project as a context:

- **Context** — what the project is (`context.md`)
- **Designed parts** — how the project is built (`program/`, `platform/`, `design/` …), each declared in the project's `instance.yaml`; a nested project lives inside the part that declares it
- **Linked items** — its sessions, tasks, pages, sources, issues, and its own rules and workflows, in their homes with `in: [project.<slug>]`; `items.yaml` lists them

## Items

| Home | Holds |
|------|-------|
| `items/sessions/` | Temporary workspaces: `<slug>.<YYYY-MM-DD>-<NNN>/`, id `session.<slug>.<YYYY-MM-DD>-<NNN>`; `<slug>` is the folder name of the context the session was born in |
| `items/tasks/` | Planned work (`pending` → `in_progress` → `done`), cataloged in `index.md`; link a session when work starts |
| `items/pages/` | The principal's own writing (below) |
| `items/sources/` | Reusable references, cataloged in `index.md`; files under `files/<context-slug>/` |
| `items/issues/` | Issues, one folder each |
| `items/knowledge/` | Curated knowledge (below) |
| `items/activity/` | The record of acts (below) |

### Knowledge

Principal-level curated wisdom at `items/knowledge/`:

| Path | Purpose |
|------|---------|
| `topics.yaml` | OECD FORD field taxonomy (`domain.field`) |
| `index.yaml` | `knowledge.<id>` → entry file lookup (the catalog) |
| `entries/` | Curated IP entry YAML files (type `knowledge`) |

Source files remain in `items/sources/files/` (or wherever an owner declares them). Knowledge entries link via `grounded_in` and `canonical_path`, paths from the principal root. Protocol: `knowledge_base.md`.

### Pages and Now

Pages (`type.page`) are the principal's own writing; documents are Jah's. A page is one markdown file with frontmatter in `items/pages/`, named by its id without `page.` (`page.issue-0-thoughts` → `issue-0-thoughts.md`). Images go in `items/pages/files/<YYYY-MM>/`.

- **Now**: one page per day, id `page.now-<YYYY-MM-DD>`, file `items/pages/now-<YYYY-MM-DD>.md`. Small things go there with no title and no filing, the way a session is Jah's workspace.
- A page's `in` says which contexts it, or some of its blocks, belong to. A page with no `in` is personal.

Placement is a suggestion: Jah proposes where a block or page belongs (an `in` entry), and the principal accepts. The page does not move; its id never changes. Pages carry `requires_approval: true`, so Jah changes their words only when asked in words. Protocol: `setup/types/page/README.md`.

### Activity

`items/activity/` records what happens in Jah's interfaces and files. Each act is an instance of type `act`: one line of a daily file.

| Path | Purpose |
|------|---------|
| `<YYYY-MM-DD>.jsonl` | The record: one act per line, append-only; past lines are never rewritten or deleted |
| `current.yaml` | The present (open views, selection, recent, pinned, open suggestions); a cache rebuilt from the record |

The record and `current.yaml` are written by the Jah daemon (`interface.md`). Acts on sensitive instances (the profile, `personal/documents/`, every session's `compiled_context.md`, anything marked `sensitivity`) record the address and op, never content. Activity is local only: never synced or published. Per-machine state, such as the daemon's `daemon.json`, lives outside the repo in the machine folder (`~/.jah/<principal>-<hash>/`), never here.

## Setup

| Home | Holds |
|------|-------|
| `setup/registry.yaml` | The type registry (`type_system.md`) |
| `setup/types/` | Type packages: a type and what is part of it (schema, README, default interfaces, workflow outlines, templates), never the principal's data |
| `setup/interfaces/` | Interfaces you chose (`type_system.md` § Interfaces) |
| `setup/workflows/` | Callable procedures, cataloged in `index.md` |
| `setup/skills/` | Transferable ways of doing a kind of work well, one Agent Skills folder each (`type_system.md` § Skills). Optional: a principal with no skills may have no folder |
| `setup/rules/` | Active constraints, `<group>/<name>.yaml` |
| `setup/preferences/` | Scoped defaults |
| `setup/connectors/` | How external services are reached (`connectors.md`) |

Which ones apply to a session follows § What "personal" means for setup items. Resolution of workflows and interfaces uses ids, the registry and `in` — never path assumptions.

## Git

All of `users/` is local. Never committed to GitHub.

## References

| Source kind | Citation format | Example |
|-------------|-----------------|--------|
| Internal | Repo-relative path | `users/katakuchi/projects/jah/context.md` |
| External | Full URL | `https://www.irs.gov/...` |

## Stable vs session

- **Stable instances** — profile, documents, context, designed parts, and the items and setup that are not sessions or acts: tasks, sources, pages, issues, knowledge, preferences, rules, workflows, skills, interfaces, types
- **Session workspace** — input, output, evaluation, trace, patch, compiled_context
- **Activity** — the append-only record of acts; neither stable instances nor session workspace

L3 existing instances update directly. Profile, a new registry entry, and `system/` follow standing contracts: a clear request that names the action is the approval (`permission_model.md`, `agency.md`).
