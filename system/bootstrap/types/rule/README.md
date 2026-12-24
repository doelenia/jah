# Rule Type

Active constraints stored as self-contained YAML **file instances**.

Rules live in **`setup/rules/`**, the home of `rule`: a **`type.directory` container** with `content_type: rule`. Read `setup/rules/instance.yaml` before creating or editing rules.

**Agents:** read `setup/rules/instance.yaml`, then this file. The placement rule: `system/agent/storage_rules.md`.

## Storage

```
users/<principal>/setup/rules/
  instance.yaml              # type: directory, content_type: rule
  <group>/<name>.yaml        # each YAML file is type: rule
```

## Which sessions a rule applies to

| `in` | Applies |
|------|---------|
| none, or `[personal.main]` | every session, unless `applies_to` narrows it |
| `[project.<name>]` | that project's sessions only; nested projects do not inherit it |

A project's rules are listed in its `items.yaml`. A project does not hold a `rules/` folder.

## Agent protocol

1. Read `rules/instance.yaml` (type.directory), `types/rule/type.yaml`, and this README.
2. Every rule file must include `id`, `type: rule`, `name`, `scope`, `status`, and `rule`.
3. Optional `activation_trigger` — when the rule applies (`session_start`, `pre_write`, `topic_shift`, `pre_approval`). Default: `[session_start]`.
4. When creating a new rule:
   - Choose group folder (e.g. `writing/`, `general/`).
   - Create `<name>.yaml` with a unique `id` (e.g. `rule.writing.<name>`), and `in` naming the project it serves (none for a rule that applies everywhere). On a file name already taken, prefix the project's slug: `<group>/<slug>.<name>.yaml`.
4. Propose new rules in session `patch.md`; apply only after user approval.

## Instance example

```yaml
id: rule.writing.concrete_observation_first
type: rule
name: Concrete Observation First
scope: global
priority: 80
status: active
activation_trigger:
  - session_start
applies_to:
  - workflow.jah.blog
rule: "Begin from a concrete observation before the abstract thesis."
```
