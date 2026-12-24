# Context Compilation

## Why it exists

Sessions should not rely on vague recall. Before work starts, Jah collects **goal-matched** type definitions, preferences, rules, tasks, sessions, sources, and the session's context into `compiled_context.md`.

After compilation, agents **orient and plan** before any implementation writes (`discovery_protocol.md` § Scope expansion), then **gap-fill** and run active discovery (`proactive_capture.md`).

## How to compile

```bash
python3 system/engines/cli.py compile-context users/<id>/items/sessions/<slug>.<YYYY-MM-DD>-<NNN>
```

The engine finds the session's **context** through `layout.session_context`: the one context named in the session's `in` (a project, or `personal.main`). Every other file comes through declarations (`system/engines/layout.py`), never from fixed folder names: the homes under `items/` and `setup/`, plus any collection a designed part declares. Where things live: `storage_rules.md`.

At every session start it first rebuilds that context's `items.yaml` (the generated list of what is linked to it), then loads (via active principal from `jah.yaml`):

1. **Agent protocol** — `constitution.md`, `agency.md`, `discovery_protocol.md`, `knowledge_base.md`, `proactive_capture.md`, `open_structure.md`, `connectors.md`
2. **System principles** — glossary, protocol, type_system
3. **Scoped types** — types referenced by the context, session, workflows, and linked task (not the full registry)
4. Personal profile (`personal/profile.md`) and the **preferences that apply** to the session's context (below)
5. The **rules that apply** to the session's context (below)
6. The context's `context.md` (projects), `instance.yaml`, and **designed parts** (e.g. `design/`): Grown Project Fields lists what each part holds, with counts, and shows each part's `instance.yaml`, `index.md` or `README.md` and the files matched to the goal, within line limits (150 per file, 1,500 for the section). Code repositories, `node_modules` and hidden folders are counted, never read
7. **Linked task** — from session `task_id` or task `session` field
8. **Related tasks** and **related sessions** — items whose `in` names the context, matched to the goal
9. **Matched knowledge** — goal keyword match against `items/knowledge/` entries (topic, summary, `applies_to`)
10. Directory container boundaries (`items/knowledge/`, `items/sources/index.md`, `setup/workflows/index.md`, `items/tasks/index.md`, and the catalogs of collections declared by designed parts)
11. **Principal connectors** — `connectors.md` protocol + `setup/connectors/README.md` index when present
12. **Linked items** — counts by type of what is linked to the context, and the path of its `items.yaml`
13. **Resolved workflows** — selective (see below)
14. Session `input.md`

Output sections: Session Goal, **Agency**, **Operation Checklist**, **Constitution**, **Agency** (full contract), Agent Protocol, System Principles, Scoped Types, Personal Profile, Personal Preferences, **Rule Index**, **Session-start Rules**, Project Context, Project Instance, Grown Project Fields, **Linked Items**, Linked Task, Related Tasks, Related Sessions, Matched Knowledge, Directory Boundaries, **Principal Connectors**, Resolved Workflows, Available Workflows, Session Input, Required Output Files, Approval Boundaries.

`compiled_context.md` embeds the profile, so the session's `compiled_context` field is `sensitivity: high`: acts on it record no content.

## Which setup items apply

Rules, workflows, preferences and interfaces live in their homes under `setup/` and say where they apply with `in`:

| `in` | Applies to |
|------|------------|
| empty, or `[personal.main]` | every session, unless its `applies_to` narrows it |
| a project's id (`[project.us-taxes]`) | that project's sessions only |

**Nested contexts do not inherit.** A session in a nested project sees its own context's items and the personal ones, never its parent project's. The engines decide this in one place (`layout.in_scope`).

## Agency and Operation Checklist

The first section after Session Goal is **Agency**: the decision bullets from `agency.md`, verbatim. They outrank a conflicting task file, rule, or the model's own judgment. The full contract is loaded again with the constitution.

The next section restates the default operation model:

**Orient → Plan → Act → Capture** — no implementation writes until Orient and Plan are complete. See `protocol.md` § Operation model.

## Task linking

| Link | How |
|------|-----|
| Session → task | Optional `task_id` on session `instance.yaml` |
| Task → session | `session: session.<slug>.<YYYY-MM-DD>-<NNN>` on task `instance.yaml` |

Compile resolves either direction and loads the task `instance.yaml` and `description.md`.

## Workflow resolution

Sessions are call sites. `compile_context.py` resolves which workflows to load — not every workflow that applies.

### Session invocation fields

| Field | Purpose |
|-------|---------|
| `workflow_id` | Explicit call, e.g. `workflow.us_taxes.tax_filing` |
| `workflow` | Path to a workflow folder, or `auto` |
| `target_type` | Hint for auto mode, e.g. `type.blog_post` |
| `task_id` | Explicit task to link, e.g. `task.jah.my_task` |

```bash
python3 system/engines/cli.py new-session us-taxes "Goal" \
  --workflow-id workflow.us_taxes.tax_filing
```

### Resolution priority

1. **`workflow_id` set** → load that workflow + dependencies
2. **`workflow` path set** (not `auto`) → load that folder
3. **`target_type` set** → load active workflows where `operates_on` matches
4. **Goal/input keyword match** → match against catalog, name, description
5. **Default** → list candidates in **Available Workflows**; load body if exactly one match

Workflow discovery searches every collection of `workflow` (`layout.collections("workflow")`), keeping those that apply to the session's context (§ Which setup items apply):

- `setup/workflows/` — the home: personal workflows and each project's (`in: [project.<name>]`)
- any workflow collection a designed part declares
- `setup/types/*/workflows/` (type-scoped workflows in type packages)

### Compiled workflow sections

- **Resolved Workflows** — invoked instance, requirements, body, evaluation, examples
- **Available Workflows** — catalog of other active workflows not invoked

## How rules propagate

Rules live in `setup/rules/`. Those that apply to the session's context (personal rules everywhere, a project's in its own sessions, never a parent's) appear in the **Rule Index** (metadata) for every session. **Session-start Rules** loads bodies for rules matching `session_start` and the session goal. Other triggers use `resolve-rules`.

```bash
python3 system/engines/cli.py resolve-rules users/<id>/items/sessions/<slug>.<YYYY-MM-DD>-<NNN> \
  --trigger pre_write --target <path>
python3 system/engines/cli.py check-write <session-path> --target <path>
```

Workflows declare `dependencies` on preferences and rules; `evaluation.md` checks compliance.

## Matched Knowledge

`compile_context.py` loads knowledge entries whose `summary`, `topic`, or `applies_to` match the session goal or the context's name. Summaries and metadata only — resolve full entries with:

```bash
python3 system/engines/cli.py resolve-knowledge <knowledge-id>
```

Only cite entries with `audit: reviewed` or `audit: endorsed` as authoritative. See `knowledge_base.md`.

## Related docs

- `knowledge_base.md` — entry schema and agent protocol
- `storage_rules.md` — the placement rule, the layout, `in` and `items.yaml`
- `discovery_protocol.md` — active search after compile
- `session_lifecycle.md` — session checkpoints
