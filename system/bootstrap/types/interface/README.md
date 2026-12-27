# Interface Type

How the principal sees and works with instances of a type. A workflow is what Jah does with a type; an interface is how you see it. Both attach to the type from outside, so the type itself (`type.yaml` + README) never lists them.

```
workflow    what Jah does with a type    operates_on: type.page
interface   how you see a type           shows:       type.page
```

System protocol: `system/agent/type_system.md` § Interfaces; activity and suggestions: `system/agent/interface.md`.

## Status

An interface instance is a declaration. The daemon's web app draws it with a renderer (`writer`, `reader`, `collection`, `session`, `fields`) from `system/interface/web/src/renderers/`; agents and engines read it.

## Instance format

Each interface is a folder with one `instance.yaml`:

```yaml
id: interface.task-board
type: interface
name: Task Board
description: "A project's tasks as a board grouped by status."
shows: [type.task]
renderer: collection
options: {layout: board, group_by: status}
status: active
```

| Field | Notes |
|-------|-------|
| `shows` | Type ids. Subtypes match through `extends`. Omit for a standalone interface, which opens as itself |
| `renderer` | A built-in renderer name, or a path to the interface's own code. A subtype may set a top-level `renderer:` default for its instances |
| `options` | Renderer settings |
| `default` | `true` wins a tie in the same scope |
| `status` | `active`, `draft`, `deprecated`; only `active` resolves |

## Where interfaces live

| Place | `in` | Applies |
|-------|------|---------|
| `setup/types/<type>/interfaces/<name>/` | — | everywhere, as the type's default (declared by the type package's `fields.interfaces`) |
| `setup/interfaces/<name>/` | none, or `[personal.main]` | everywhere, unless `applies_to` narrows it |
| `setup/interfaces/<name>/` | `[project.<name>]` | inside that project only; nested projects do not inherit it |
| declared by a designed part, standalone (no `shows`) | — | itself; it lives inside the part that declares it |

`setup/interfaces/` is the home of `interface`: a `type.directory` with `content_type: interface`. A context does not hold an `interfaces/` folder.

## Which interface opens

To open an instance of type T:

1. Collect the active interfaces whose `shows` names T or an ancestor of T: those in `setup/interfaces/` whose `in` names the instance's context, the personal ones, and the type packages'.
2. The most specific type wins: an interface for `page` beats one for `base`. The writer and the reader both show `page`; the writer has `default: true`, so it opens and the reader is the alternative.
3. On a tie, the nearest scope wins (the instance's project, then personal, then the type package), then `default: true`.
4. The rest are alternative views (writer · reader, table · board).

An interface with no `shows` opens as itself. Every other instance, an interface with `shows` included, opens in its resolved interface.

## Starter set

| Interface | Path | `shows` | Renderer |
|-----------|------|---------|----------|
| `interface.fields` | `types/base/interfaces/fields/` | `type.base` | fields |
| `interface.reader` | `types/document/interfaces/reader/` | `type.document`, `type.page` | reader |
| `interface.writer` | `types/page/interfaces/writer/` | `type.page` | writer |
| `interface.collection` | `types/directory/interfaces/collection/` | `type.directory` | collection |
| `interface.session` | `types/session/interfaces/session/` | `type.session` | session |

## Actions

An interface's buttons are the active workflows whose `operates_on` is the instance's type or an ancestor, from the personal workflows and those whose `in` names the instance's project. A workflow with no `operates_on` is a button on the context it belongs to, and `run` on its own page. Interfaces declare no actions of their own.

## Growth

Interfaces are the principal's, like workflows: patch one (`options`), add one (a board for a project's tasks), replace a renderer with your own code. Jah may suggest any of these from activity (`system/agent/interface.md`).

## Do not

- Add an interface key to a type. Interfaces point at types; types do not point at interfaces.
- Copy renderer code into the principal tree. Point `renderer` at a built-in name or at your own code.
- Put protocol logic in a renderer. Call the engines (`system/interface/README.md`).
