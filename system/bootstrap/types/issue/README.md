# Issue Type

A problem, question or request recorded to look at later, distinct from a **task** (planned work with a status lifecycle) and a **session** (the work itself).

**Agents:** read this file and `setup/types/issue/type.yaml` before creating or changing an issue.

## Where issues live

```
users/<id>/items/issues/
  instance.yaml       # type: directory, content_type: issue
  <name>/
    instance.yaml     # type: issue
    <body>.md         # the issue in words, declared in the issue's fields
```

`items/issues/` is the home of `issue`. An issue names the contexts it belongs to with `in` (`in: [project.jah]`); with no `in` it is personal. A context does not hold an `issues/` folder.

## Agent protocol

1. Read `items/issues/instance.yaml`, then this README and `type.yaml`.
2. Create the folder `items/issues/<kebab-name>/` with `instance.yaml` (`type: issue`, `in`, and the fields `type.yaml` declares) and its body file.
3. When an issue turns into planned work, create a task and link it; when work starts, a session.
