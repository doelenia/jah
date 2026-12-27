# Changelog

All notable changes to the Jah system (`system/`) are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.8.39] - 2026-12-27

### Added

- New pages, a chat button everywhere, host sign-in, past sessions that say what they were about; ids in any script


## [0.8.38] - 2026-12-27

### Added

- migrate-storage keeps files lying loose in a project's sources folder in that project's own group (items/sources/files/<slug>/), with its sensitivity mark, instead of putting them in the folder every context shares; plan counts them.


## [0.8.37] - 2026-12-27

### Added

- The interface is always on while Jah runs: checking it, and starting it when it is off, is the first thing Jah does; it keeps one address and stays signed in


## [0.8.36] - 2026-12-26

### Added

- Claude Code sessions started from the interface ask before they act, whatever the principal's Claude Code settings allow, and a message goes only to the Claude Code window that is in that session.


## [0.8.35] - 2026-12-26

### Added

- The interface works end to end with a real Codex and a real Claude Code: the session panel keeps the whole conversation, every selection in a page has an address, a placement suggestion files its line; docs as built


## [0.8.34] - 2026-12-26

### Added

- Matched Knowledge is short: summaries cut at about 1,200 characters, the session's own context first, other contexts' entries only when the goal names them


## [0.8.33] - 2026-12-26

### Added

- Interface: the session panel no longer stays on "running" when a short turn ends before the send is answered.


## [0.8.32] - 2026-12-26

### Added

- Interface: Jah gets the exact words the principal selected. A range in a block counts its text as drawn, on both sides, so bold text or a link before a selection no longer shifts it; the prompt note also shows the words selected in a block without an id. The docs describe the daemon as built.


## [0.8.31] - 2026-12-26

### Added

- Interface: the web app meets the daemon. Sessions load their state, selections and suggestions count characters as the engines do, links scroll to and mark their range, a directory shows its items, and a session started outside a project asks for its context.


## [0.8.30] - 2026-12-26

### Added

- Interface: Claude Code and Codex hear what the principal did. A prompt hook adds the activity note, a write hook marks Jah's own edits, and an MCP server offers `jah_activity`, `jah_act` and `jah_list_items`, with an optional Claude Code channel. Samples only; nothing is installed.


## [0.8.29] - 2026-12-26

### Added

- New type `skill`: a reusable way of doing a kind of work, kept in `setup/skills/` in the Agent Skills format. `resolve-skill`, `validate-skills` and `export-skills` read, check and link them; workflows and sessions can name the skills they use.


## [0.8.28] - 2026-12-26

### Added

- Sessions read what the principal just did: `compile-context` gains Recent Activity, Related Pages, Resolved Skills and Available Skills, and `--stdout`; `validate-structure` checks page folders; `check-write` says when a change lands as a suggestion.


## [0.8.27] - 2026-12-26

### Added

- Interface: sessions from the daemon. Start, message, stop and approve a Jah session on Codex or Claude Code through `/api/sessions`; `create_session` is importable, and `new-session` takes optional `--target`, `--host-thread` and `--task-id`.


## [0.8.26] - 2026-12-26

### Added

- Interface: the daemon core. `serve.py` watches declared files, records acts, keeps `current.yaml` and each context's `items.yaml`, and serves the world API, `/ws` and the web app on 127.0.0.1.


## [0.8.25] - 2026-12-24

### Added

- Storage switch S7: after the migration, an old session id that was unique resolves to its new id through moved.yaml; repeated ones are listed by plan and left unmapped.


## [0.8.24] - 2026-12-24

### Added

- Storage switch, rehearsal fixes: items.yaml keeps titles with commas or brackets intact; resolve-id follows moved.yaml for paths written as users/<id>/…; the placement check leaves a session's folder and a type package's own files alone.


## [0.8.23] - 2026-12-24

### Added

- compile-context: Grown Project Fields lists each designed part with counts and shows matched files within line limits (150 per file, 1,500 per section); code repositories, node_modules and hidden folders are counted, never read.


## [0.8.22] - 2026-12-24

### Added

- Storage switch, step 1 integrated: tests run on the new layout by default (the old one still with JAH_TEST_LAYOUT=v0); layout.py reads YAML with libyaml and reuses its walk while nothing it read has changed (compile-context on a large Jah 5.8 s to 1.7 s); acts on a sensitive path written from the Jah root carry no content.


## [0.8.21] - 2026-12-24

### Added

- Storage switch S7: migrate-storage plan, apply and reverse move a Jah from the old layout to the new one and back; starter-type prose is updated only where it is still the old starter text.


## [0.8.20] - 2026-12-24

### Added

- Storage switch S6: the id index, pages, interfaces, permissions, activity and the daemon find files through layout.py on both layouts; sensitivity comes from layout.is_sensitive and daemon.json lives in the machine folder.


## [0.8.19] - 2026-12-24

### Added

- Storage switch S4: new-session, compile-context, archive and instances find files through layout.py on both layouts; sessions get ids per context on the new layout; personal type-scoped workflows are offered only for their type or by id.


## [0.8.18] - 2026-12-24

### Added

- Storage switch, coordinator fixes for step 1: the new-layout test data takes the migration tool's README files and seed wording; starter catalogs head their section with the context id (personal.main); a new principal's items.yaml lists what the seeds link to it.


## [0.8.17] - 2026-12-24

### Added

- Storage switch S5: rules, check-write, knowledge, validate-structure and connectors find files through layout.py on both layouts; validate-structure checks the placement rule on the new layout.


## [0.8.16] - 2026-12-24

### Added

- Storage switch S3 (web): the web app builds no path; POST /api/pages in the client and the mock (idempotent Now page); tree nodes carry kind, in and virtual; the project of an instance comes from in; mock, fixtures, dev pages and tests on the new layout and session ids


## [0.8.15] - 2026-12-24

### Added

- Storage switch S2 (bootstrap and docs): new principals get the new layout (items.seed, setup.seed, registry seed with items, setup, knowledge, act, issue); init_jah.py refuses an existing principal, honours JAH_ROOT and never deletes; every agent doc, interface.md, api.md (tree, POST /api/pages, session ids, daemon.json), READMEs, CLAUDE.md and the Cursor rule describe the new layout


## [0.8.14] - 2026-12-24

### Added

- Storage switch S1 (ground): layout.py finds every place through declarations on both layouts; new and changed type schemas (items, setup, knowledge, act, issue; role: context); fixtures root-v0 and root-v1 with old-layout-only markers; list-items and rebuild-links; machine_dir outside the repo


## [0.8.13] - 2026-12-23

### Added

- Interface v1, step 1 integration: sessions addressed by path, ranges in code points, range addresses are content, optional act fields, note cut rule, since as a position, device in /api/current, directory items in /api/instance, only pages saved in v1


## [0.8.12] - 2026-12-23

### Added

- Interface v1, J8: the reader (pages and documents, sanitized links and images), collection (list, table, board), fields and session (streamed replies, approvals by click, stop, the Claude Code resume hint) renderers


## [0.8.11] - 2026-12-23

### Added

- Interface v1, J7: the shell (navigator with Now, main and side panes, header with alternative interfaces and workflow buttons, margin chips, saving with conflict handling, looking acts), the HTTP and WebSocket client, and an in-memory mock daemon


## [0.8.10] - 2026-12-23

### Added

- Interface v1, J9: chat runners for Codex (codex app-server over JSON-RPC, approvals handed to the caller) and Claude Code (claude -p --resume, refusals reported), tested on recorded fakes; live tests skipped until the CLIs are installed


## [0.8.9] - 2026-12-23

### Added

- Interface v1, J5: activity engine (locked appends with <date>.<n> ids, content stripped on sensitive targets, current.yaml apply and rebuild, the host note within each cap) and the act, activity and rebuild-current commands


## [0.8.8] - 2026-12-23

### Added

- Interface v1, J6: world engine (pages read, diffed and changed; ids from declared structure only; interface resolution and workflow buttons; requires_approval; watch roots), under 0.6 s on a 4-million-file principal


## [0.8.7] - 2026-12-23

### Added

- Interface v1, step 0 integration: the test fixture links to its own demo project instead of Ausna


## [0.8.6] - 2026-12-23

### Added

- Interface v1, step 0 integration: api.md matches auth.py (loopback Host check, Sec-Fetch-Site rule, own-origin rule, web app served only to the UI cookie)


## [0.8.5] - 2026-12-23

### Added

- Interface v1, J4: the web package and the writer (Tiptap 3 block editor with callouts that hold blocks, nested lists, checklists, links, images), page markdown that round-trips byte for byte, and slots for every renderer


## [0.8.4] - 2026-12-23

### Added

- Interface v1, J3: starter types interface and page with five starter interfaces, Now/pages/interfaces folders and activity/ seeded for new principals; init_jah.py keeps existing files in seeded folders; type docs updated


## [0.8.3] - 2026-12-23

### Added

- Interface v1, J2: shared names (activity, addresses, pages, interfaces, permissions engines; daemon app, bus, auth; chat runner contract), JAH_ROOT and JAH_NOW, the test fixture and runner; stubs answer not built yet


## [0.8.2] - 2026-12-23

### Added

- Interface v1, J1: the interface protocol (system/agent/interface.md) and the daemon API (system/interface/api.md), marked being built


## [0.8.1] - 2026-10-19

### Added

- Feedback is diagnose-and-propose: one Decision bullet on the agent adapters; make the change only when the turn asks for it or the fix is too small to confirm


## [0.8.0] - 2026-10-15

### Added

- Agency contract: the principal's current intention outranks task files, rules, and agent judgment
- Suggestion versus warning: an ordinary intention mismatch is done and noted; a hard-to-undo or low-confidence mismatch waits once
- Decision bullets are injected verbatim into the Cursor rule, CLAUDE.md, compiled context, and resolve-rules
- A provider refusal is reported as a provider block and is not retried; a clear request that names a standing contract is the approval


## [0.7.3] - 2026-10-11

### Added

- Connector route map: users/<id>/connectors/routes.yaml records every route per service and host (repo MCP, user MCP, host connector, native CLI, direct API, browser) with preferred_on, discover, and auth hints
- Availability rule: agents check the route map and try the preferred route for their host before reporting a service unavailable; a host auth notice about one MCP server name is not the service
- New engine command check-connectors: validates the route map and flags drift against .mcp.json, .cursor/mcp.json, ~/.cursor/mcp.json; compiled context renders a Connector Routes table
- Versioning: patch by default; minor/major only on the principal's explicit instruction (bump_release.py requires --principal-approved)


## [0.7.2] - 2026-09-21

### Added

- License the public repository under MIT and document issue and pull request contributions.


## [0.7.1] - 2026-09-09

### Added

- Require Jah-root-relative connector and MCP paths (no machine /Users/ prefixes).


## [0.7.0] - 2026-08-25

### Added

- Add project archive under `projects/archive/` (`kind: project_archive` — not a project instance)


## [0.6.4] - 2026-06-15

### Added

- Move type coherence out of constitution into extendable rules


## [0.6.3] - 2026-06-15

### Added

- Require type coherence review before type-system work


## [0.6.2] - 2026-06-14

### Added

- Forbid agent memory for durable facts in proactive capture


## [0.6.1] - 2026-06-13

### Added

- Slim compile to session-start rules; add advisory check-write CLI


## [0.6.0] - 2026-06-13

### Added

- Add resolve-rules CLI and rule checkpoint protocol


## [0.5.0] - 2026-06-13

### Added

- Add constitution, rules lib, and Rule Index in compile-context


## [0.4.3] - 2026-06-11

### Changed

- `type.project` — extend projects as a **project directory** (typed subdirs, one folder per database row), not a flat `documents/` file repo
- `types/project/README.md` — project directory vs file repo table, migration mapping, agent protocol, and anti-patterns
- `open_structure.md`, `type_system.md` — cross-reference project-directory growth


## [0.4.2] - 2026-06-11

### Added

- Document connector access methods (MCP vs native CLI) and compile connectors index


## [0.4.1] - 2026-06-10

### Changed

- Rename principal `tools` field and folder to `connectors` — external services, devices, MCP, custom glue (`type.principal`, agent docs, engines)
- Add `system/release/scripts/migrate_tools_to_connectors.py` for local principal migration


## [0.4.0] - 2026-06-10

### Added

- `system/instance.yaml` — declared system layers (agent, bootstrap, engines, release, interface)
- `system/README.md` and per-layer READMEs
- `system/engines/` — protocol runtime grouped by domain (knowledge, context, registry, structure, session, instances)
- `system/engines/cli.py` — unified CLI for all protocol engines
- `system/interface/` — reserved layer stub for future human-facing surfaces
- Compatibility shims at `system/scripts/` forwarding to `system/release/scripts/`

### Changed

- Agent protocol docs moved to `system/agent/` (from flat `system/*.md`)
- Release artifacts moved to `system/release/` (`VERSION`, `CHANGELOG.md`, `versioning.md`, scripts)
- `init_jah.py` no longer copies Python scripts to principals — engines stay in `system/engines/`
- `type.principal` `tools` field is optional — integrations only (MCP, custom glue), not protocol code
- `design_logic.md` — system layer model and spec↔engine pairing
- All docs, `CLAUDE.md`, bootstrap SETUP, and type READMEs updated for new paths and CLI

### Removed

- `system/bootstrap/tools/` — runtime code consolidated under `system/engines/`

## [0.3.1] - 2026-06-10

### Added

- **Operation model** (Orient → Plan → Act → Capture) as top-priority default in `protocol.md`
- **Operation Checklist** preamble in `compile_context.py` — first section after Session Goal in every compiled context
- **Scope expansion** mandatory step in `discovery_protocol.md` — enumerate relevant paths before implementation; Session plan in `trace.md`

### Changed

- `session_lifecycle.md`, `context_compilation.md`, `CLAUDE.md`, `.cursor/rules/jah-system.mdc` — align with orient/plan before act

## [0.3.0] - 2026-06-10

### Added

- `system/knowledge_base.md` — curated IP engine: OECD FORD field topics, entry schema, facet separation, agent create/update/find/audit protocol
- `system/bootstrap/knowledge-base/` — topics.yaml (full FORD L1+L2 + `general.uncategorized`), index.yaml, instance.yaml scaffold
- Bootstrap tool scripts: `knowledge_lib.py`, `resolve_knowledge.py`, `validate_knowledge.py`
- `compile_context.py` — **Matched Knowledge** section; loads `knowledge_base.md` in agent protocol
- Principal `knowledge_base` field on `type.principal`; init copies `knowledge-base/` and tool scripts

### Changed

- Read order includes `knowledge_base.md` after `discovery_protocol.md`
- `proactive_capture.md`, `discovery_protocol.md`, `context_compilation.md`, `permission_model.md`, `principal_model.md`, `glossary.md`, `session_lifecycle.md`, `improvement_protocol.md`, `protocol.md`, `storage_rules.md`, `design_logic.md`, `CLAUDE.md`, bootstrap `SETUP.md` — knowledge-base integration
- `init_jah.py` — scaffolds knowledge-base and copies bootstrap scripts

## [0.2.1] - 2026-06-10

### Added

- `system/discovery_protocol.md` — active search, discovery log, reference checklist, auto-update vs ask table
- Goal-aware `compile_context.py`: scoped types, linked/related tasks and sessions, grown project fields, all preferences, project rules
- Session `task_id` field; evaluation and trace templates with reference checklist and discovery log
- Principal auto-update permission (L3): existing instances and types without approval; profile and new registry entries still require ask; system/ requires explicit request

### Changed

- `permission_model.md`, `proactive_capture.md`, `improvement_protocol.md`, `session_lifecycle.md`, `context_compilation.md`, `protocol.md` — aligned with discovery and auto-update model
- `patch.md` scope narrowed to profile, new registry types, and system proposals


## [0.2.0] - 2026-06-10

### Added

- Open structure strategy: `system/open_structure.md`; `open_fields` default on `type.base`; container baseline `fields`
- `type.type_package` starter type for improvable type folders
- `type.task` starter type with directory container scaffold
- Structural parity validation (`validate_structure.py`) documented in protocol
- Protocol read order and setup updated for open structure and venv


## [0.1.1] - 2026-06-10

### Added

- Principal architecture: users/<id>/ layout with registry.yaml and bootstrap
- Replace legacy memory/types/tools root paths; remove work_pattern
- Unify terminology: system (not kernel), principal (not top-level memory)


## [0.1.0] - 2026-06-09

### Added

- System versioning with `system/VERSION` and `system/CHANGELOG.md`
- Root `README.md` for open-source discovery (intro, quick start, recent updates)
- `system/scripts/bump_release.py` and `check_release.py` for release workflow and pre-commit guard
- `system/versioning.md` — release workflow and semver policy
- Protocol, storage, improvement, design, and glossary docs updated for versioning
