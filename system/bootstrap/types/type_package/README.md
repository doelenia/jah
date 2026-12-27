# Type Package

A registered type folder (`types/<name>/`) as a **living container** — same growth model as projects — that also carries a leaf schema.

**Agents:** read `types/<name>/instance.yaml` (when present), `type.yaml`, and this README.

## Structure

```
users/<principal>/setup/types/<name>/
  instance.yaml       # type: type_package (optional until package is formalized)
  type.yaml           # leaf schema — required baseline
  README.md           # agent protocol — required baseline
  templates/          # optional — copy when creating instances
  workflows/          # optional scaffolds
  interfaces/         # optional — the type's default interfaces (types/interface/README.md)
```

## Baseline vs growth

`type.type_package` declares a **minimal baseline** in `type.yaml` `fields`:

- **Required:** `type_schema` (`type.yaml`), `readme` (`README.md`)
- **Optional baseline:** `templates/`, `workflows/`, `interfaces/`

Instances may **add** fields beyond baseline (`open_fields` defaults true on `type.base`). They must not drop required baseline fields.

## Agent protocol

1. Read `setup/types/type_package/type.yaml` and this README.
2. When formalizing a type as a package, add `instance.yaml` with `type: type_package` and register baseline fields.
3. **Adopt** — register in `setup/registry.yaml` (`path: types/<name>`, relative to `setup/`). If instances of the type pile up, give it a home: a directory field of `items` (or `setup`) with `content_type: <name>`. If they are parts of something, the owner declares them (a designed part's directory field).
4. **Use templates** — copy from `setup/types/<name>/templates/` when creating an instance (same pattern as workflow scaffolds).
5. **Improve** — patch the type package; propagate to instances via session `patch.md`.

## Example (future)

```
types/event/
  instance.yaml
  type.yaml
  README.md
  templates/
    instance.template.yaml
  workflows/
    announce/
```

Events pile up, so `items/` gets an `events/` home with `content_type: event`, and each event names its projects in `in`. No separate project subtype required.

A type package holds the type and what is part of it, never the principal's data, so a type can be shared without data.
