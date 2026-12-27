# Items Type

The principal's `items/` folder: everything that piles up as work happens, one folder per item type. Each folder is that type's **home**.

**Agents:** read this file and `setup/types/items/type.yaml` before creating a new kind of item. The placement rule: `system/agent/storage_rules.md`.

## Structure

```
users/<id>/items/
  instance.yaml       # type: items — id items.<principal>
  sessions/           # content_type session    <slug>.<YYYY-MM-DD>-<NNN>/
  tasks/              # content_type task       <name>/, catalog index.md
  pages/              # content_type page       <id without "page.">.md, files/<YYYY-MM>/
  sources/            # content_type source     catalog index.md, files/<context-slug>/…
  issues/             # content_type issue      <name>/
  knowledge/          # content_type knowledge  index.yaml, topics.yaml, entries/
  activity/           # content_type act        one <YYYY-MM-DD>.jsonl per day, current.yaml
```

Each folder is a `type.directory` declared in `items/instance.yaml` with id `directory.<field>.items`. All are required: `init_jah.py` creates each one, empty, with its `instance.yaml`.

## Homes and links

- An item that no instance declares lives in its type's home: the folder here (or under `setup/`) whose `content_type` is its type or nearest ancestor.
- It points at the contexts it belongs to with `in` (`in: [project.ausna]`). No `in` means personal.
- A context never holds a collection of an item type. Its `items.yaml` lists what is linked to it; `list-items <context>` gives the same list live.
- Something declared by an owner stays inside it, whatever its type (a course's readings, a session's files).

## Adding a home

A new item type gets a home by adding a directory field here (`<field>/` with `content_type: <type>`) and its `instance.yaml`. Only folders directly under `items/` and `setup/` are homes, and each item type has at most one.

## Do not

- Put a context, or a context's designed parts, under `items/`.
- Create a second home for a type, or a collection of an item type inside a context.
- Edit a context's `items.yaml` by hand.
