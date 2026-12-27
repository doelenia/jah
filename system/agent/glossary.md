# Glossary

Use this vocabulary consistently across Jah. **One term per concept** — do not use synonyms in docs or scripts.

## Terminology canon

| Use | Never use | Meaning |
|-----|-----------|---------|
| **system** | kernel | Tracked protocol layer at `system/` |
| **principal** | (top-level) memory | A user's local world: `users/<id>/` |
| **registry** | built-in types | `setup/registry.yaml` — authoritative type index for a principal |
| **bootstrap** | — | `system/bootstrap/` — copy-once starter kit |
| **starter types** | built-in types | Types copied from bootstrap into `users/<id>/setup/types/` |
| **instance** | — | Living thing with `instance.yaml` |
| **type** | — | Schema registered in the principal's registry |
| **workflow** | work_pattern | Callable `type.workflow` instance |
| **skill** | host skill (for the kind) | A transferable way of doing a kind of work well (`type.skill`). "Host skill" or "Agent Skills folder" names the format it is stored in |
| **system version** | kernel version | Semver in `system/release/VERSION` |
| **engine** | tool (system) | Protocol runtime under `system/engines/` |
| **connector** | integration, principal tool, tools (principal) | Optional wiring under `users/<id>/setup/connectors/` |
| **interface** | app | A `type.interface` instance: how the principal sees a type |
| **page** | doc, note | The principal's own writing (`type.page`); Jah's writing is a **document** |
| **current** (`current.yaml`) | now.yaml | The present state in `items/activity/`; **Now** names the daily page |
| **context** | container (for a project or personal) | An instance whose type has `role: context` (`project`, `personal`), at any depth |
| **item** | — | An instance of an item type: lives in its type's home and links to contexts with `in` |
| **`in`** | `main_instance`, `project`, `about` (as membership fields) | The one "belongs to" field: the context ids an item belongs to |

## Core terms

| Term | Meaning |
|------|---------|
| **Type** | Reusable form — `users/<id>/setup/types/<name>/type.yaml` + README, registered in `setup/registry.yaml` |
| **Instance** | A living thing under a principal (profile, project, workflow, session, etc.) |
| **Principal** | Namespace at `users/<id>/` — `instance.yaml` (with `system_version`) declaring `personal`, `projects`, `items`, `setup` (`principal_model.md`) |
| **Registry** | `users/<id>/setup/registry.yaml` — maps type names to paths (relative to `setup/`) and `extends` chains |
| **Context** | An instance whose type has `role: context` — `personal` and each project, at any depth, archived ones included. A hub: it declares its own single fields and designed parts, never items (`storage_rules.md`) |
| **Designed part** | What a context declares besides its single fields: the parts built into it (`program/`, `platform/`, `design/`). What a part declares lives inside it, whatever its type |
| **Item type** | A type that has a home. Under `items/`: session, task, page, source, issue, knowledge, act. Under `setup/`: type_package, interface, workflow, skill, rule, preference |
| **Item** | An instance of an item type. Unless an owner that is not a context declares it, it lives in its type's home and names its contexts with `in` |
| **Home** | The one directory field of the principal's `items` or `setup` instance whose `content_type` is the type or its nearest ancestor (`items/sessions/`, `setup/rules/`). Only directories directly under `items/` and `setup/` are homes |
| **`in`** | The one "belongs to" field: a list of context ids (`in: [project.ausna]`); a page may use a map (`{project.ausna: all}` or `{project.ausna: [k3f9]}`). No `in` means `personal.main`. For setup items, no `in` or `personal.main` means everywhere, unless `applies_to` narrows it; nested contexts do not inherit |
| **`items.yaml`** | A context's generated list of what is linked to it, from the `in` fields (a `derived: true` field). Jah rebuilds it; never edit it; no engine decides from it. Live list: `list-items <context> [--type <type>]`; rewrite: `rebuild-links [<context>]` |
| **Items** (instance) | `items/` — the principal's `items.<id>` instance (type `items`, `role: container`): the homes of sessions, tasks, pages, sources, issues, knowledge and activity |
| **Setup** (instance) | `setup/` — the principal's `setup.<id>` instance (type `setup`, `role: container`): the registry and the homes of types, interfaces, workflows, skills, rules, preferences, connectors; also `moved.yaml` and `migrations/` |
| **Derived field** | A field with `derived: true`: Jah rebuilds the file, nobody edits it, no engine reads it as truth, `validate-structure` checks it is current |
| **`system_version`** | On `users/<id>/instance.yaml`: the system version that `init_jah.py` or the migration ran with |
| **Machine folder** | Per-machine state outside the repo, at `env.machine_dir()`: `~/.jah/<principal>-<hash>/` (or under `$JAH_STATE`); holds `daemon.json`, `interface.json` (the interface's port and signed-in browsers) and `serve.log`. Never synced with the principal |
| **Bootstrap** | First-time copy from `system/bootstrap/` into a new principal |
| **Stable instances** | Long-lived instances (profile, context, workflows, sources) — vs session workspace |
| **Connector** | Optional principal-specific wiring under `users/<id>/setup/connectors/` — documents access method (MCP or native CLI); see `connectors.md` |
| **Connector access (MCP)** | External service via Model Context Protocol — requires per-agent MCP config documented in connector README |
| **Connector access (native CLI)** | External service via principal script/shell — agent-agnostic; no MCP setup |
| **Connector route** | One way to reach a service from a given host (repo MCP, user MCP, host connector, native CLI, direct API, browser) |
| **Route map** | `setup/connectors/routes.yaml` — every connector route per service and host; checked by `check-connectors` (not the type `registry`) |
| **Engine** | System protocol runtime under `system/engines/` |
| **Session** | Temporary working instance in `items/sessions/<slug>.<YYYY-MM-DD>-<NNN>/` (id `session.<slug>.<YYYY-MM-DD>-<NNN>`), with exactly one context in `in` |
| **Trace** | Record of what happened during a session |
| **Reference** | Citation of a source; internal = repo-relative path, external = full URL |
| **Profile** | Canonical personal facts in `users/<id>/personal/profile.md`; updated via `patch.md` |
| **Intention** | What the principal is trying to do, evidenced by this turn, this session, and goals they already stated (`agency.md`) |
| **Standing contract** | Prior instruction from the principal about how Jah may act (permission levels, activated rules). A clear current request that names the action satisfies it |
| **Foreign constraint** | A task file, type README, project rule, or preference that conflicts with the current intention. Evidence. Not a veto |
| **Mistake** | An intention mismatch: the literal action diverges from the intention Jah has evidence for. Not a moral judgment |
| **Suggestion** | Response to an ordinary mistake: do the action and state the possible mismatch (`agency.md`). Not the interface act of the same name (below) |
| **Warning** | Response to an important mistake: do not act yet; ask once. Important means hard to undo, or low confidence in the intention |
| **Provider block** | A refusal by the agent host under that host's own policy. Jah reports it and does not retry the slice |
| **Operation model** | Default agent phases: Orient → Plan → Act → Capture (`protocol.md`) |
| **Session plan** | Pre-implementation scope in `trace.md` — files to read, likely updates, open questions |
| **Context compilation** | Collecting goal-matched types, preferences, rules, tasks, sessions, sources, and session input before work |
| **Discovery protocol** | Active search, discovery log, and reference checklist — see `discovery_protocol.md` |
| **Knowledge base** | Curated IP index at `items/knowledge/` — see `knowledge_base.md` |
| **Knowledge entry** | One audited wisdom item (type `knowledge`) in `items/knowledge/entries/` registered in `index.yaml` |
| **Topic** | FORD field facet on an entry: `domain.field` from `topics.yaml` |
| **Context facet** | Where wisdom applies: `applies_to` refs (project, type, workflow, rule) |
| **Proactive capture** | Agent behavior: gap-fill, capture, improve — see `proactive_capture.md` |
| **Workflow** | Callable procedure (`type.workflow`); invoked by sessions via `workflow_id` |
| **Skill** | A way of doing a kind of work well that another person or agent can pick up (`type.skill`): an Agent Skills folder (`SKILL.md`, `check.md`) with Jah's `instance.yaml`, in `setup/skills/`. Named in a session's or workflow's `skills` field; `check.md` is its transfer test (`type_system.md` § Skills) |
| **System version** | Semver in `system/release/VERSION` for tracked system releases on GitHub |
| **Changelog** | Release history in `system/release/CHANGELOG.md` |
| **Archive** | `projects/archive/` — directory (`kind: project_archive`) of archived project instances; not itself a project (`archive.md`) |
| **Open structure** | Declared folder meaning via `instance.yaml` `fields`; default open growth (`open_structure.md`) |
| **System layer** | Declared field under `system/instance.yaml` (agent, bootstrap, engines, release, interface) |
| **Baseline fields** | Minimal `fields` on a container type — every instance must scaffold from this |
| **Grown fields** | Extra `fields` on an instance beyond the type baseline |
| **Type package** | `setup/types/<name>/` as living container + leaf schema (`type.type_package`); holds the type and what is part of it, never the principal's data |
| **Structural parity** | Declared `fields` match on-disk layout; checked by `validate_structure.py` |

## Interface terms

Protocol: `interface.md`; types: `type_system.md` § Interfaces, § Pages.

| Term | Meaning |
|------|---------|
| **Address** | What an act or a link points at: `target[#anchor][:range]`. The target is an instance id when there is one (`page.issue-0-thoughts`, `context.<project>`), otherwise a path from the principal root; the anchor is a block (`#^k3f9`) or a field (`#in`); the range is character offsets (`:14-58`). A selection is an address |
| **Act** | One change or look by anyone (principal, Jah, or an outside edit), an instance of type `act` written as one line in activity with who, from which surface (`via`), the op, and the address. Act ids are `<YYYY-MM-DD>.<n>` |
| **Activity** | `items/activity/`: the home of acts — the append-only record (`<YYYY-MM-DD>.jsonl`) and `current.yaml`. Local only |
| **Current** | `current.yaml` in `items/activity/`: what is open, selected, recent, pinned and pending right now. A cache, rebuilt from the record |
| **Interface** | An instance of `type.interface`: how the principal sees and works with instances of a type (`shows`), drawn by a renderer from `system/interface/`. Lives in its type package (the type's default) or in `setup/interfaces/` (a project's carries `in`) |
| **Renderer** | System code that draws an interface, named by its `renderer` field: `writer`, `reader`, `collection`, `session`, `fields` in `system/interface/web/src/renderers/`, or a path to the interface's own code. Never copied into `users/<id>/` |
| **Page** | An instance of `type.page`: the principal's own writing, in blocks, as one markdown file with frontmatter. `requires_approval: true`, so Jah suggests changes unless asked in words |
| **Now** | The principal's daily page, id `page.now-<YYYY-MM-DD>`, file `items/pages/now-<YYYY-MM-DD>.md`: the inbox for small things, with no title and no filing |
| **Suggestion (act)** | An act Jah proposes on an instance that requires approval (`op: suggest`). It waits beside its address until the principal accepts or rejects it; both answers are acts. Not the agency response called Suggestion above |

## Layers

1. **`system/`** — Declared layers: agent, bootstrap, engines, release (tracked on GitHub)
2. **`users/<id>/`** — Principal local world: contexts (`personal/`, `projects/`), `items/`, `setup/` (local)
3. **Machine folder** — `~/.jah/<principal>-<hash>/`: per-machine state such as `daemon.json`, outside the repo

Agent-service folders (`.cursor/`, `.claude/`) are outside this model.
