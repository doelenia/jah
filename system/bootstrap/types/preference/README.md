# Preference Type

Scoped defaults. Each **leaf folder** is one `type: preference` instance.

Preferences live in **`setup/preferences/`**, the home of `preference`: a **`type.directory` container** with `content_type: preference`. Read `setup/preferences/instance.yaml` before creating or editing preferences.

**Agents:** read `setup/preferences/instance.yaml`, then this file. The placement rule: `system/agent/storage_rules.md`.

## Structure

```
users/<principal>/setup/preferences/
  instance.yaml              # type: directory, content_type: preference
  <name>/
    instance.yaml            # type: preference (leaf) — in: [project.<name>], or no in for everywhere
    general.md               # content file (path in content_path)
```

A preference with no `in` (or `in: [personal.main]`) applies everywhere unless `applies_to` narrows it; one that names a project applies to that project's sessions only, and nested projects do not inherit it.

## Agent protocol

1. Read `preferences/instance.yaml` (type.directory), `types/preference/type.yaml`, and this README.
2. Read the preference folder's `instance.yaml` for `id`, `scope`, and `content_path`.
3. Edit the content file at `content_path` only with user approval; propose in `patch.md`.
4. When creating a new preference:
   - Create folder under `setup/preferences/<name>/`.
   - Add `instance.yaml` with `type: preference`, `scope`, `content_path`, and `in` naming the project it serves (none for everywhere).
   - Create the content markdown file.

## Instance example

```yaml
id: preference.writing
type: preference
name: Writing Preferences
scope: global
content_path: general.md
```
