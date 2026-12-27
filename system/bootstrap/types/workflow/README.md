# Workflow Type

Callable repeatable procedure — like a function with preconditions, body, and postconditions.

Each **leaf folder** is one `type: workflow` instance. Workflows live in **`setup/workflows/`**, the home of `workflow`: a `type.directory` with `content_type: workflow`. Read `setup/workflows/instance.yaml` before creating or invoking a workflow.

**Agents:** read `setup/workflows/instance.yaml`, then this file. The placement rule: `system/agent/storage_rules.md`.

## Types vs memory

| Layer | Location | Role |
|-------|----------|------|
| **Type** | `setup/types/workflow/` | Schema, agent protocol, templates |
| **Type scaffold** | `setup/types/<artifact_type>/workflows/<name>/` | Default signature + markdown templates (not invoked directly) |
| **Setup** | `setup/workflows/<name>/` | Living callable instances; `in` says which project's sessions they serve |

Types hold contracts and scaffolds. `setup/workflows/` holds what you actually invoke.

## Structure

```
users/<principal>/setup/workflows/
  instance.yaml              # type: directory, content_type: workflow
  index.md                   # catalog — required
  <name>/
    instance.yaml            # type: workflow (leaf) — in: [project.<name>], or no in for personal
    requirements.md          # preconditions
    workflow.md              # procedure body
    evaluation.md            # postconditions
    examples.md
    common_failures.md       # optional
```

## Which sessions a workflow serves

| `in` | Serves |
|------|--------|
| none, or `[personal.main]` | every session, unless `applies_to` narrows it |
| `[project.<name>]` | that project's sessions only; nested projects do not inherit it |

A project's workflows are listed in its `items.yaml`; `list-items <project> --type workflow` gives them live. A project does not hold a `workflows/` folder.

## Scope

`scope` is the workflow's kind, not its place: where it applies is `in`.

| scope | Meaning | Example |
|-------|---------|---------|
| `personal` | Cross-project utility | `setup/workflows/literature-review/` (no `in`) |
| `type` | Operates on instances of an artifact type | Draft a `type.blog_post` |
| `project` | Project-specific procedure | `workflow.us_taxes.tax_filing` |

## Invocation (sessions)

Sessions are call sites. Set in session `instance.yaml`:

- `workflow_id` — explicit call (strongest), e.g. `workflow.us_taxes.tax_filing`
- `workflow` — a workflow folder, or `auto` for compile-time resolution
- `target_type` — hint for auto mode, e.g. `type.blog_post`

`compile_context.py` resolves workflows at compile time — only invoked workflows load full bodies.

## Agent protocol

1. Read `setup/workflows/instance.yaml` (type.directory), `setup/types/workflow/type.yaml`, and this README.
2. Read the workflow folder's `instance.yaml` for `id`, `scope`, `dependencies`.
3. Each document field (`requirements`, `workflow`, …) is `type.document` — see `types/document/README.md`.
4. When creating a new workflow:
   - Create folder under `setup/workflows/<name>/` (on a name already taken, prefix the project's slug: `ausna.blog/`).
   - Add `instance.yaml` with `type: workflow`, `scope`, `status: active`, and `in` naming the project it serves (none for a personal one).
   - Create the four core markdown files.
   - Add entry to `setup/workflows/index.md`, in the section of the workflow's context.
5. To scaffold from a type default: copy from `setup/types/<artifact_type>/workflows/<name>/` into `setup/workflows/<name>/`, set `in`, then customize.

## Type scaffolds

When an artifact type needs default procedures, add scaffolds only under types:

```
types/blog_post/workflows/draft/
  signature.template.yaml
  workflow.template.md
  requirements.template.md
  evaluation.template.md
```

Instantiate into `setup/workflows/draft/` (with `in` for the project) on first use. Instances override type scaffolds.

## Instance examples

```yaml
# Project-scoped
id: workflow.us_taxes.tax_filing
type: workflow
name: Tax Filing
scope: project
in: [project.us_taxes]
status: active
dependencies:
  - personal/profile.md

---
# Type-scoped (when artifact type exists)
id: workflow.blog.draft
type: workflow
name: Draft Blog Post
scope: type
operates_on: type.blog_post
status: active
dependencies:
  - setup/preferences/writing/general.md
  - setup/rules/writing/
```
