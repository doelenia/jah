# Session Type

One temporary workspace for one task, in one context. Example: `users/<principal>/items/sessions/jah.2026-12-24-001/`, id `session.jah.2026-12-24-001`.

**Agents:** read this file before creating or working in a session.

> **Default location — local repo.** Sessions (and their artifacts, and any regular files a session produces) are created **here in the local jah repo**, never on an external surface. "Create a session in `<project>`" always means a local session in `items/sessions/` with `in: [project.<project>]`, even when a same-named page exists in Notion or elsewhere. Only write to an external surface when the user names it for that specific item. See `system/agent/storage_rules.md` § *Default creation target*.

## Structure

```
users/<principal>/items/sessions/
  instance.yaml              # type: directory, content_type: session — read before creating sessions
  <slug>.<YYYY-MM-DD>-<NNN>/
    instance.yaml            # in: [<context id>] — exactly one context
    input.md
    compiled_context.md      # sensitivity: high (it embeds the profile)
    output.md
    evaluation.md
    trace.md
    patch.md
```

- **`<slug>`** is the folder name of the context the session was born in (`jah`, `ausna`, `personal`). Numbering is per slug and date; the date comes from the clock (`JAH_NOW` in tests).
- **The id** is `session.<slug>.<YYYY-MM-DD>-<NNN>`, unique across the principal. The API's `session_id` is this id.
- **`in`** names exactly one context: the project, or `personal.main`. The session is listed in that context's `items.yaml`.
- An archived project's sessions stay here; only the project folder moves.

## Agent protocol

1. Read `setup/types/session/type.yaml` and this README.
2. Create sessions with `python3 system/engines/cli.py new-session <context> "Goal"` (optional `--workflow-id`). `<context>` is a context id (`project.jah`, `personal.main`), a project name, or a project path.
3. Compile context before work: `python3 system/engines/cli.py compile-context <session-path>` (e.g. `users/<principal>/items/sessions/jah.2026-12-24-001`).
4. Read `compiled_context.md` and run **active discovery** (`system/agent/discovery_protocol.md`).
5. Resolve `in` → read the context's `instance.yaml` (and its `items.yaml` for what else is linked to it) and the relevant field type READMEs.
6. Link tasks: set `task_id` on the session or `session` on the task when work starts.
7. Write session artifacts freely (L2). Update existing principal instances/types directly when capture is clear (L3).
8. Profile, a new registry entry, or `system/`: a clear request that names the action is the approval (`system/agent/agency.md`). Do not ask a second time. If the agent is proposing the write, use `patch.md`.
9. End with complete `output.md`, `evaluation.md` (reference checklist), `trace.md` (discovery log), and `patch.md` (profile/system/new-type proposals only).

## Field types

| Field | Type | Notes |
|-------|------|-------|
| `goal` | scalar | Set at creation |
| `in` | scalar (many) | The one context the session belongs to, by id |
| `workflow_id` | scalar | Explicit workflow invocation |
| `workflow` | scalar | A workflow folder, or `auto` |
| `target_type` | scalar | Hint for auto resolution |
| `target` | scalar | Optional address the session was started on (a workflow button in an interface) |
| `host_thread` | scalar | Optional chat host thread or session id, for resuming on that host |
| `task_id` | scalar | Optional linked task |
| `input`, `output`, … | type.session_artifact | See `types/session_artifact/README.md` |
