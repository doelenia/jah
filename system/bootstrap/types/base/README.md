# Base Type

Root schema for all Jah types. Every other type extends this.

**Agents:** read this file when creating a new type or any `instance.yaml`. Run **Type coherence review** (`system/agent/type_system.md`) before any type or instance shape change.

## Required on every instance

```yaml
id: <unique-id>
type: <type-name>   # a key of setup/registry.yaml — e.g. project, session, preference
name: <human name>
```

## Open fields (default)

`type.base` sets `open_fields: true`. Container instances may declare registry-resolvable fields beyond the type's minimal baseline. Opt-out (`open_fields: false`) is rare.

## Container vs leaf `fields`

| Type role | `fields` in `type.yaml` |
|-----------|-------------------------|
| **Container** (`role: container`) or **context** (`role: context`) | Minimal baseline — every instance must scaffold from this and may grow beyond it |
| **Leaf** (task, workflow, session, …) | Item schema — not instance field growth |

## Field instances

Container and context instances (principal, items, setup, project, personal, type_package) declare child field instances in a `fields:` block:

```yaml
fields:
  context:
    id: context.jah
    type: context
    storage: context.md
  design:
    id: directory.design.jah
    type: directory
    content_type: document
    storage: design/
```

The type baseline lists required scaffolding (e.g. `context`). Grown fields (e.g. `design/`) are declared only on the instance. A context (`role: context`) declares no directory of an item type: those items live in their type's home and name the context with `in` (`system/agent/storage_rules.md`).

Optional field keys: `sensitivity` (everything stored there is sensitive) and `derived: true` (Jah rebuilds the file; nobody edits it by hand and no engine reads it as truth, e.g. a context's `items.yaml`).

Each field's `type` must resolve in `setup/registry.yaml`. Before working with a field, read that type's README.
