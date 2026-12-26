# Type System

How types work in Jah. Types are the **growth engine** — users extend their work/life model through the registry.

## Location

Type definitions live in type packages at `users/<id>/setup/types/<name>/`:

| File | Purpose |
|------|---------|
| `type.yaml` | Schema — fields with typed references |
| `README.md` | **Agent protocol** — how to work with this type |

Registered in `users/<id>/setup/registry.yaml`. Starter types come from bootstrap; the principal owns them after init. A type package holds the type and what is part of it (schema, README, default interfaces, workflow outlines, templates), never the principal's data, so a type can be shared without data. Engines find the registry and the type packages through the principal's declarations (`system/engines/layout.py`).

## Registry

`users/<id>/setup/registry.yaml` is the authoritative type index:

```yaml
id: registry.<id>
version: 1
types:
  project:
    id: type.project
    path: types/project
    extends: base
  blog_post:
    id: type.blog_post
    path: types/blog_post
    extends: document
aliases: {}
```

- **path** — relative to the registry file's folder (`setup/`), so `types/project` is `setup/types/project/`
- **extends** — registry key of parent type (`null` for root)
- **aliases** — optional backward-compatible names

## Type resolution protocol (required)

**Before working with any instance or field:**

1. Read `jah.yaml` → `active_principal`
2. Read `users/<id>/setup/registry.yaml`
3. Read `instance.yaml` → get `type` (resolve aliases)
4. Registry lookup → `path` → read `type.yaml`
5. Walk `extends` chain via registry; **merge fields** (child overrides parent on conflict)
6. Read README chain: base → … → child (child supplements parent)
7. For each field in scope, repeat for the field's declared type
8. Read child `instance.yaml` files for folder-based instances

Do not infer behavior from folder names alone. See `open_structure.md` for the open structure strategy.

### Open structure

- **`open_fields: true`** on `type.base` — container instances may add registry-resolvable fields beyond the type baseline (default; growth is normal).
- **Container type `fields`** — minimal baseline every instance must scaffold from; not an exhaustive allow-list.
- **Instance `fields`** — baseline + grown fields; authoritative shape for that living folder.
- **Leaf type `fields`** — item schema (task, workflow, …); not instance field growth.
- **Project directory** — when extending `type.project`, prefer typed subdirectories (designed parts) over a flat `documents/` repo (`setup/types/project/README.md`).
- **Contexts declare no items** — a type with `role: context` (`project`, `personal`) declares its own single fields and designed parts, never an instance of an item type (a type with a home under `items/` or `setup/`), neither as a collection nor as a list. Items live in their type's home and link to contexts with `in` (`storage_rules.md`).

### Extends merge rules

- Child `fields` override parent fields with the same name
- Child `optional`, `storage`, `description` replace parent for that field
- README: child sections append; use an **Overrides** section to replace a parent protocol step

## Type growth operators

| Operator | Effect |
|----------|--------|
| **Register** | Add entry to `setup/registry.yaml` + create `setup/types/<name>/` |
| **Extend** | New type with `extends: <parent>` in registry |
| **Patch** | Edit owned `type.yaml` or README |
| **Attach workflow** | Add `type.workflow` instance in `setup/workflows/` (with `in` for a project's), or an outline under `setup/types/<artifact>/workflows/` |
| **Attach interface** | Add `type.interface` instance under `setup/types/<type>/interfaces/` (the type's default) or in `setup/interfaces/` (with `in` for a project's) |
| **Add container field** | Add field to instance `fields` (grown field) or extend type baseline via patch |
| **Add type package** | Register type with `type: type_package` instance under `setup/types/<name>/` |
| **Give a type a home** | Add a directory field to `items` or `setup` whose `content_type` is the type; its instances then live there and link with `in` |
| **Deprecate** | Mark registry entry `status: deprecated` |

Propose via session `patch.md`; apply after user approval (L4).

## Type coherence review (required)

**Whenever** you create, register, extend, patch, or design a type **or** create or reshape a typed instance (container fields, `instance.yaml`, `content_type`), run this review **before** writing. Enforced by principal rule `rule.general.type_coherence` (seeded at bootstrap; editable or replaceable under `setup/rules/`).

This is not optional discovery — it prevents duplicate types, overlapping abstractions, and designs that do not scale.

### When to run

| Situation | Review before |
|-----------|---------------|
| New registry entry (`setup/registry.yaml`) | Any write to `setup/registry.yaml` or new `setup/types/<name>/` |
| Extend or patch a type | Edits to `type.yaml`, type README, or type package |
| Add or change container fields | Instance `fields` blocks, directory `content_type` |
| Design session (no write yet) | Proposing a type in `design/`, `patch.md`, or plan |
| Instance type change | Changing `type:` on any `instance.yaml` |

### How to run

1. **Survey the registry** — read `users/<id>/setup/registry.yaml` and run:
   ```bash
   python3 system/engines/cli.py list-types
   python3 system/engines/cli.py validate-registry   # optional sanity check
   ```
2. **Resolve rules** for the write target:
   ```bash
   python3 system/engines/cli.py resolve-rules <session-path> \
     --trigger pre_write --target <path>
   ```
   Use `pre_approval` when registering a new type; use `topic_shift` when scope moves to a different type subtree.
3. **Compare** the planned change against every related type:
   - same or similar `extends` parent?
   - overlapping purpose or fields with an existing type?
   - could this be a field, alias, workflow, or patch instead of a new type?
   - naming clear and distinct from siblings and `aliases`?
   - right level of abstraction (not skipping parent types, not over-specializing)?
   - fields reuse registry types instead of ad-hoc scalars?
4. **Decide** — proceed, revise, merge with an existing type, or deprecate the weaker duplicate.
5. **Proactively surface issues** — if you find duplication, confusion, or unsustainable design, tell the user and propose a fix **before** applying L4 registry changes or large L3 type patches.
6. **Log** in `trace.md`:

```markdown
## Type coherence review

| Field | Value |
|-------|-------|
| trigger | pre_write |
| target | users/<id>/setup/types/foo/type.yaml |
| action | extend | register | patch | design | instance_field |
| related_types | document, context |
| rationale | One sentence — why this type/field exists and why this shape |
| issues_found | none — or: overlaps with X; suggest merge / rename / extend Y |
| resolution | proceed | revise | defer — and what changed |
```

### Review checklist

- [ ] Full registry surveyed (`list-types` or `registry.yaml`)
- [ ] Closest existing types read (`type.yaml` + README + extends chain)
- [ ] Clear rationale — not "we might need this later"
- [ ] No duplicate purpose with an existing type unless deprecated
- [ ] `extends` points at the narrowest correct parent
- [ ] Field types resolve in registry; no parallel informal schemas
- [ ] Names and storage paths are predictable and documented
- [ ] Change is sustainable — instances can grow without breaking the model
- [ ] User informed of any issues found; L4 proposals in `patch.md`

## Conventions

Every type has:

```yaml
id: type.<name>
description: "..."
extends: type.base
role: container          # container types only; context types say role: context
fields:                  # minimal baseline (containers) or item schema (leaves)
  <field_name>:
    type: type.<other> | scalar
    cardinality: one | many
    storage: <path>
    optional: true
    derived: true        # optional: generated by Jah (e.g. a context's items.yaml)
```

Container instances declare baseline + optional grown fields in their own `instance.yaml`.

- **`role: context`** marks a context (`project`, `personal`): a hub that declares its own single fields and designed parts, never items. Engines treat a context as a container for structure checks.
- **`derived: true`** on a field: Jah rebuilds the file, nobody edits it by hand, no engine reads it as truth, the id index and the migration skip it, and `validate-structure` checks it is current. Each context's `items` field (`items.yaml`) is derived.
- **`in`** is the one "belongs to" field of item types: `in: {type: scalar, cardinality: many, optional: true}`, a list of context ids (a page may use a map of id → `all` or block ids). No `in` means `personal.main`.

### Directory type (`type.directory`)

Directory containers declare `content_type` as a **registry type id**. Resolve via registry before write — not a closed enum.

Each container must have `instance.yaml`. See `setup/types/directory/README.md`.

A type's **home** is the one directory field of the principal's `items` or `setup` instance whose `content_type` is the type or its nearest ancestor. Only directories directly under `items/` and `setup/` are homes; a type with a home is an **item type**. Other directories (a designed part's `readings/`, a session's files) hold what their owner declares.

### Workflow type (`type.workflow`)

Callable procedure with `requirements.md`, `workflow.md`, `evaluation.md`, `examples.md`.

| Field | Purpose |
|-------|---------|
| `scope` | `personal`, `type`, or `project`: the workflow's kind, not a place |
| `operates_on` | Artifact type id when `scope: type` |
| `in` | Context ids the workflow belongs to; empty or `personal.main` = applies everywhere |
| `applies_to` | Narrowing for personal workflows |

Workflows live in `setup/workflows/`. A personal one (no `in`) applies to every session unless `applies_to` narrows it; a project's (`in: [project.<slug>]`) applies to that project's sessions only; nested contexts do not inherit their parent's.
| `status` | `active`, `draft`, or `deprecated` |

### Skills (`type.skill`)

A skill is a way of doing a kind of work well, packaged so another person or agent can pick it up and do the work that way. A workflow says what steps to run; a skill says how this kind of work is done well, in one way. A workflow *uses* skills (its `skills` field); a skill may *offer* workflows as its standard moves (`offers`). Preferences and rules stay the principal's and are never copied into a skill.

A skill is a folder in Agent Skills format, so agent hosts load it as it is:

| File | Holds | Travels? |
|------|-------|----------|
| `SKILL.md` | frontmatter `name` (the folder name) and `description`, then the way, principles, techniques, pitfalls | yes |
| `check.md` | the transfer test: how to tell, from the work alone, that it was done this way | yes |
| `references/`, `scripts/`, `assets/` | optional material, read only when needed | yes |
| `instance.yaml` | Jah's record: `id: skill.<name>`, `domain`, `way`, `in`, `applies_to`, `learned_from`, `offers`, `status` | no |

| Field | Purpose |
|-------|---------|
| `domain` | The kind of work |
| `way` | One sentence: what makes this way distinct |
| `in` | Context ids; empty or `personal.main` = applies everywhere |
| `applies_to` | Narrows relevance: type ids, workflow ids |
| `learned_from` | Whose way it is and how it was learned |
| `status` | `active`, `draft`, or `deprecated`; only `active` resolves and is exported |

Skills live in `setup/skills/`, the home of `skill`, with the same scope rule as workflows: no `in` applies everywhere, `in: [project.<slug>]` applies to that project's sessions only, nested contexts do not inherit. A type package may declare skills of its own (`setup/types/<type>/skills/`). A context never holds a skill.

**Portability:** everything private (`in`, `applies_to`, `learned_from`) stays in `instance.yaml`. The rest of the folder never names a path under `users/`, a context id, or the principal's profile or preferences.

**Use:** compiled context holds **Resolved Skills** (the full `SKILL.md` of each skill named in the session's `skills` field or an invoked workflow's `skills`) and **Available Skills** (name, way and description of up to 8 other active skills in scope that match the goal). `resolve-skill <id>` loads one; `validate-skills` checks format, portability, unique names and every `skills` id; `export-skills` links active skills into `.claude/skills/` and `.agents/skills/` for Claude Code and Codex.

Full protocol: `setup/types/skill/README.md`.

### Interfaces (`type.interface`)

An interface is how the principal sees and works with instances of a type. A workflow is what Jah does with a type; an interface is how you see it. Both attach from outside: a type's `type.yaml` and README never list them.

```
workflow    what Jah does with a type    operates_on: type.page
interface   how you see a type           shows:       type.page
```

| Field | Purpose |
|-------|---------|
| `shows` | Type ids this interface shows. Subtypes match through `extends`. Omit for a standalone interface, which carries its own data and opens as itself |
| `renderer` | A built-in renderer in `system/interface/web/src/renderers/` (`writer`, `reader`, `collection`, `session`, `fields`), or a path to the interface's own code |
| `options` | Renderer settings, e.g. `{layout: board, group_by: status}` |
| `default` | `true` wins a tie in the same scope |
| `status` | `active`, `draft`, or `deprecated`; only `active` resolves |

The declaration is the principal's; the renderer that draws it is system code and is never copied into `users/<id>/`. The renderers are being built; until they run, an interface is a declaration that agents and engines read.

**Where interfaces live:**

| Place | Applies | Declared by |
|-------|---------|-------------|
| `setup/types/<type>/interfaces/<name>/` | everywhere, as the type's default | the type package's `instance.yaml` (`fields.interfaces`) |
| `setup/interfaces/<name>/` with no `in` | everywhere | `setup/instance.yaml` (`fields.interfaces`, the home) |
| `setup/interfaces/<name>/` with `in: [project.<slug>]` | inside that project | the home; `in` names the project |
| a designed part's own `interfaces/` collection | inside the context that holds the part | that part, like anything it declares |
| anywhere, standalone (no `shows`) | itself | its owner, like any instance |

Each `interfaces/` folder is a `type.directory` with `content_type: interface` and its own `instance.yaml`. In a type package, `interfaces/` is an optional baseline field of `type.type_package`, beside `templates/` and `workflows/`.

**Resolution order.** To open an instance of type T:

1. Collect the `active` interfaces whose `shows` names T or an ancestor of T (through `extends`): the instance's project's (by `in`, or declared by one of its parts), the personal ones, and the type packages'.
2. The most specific type wins: an interface for `page` beats one for `base`.
3. On a tie, the nearest scope wins (project, then personal, then the type package), then `default: true`.
4. The rest are alternative views (writer · reader, table · board).

An interface with no `shows` opens as itself. Every other instance, an interface with `shows` included, opens in its resolved interface. Do not infer an interface from folder names.

**Type-level `renderer` default.** A type that extends `interface` may set a top-level `renderer:` key in its own `type.yaml` as the default for its instances, and mark the `renderer` field optional in its `fields`. Its instances then omit `renderer`. This is the same pattern as a type-level `requires_approval` (as on `type.directory`): a top-level key on a type applies to every instance of it. Example: a `search-interface` type whose instances carry their own records sets `renderer: types/search-interface/build.py`.

**Actions.** An interface's buttons are the active workflows whose `operates_on` is the instance's type or an ancestor, from personal and the instance's project (by `in`). Interfaces declare no actions of their own.

**Starter interfaces** (bootstrap, in the type packages):

| Interface | Path | `shows` | Renderer |
|-----------|------|---------|----------|
| `interface.fields` | `setup/types/base/interfaces/fields/` | `type.base` | fields |
| `interface.reader` | `setup/types/document/interfaces/reader/` | `type.document`, `type.page` | reader |
| `interface.writer` | `setup/types/page/interfaces/writer/` | `type.page` (`default: true`) | writer |
| `interface.collection` | `setup/types/directory/interfaces/collection/` | `type.directory` | collection |
| `interface.session` | `setup/types/session/interfaces/session/` | `type.session` | session |

Full protocol: `setup/types/interface/README.md`.

### Pages (`type.page`)

A page is the principal's own writing, in blocks. `page` extends `base`, not `document`: documents are Jah's writing, pages are the principal's voice. `type.page` sets `requires_approval: true`, so a change Jah makes to a page lands as a suggestion unless the principal asked for that change in words (`interface.md`).

- One markdown file with YAML frontmatter (`id`, `type: page`, `title`, `created`, optional `in`), no `instance.yaml` and no subpage folders.
- Pages live in their home, `items/pages/`, as `<id without "page.">.md`; `in` says which contexts the page or some of its blocks belong to. **Now** is one page per day: id `page.now-<YYYY-MM-DD>`, file `items/pages/now-<YYYY-MM-DD>.md`.
- Link by id (`jah:<id>`, `jah:<id>#^<block>`); images go in `items/pages/files/<YYYY-MM>/`.

Full protocol, file format and block ids: `setup/types/page/README.md`.

## Starter types (bootstrap)

Bootstrap copies these into new principals — all editable after init:

| Type | Purpose |
|------|---------|
| `base` | Root schema |
| `principal` | Principal container (`personal`, `projects`, `items`, `setup`, `system_version`) |
| `items` | Container of the homes of items (`items/`) |
| `setup` | Container of the homes of setup (`setup/`) and the registry |
| `directory` | Directory boundary |
| `document` | Single content file |
| `context` | Project background |
| `profile` | Personal facts |
| `personal` | You as a context (`role: context`) |
| `session` | Temporary workspace; exactly one context in `in` |
| `session_artifact` | Session file |
| `project` | A project as a context (`role: context`) |
| `preference` | Scoped preference |
| `rule` | Scoped rule |
| `source` | Reference material |
| `workflow` | Callable procedure |
| `skill` | A transferable way of doing a kind of work well, stored as an Agent Skills folder |
| `task` | Planned work item with lifecycle |
| `issue` | A tracked issue, one folder each |
| `knowledge` | A curated knowledge entry (`knowledge_base.md`) |
| `act` | One act of the activity record: a line of a daily `<YYYY-MM-DD>.jsonl` in `items/activity/` (`interface.md`) |
| `type_package` | Living type folder — schema + templates + workflows + interfaces |
| `interface` | How the principal sees a type (`shows`, `renderer`) |
| `page` | The principal's own writing, in blocks (`requires_approval: true`) |

See `system/bootstrap/registry.seed.yaml` for the full seed.

## Validation

Optional principal scripts:

- `validate_registry.py` — broken extends chains or unknown instance types
- `validate_structure.py` — baseline fields, grown fields, storage parity (`open_structure.md`)

`compile_context.py` loads registry types into sessions at runtime.
