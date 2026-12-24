# Personal Type

You, as a context, at `users/<principal>/personal/`.

**Agents:** read this file before reading or modifying personal memory. Open structure: `system/agent/open_structure.md`. The placement rule: `system/agent/storage_rules.md`.

## A context, not a container

`type.personal` has `role: context`. It declares its own single fields and its designed parts, never a collection of an item type. Your rules, workflows, preferences, interfaces, sources, tasks and pages live in their homes under `setup/` and `items/`; with no `in` (or `in: [personal.main]`) they are personal.

What "personal" means for setup items: a rule, workflow, preference or interface that is personal applies everywhere, unless its `applies_to` narrows it.

## Structure

```
users/<principal>/personal/
  instance.yaml       # type: personal — id personal.main
  profile.md          # type.profile (required)
  documents/          # type.directory, content_type document — sensitivity: high (optional)
  items.yaml          # generated: everything linked to personal (derived; never edit by hand)
```

## What is linked to personal

`items.yaml` lists every item whose `in` is empty or names `personal.main`, by type: id, path and title. Jah rebuilds it when an item is created or its `in` changes. For the live list:

```bash
python3 system/engines/cli.py list-items personal.main [--type <type>]
python3 system/engines/cli.py rebuild-links personal.main
```

No engine decides anything from `items.yaml`; the truth stays in each item's `in`.

## Agent protocol

1. Read `setup/types/personal/type.yaml` and this README.
2. Read `personal/instance.yaml` to resolve field ids and paths.
3. Before writing to `documents/`, read its `instance.yaml`, then `setup/types/document/README.md`. It is sensitive: an act on it records no content.
4. Propose changes to stable personal memory in session `patch.md`; apply only after user approval. A clear request that names the profile change is the approval (`system/agent/agency.md`).

## Creating things that belong to personal

| What | Where | How |
|------|-------|-----|
| A fact about you | `profile.md` | L4; see `setup/types/profile/README.md` |
| A reference file only you keep | `documents/<name>.<ext>` | Sensitive; documents have no home |
| A rule, workflow, preference, interface | `setup/<type folder>/` | No `in`: applies everywhere |
| A source, task, page, issue | `items/<type folder>/` | No `in`: personal |
| A designed part (a body of your own work) | a subfolder of `personal/` declared in `fields` | Its own `instance.yaml` |
