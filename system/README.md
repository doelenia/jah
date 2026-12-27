# Jah System

Declared system instance for the Jah protocol. Inspect `instance.yaml` first — same discovery model as principal instances (`system/agent/open_structure.md`).

## Layers

| Layer | Path | Role |
|-------|------|------|
| **Agent** | `agent/` | Behavioral protocol — what agents should do |
| **Bootstrap** | `bootstrap/` | First-run kit — seeds a new principal (data only) |
| **Engines** | `engines/` | Runtime — implements protocol against principal data |
| **Release** | `release/` | Version, changelog, init and bump scripts |
| **Interface** | `interface/` | Human-facing surface — the local daemon (`jah serve`), the web app, and what connects Claude Code and Codex to it |

## Read order

1. `agent/protocol.md` — primary entry
2. `agent/design_logic.md` — philosophy and system layers
3. `agent/open_structure.md` — declared folder growth
4. `agent/storage_rules.md` — where things live: contexts, `items/`, `setup/`
5. `bootstrap/SETUP.md` — if bootstrapping a principal

## CLI

All protocol engines run from a single entry:

```bash
python3 system/engines/cli.py <command> [args...]
```

Commands include `check-interface` (what Jah runs first), `compile-context`, `new-session`, `list-items`, `rebuild-links`, `list-instances`, `validate-registry`, `validate-structure`, `validate-knowledge`, `resolve-knowledge`, `migrate-storage`

See `engines/README.md` for details.

## Interface

A local web app where the principal writes, sees any instance and runs sessions. Claude Code and Codex see what the principal does there. Protocol: `agent/interface.md`. Install and run: `interface/README.md`.

## Bootstrap a principal

```bash
python3 system/release/scripts/init_jah.py <principal-id>
```

It writes `users/<principal-id>/` from `bootstrap/`, refuses if that principal exists, and never overwrites or deletes anything.

## System changes

Bump version before every system commit:

```bash
python3 system/release/scripts/bump_release.py --bump patch -m "Summary"
```

See `release/versioning.md`.
