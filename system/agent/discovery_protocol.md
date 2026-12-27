# Discovery Protocol

How Jah agents actively link relevant files before and during work.

## Purpose

Compiled context pre-loads goal-matched dependencies. Agents still **discover** anything missing — search, read, document, and ask when unsure.

Discovery is not optional search after the fact. It starts with **scope expansion** so agents do not optimize for a single deliverable while missing related principal instances.

## When to run

| Checkpoint | Action |
|------------|--------|
| After compilation | Read Operation Checklist; run scope expansion; write Session plan in `trace.md` |
| Before implementation writes | Confirm plan lists files to read/update; types resolved |
| During work | Follow references; search when a claim needs a source; **rule checkpoints** on scope shift or principal writes |
| Before session end | Diff plan vs outcome; complete discovery log and reference checklist |

## Scope expansion (mandatory before implementation)

After reading compiled context, **enumerate candidate relevant paths** before choosing what to read or write.

1. **Context** — everything about a context is two things: its folder, and the items whose `in` names it.
   - Its folder: read the session's context `instance.yaml` (`projects/<slug>/instance.yaml`, or `personal/instance.yaml`) → `fields`; list every declared path (single fields and designed parts: `context.md`, `design/`, `program/`, …).
   - Its items: the context's `items.yaml` is the quick list of what is linked to it (sessions, tasks, pages, sources, issues, rules, workflows …, each with id, path and title). It is generated: Jah rebuilds it, and it can lag a hand edit. For the live list, run `python3 system/engines/cli.py list-items <context> [--type <type>]`, which reads the `in` fields.
   - Neither list replaces reading `instance.yaml`: resolve each item you touch (`instance.yaml` → type → README).
2. **Principal cross-links** — from compiled context and goal keywords:
   - knowledge entries whose `applies_to` matches this context, type, or workflow
   - linked and related tasks and sessions
   - personal rules and preferences (in `setup/`, no `in`) when the goal touches them
   - skills: Resolved Skills and Available Skills in compiled context; load an available one with `python3 system/engines/cli.py resolve-skill <id>` when the work calls for it
3. **Work-type siblings** — for the kind of work (system feature, project doc, workflow, type patch): which sibling artifacts are usually also in scope?
   - the context's `design/`, `context.md`
   - `items/knowledge/` entries and index
   - related `setup/types/<name>/` README and type.yaml
   - prior sessions on the same topic (in the context's `items.yaml`, or `list-items <context> --type session`)
4. **Record candidates** — add paths to **Session plan** in `trace.md` (read list and likely-update list) before any implementation write.

Scope expansion answers: *"What else might be relevant?"* — not *"What did the user message mention?"*

## Active discovery steps

1. **Start from compiled context** — Operation Checklist, linked task, related tasks/sessions, linked items, grown project fields, scoped types, matched knowledge.
2. **Scope expansion** — complete the four steps above; update Session plan in `trace.md`.
3. **Search when gaps remain** — use `list-items`, repo search (`grep`, semantic search, `list-instances`) for:
   - the context's `design/`, `context.md` and designed parts
   - its tasks, sources and pages (`items/tasks/`, `items/sources/`, `items/pages/` entries whose `in` names it)
   - prior sessions on the same topic (`items/sessions/`, by `in`)
   - personal `profile.md`; preferences and rules in `setup/preferences/`, `setup/rules/`
   - `items/knowledge/` — `index.yaml`, `entries/`, `topics.yaml`; or `resolve-knowledge`
   - `setup/types/<name>/` when schema is in scope
   - `setup/skills/` for a way of doing this kind of work: the context's (`list-items <context> --type skill`) and the personal ones (no `in`)
   - `system/` docs when changing protocol (L5 — a clear request that names `system/` is the approval)
4. **Read before acting** — resolve `instance.yaml` → type → README for every instance you touch.
5. **Document in `trace.md`**:

```markdown
## Session plan

| Item | Path or note |
|------|----------------|
| Goal | (from session) |
| Files to read | users/.../design/, system/agent/knowledge_base.md, … |
| Files likely to update | users/.../projects/jah/design/, items/knowledge/entries/, … |
| Open questions | … |

## Discovery log

| Path | Why read | Used? |
|------|----------|-------|
| users/.../items/tasks/foo/instance.yaml | Linked task | yes |
| users/.../items/knowledge/entries/foo.yaml | Matched knowledge | yes |
```

6. **Ask the user** when:
   - Missing info would cause wrong output
   - Unsure whether a fact belongs in stable memory or the session
   - A **system/** change seems needed and the current request did not name `system/`
   - A **profile** update seems warranted and the current request did not name the profile

## Auto-update vs ask

| Target | Agent may update without a new request | Agent-originated write |
|--------|----------------------------------------|------------------------|
| Existing principal instances (tasks, context, design, rules, prefs, sources, workflows, skills, knowledge) | Yes | — |
| Existing principal type definitions (`setup/types/`) | Yes | — |
| Principal connectors (`setup/connectors/`) | Yes | — |
| New registry type registration | When the current request names it | Otherwise propose in `patch.md` |
| Personal profile | When the current request names it | Otherwise propose in `patch.md` |
| `system/` | When the current request names `system/` (then a GitHub PR) | Otherwise propose; do not edit |

When a task uses an external service, orient on `setup/connectors/README.md` and the connector's `README.md` before acting. MCP config is per-agent — connector docs are canonical (`connectors.md`).

When auto-updating, cite the source path in the session `trace.md` and record what changed.

## Rule checkpoints

When scope changes or before writes outside the session folder, resolve applicable rules and attest in `trace.md`. See `constitution.md` C1–C10.

### When to checkpoint

| Trigger | Run when |
|---------|----------|
| `topic_shift` | Write target moves to a new context, designed part, item home, or instance type |
| `pre_write` | Before writing to any principal path (L3) outside the current resolved scope |
| `pre_approval` | Before L4+ actions: profile, new registry entry, `system/` edit, publish |
| Type-system work | Before create/register/patch/design of types or typed instances — log `## Type coherence review` (`type_system.md`) |

### How to checkpoint

1. Run resolve-rules:
   ```bash
   python3 system/engines/cli.py resolve-rules <session-path> \
     --trigger <trigger> --target <path>
   ```
2. Read matched rules; resolve types for the write target (`instance.yaml` → type → README). Matched rules are evidence. The agency block printed above them outranks a rule that conflicts with the current intention (`agency.md`).
3. Append to `trace.md`:

```markdown
## Rule checkpoint

| Field | Value |
|-------|-------|
| trigger | pre_write |
| target | users/katakuchi/projects/jah/design/foo.md |
| rule_ids | rule.general.require_references |
```

## Related docs

- `constitution.md` — meta-rules and triggers
- `protocol.md` — operation model (Orient → Plan → Act → Capture)
- `knowledge_base.md` — knowledge entry protocol
- `context_compilation.md` — what compile loads automatically
- `proactive_capture.md` — gap-fill, capture, improve
- `permission_model.md` — L2–L7 boundaries
- `session_lifecycle.md` — session checkpoints
