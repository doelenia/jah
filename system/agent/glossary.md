# Glossary

Use this vocabulary consistently across Jah. **One term per concept** — do not use synonyms in docs or scripts.

## Terminology canon

| Use | Never use | Meaning |
|-----|-----------|---------|
| **system** | kernel | Tracked protocol layer at `system/` |
| **principal** | (top-level) memory | A user's local world: `users/<id>/` |
| **registry** | built-in types | `registry.yaml` — authoritative type index for a principal |
| **bootstrap** | — | `system/bootstrap/` — copy-once starter kit |
| **starter types** | built-in types | Types copied from bootstrap into `users/<id>/types/` |
| **instance** | — | Living thing with `instance.yaml` |
| **type** | — | Schema registered in the principal's registry |
| **workflow** | work_pattern | Callable `type.workflow` instance |
| **system version** | kernel version | Semver in `system/release/VERSION` |
| **engine** | tool (system) | Protocol runtime under `system/engines/` |
| **connector** | integration, principal tool, tools (principal) | Optional wiring under `users/<id>/connectors/` |
| **interface** | app | A `type.interface` instance: how the principal sees a type |
| **page** | doc, note | The principal's own writing (`type.page`); Jah's writing is a **document** |
| **current** (`current.yaml`) | now.yaml | The present state in `activity/`; **Now** names the daily page |

## Core terms

| Term | Meaning |
|------|---------|
| **Type** | Reusable form — `users/<id>/types/<name>/type.yaml` + README, registered in `registry.yaml` |
| **Instance** | A living thing under a principal (profile, project, workflow, session, etc.) |
| **Principal** | Namespace at `users/<id>/` — registry, types, personal, projects, optional connectors |
| **Registry** | `users/<id>/registry.yaml` — maps type names to paths and `extends` chains |
| **Bootstrap** | First-time copy from `system/bootstrap/` into a new principal |
| **Stable instances** | Long-lived instances (profile, context, workflows, sources) — vs session workspace |
| **Connector** | Optional principal-specific wiring under `users/<id>/connectors/` — documents access method (MCP or native CLI); see `connectors.md` |
| **Connector access (MCP)** | External service via Model Context Protocol — requires per-agent MCP config documented in connector README |
| **Connector access (native CLI)** | External service via principal script/shell — agent-agnostic; no MCP setup |
| **Connector route** | One way to reach a service from a given host (repo MCP, user MCP, host connector, native CLI, direct API, browser) |
| **Route map** | `users/<id>/connectors/routes.yaml` — every connector route per service and host; checked by `check-connectors` (not the type `registry`) |
| **Engine** | System protocol runtime under `system/engines/` |
| **Session** | Temporary working instance under a project |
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
| **Knowledge base** | Curated IP index at `knowledge-base/` — see `knowledge_base.md` |
| **Knowledge entry** | One audited wisdom item in `knowledge-base/entries/` registered in `index.yaml` |
| **Topic** | FORD field facet on an entry: `domain.field` from `topics.yaml` |
| **Context facet** | Where wisdom applies: `applies_to` refs (project, type, workflow, rule) |
| **Proactive capture** | Agent behavior: gap-fill, capture, improve — see `proactive_capture.md` |
| **Workflow** | Callable procedure (`type.workflow`); invoked by sessions via `workflow_id` |
| **System version** | Semver in `system/release/VERSION` for tracked system releases on GitHub |
| **Changelog** | Release history in `system/release/CHANGELOG.md` |
| **Archive** | `projects/archive/` — directory (`kind: project_archive`) of archived project instances; not itself a project (`archive.md`) |
| **Open structure** | Declared folder meaning via `instance.yaml` `fields`; default open growth (`open_structure.md`) |
| **System layer** | Declared field under `system/instance.yaml` (agent, bootstrap, engines, release, interface) |
| **Baseline fields** | Minimal `fields` on a container type — every instance must scaffold from this |
| **Grown fields** | Extra `fields` on an instance beyond the type baseline |
| **Type package** | `types/<name>/` as living container + leaf schema (`type.type_package`) |
| **Structural parity** | Declared `fields` match on-disk layout; checked by `validate_structure.py` |

## Interface terms

The interface layer is being built; these terms are fixed now. Protocol: `interface.md`; types: `type_system.md` § Interfaces, § Pages.

| Term | Meaning |
|------|---------|
| **Address** | What an act or a link points at: `target[#anchor][:range]`. The target is an instance id when there is one (`page.issue-0-thoughts`, `context.<project>`), otherwise a path from the principal root; the anchor is a block (`#^k3f9`) or a field (`#about`); the range is character offsets (`:14-58`). A selection is an address |
| **Act** | One change or look by anyone (principal, Jah, or an outside edit), written as one line in activity with who, from which surface (`via`), the op, and the address. Act ids are `<YYYY-MM-DD>.<n>` |
| **Activity** | `users/<id>/activity/`: the append-only record of acts (`YYYY-MM-DD.jsonl`) and `current.yaml`. A protocol store, like the knowledge base, not a type. Local only |
| **Current** | `activity/current.yaml`: what is open, selected, recent, pinned and pending right now. A cache, rebuilt from the record |
| **Interface** | An instance of `type.interface`: how the principal sees and works with instances of a type (`shows`), drawn by a renderer from `system/interface/`. Lives where workflows live: type packages, `personal/interfaces/`, project `interfaces/` |
| **Renderer** | System code that draws an interface, named by its `renderer` field: `writer`, `reader`, `collection`, `session`, `fields` in `system/interface/web/src/renderers/`, or a path to the interface's own code. Never copied into `users/<id>/` |
| **Page** | An instance of `type.page`: the principal's own writing, in blocks, as one markdown file with frontmatter. `requires_approval: true`, so Jah suggests changes unless asked in words |
| **Now** | The principal's daily page, `personal/now/YYYY-MM-DD.md`: the inbox for small things, with no title and no filing |
| **Suggestion (act)** | An act Jah proposes on an instance that requires approval (`op: suggest`). It waits beside its address until the principal accepts or rejects it; both answers are acts. Not the agency response called Suggestion above |

## Layers

1. **`system/`** — Declared layers: agent, bootstrap, engines, release (tracked on GitHub)
2. **`users/<id>/`** — Principal local world: registry, types, instances, optional connectors (local)

Agent-service folders (`.cursor/`, `.claude/`) are outside this model.
