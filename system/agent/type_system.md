# Type System

How types work in Jah. Types are the **growth engine** — users extend their work/life model through the registry.

## Location

Type definitions live in `users/<id>/types/<name>/`:

| File | Purpose |
|------|---------|
| `type.yaml` | Schema — fields with typed references |
| `README.md` | **Agent protocol** — how to work with this type |

Registered in `users/<id>/registry.yaml`. Starter types come from bootstrap; the principal owns them after init.

## Registry

`users/<id>/registry.yaml` is the authoritative type index:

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

- **path** — relative to principal root
- **extends** — registry key of parent type (`null` for root)
- **aliases** — optional backward-compatible names

## Type resolution protocol (required)

**Before working with any instance or field:**

1. Read `jah.yaml` → `active_principal`
2. Read `users/<id>/registry.yaml`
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
- **Project directory** — when extending `type.project`, prefer typed subdirectories over a flat `documents/` repo (`types/project/README.md`).

### Extends merge rules

- Child `fields` override parent fields with the same name
- Child `optional`, `storage`, `description` replace parent for that field
- README: child sections append; use an **Overrides** section to replace a parent protocol step

## Type growth operators

| Operator | Effect |
|----------|--------|
| **Register** | Add entry to `registry.yaml` + create `types/<name>/` |
| **Extend** | New type with `extends: <parent>` in registry |
| **Patch** | Edit owned `type.yaml` or README |
| **Attach workflow** | Add `type.workflow` instance under a container or `types/<artifact>/workflows/` |
| **Attach interface** | Add `type.interface` instance under `types/<type>/interfaces/`, `personal/interfaces/` or a project's `interfaces/` |
| **Add container field** | Add field to instance `fields` (grown field) or extend type baseline via patch |
| **Add type package** | Register type with `type: type_package` instance under `types/<name>/` |
| **Deprecate** | Mark registry entry `status: deprecated` |

Propose via session `patch.md`; apply after user approval (L4).

## Type coherence review (required)

**Whenever** you create, register, extend, patch, or design a type **or** create or reshape a typed instance (container fields, `instance.yaml`, `content_type`), run this review **before** writing. Enforced by principal rule `rule.general.type_coherence` (seeded at bootstrap; editable or replaceable under `personal/rules/`).

This is not optional discovery — it prevents duplicate types, overlapping abstractions, and designs that do not scale.

### When to run

| Situation | Review before |
|-----------|---------------|
| New registry entry (`registry.yaml`) | Any write to `registry.yaml` or new `types/<name>/` |
| Extend or patch a type | Edits to `type.yaml`, type README, or type package |
| Add or change container fields | Instance `fields` blocks, directory `content_type` |
| Design session (no write yet) | Proposing a type in `design/`, `patch.md`, or plan |
| Instance type change | Changing `type:` on any `instance.yaml` |

### How to run

1. **Survey the registry** — read `users/<id>/registry.yaml` and run:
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
| target | users/<id>/types/foo/type.yaml |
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
role: container          # container types only
fields:                  # minimal baseline (containers) or item schema (leaves)
  <field_name>:
    type: type.<other> | scalar
    cardinality: one | many
    storage: <path>
    optional: true
```

Container instances declare baseline + optional grown fields in their own `instance.yaml`.

### Directory type (`type.directory`)

Directory containers declare `content_type` as a **registry type id**. Resolve via registry before write — not a closed enum.

Each container must have `instance.yaml`. See `users/<id>/types/directory/README.md`.

### Workflow type (`type.workflow`)

Callable procedure with `requirements.md`, `workflow.md`, `evaluation.md`, `examples.md`.

| Field | Purpose |
|-------|---------|
| `scope` | `personal`, `type`, or `project` |
| `operates_on` | Artifact type id when `scope: type` |
| `project` | Project id when `scope: project` |
| `applies_to` | Narrowing for personal workflows |
| `status` | `active`, `draft`, or `deprecated` |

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

**Where interfaces live** (the same homes as workflows):

| Place | Applies | Registered in |
|-------|---------|---------------|
| `types/<type>/interfaces/<name>/` | everywhere, as the type's default | the type package's `instance.yaml` (`fields.interfaces`) |
| `personal/interfaces/<name>/` | everywhere | `personal/instance.yaml` (`fields.interfaces`) |
| `projects/<project>/interfaces/<name>/` | inside that project | the project's `instance.yaml` (`fields.interfaces`) |
| anywhere, standalone (no `shows`) | itself | its parent instance, like any instance |

Each `interfaces/` folder is a `type.directory` with `content_type: interface` and its own `instance.yaml`. In a type package, `interfaces/` is an optional baseline field of `type.type_package`, beside `templates/` and `workflows/`.

**Resolution order.** To open an instance of type T:

1. Collect the `active` interfaces whose `shows` names T or an ancestor of T (through `extends`), from the instance's project, from personal, and from the type packages.
2. The most specific type wins: an interface for `page` beats one for `base`.
3. On a tie, the nearest scope wins (project, then personal, then the type package), then `default: true`.
4. The rest are alternative views (writer · reader, table · board).

An interface with no `shows` opens as itself. Every other instance, an interface with `shows` included, opens in its resolved interface. Do not infer an interface from folder names.

**Type-level `renderer` default.** A type that extends `interface` may set a top-level `renderer:` key in its own `type.yaml` as the default for its instances, and mark the `renderer` field optional in its `fields`. Its instances then omit `renderer`. This is the same pattern as a type-level `requires_approval` (as on `type.directory`): a top-level key on a type applies to every instance of it. Example: a `search-interface` type whose instances carry their own records sets `renderer: types/search-interface/build.py`.

**Actions.** An interface's buttons are the active workflows whose `operates_on` is the instance's type or an ancestor, from personal and the instance's project. Interfaces declare no actions of their own.

**Starter interfaces** (bootstrap, in the type packages):

| Interface | Path | `shows` | Renderer |
|-----------|------|---------|----------|
| `interface.fields` | `types/base/interfaces/fields/` | `type.base` | fields |
| `interface.reader` | `types/document/interfaces/reader/` | `type.document`, `type.page` | reader |
| `interface.writer` | `types/page/interfaces/writer/` | `type.page` (`default: true`) | writer |
| `interface.collection` | `types/directory/interfaces/collection/` | `type.directory` | collection |
| `interface.session` | `types/session/interfaces/session/` | `type.session` | session |

Full protocol: `users/<id>/types/interface/README.md`.

### Pages (`type.page`)

A page is the principal's own writing, in blocks. `page` extends `base`, not `document`: documents are Jah's writing, pages are the principal's voice. `type.page` sets `requires_approval: true`, so a change Jah makes to a page lands as a suggestion unless the principal asked for that change in words (`interface.md`).

- One markdown file with YAML frontmatter (`id`, `type: page`, `title`, `created`, optional `about`), no `instance.yaml` and no subpage folders.
- Pages live in directories with `content_type: page`: `personal/now/` (Now, one page per day), `personal/pages/` (not yet placed), and a project's `pages/` (grown the first time it needs one).
- Link by id (`jah:<id>`, `jah:<id>#^<block>`); images go in the directory's `files/YYYY-MM/`.

Full protocol, file format and block ids: `users/<id>/types/page/README.md`.

## Starter types (bootstrap)

Bootstrap copies these into new principals — all editable after init:

| Type | Purpose |
|------|---------|
| `base` | Root schema |
| `principal` | Principal container |
| `directory` | Directory boundary |
| `document` | Single content file |
| `context` | Project background |
| `profile` | Personal facts |
| `personal` | Personal scope container |
| `session` | Temporary workspace |
| `session_artifact` | Session file |
| `project` | Project container |
| `preference` | Scoped preference |
| `rule` | Scoped rule |
| `source` | Reference material |
| `workflow` | Callable procedure |
| `task` | Planned work item with lifecycle |
| `type_package` | Living type folder — schema + templates + workflows + interfaces |
| `interface` | How the principal sees a type (`shows`, `renderer`) |
| `page` | The principal's own writing, in blocks (`requires_approval: true`) |

See `system/bootstrap/registry.seed.yaml` for the full seed.

## Validation

Optional principal scripts:

- `validate_registry.py` — broken extends chains or unknown instance types
- `validate_structure.py` — baseline fields, grown fields, storage parity (`open_structure.md`)

`compile_context.py` loads registry types into sessions at runtime.
