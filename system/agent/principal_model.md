# Principal Model

Where living instances live in Jah.

## Structure

```
users/<id>/
  instance.yaml
  registry.yaml
  types/
  personal/
    instance.yaml
    profile.md
    preferences/
    rules/
    workflows/        # optional cross-project workflows
    sources/
    documents/
    now/              # Now: one page per day (YYYY-MM-DD.md) — directory, content_type page
    pages/            # pages not yet placed in a project — directory, content_type page
    interfaces/       # interfaces for everywhere — directory, content_type interface
  knowledge-base/     # curated IP index — see system/agent/knowledge_base.md
  activity/           # the record of acts and current.yaml — see interface.md
  projects/
    instance.yaml     # fields.archive → archive/ (kind: project_archive; not a project)
    <project>/
      instance.yaml
      context.md
      rules/
      sources/
      workflows/
      sessions/
      tasks/
      pages/          # optional — grown when the project's first page is born or placed
      interfaces/     # optional — interfaces that apply inside this project
    archive/          # optional — archived projects (`archive.md`)
      instance.yaml   # type: directory, kind: project_archive
      <project>/
        instance.yaml   # type: project, status: archived
  connectors/         # optional — external services, devices, MCP, custom glue
```

## Instance rule

Every folder representing a living instance contains `instance.yaml`:

```yaml
id: <unique-id>
type: <type-name>
name: <human name>
```

Container instances declare typed child fields in a `fields:` block — **baseline + grown fields** (`open_structure.md`). The type declares a minimal baseline; the instance is authoritative for shape. Resolve each field's type through `registry.yaml` — see `type_system.md`.

## Personal scope

- **Profile** — stable personal facts (`profile.md`)
- **Preferences** — scoped defaults
- **Rules** — active constraints
- **Workflows** — optional cross-project callables
- **Sources / documents** — reusable files
- **Now** — the principal's inbox: one page per day in `now/`
- **Pages** — the principal's pages not yet placed in a project (`pages/`)
- **Interfaces** — interfaces the principal chose for everywhere (`interfaces/`)

### Profile

`users/<id>/personal/profile.md` is the canonical store for **stable personal facts**.

**Update protocol:**

1. Context compilation includes the current profile.
2. Agents **must propose** profile updates in session `patch.md` — not write `profile.md` directly.
3. Apply profile changes manually after review (L4).

## Knowledge base

Principal-level curated wisdom at `users/<id>/knowledge-base/`:

| Path | Purpose |
|------|---------|
| `topics.yaml` | OECD FORD field taxonomy (`domain.field`) |
| `index.yaml` | `knowledge.<id>` → entry file lookup |
| `entries/` | Curated IP entry YAML files |

Source files remain in scope `sources/files/`. Knowledge entries link via `grounded_in` and `canonical_path`. Protocol: `knowledge_base.md`.

## Project scope

- **Context** — what the project is
- **Rules / sources** — project-specific references
- **Workflows** — callable procedures; cataloged in `workflows/index.md` when present
- **Tasks** — planned work backlog; cataloged in `tasks/index.md` when present
- **Sessions** — temporary workspaces

### Sources

| Path | Purpose |
|------|---------|
| `sources/index.md` | Catalog of every resource |
| `sources/files/` | Binary and file-based assets |

## Workflows

Workflow instances (`type.workflow`) may live:

- `users/<id>/personal/workflows/<name>/`
- `users/<id>/projects/<project>/workflows/<name>/`
- `users/<id>/types/<artifact>/workflows/<name>/` (type-scoped)

Resolution uses `workflow_id`, registry, and parent `fields` — not path assumptions alone.

## Tasks

Task instances (`type.task`) may live:

- `users/<id>/personal/tasks/<name>/`
- `users/<id>/projects/<project>/tasks/<name>/`

Tasks track backlog lifecycle (`pending` → `in_progress` → `done`). Link a session when work starts.

## Pages and Now

Pages (`type.page`) are the principal's own writing; documents are Jah's. A page is one markdown file with frontmatter, in a directory with `content_type: page`:

| Directory | Holds |
|-----------|-------|
| `users/<id>/personal/now/` | **Now**: one page per day, `YYYY-MM-DD.md` (id `page.now-YYYY-MM-DD`). Small things go there with no title and no filing, the way a session is Jah's workspace |
| `users/<id>/personal/pages/` | Pages not yet placed |
| `users/<id>/projects/<project>/pages/` | Pages that belong to a project; the project grows this field the first time it needs one |

Placement is a suggestion: Jah proposes where a block or page belongs (`about`, or a move), and the principal accepts. Pages carry `requires_approval: true`, so Jah changes their words only when asked in words. Protocol: `types/page/README.md`.

## Interfaces

Interface instances (`type.interface`) live where workflows live:

- `users/<id>/types/<type>/interfaces/<name>/` (the type's default; the starter interfaces live here)
- `users/<id>/personal/interfaces/<name>/` (everywhere)
- `users/<id>/projects/<project>/interfaces/<name>/` (inside that project)

Each `interfaces/` folder is a directory with `content_type: interface`, registered in its parent's `fields.interfaces`. Which interface opens an instance follows the resolution order in `type_system.md` § Interfaces.

## Activity

`users/<id>/activity/` records what happens in Jah's interfaces and files. It is a protocol store, like `knowledge-base/`: declared on the principal as a plain storage field (`activity: {storage: activity/}`), with its schema in the system spec (`interface.md`), not in the registry.

| Path | Purpose |
|------|---------|
| `YYYY-MM-DD.jsonl` | The record: one act per line, append-only; past lines are never rewritten or deleted |
| `current.yaml` | The present (open views, selection, recent, pinned, open suggestions); a cache rebuilt from the record |
| `README.md` | What the folder is; seeded at bootstrap |

The record and `current.yaml` are written by the Jah daemon, which is being built; until it runs, the folder holds only its README. Acts on sensitive instances record the address and op, never content. Activity is local only: never synced or published.

## Git

All of `users/` is local. Never committed to GitHub.

## References

| Source kind | Citation format | Example |
|-------------|-----------------|--------|
| Internal | Repo-relative path | `users/katakuchi/personal/profile.md` |
| External | Full URL | `https://www.irs.gov/...` |

## Stable vs session

- **Stable instances** — profile, preferences, rules, context, workflows, tasks, sources, pages, interfaces
- **Session workspace** — input, output, evaluation, trace, patch, compiled_context
- **Activity** — the append-only record of acts; neither stable instances nor session workspace

L3 existing instances update directly. Profile, a new registry entry, and `system/` follow standing contracts: a clear request that names the action is the approval (`permission_model.md`, `agency.md`).
