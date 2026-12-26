# Context Compilation

## Why it exists

Sessions should not rely on vague recall. Before work starts, Jah collects **goal-matched** type definitions, preferences, rules, tasks, sessions, sources, and the session's context into `compiled_context.md`.

After compilation, agents **orient and plan** before any implementation writes (`discovery_protocol.md` § Scope expansion), then **gap-fill** and run active discovery (`proactive_capture.md`).

## How to compile

```bash
python3 system/engines/cli.py compile-context users/<id>/items/sessions/<slug>.<YYYY-MM-DD>-<NNN>
python3 system/engines/cli.py compile-context <session-path> --stdout   # print it; write nothing
```

`--stdout` prints the compiled context instead of writing `compiled_context.md`, and skips the `items.yaml` rebuild, so it writes nothing (a read-only look at a session).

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
9. **Matched knowledge** — up to 8 entries of `items/knowledge/`, the context's own first, each with the start of its summary (below)
10. Directory container boundaries (`items/knowledge/`, `items/sources/index.md`, `setup/workflows/index.md`, `items/tasks/index.md`, and the catalogs of collections declared by designed parts)
11. **Principal connectors** — `connectors.md` protocol + `setup/connectors/README.md` index when present
12. **Linked items** — counts by type of what is linked to the context, and the path of its `items.yaml`
13. **Recent activity** — the acts of the last 3 days on the context (below)
14. **Related pages** — the pages whose `in` names the context, with their words (below)
15. **Resolved workflows** — selective (see below)
16. **Skills** — resolved and available (below)
17. Session `input.md`

Output sections: Session Goal, **Agency**, **Operation Checklist**, **Constitution**, **Agency** (full contract), Agent Protocol, System Principles, Scoped Types, Personal Profile, Personal Preferences, **Rule Index**, **Session-start Rules**, Project Context, Project Instance, Grown Project Fields, **Linked Items**, **Recent Activity**, Linked Task, Related Tasks, Related Sessions, **Related Pages**, Matched Knowledge, Directory Boundaries, **Principal Connectors**, Resolved Workflows, Available Workflows, **Resolved Skills**, **Available Skills**, Session Input, Required Output Files, Approval Boundaries.

`compiled_context.md` embeds the profile, so the session's `compiled_context` field is `sensitivity: high`: acts on it record no content.

## Recent activity and related pages

**Recent Activity** follows Linked Items. It lists the acts of today and the two days before (by `env.now()`, so `JAH_NOW` sets "today") on the session's context: the context itself (`project.demo`), what it declares (its `context.md`, its designed parts and what they hold, never a nested context's), and every item linked to it (`layout.linked_items`). Each act's target is read as it is named now: an old id through `moved.yaml`'s `ids` (`session.2026-12-22-001` → `session.demo.2026-12-22-001`) and an old path through its `paths`, because acts keep the ids and paths they were written with. An `accept` or `reject` counts where its suggestion was. Acts are grouped by instance, oldest first, one short line each (`activity/note.py`'s `format_act`); past 60 acts the earliest are counted, not shown. A whole day: `activity --day <YYYY-MM-DD>`.

**Related Pages** follows Related Sessions. It shows each page whose `in` names the context, newest first: the whole page when `in` says `all`, or only the blocks `in` lists (each with the blocks nested under it). Each page is fenced, cut to 150 lines, with 600 lines for the section; pages that do not fit are listed by path. Linked Items gives the counts; this section gives the words.

## Skills

**Resolved Skills** and **Available Skills** follow Available Workflows. Resolved Skills holds the full `SKILL.md` of each skill named in the session's `skills` field or in an invoked workflow's `skills`. Available Skills lists the name, way and description of up to 8 other active skills that are in scope for the session's context and match its goal; an agent loads one with `resolve-skill <id>`. When the skills engine is not installed, both sections say so.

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

`check-write` also gives the advisory "lands as a suggestion unless the principal asked for this change" for a target where `requires_approval` is true, such as every page (`interface.md` § Suggestion by permission).

Workflows declare `dependencies` on preferences and rules; `evaluation.md` checks compliance.

## Matched Knowledge

`compile-context` lists at most 8 knowledge entries, in this order:

1. **For this context** — `applies_to` names it, by id (`project.jah`) or by name (`workflow.jah.blog`). They all match.
2. **For no context in particular** — no `applies_to`, or one that names only types, skills or personal. They match when a word of the goal or input occurs in the `summary`, `topic` or id.
3. **For other contexts** — they need more than a shared word: the goal names that context, or holds two words of the entry's id, or the goal or input writes the entry's id or one of its `applies_to` refs.

Within each group, entries whose id shares the most words with the goal come first, then audited ones, then stable ones. A project inside another does not get its parent's entries as its own.

The section shows metadata and the summary. A summary much over 1,200 characters is cut there, at a sentence or word end, and a **summary cut** line gives both lengths and the command that prints the whole entry:

```bash
python3 system/engines/cli.py resolve-knowledge <knowledge-id>
```

Only cite entries with `audit: reviewed` or `audit: endorsed` as authoritative. See `knowledge_base.md`.

## Related docs

- `knowledge_base.md` — entry schema and agent protocol
- `storage_rules.md` — the placement rule, the layout, `in` and `items.yaml`
- `discovery_protocol.md` — active search after compile
- `session_lifecycle.md` — session checkpoints
