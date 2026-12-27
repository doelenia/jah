# Skill Type

A way of doing a kind of work well, packaged so another person or agent can pick it up and do the work that way.

- **Expertise:** knowledge, techniques, judgment and pitfalls for a kind of work, not a fixed sequence of steps.
- **A way:** good *in a certain way*. It carries a point of view, so two skills can cover the same domain differently.
- **Transferable:** someone else, given only the skill, does the work recognizably that way. `check.md` is that test.

System protocol: `system/agent/type_system.md` § Skills. The placement rule: `system/agent/storage_rules.md`.

## Skill and its neighbours

| Kind | Answers | Assumes | Travels? |
|---|---|---|---|
| **Workflow** | What steps do I run for this job? | a call site (a session) | partly |
| **Skill** | How is this kind of work done well, this way? | nothing private | **yes, by design** |
| **Preference** | What does the principal like? | the principal | no |
| **Rule** | What must or must never happen? | a scope and a trigger | no |
| **Knowledge entry** | What is true? | nothing | yes, but holds no way of working |
| **Type README** | How is an instance of this type handled correctly? | the type | with the type |

A workflow *uses* skills (its `skills` field); a skill can *offer* workflows as its standard moves (`offers`); knowledge entries *ground* a skill's principles; preferences and rules stay the principal's and are never copied into a skill.

"Skill" means this kind. A host's "skill" (Claude Code, Codex) is a format: an Agent Skills folder. A Jah skill is stored in that format, so hosts can load it as it is.

## Where skills live

| Place | Holds |
|---|---|
| `setup/skills/<name>/` | every skill nobody declares: **the home** of `skill` |
| `setup/types/<type>/skills/<name>/` | skills a type package declares as part of its type (its optional `skills` field) |
| a project or `personal/` | **never**: a project's skill lives in `setup/skills/` with `in: [project.<name>]` |

`setup/skills/` is a `type.directory` with `content_type: skill`, declared by the `setup` instance's optional `skills` field. Read `setup/skills/instance.yaml` before creating a skill.

## A skill on disk

```
setup/skills/native-chinese-writing/
  instance.yaml        Jah's record: id, type, name, domain, way, in, applies_to, learned_from, offers, status
  SKILL.md             the skill itself, in Agent Skills format
  check.md             the transfer test
  references/          optional: longer material, read only when needed
  scripts/  assets/    optional
```

```yaml
id: skill.native-chinese-writing
type: skill
name: native-chinese-writing
domain: "writing Chinese for a community audience"
way: "A native rewrite from the speakers' own words, never a translation of English."
in: [project.ausna]
learned_from:
  - "the initiator's corrections, 2026-12"
status: active
fields:
  skill:
    type: document
    storage: SKILL.md
  check:
    type: document
    storage: check.md
```

```markdown
---
name: native-chinese-writing
description: Write Chinese for a community audience as a native rewrite from the speakers' own words, never a translation of English. Use when drafting or revising Chinese text from a Chinese-speaking source.
---

# Native Chinese writing

## The way
…
## Check
Before you finish, test the draft against check.md.
```

- **Id:** `skill.<name>`, with `<name>` the folder name and the `name` in `SKILL.md`. Unique across Jah, so exported skills never collide.
- **Name:** lowercase letters, digits and single hyphens, 1–64 characters, not starting or ending with a hyphen.
- **Description:** what the skill does and when to use it, 1–1024 characters. Hosts read it to decide when to load the skill.
- **Frontmatter:** only the Agent Skills keys: `name`, `description`, and optionally `license`, `compatibility`, `metadata`, `allowed-tools`.
- **Templates:** `SKILL.template.md` and `check.template.md` in this package.

## Which sessions see a skill

| `in` on the skill | A session sees it when |
|---|---|
| none, or `[personal.main]` | always, unless `applies_to` narrows it |
| `[project.<name>]` | the session belongs to that project |
| any | never through a parent context: nested projects do not inherit |

That is `layout.in_scope`, the same rule as workflows, rules and preferences. A skill with `in: [project.<name>]` is also listed in the project's `items.yaml`.

## Portability

| Part | Travels? | Holds |
|---|---|---|
| `SKILL.md`, `check.md`, `references/`, `scripts/`, `assets/` | **yes: this is the skill** | the way, its principles, techniques, pitfalls, test |
| `instance.yaml` | no: Jah's record of the skill | `in`, `applies_to`, `learned_from`, `status`, `requires_approval` |

Outside `instance.yaml`, a skill never names a path under `users/`, a context id, or the principal's profile or preferences. `validate-skills` checks it.

To share a skill with another person or another Jah, copy the folder and clear `in` and `applies_to`.

## How sessions use skills

| Where | What |
|---|---|
| `compiled_context.md` **Resolved Skills** | the full `SKILL.md` of each skill named in the session's `skills` field or in an invoked workflow's `skills` |
| `compiled_context.md` **Available Skills** | name, way and description of up to 8 other active skills in scope for the session's context that match its goal |
| `resolve-skill <id>` | prints a skill's `SKILL.md` and lists its references, for an available skill the work calls for |

At each step of a session:

- **Orient:** read Resolved Skills; scan Available Skills for the kind of work at hand.
- **Plan:** name the skills the work will use in `trace.md`.
- **Act:** work the skill's way; read references only when needed.
- **Capture:** test the work against each used skill's `check.md`. A correction the principal repeats about *how* work is done is a skill signal: patch the skill, or propose a new one, and record whose correction it was in `learned_from`.

## Commands

```bash
python3 system/engines/cli.py resolve-skill skill.<name>     # SKILL.md and its references
python3 system/engines/cli.py validate-skills                # format, portability, unique names, skills ids
python3 system/engines/cli.py export-skills                  # link active skills for Claude Code and Codex
```

`export-skills` links every active skill into `.claude/skills/<name>` and `.agents/skills/<name>` at the Jah root, as symlinks. Draft and deprecated skills are not exported. An entry there that is not a symlink is skipped and reported, never overwritten. `--dry-run` shows what it would do.

## Agent protocol

1. Read `setup/skills/instance.yaml`, `setup/types/skill/type.yaml` and this README.
2. To create a skill:
   - Pick the name: what the way is, in lowercase words joined by hyphens (`native-chinese-writing`). On a name already taken, choose another; ids are unique across Jah.
   - Create `setup/skills/<name>/` with `instance.yaml` (`id: skill.<name>`, `type: skill`, `name`, `domain`, `way`, `status`), `SKILL.md` from `SKILL.template.md` and `check.md` from `check.template.md`.
   - Set `in` to the project it serves; none means everywhere.
   - Put whose way it is in `learned_from`.
   - Run `validate-skills`.
3. To change a skill: patch it directly (L3) and log the change in `trace.md`. A skill with `requires_approval: true` embodies the principal's own voice: Jah's changes to it are suggestions.
4. Name the skills a workflow uses in its `skills` field, and the skills a session needs in the session's `skills` field.
5. After adding, renaming or retiring a skill, run `export-skills` so the hosts see the change.
