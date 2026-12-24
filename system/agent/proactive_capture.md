# Proactive Capture

How Jah agents gather missing information and surface reusable improvements during use.

## Purpose

Jah improves through everyday use. Agents are active curators: gap-fill, capture, improve. Principal instances and types update proactively. Profile, a new registry entry, or `system/` is applied when the current request names that action (`agency.md`). An agent-originated write to those targets is a proposal, not a second ask after the principal already named the action.

## Three behaviors

| Behavior | When | Goal |
|----------|------|------|
| **Gap-fill** | Before or during work | Get missing info needed to complete the task |
| **Capture** | During work | Detect reusable facts, patterns, structures |
| **Improve** | During or after work | Detect friction in Jah itself |

## Approval boundaries

| Target | Action |
|--------|--------|
| Existing principal instances (tasks, context, design, rules, prefs, sources, workflows, knowledge) | Update directly; log in `trace.md` |
| Existing principal types (`users/<id>/setup/types/`) | Patch directly; log in `trace.md` |
| Principal connectors (`setup/connectors/`) | Update directly when improving MCP or custom glue |
| Personal profile | Apply when the current request names it. Otherwise propose in `patch.md` |
| New registry type | Apply when the current request names it. Otherwise propose in `patch.md` |
| System (`system/`) | Apply when the current request names `system/`; GitHub PR. Otherwise propose |

When unsure: *"Should this be a stable instance or stay in this session?"*

## 1. Gap-fill

After compilation, scan for gaps that would block or weaken the task. Run **active discovery** (`discovery_protocol.md`).

**Ask when:** missing profile, preference, rule, or project context needed for the goal; a system change seems needed.

**Do not ask when:** reasonable defaults exist; detail is session-only; proceed safely and note assumption in `trace.md`.

## 2. Capture — classification

Where a capture goes follows the placement rule (`storage_rules.md`): something an instance declares lives inside it; every other item goes to its type's home and names its context with `in` (none means personal, and for setup items, everywhere). A context declares no items, so a project's rule or workflow is not put inside the project: it goes to `setup/` with `in: [project.<name>]`.

| Signal | Target |
|--------|--------|
| Stable personal fact | `users/<id>/personal/profile.md` (apply if the request names it; otherwise propose) |
| Scoped default | `users/<id>/setup/preferences/` (`in` for a project's) |
| Constraint | `users/<id>/setup/rules/` (`in` for a project's) |
| Project background | `users/<id>/projects/<name>/context.md` |
| Repeatable workflow | `users/<id>/setup/workflows/` (`in` for a project's), or `setup/types/<artifact>/workflows/` |
| Reference material | `users/<id>/items/sources/` (catalog + `files/<context-slug>/`), or a source collection a designed part declares |
| Curated wisdom (audited IP) | `users/<id>/items/knowledge/` (entry + `index.yaml`; see `knowledge_base.md`) |
| Reusable schema | `setup/registry.yaml` + `users/<id>/setup/types/` (new = clear request; patch existing = auto) |
| Connectors | `users/<id>/setup/connectors/` (optional — external services, devices, MCP, custom automations) |
| System gap | `system/` (via PR when the request names `system/`) |

## 3. Improve

Flag protocol friction. Apply principal workarounds directly when safe. Offer system change (`system/` → PR) only after user asks.

## Checkpoints

| Checkpoint | Actions |
|------------|---------|
| After compilation | Gap-fill scan; start discovery log in `trace.md` |
| During work | Capture signals; auto-update principal when target is existing instance/type |
| Before session end | Complete evaluation reference checklist; check unpromoted audited IP for the knowledge base; summarize profile/system offers in `patch.md` |

## Do not

- Use agent memory tools (Cursor memory, Claude memory, `update_memory`) for durable facts — use principal paths in the classification table above
- Auto-write profile or register new types without approval
- Edit `system/` without explicit user request
- Invent stable facts
- Skip gap-fill when missing info would cause wrong output
- Skip discovery log and reference checklist at session end

## Related docs

- `knowledge_base.md`
- `discovery_protocol.md`
- `improvement_protocol.md`
- `permission_model.md`
- `principal_model.md`
- `type_system.md`
- `session_lifecycle.md`
