# Storage Rules

Where things live and what not to move.

## Two layers

| Layer | Path | Purpose | Git |
|-------|------|---------|-----|
| System | `system/` | Protocol, bootstrap, design docs, release scripts | **Tracked** |
| Principal | `users/<id>/` | Contexts, items, setup (registry, types, connectors) | Local |

## Default creation target — local jah repo

**New sessions, documents, and any regular files are created inside this repo under `users/<active_principal>/…` by default.** This is the home for created content unless the user explicitly names an external surface *for that item*.

- Do **not** create or write content in an external surface (Notion, Google Docs, Drive, etc.) unless the user names it for the thing being created ("put this in Notion", "make a Google Doc"). "Create a session in `<project>`" means the **local** project, even when a same-named page exists externally.
- A local instance **may reference** an external page without the content living there — e.g. a `notion_url:` field on the instance. Referencing ≠ authoring there.
- External surfaces reached through connectors are **read-first**. Writing/publishing to them is an external action that requires explicit user direction (`permission_model.md`).

## Active principal

Repo root `jah.yaml`:

```yaml
active_principal: <id>
```

Scripts and agents resolve `users/<active_principal>/` for all local work.

**Path portability:** treat Jah root as the only stable prefix for in-repo files, and refer to things by id or by a path that starts inside the user folder. Engines use `repo_root()` from `system/engines/env.py` (derived from the engine file location, not `$PWD` or `/Users/…`). Connector CLIs use `Path(__file__)` / `dirname "$0"`. Machine-only secrets stay under `$HOME/.config/jah/`.

Declared instance `fields` must match on-disk layout — run `python3 system/engines/cli.py validate-structure` (`open_structure.md`).

## The rule

> **Something declared by an instance lives inside that instance. Everything else lives in its type's home and is linked. A context declares no items.**

- **Declared** = named in an instance's `fields`: a single field, a list of instances, or an item in a declared directory. It lives inside that instance, whatever its type: a project's `context.md` and designed parts, a course's readings, the profile, a session's files, a type's default interfaces.
- **Home** = the one directory field of the `items` or `setup` instance whose `content_type` is the type, or its nearest ancestor. A type with a home is an **item type**. Only directories directly under `items/` and `setup/` are homes.
- **Context** = an instance whose type has `role: context` (`project`, `personal` and their subtypes), at any depth, archived ones included. Before the switch, where `project` and `personal` still say `role: container`, a context is an instance of `project`, `personal` or a subtype of either.
- **A context declares no instance of an item type**, neither as a collection nor as a list. It may declare its own single fields and its designed parts (instances of non-context, non-item types, and their collections).
- **Code decides, in this order:** declared by an owner → inside the owner; otherwise → its type's home. A new instance goes into the owner the request names, if that owner is not a context; else into its type's home, with `in` naming the context.
- **Setup items and "personal".** A rule, workflow, preference or interface whose membership is empty or `personal.main` applies everywhere, unless its `applies_to` names a context (then it applies there). One with a project's id applies to that project's sessions only. **Nested contexts do not inherit** their parent's rules or workflows: a session sees its own context's and the personal ones.
- **Documents have no home.** A document is always declared by its owner (`personal/documents/`, a project's `design/`).
- **Each context lists what is linked to it** in one derived field, `items` (`items.yaml` in its folder), generated from the `in` fields. It lists links, not items, so it does not break "a context declares no items". Engines never decide anything from it; the truth stays in `in`.

The judgment lives in type design, once per type (which types are contexts, which have a home, which fields a type or part declares), never per item. Engines find every place through `system/engines/layout.py`, which reads only declarations; no engine names a folder.

## Principal layout

```
users/<id>/
  instance.yaml             type principal · system_version · fields: personal, projects, items, setup
  personal/                 type personal (a context): profile.md, items.yaml (derived), documents/ (sensitivity: high), designed parts
  projects/                 type directory, content_type project; archive/ inside (archive.md)
    <slug>/                 type project (a context): instance.yaml, context.md, items.yaml (derived), designed parts
  items/                    type items (role: container)
    instance.yaml
    sessions/               content_type session   <slug>.<YYYY-MM-DD>-<NNN>/
    tasks/                  content_type task      <name>/          catalog index.md
    pages/                  content_type page      <id without "page.">.md, files/<YYYY-MM>/
    sources/                content_type source    catalog index.md, files/<context-slug>/…
    issues/                 content_type issue     <name>/
    knowledge/              content_type knowledge catalog index.yaml, topics.yaml, entries/
    activity/               content_type act       <YYYY-MM-DD>.jsonl, current.yaml
  setup/                    type setup (role: container)
    instance.yaml
    registry.yaml           entry paths are relative to this file's folder (path: types/<name>)
    types/                  content_type type_package
    interfaces/             content_type interface
    workflows/              content_type workflow  catalog index.md
    rules/                  content_type rule      <group>/<name>.yaml
    preferences/            content_type preference
    skills/                 content_type skill     <name>/ (SKILL.md, check.md, instance.yaml); optional
    connectors/             plain storage
    moved.yaml              old path → new path; old id → new id (directory ids only)
    migrations/             one manifest per migration
```

- The `items` and `setup` instances have ids `items.<principal>` and `setup.<principal>`; their directory fields have ids `directory.<field>.items` and `directory.<field>.setup`. Every field above is required, except `skills` (a principal with no skills may have no folder; `init_jah.py` and the migration create it empty), so a new principal and a migrated one have each one, empty if need be, with its `instance.yaml`.
- `moved.yaml` and `migrations/` are declared fields of `setup` (plain storage).
- **Machine state** lives outside the repo (which may sit in a synced folder): `env.machine_dir()` = `$JAH_STATE/<principal>-<hash>/` when `JAH_STATE` is set, else `~/.jah/<principal>-<hash>/`, where `<hash>` is the first 8 hex digits of the SHA-256 of the resolved Jah root. The daemon's `daemon.json` lives there, never in the user folder.
- **`system_version`** on `users/<id>/instance.yaml` is the `system/release/VERSION` that wrote the layout (`init_jah.py` or `migrate-storage`).

**The old layout (v0)**, still read by every engine: `registry.yaml`, `types/`, `knowledge-base/`, `connectors/` and `activity/` are fields of the principal; `personal/` and each project hold their own `sessions/`, `tasks/`, `pages/`, `sources/`, `rules/`, `workflows/`, `preferences/`, `interfaces/` collections; sessions are `session.<YYYY-MM-DD>-<NNN>` in `<project>/sessions/`. `layout.version()` tells them apart: `v1` when the principal declares `items`. `migrate-storage` moves a Jah from v0 to v1 and back.

## Fields and ids

- **`in`: the one "belongs to" field.** In `type.yaml`: `in: {type: scalar, cardinality: many, optional: true}`. The value is a list of context ids (`[project.ausna]`); a page may use a map (`{project.ausna: all}` or `{project.ausna: [k3f9]}`). It replaces `main_instance`, `project` and `about`. **Other relations stay:** `applies_to` (relevant to any id), `task_id` and `session` (links between items), `parent`.
- **Context ids are declared instance ids** (`project.ausna`, `personal.main`), never derived from folder names. An item with no `in` belongs to `personal.main`.
- **On the old layout, membership is also implied by place:** an item inside a context's declared collection belongs to that context. `layout.membership(data, path)` returns it, and reads `main_instance` as a path from the Jah root, from the principal root, or absolute.
- **What a migration writes as `in`:** for items moved from a project, `in: [<project id>]` when they have no membership field; for items moved from `personal`, nothing (no `in` means personal, and for setup items, everywhere).
- **Now** is defined once, by id: a page whose id starts with `page.now-`. Its file is `items/pages/now-<YYYY-MM-DD>.md` (old layout: `personal/now/<YYYY-MM-DD>.md`).
- **Session ids** are `session.<slug>.<YYYY-MM-DD>-<NNN>` in `items/sessions/<slug>.<YYYY-MM-DD>-<NNN>/`. `<slug>` is the folder name of the context the session was born in (`jah`, `ausna`, `personal`). Numbering is per slug and date, from `env.now()`; ids are unique across the Jah. A session's `in` names exactly one context. (Old layout: `session.<YYYY-MM-DD>-<NNN>` in the project's own `sessions/`; not unique across projects.)
- **`protocol:`** is not written on directory instances (a migration drops it); read the content type's README through the registry.
- **Retired ids.** When collections from several contexts merge, their directory instances are replaced by the `items`/`setup` directory instance, and their ids go into `moved.yaml` under `ids:`. Item ids never change (session ids are renamed once, by the migration, per the rule above).
- **Name collisions** when collections merge: the first in catalog order keeps its name; each later one gets its origin context's slug as a prefix (`ausna.blog/`; for rules `<group>/<slug>.<name>.yaml`). Context folder names (the session slugs) are unique across depths.
- **Catalog merges** (`sources/index.md`, `tasks/index.md`, `workflows/index.md`): one section per origin context, in order: personal, then projects by slug with nested ones after their parent. A section is a line `## <context id>`, a blank line, then the origin catalog's text verbatim with its paths rewritten. Source files move to `files/<context-slug>/<their path under files/>`.
- **`moved.yaml`**: `paths:` maps an old path to its new one, both from the principal root; an entry for a folder covers everything under it, and the longest match wins. `ids:` maps a retired directory id to the one that replaced it. Session history (traces, compiled contexts, outputs) is never rewritten; an old path resolves through `moved.yaml`.

### `items.yaml`

```yaml
# Generated from the `in` fields. Jah rebuilds it; never edit by hand.
context: project.ausna
rebuilt: <ISO 8601 time>
sessions:
  - {id: session.ausna.2026-12-21-001, path: items/sessions/ausna.2026-12-21-001, title: "…"}
tasks: […]
```

- A context declares it as `items: {storage: items.yaml, derived: true}`; only a context that declares it gets one.
- One key per home (its field name) that has at least one linked item, in the order of the `items/` then `setup/` fields; entries sorted by id; paths from the principal root; `title` when the item has one. Type packages are found through the registry and are not listed. For `personal`, it lists items with no `in` or with `personal.main`.
- **Rebuilt** by every engine that creates an item or changes an `in` (`new-session`, page writes, `migrate-storage`, `archive`), by `compile-context` for the session's context, by the daemon when it sees a change, and by `rebuild-links`. A file that already says the same (apart from `rebuilt`) is left as it is. `validate-structure` reports one that is out of date.
- **`derived: true`** on any field declaration means: Jah rebuilds the file, nobody edits it by hand, no engine reads it as truth, the id index and the migration skip it, and `validate-structure` checks it is current.

```bash
python3 system/engines/cli.py list-items <context> [--type <type>] [--json]   # live, from the `in` fields
python3 system/engines/cli.py rebuild-links [<context>]                       # rewrite items.yaml
```

`<context>` is a context id, a project name or a path.

## Sensitivity and write levels

- **Sensitive** (acts record the address and op only, never content): `sensitivity` set on the instance itself; on a field declaration that covers it, in its owner's `instance.yaml` or its owner's `type.yaml`; or on any `instance.yaml` above it, up to the principal root. The starter types mark personal's `profile` and `documents` and every session's `compiled_context` (it embeds the profile). A source collection marked sensitive keeps the marking in an `instance.yaml` above its files. `layout.is_sensitive(path)`.
- **Write levels** (`layout.level_for(path, session_path)`): L5 under `system/`; L4 for personal's profile field and the registry file; L2 inside the current session; L3 elsewhere under the principal (`permission_model.md`).

## Git policy

GitHub tracks the **system and landing page**: `system/`, root `README.md`, and `.gitignore`. Everything else is local and must not be committed.

```
.gitignore pattern:
  ignore *
  except .gitignore, README.md, and system/**
```

System version and history: `system/release/VERSION`, `system/release/CHANGELOG.md` (see `../release/versioning.md`).

Local-only paths include: `users/`, `jah.yaml`, `CLAUDE.md`, `requirements.txt`, sessions, outputs, and agent-service folders.

## Bootstrap

Uninitialized repos copy `system/bootstrap/` via `system/release/scripts/init_jah.py`. See `../bootstrap/SETUP.md`.

## What we do not create

- **`agents/`** — no Jah-managed agent instruction folder.
- **`patches/`** — no central patch queue. Session `patch.md` is a local working proposal.
- **Root `memory/`, `types/`, `tools/`** — legacy; use principal paths only.

## Agent-service folders

Tools like Cursor or Claude Code may create dot-folders at the repo root. These are:

- Not part of the Jah layer model
- Not tracked on GitHub
- Not stable instances unless manually promoted

Do not nest them under `users/`.

## Instance rule

Every folder representing a living instance should contain `instance.yaml` with at least `id`, `type`, and `name`.

Resolve `type` through the registry (`setup/registry.yaml`; old layout `registry.yaml`) before reading `type.yaml`. See `type_system.md`.
