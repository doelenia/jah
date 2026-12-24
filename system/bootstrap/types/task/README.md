# Task Type

Planned work item — backlog and lifecycle tracking distinct from ephemeral **sessions** (execution) and repeatable **workflows** (procedures).

Each **leaf folder** is one `type: task` instance. Tasks live in **`items/tasks/`**, the home of `task`: a `type.directory` with `content_type: task`. Read `items/tasks/instance.yaml` before creating or updating tasks.

**Agents:** read `items/tasks/instance.yaml`, then this file. The placement rule: `system/agent/storage_rules.md`.

## Tasks vs sessions vs workflows

| Concept | Role | Lifetime |
|---------|------|----------|
| **Task** | Planned work with status (backlog → done) | Persistent until closed |
| **Session** | Isolated workspace executing one unit of work | Temporary |
| **Workflow** | Callable repeatable procedure | Persistent template |

A task may spawn a session when work starts (`status: in_progress`, `session` field set).

## Structure

```
users/<principal>/items/tasks/
  instance.yaml              # type: directory, content_type: task
  index.md                   # catalog — required
  <name>/
    instance.yaml            # type: task (leaf) — in: [project.<name>], or no in for personal
    description.md           # goal, acceptance criteria, notes
```

A task belongs to the contexts its `in` names; with no `in` it is on the personal backlog. A project's tasks are the ones whose `in` names it: its `items.yaml` lists them, and `list-items <project> --type task` gives them live. A project does not hold a `tasks/` folder.

## Agent protocol

1. Read `items/tasks/instance.yaml` (type.directory), `setup/types/task/type.yaml`, and this README.
2. Read the task folder's `instance.yaml` for `id`, `status`, `scope`, `in`.
3. When creating a new task:
   - Create folder under `items/tasks/<kebab-name>/`.
   - Add `instance.yaml` with `type: task`, `status: pending`, `scope`, and `in` naming the project (none for a personal task).
   - Write `description.md` with goal and acceptance criteria.
   - Add entry to `items/tasks/index.md`, in the section of the task's context.
4. When starting work on a task:
   - Create or reuse a session.
   - Set task `status: in_progress` and `session: <session-id>`.
5. When work completes, set `status: done` and keep the linked session for traceability.

## Instance example

```yaml
id: task.example.my_task
type: task
name: My Task
status: pending
scope: project
in: [project.example]
priority: medium
description:
  type: document
  storage: description.md
```
