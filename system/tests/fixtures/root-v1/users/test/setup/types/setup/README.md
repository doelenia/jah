# Setup Type

The principal's `setup/` folder: how Jah works for this principal. What is here changes how Jah behaves, not what you work on.

**Agents:** read this file and `setup/types/setup/type.yaml` before changing the registry, a type package, or a setup item. The placement rule: `system/agent/storage_rules.md`.

## Structure

```
users/<id>/setup/
  instance.yaml       # type: setup — id setup.<principal>
  registry.yaml       # the type index; entry paths are relative to this folder (path: types/<name>)
  types/              # content_type type_package — one package per registered type
  interfaces/         # content_type interface
  workflows/          # content_type workflow, catalog index.md
  rules/              # content_type rule, <group>/<name>.yaml
  preferences/        # content_type preference
  connectors/         # plain storage — how external services are reached (system/agent/connectors.md)
  moved.yaml          # old path -> new path, retired directory ids -> new id (written by migrate-storage)
  migrations/         # one manifest per migration
```

The directory fields have ids `directory.<field>.setup`. All fields are required: `init_jah.py` creates each one, empty if need be.

## Which setup items apply

| `in` | Applies |
|------|---------|
| none, or `[personal.main]` | everywhere, unless `applies_to` narrows it |
| `[project.<name>]` | in that project's sessions only |

Nested projects do not inherit their parent's rules, workflows, preferences or interfaces.

## Do not

- Put the principal's data in a type package: `types/<name>/` holds the type and what is part of it (schema, README, templates, workflow outlines, default interfaces).
- Keep a project's rules or workflows inside the project folder: they live here with `in: [project.<name>]`.
- Edit `moved.yaml` or `migrations/` by hand.
