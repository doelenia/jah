# Engines Layer

Protocol runtime for Jah. Engines read principal data and implement behavior defined in `system/agent/`.

Every engine finds files through declarations, with `layout.py`: the principal's `fields`, then `items` and `setup`, then each directory's `content_type`. No engine names a principal folder (`personal/…`, `items/…`, `setup/…`, `projects/<p>/<field>`); folder names live only in declarations and in the bootstrap seeds. `layout.py` reads both the current layout and the one from before 1.0.0.

## CLI

```bash
python3 system/engines/cli.py <command> [args...]
```

| Command | Purpose |
|---------|---------|
| `compile-context` | Build session `compiled_context.md` (optional `--stdout`: print it, write nothing) |
| `new-session` | Create a session in `items/sessions/` for a context (`<context>`: context id, project name or path) |
| `list-instances` | List all `instance.yaml` paths |
| `validate-registry` | Check registry and type references |
| `list-types` | Survey all registered types (extends, description) |
| `validate-structure` | Check declared fields vs disk, page folders, and the placement rule on the new layout |
| `validate-knowledge` | Check the knowledge index and entries (`items/knowledge/`) |
| `resolve-knowledge` | Look up knowledge entries |
| `resolve-rules` | Resolve active rules for a session trigger |
| `check-write` | Advisory L4+, type-coherence and requires-approval write check (optional `--strict`) |
| `check-connectors` | Validate `setup/connectors/routes.yaml` routes and flag drift against `.mcp.json`, `.cursor/mcp.json`, `~/.cursor/mcp.json` (optional `--strict`) |
| `archive-project` | Move a project to `projects/archive/` (`kind: project_archive`) |
| `unarchive-project` | Restore a project from `projects/archive/` to `projects/<name>/` |
| `list-items` | Everything linked to a context, live from the `in` fields (optional `--type`) |
| `rebuild-links` | Rewrite the generated `items.yaml` of one context, or of all |
| `migrate-storage` | `plan` / `apply` / `reverse`: move a Jah from the layout before 1.0.0 to the current one, and back |
| `resolve-skill` | Print a skill's `SKILL.md` and list its check and references (`<id>`; `--all` for a draft or deprecated one; `--json`) |
| `validate-skills` | Check skills: Agent Skills format, portability, unique names, and every `skills` id in workflows and sessions |
| `export-skills` | Link every active skill into `.claude/skills/` and `.agents/skills/` at the Jah root, as symlinks; an entry that is not a symlink is skipped, never overwritten (`--dry-run`) |

## Layout

```
engines/
  env.py           # Jah root, principal, registry and type resolution, machine folder
  layout.py        # where everything is, through declarations (both layouts)
  cli.py           # unified entry point
  knowledge/       # pairs with agent/knowledge_base.md
  context/         # pairs with agent/context_compilation.md
  rules/           # pairs with agent/constitution.md, context_compilation.md
  registry/        # pairs with agent/type_system.md
  structure/       # pairs with agent/open_structure.md
  session/         # pairs with agent/session_lifecycle.md
  instances/       # instance discovery
  archive/         # pairs with agent/archive.md
  links/           # items.yaml, list-items, rebuild-links (agent/storage_rules.md)
  storage/         # migrate-storage
  skills/          # pairs with agent/type_system.md § Skills
```

## Adding an engine

1. Add spec in `system/agent/<topic>.md`
2. Create `engines/<topic>/` with `lib.py` (if shared) and command module
3. Register command in `cli.py`
4. Document in this README
5. Bump `system/release/VERSION`

Engines are **not copied** to principals. Updates flow from `git pull` on `system/`.
