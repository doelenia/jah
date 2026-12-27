# Interface

The daemon's HTTP and WebSocket API is in `system/interface/api.md`; how to run it and connect a chat host is in `system/interface/README.md`. It runs only on the layout of `storage_rules.md`.

## Why it exists

The interface is where the principal writes and looks, and where chat and Jah meet. For an agent to know what the principal is doing, and for the interface to show what an agent does, both sides need one way to point at things and one record of what happened.

- An **address** points at an instance, a block, a field or a range of characters (§2).
- An **act** is any change or look, by anyone. Acts are written to the principal's **activity** (§1, §3, §4).
- **`current.yaml`** is the present: what is open, selected and pending (§5).
- Chat hosts read activity at each prompt and act through the same record (§6).
- **Permission** decides whether an act by Jah lands or waits as a suggestion (§7).
- An **interface** decides how an instance is drawn, and the workflows that operate on its type are its buttons (§8).
- Jah learns from the record and suggests how the principal's Jah should grow (§9).

Protocol logic lives in the engines: `system/engines/activity/`, `addresses/`, `pages/`, `interfaces/`, `permissions/`. Interface code in `system/interface/` (the daemon, the MCP server, the hooks, the chat runners, the web app) calls them and copies none of it (`system/interface/README.md`).

## Always on

The interface is on whenever Jah runs, and that is the first thing Jah checks, before it reads, plans or writes anything. `check-interface` (`engines/interfaces/running.py`) looks for it and starts it when it is off. It runs:

- when a chat opens and at every prompt, through the chat hooks (`SessionStart`, `UserPromptSubmit`);
- before `new-session` and `compile-context`;
- by the agent's own hand, as its first step, on a host without hooks.

Then:

- **It stays.** It does not end with the chat that started it. After a crash or a restart of the computer, the next prompt brings it back.
- **It has one address,** `http://127.0.0.1:5240/` unless another program had that port the first time, and a browser signed in once stays signed in.
- **It is the version in `system/`.** One left from before a system update is restarted, unless a turn runs in it.
- **It never holds up the work.** When it cannot be on (the old layout, no Python environment, a sandboxed shell), Jah says why and goes on.
- **Only the principal signs in.** An agent can have the interface open itself in the principal's browser (`check-interface --open`); it never sees the link.

## 1. Store

Acts are items of the core type `act`. Their home is `users/<id>/items/activity/`: the `activity` field of the principal's `items` instance, a directory with `content_type: act`. The type's schema holds the common fields (§3); this spec holds the ops and the rules. Engines find the folder through declarations (`layout.store_named("activity")`), never by its name.

| File | What it is |
|------|------------|
| `<YYYY-MM-DD>.jsonl` | The record: one act per line, filed by the principal's local date of `t` |
| `current.yaml` | The present: a cache rebuilt from the record (§5) |
| `instance.yaml` | The directory's declaration: `content_type: act`, one day file per date |

**`daemon.json` is not in the store.** The daemon writes it when it starts, in the machine folder `env.machine_dir()` (see Data root and time): `{port, pid, agent_token, started}`. It is not part of the record. It counts only while its `pid` is alive; a file whose process is gone means the daemon is off. Beside it, `sessions.json` and `sessions/<session id>.jsonl` keep what a chat host said in each session the interface holds (`api.md`): a host's own words are not acts, so they stay out of the record.

- **Nothing is rewritten or deleted.** Past lines never change. A correction is a new act.
- **One writer at a time.** While the daemon runs, it is the only writer: the hooks, the MCP server and the CLI send their acts through its API (`api.md`), so the daemon stays the one writer.
- **When the daemon is off,** the hooks, the MCP server and the CLI write through the engines directly, and the day file's lock serializes them. `daemon_info()` tells them which case holds.
- **Local only.** Activity stays in `users/<id>/`, which git does not track, and is never synced or published. `daemon.json` holds the agent credential (`api.md`), so it lives outside the repo, which may sync to a cloud drive, and never leaves the machine.

In code, `activity/store.py`:

```python
activity_dir(principal: str | None = None) -> Path   # the declared activity store
append_act(fields: dict) -> Act   # sets id and t, takes the day file's lock, validates, strips content for sensitive targets
read_acts(since: str | None = None, day: date | None = None) -> Iterator[Act]
get_act(id: str) -> Act | None
daemon_info() -> dict | None      # daemon.json in env.machine_dir() when its pid is alive
```

`append_act` is the only way a line is added. The daemon calls it when it runs; the CLI, hooks and MCP server call it when it does not.

## 2. Addresses

```
address  = target [ "#" anchor ] [ ":" range ]
target   = instance-id | path-from-principal-root
anchor   = "^" block-id | field-name
range    = start "-" end
```

```
page.issue-0-thoughts#^k3f9:14-58
└──── instance id ───┘└block┘└range┘
```

- **target:** an instance id when the thing has one (`page.issue-0-thoughts`, `context.ausna`, `session.jah.2026-12-22-002`); otherwise a path from the principal root (`projects/jah/design/README.md`). A path that moved resolves through `setup/moved.yaml`.
- **block-id:** four characters `[a-z0-9]`, written at the end of the block's line in the file (`^k3f9`). A block earns an id only when something points at it: a link, an `in`, a suggestion.
- **Ids may use any script** (`page.河流`): after the type, letters, marks and digits of any language, with `.`, `_` and `-`.
- **field-name:** a field of the instance (`#in`, `#title`).
- **range:** character offsets, 0-based, end exclusive: within the block when a block is given, otherwise within the body. Offsets count Unicode code points, not UTF-16 units (they differ after an emoji such as 💡); the web client converts. **Within a block, they count its text as drawn:** marks, code ticks, link targets, images and backslashes are left out, and a line break counts as one. So `^k3f9:2-3` names `b` in `a **b** c`. Within the body, they count the file's own characters. `pages.drawn.range_text(page, address)` gives the words an address names.
- **Sessions are addressed by their id**, which is unique across Jah: `session.<slug>.<YYYY-MM-DD>-<NNN>`, where `<slug>` is the folder name of the context the session was born in (`session.jah.2026-12-23-004`; folder `items/sessions/jah.2026-12-23-004/`). What Jah writes (the `session` field of an act, `session_id` in the API) is that id. Before 1.0.0 (the old layout), session ids repeated across projects, so sessions were addressed by their path; `migrate-storage` gives every session its unique id.
- A selection is an address. A suggestion points at an address. An act changes what an address holds.

In code, `addresses/grammar.py`:

```python
@dataclass(frozen=True) Address(target: str, block: str | None = None, field: str | None = None, start: int | None = None, end: int | None = None)
parse_address(s: str) -> Address   # raises ValueError
format_address(a: Address) -> str
is_instance_id(target: str) -> bool
BLOCK_ID_RE
```

### The id index

Ids resolve to paths through an index. The index is built from **declared structure only**: instance fields with `id` and `storage`, followed from the principal's `instance.yaml` down (through `personal`, `projects`, `items` and `setup`), plus the frontmatter of pages in `page_dirs()`. It never walks every file: a principal's tree can hold millions of files under code folders. Derived fields (a context's `items.yaml`) are not instances, and the index skips them. When two instances claim one id, the duplicate is reported and the first wins. The index is rebuilt from files and never stored as truth, so a page that moves keeps its id and every link to it; an old path resolves through `setup/moved.yaml`.

In code, `addresses/index.py`:

```python
build_index(principal: str | None = None) -> dict[str, Path]   # walks declared structure only, never every file
resolve_id(id: str) -> Path | None
resolve_path(address: Address) -> Path | None
search_ids(query: str, limit: int = 20) -> list[dict]          # {id, title, type, path}
tracked_file(path: Path) -> str | None                          # the address to record for a changed file, or None to ignore it
watch_roots(principal: str | None = None) -> list[Path]
```

`tracked_file` and `watch_roots` decide what the daemon watches (§4). Both prune hidden folders, `node_modules`, `.next`, `.venv`, `.git` and the activity store.

## 3. The record

### Common fields

| Field | Required | Value |
|-------|----------|-------|
| `id` | yes | `<YYYY-MM-DD>.<n>`, with `n` counting from 1 in that day's file. The id names its file |
| `t` | yes | ISO 8601 with offset |
| `actor` | yes | `principal`, `jah`, `external` (a file changed outside any interface, author unknown) |
| `via` | yes | the surface: `writer@<device>`, `claude-code`, `codex`, `cli`, `file` |
| `op` | yes | see below |
| `at` | per op | the address acted on |
| `session` | no | the Jah session id, when the act came from one |
| `view` | no | the pane: `<device>.main`, `<device>.side` |
| `why` | no | Jah's reason, one line |

### Ops

| Group | `op` | Fields beyond the common ones | Meaning |
|-------|------|-------------------------------|---------|
| instances | `create` | `at`, `after` (initial fields) | an instance is born |
| | `rename` | `at`, `before`, `after` | title or name changed (the id never changes) |
| | `move` | `at`, `before`, `after` (paths) | an instance moved; the id stays |
| | `delete` | `at`, `before` (path) | an instance removed |
| content | `insert` | `at` (block), `after` | a block added |
| | `edit` | `at`, `before`, `after` | a block or field changed |
| | `move` | `at` (block), `before`, `after` (positions) | a block moved within or between pages |
| | `delete` | `at` (block), `before` | a block removed |
| looking | `open` | `at`, `view` | a pane shows an instance |
| | `select` | `at` (with range), `view` | a selection that lasted |
| | `view` | `at`, `from`, `to` | one visit, written on leaving |
| | `close` | `at`, `view` | a pane stops showing it |
| | `pin`, `unpin` | `at` | kept at hand, or not |
| sessions | `start` | `at` (session id), `target` (address, optional) | a session started, e.g. by a workflow button |
| | `message` | `at` (session id), `after` (text), `attach` (addresses, optional) | a message sent to a session |
| | `stop` | `at` (session id) | a turn stopped |
| | `answer` | `ref`, `after` (`allow` or `deny`) | the principal answered an agent's permission request |
| suggestions | `suggest` | `at`, `act` (the proposed act, without `id`, `t`, `actor`), `why`, `evidence` (act ids, optional) | an act waiting for approval |
| | `accept` | `ref` | applies the suggested act |
| | `reject` | `ref`, `why` (optional) | leaves it |

- `move` and `delete` name both an instance op and a content op. The address tells them apart: an address with a block (`#^k3f9`) or a range (`:120-148`) is content; any other is an instance. A block without an id is addressed by its range in the body: from the new body for `insert`, `edit` and `move`, from the old body for `delete`. Their required fields are the same in both groups.
- `accept` applies the suggested act as written, with no separate act for the change: `ref` names the suggestion, and the suggestion's `act` is what was applied.
- For `answer`, `ref` is the permission request's id as the chat host gave it.

### Who makes which op

| Who | Ops | Through |
|-----|-----|---------|
| The principal | the looking ops, `pin` and `unpin`; content and instance ops by writing; `start`, `message`, `stop`; `PRINCIPAL_OPS` (`accept`, `reject`, `answer`) | the interface, with the UI credential (`api.md`) |
| An agent (`actor: jah`) | `AGENT_OPS` (`open`, `close`, `suggest`, `message`); content and instance ops only by writing files, attributed to it (§4) | `jah_act`, `POST /api/act` with the agent credential, or the engines when the daemon is off |
| Anyone else (`actor: external`) | content and instance ops | the watcher, from a file changed outside any interface |

An agent can never make `accept`, `reject` or `answer`. Only the principal's click answers a suggestion or a permission request; Jah never answers its own.

### Content in acts

- **Pages:** `before` and `after` carry the block's text. When only a block's shape changed (a box ticked, a heading level), they carry its markdown instead (`- [ ] x` → `- [x] x`). Optional fields: `index`, `depth` and `md` on `insert`; `index` and `md` on `delete`; `depth_before` and `depth_after` on a `move` that changes depth. A changed page title is a `rename`; any other changed frontmatter key is an `edit` at `<page>#<key>`.
- **Other files:** `diff` (unified, up to 20 KB) replaces `before` and `after`; above that, `summary` only (`"+12 −3 lines"`).
- **Sensitive instances** (whatever `layout.is_sensitive` names: `sensitivity` set on the instance, on the field that declares it, or on any `instance.yaml` above it; this covers the profile, everything under `personal/documents/` and every session's `compiled_context.md`, which embeds the profile): the act records the address and the op only, never content. `append_act` strips `before`, `after` and `diff` from such acts, whoever sends them: from change ops and from the act a `suggest` proposes; a `message`'s text is kept. A target whose id the index does not know counts as not sensitive; an index that fails counts as sensitive, so nothing leaks.

In code, `activity/model.py`:

```python
OPS: dict[str, frozenset[str]]   # op → required fields (the Ops table above)
@dataclass Act(id, t, actor, via, op, fields: dict)   # fields: the rest of the line (at, session, view, why and the op's own fields)
act_from_json(line: str) -> Act
act_to_json(act: Act) -> str
make_act_id(day: date, n: int) -> str
parse_act_id(id: str) -> tuple[date, int]
validate_act(act: Act) -> list[str]   # the problems found; empty when the act is valid
AGENT_OPS       # open, close, suggest, message
PRINCIPAL_OPS   # accept, reject, answer
```

## 4. When acts are written

| Activity | Written as |
|----------|------------|
| Typing | one `insert` or `edit` per block per pause (2 s idle, or leaving the block) |
| Looking | one `view` per visit of at least 5 s, written when the pane leaves the instance |
| Selecting | one `select` if it lasts 3 s, or if a chat turn starts while it is current |
| A file changed outside any interface | acts from the watcher's diff, `actor: external`, `via: file`: by block for pages, by file otherwise |
| An agent writing a file | the same, attributed `actor: jah`, `via: <host>`, `session` when a host hook reports the write (`PostToolUse`: Claude Code's `Write`, `Edit`, `MultiEdit` and `NotebookEdit`; Codex's `apply_patch`) |
| A change Jah proposes on a `requires_approval` instance | `suggest`, unless the principal asked for that change in words (§7) |

**The record stays small without deleting anything.** Typing is one act per block per pause, not one per keystroke. A look is one `view` per visit. A selection becomes an act only if it lasts or a chat turn follows it.

**The watcher.** The daemon watches `watch_roots()` and records acts only for files that `tracked_file` knows: pages, declared document fields, `instance.yaml`. Everything else is ignored (derived files such as `items.yaml` included), and the activity store, hidden folders, `node_modules`, `.next`, `.venv` and `.git` are never watched.

- A changed page is diffed block by block with `pages.diff_blocks`. Any other file is recorded by file, as `diff` or `summary`.
- How it watches: on macOS, one recursive FSEvents watch of the principal root, filtered by path before anything else (a pruned name anywhere, the activity store, or a file not directly in a declared folder drops the event); with any other observer, one watch per declared folder, without recursion. `JAH_WATCH_OBSERVER` (`auto`, `fsevents`, `kqueue`, `polling`) chooses. When a folder or an `instance.yaml` appears, disappears or changes, it reads `watch_roots()` again.
- A change waits 2 seconds after its last event, then is compared with what the watcher last saw of the file. The daemon takes that baseline at start, in the background. It keeps a file's text up to 256 KB (1 MB for a page); a larger file is compared by size and modification time, and a change to it is recorded as a `summary`.
- A file gone is a `delete` at its address (`before`: its path); a file gone and one come with the same id at once is a `move` (`before`, `after`: the paths). A new `instance.yaml` is a `create` whose `after` is its fields; another new file is a `create` with its `diff`.
- When an item in the `items` or `setup` homes changes, the watcher rebuilds the `items.yaml` of each context its `in` named before or after (`layout.refresh_items`).
- A file is recorded as Jah's (`actor: jah`) when an agent's host reports the write through `POST /api/attribute` before or soon after the watcher sees it (`api.md`). Otherwise it is `external`.
- A write the daemon made itself (a page saved from the writer, an accepted suggestion, a new session's folder) is recorded once, by the route that made it, not again by the watcher.
- The watcher runs only inside the daemon. A file changed outside any interface while the daemon is off makes no act, then or at the next start; the file itself stays the truth.

## 5. The present: `current.yaml`

```yaml
views:
  <device>:
    main: <address>
    side: <address>
    selection: <address>
recent: [<address>, …]        # newest first, at most 20
pinned: [<address>, …]
open_suggestions: [<act id>, …]
seen:
  <host>: <act id>            # the last act that host was told about
```

Everything here except `seen` can be rebuilt from the record:

- `views` from the latest `open`, `close` and `select` per device;
- `recent` from `open` and `view`;
- `pinned` from `pin` and `unpin`;
- `open_suggestions` from `suggest` acts with no `accept` or `reject`.

`seen` is the one thing the record cannot hold. If it is lost, a host is told about the acts since its session started. A restart restores the principal's screen, and an agent can read the present with the daemon off.

While the daemon runs, it keeps `current.yaml` by applying each act as it is written. With the daemon off, the engines update it the same way.

In code, `current.py` in the activity engine:

```python
load_current() -> dict
save_current(current: dict) -> None
apply_act(current: dict, act: Act) -> dict
rebuild_current() -> dict   # everything except seen, which the record cannot hold
```

This `apply_act` updates the present. `pages.apply_act` (§8) applies an accepted content act to a page. They are different functions.

## 6. Reading activity

- **Prompt hook** (`UserPromptSubmit`, in Claude Code and Codex). It reads `current.yaml` and the acts after `seen[<host>]`, and renders a short note within the host's cap: Claude Code 10,000 characters, Codex about 2,500 tokens. The note puts the current view and the selection, with its words, first, then the acts in time order, grouped by instance, cut to the cap, pointing to `jah_activity` for the rest. Then it moves `seen[<host>]` to the last act the note covers: through `POST /api/seen` when the daemon runs, otherwise directly. When nothing is new, it says nothing. Both hosts read the same output, `{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "<note>"}}`; the hook never blocks a prompt.
- **MCP `jah_activity(since?)`:** the same content, in full: the acts after `since`, or today's acts without it. It never moves `seen`.
- **MCP `jah_act(fields)`:** makes an act. It is limited to `AGENT_OPS`, so a change to a page that Jah was not asked for goes in as a `suggest` (§7). `session` is set from `JAH_SESSION`, which the interface gives each Claude Code run it starts. A content op on a target where `requires_approval` is true is sent as a `suggest` of that change; on any other target an agent changes the file by writing it.
- **MCP `jah_list_items(context, type?)`:** what is linked to a context.
- **`compile-context`:** a **Recent Activity** section, with the acts of the last 3 days (today and the two days before, by `env.now()`) on the context, its declared parts and its linked items, old ids and paths read through `moved.yaml`, rendered short; and a **Related Pages** section, with the pages and blocks whose `in` names that context. `--stdout` prints the compiled context without writing.

In code, `activity/note.py`:

```python
render_note(host: str, cap_chars: int) -> tuple[str, str | None]   # the note, and the last act id it covers
```

`render_note` runs at every prompt, so it must be fast: it never builds the id index.

- **Over the cap,** the oldest acts are cut first and one line names them and points to `jah_activity(since=…)`; the current view and selection are always kept. The id returned is the newest act, so `seen` moves past everything and the host always hears what just happened.
- **A host with no `seen` mark** is told about today's acts; a hook that knows when its session started may pass `since`.
- **The CLI** (`act`) allows only what `POST /api/act` allows: as `jah`, `AGENT_OPS`; as `principal`, the looking ops plus `pin` and `unpin`. `accept`, `reject` and `answer` need the daemon.

### Acting on chat

The interface can start a Jah session on a chat host, send it a message, stop a turn and answer the host's permission requests. Each is an act (`start`, `message`, `stop`, `answer`), and the routes are in `api.md`. A message may carry addresses (`attach`); the principal's selection reaches the host in the prompt note. A message to a session that is open in a Claude Code window can go in through that window's channel instead of a new process.

An agent started here asks before it acts: reading inside the Jah root and writing in its own session's folder go ahead, and the principal answers the rest in the session panel (Claude Code: `chat/approval.py`; Codex: its own settings).

## 7. Suggestion by permission

`requires_approval` is a key every instance and type may carry (`type.base`). It decides how an act by Jah lands:

- **When Jah would change something that requires approval,** the change lands as a **suggestion**: a `suggest` act whose `act` is the proposed change (without `id`, `t`, `actor`), with `why` and, when it rests on earlier acts, `evidence`. The suggestion shows beside what it touches; accepting applies it, rejecting leaves it, and both are acts.
- **When the principal asked for that change in words** ("rewrite this paragraph"), the request is the approval (`agency.md`), so the act lands directly.
- **Everything else** lands directly, attributed (`actor: jah`, `via`, `session`), and can be undone from its `before` and `after`.

Pages carry `requires_approval: true` on their type. So Jah writes in the margin, never in the principal's sentences, unless asked.

- **Placing a page, or some of its lines,** is an `edit` of its `in`: `at: page.x#in`, `after` the whole new `in`, either `[project.y]` or `{project.y: [k3f9, ":37-72"]}`. Most of the principal's lines have no id, so a line may be named by its range in the body, as the note shows it. The act then keeps the line's words in `words`, and the line gets its id when the principal accepts. A suggestion writes nothing into a page.
- **A suggested page change is checked when it is made** (`pages.suggest.ready`): `before` is filled in, or must match the page now; the contexts and blocks must exist. One that could never be accepted is refused, with what to correct.

In code, `permissions/lib.py`:

```python
requires_approval(target: Path) -> bool
```

It is true when `requires_approval: true` sits on the instance or along its type chain. A list there (as on session instances) names actions, not the content, and counts as false.

- **Where suggestions live.** `open_suggestions` in `current.yaml` lists every `suggest` with no `accept` or `reject`. The interface draws them as chips in the margin beside the block they touch, at most three per view.
- **Accepting.** `accept` comes only from the principal, through the UI credential. It applies the suggested act as written (`pages.apply_act` for a content act on a page); the `accept` line names the suggestion, whose `act` is what was applied. If the page changed so that the act no longer fits, accepting says so and the suggestion stays open. A suggestion already accepted or rejected cannot be accepted again.
- **The write check.** `check-write` on a target where `requires_approval` is true gives the advisory "lands as a suggestion unless the principal asked for this change".

## 8. Interfaces and actions

An **interface** is an instance of `type.interface`: how the principal sees and works with instances of a type. A workflow is what Jah does with a type; an interface is how the principal sees it. Both point at the type from outside, so a type never lists its workflows or its interfaces.

```
workflow    what Jah does with a type    operates_on: type.page
interface   how you see a type           shows:       type.page
```

| Field | Notes |
|-------|-------|
| `shows` | Type ids. Subtypes match through `extends`. Omitted for a standalone interface, which opens as itself |
| `renderer` | A built-in renderer, or a path to the interface's own code. A subtype may set a top-level `renderer:` default for its instances |
| `options` | Renderer settings, e.g. `{layout: board, group_by: status}` |
| `default` | `true` wins a tie in the same scope |
| `status` | `active`, `draft`, `deprecated`; only `active` resolves |

### Where interfaces live

Interfaces live where workflows live (`improvement_protocol.md`), by the storage rule (`storage_rules.md`): something declared by an instance lives inside it; everything else lives in its type's home and is linked with `in`.

| Place | Applies | Declared by |
|-------|---------|-------------|
| `setup/types/<type>/interfaces/<name>/` | everywhere, as the type's default | the type package's `instance.yaml` (`fields.interfaces`) |
| `setup/interfaces/<name>/` with no `in`, or `in: [personal.main]` | everywhere, by the principal's choice, unless `applies_to` narrows it | `setup/interfaces/`, the home of `type.interface` |
| `setup/interfaces/<name>/` with `in: [project.<name>]` | inside that project only | `setup/interfaces/` |
| standalone (no `shows`), declared by an instance | itself | its owner, like any declared instance |

A context declares no interfaces: a project's interfaces are setup items linked to it with `in`. A nested project does not inherit its parent's.

### Which interface opens

To open an instance of type T:

1. Collect the active interfaces whose `shows` names T or an ancestor of T: those linked to the instance's context (its `in`; for a declared instance, its owner's context; no `in` means `personal.main`), the personal ones, and those of the type packages.
2. **The most specific type wins:** an interface for `page` beats one for `base`.
3. On a tie, **the nearest scope wins** (the instance's context, then personal, then the type package), then `default: true`.
4. The rest are **alternatives**, named in the header (writer · reader, table · board).

An interface with no `shows` opens as itself. Every other instance, an interface with `shows` included, opens in its resolved interface.

### Renderers

The built-in renderers are system code in `system/interface/web/src/renderers/<name>/`, never copied into the principal's tree. The declarations that use them are the principal's.

| Renderer | Draws |
|----------|-------|
| `writer` | a page, as blocks: the principal's voice |
| `reader` | Jah's writing (a document) rendered, and the reading view of a page |
| `collection` | a directory's items: a list of pages, or a table whose columns come from the content type's fields |
| `fields` | any instance, as its fields, each in its own type's renderer |
| `session` | a session, in the side pane: goal, messages, approvals, stop |

An interface whose `renderer` is a path to its own code (a `search-interface`) opens in the `fields` view in v1, with the path shown. Running that code is later.

### Actions

An instance's buttons are the **active workflows whose `operates_on` is its type or an ancestor** and that apply where the instance is: the personal ones (no `in`, or `in: [personal.main]`), unless `applies_to` narrows them, and those whose `in` names the instance's context. A nested context does not inherit its parent's workflows. Interfaces declare no actions of their own. A button starts a session with the open instance as its `target` (`POST /api/sessions` in `api.md`).

- **A workflow with no `operates_on`** works on its context as a whole, so it is a button on that context: the ones its `in` (else its `applies_to`) names, or `personal.main`.
- **A workflow's own page** has one button, `run`: a session in the workflow's context, with no `target`.
- **Every instance but a session also has `chat`:** a session about it, with no workflow. A session has its own box to write in; one that no host here can resume goes on in a new chat, whose `target` is the earlier session.

In code, `interfaces/lib.py`:

```python
@dataclass Resolved(interface_id, renderer, options, path, alternatives)
list_interfaces(scope: Path | None = None) -> list[dict]
resolve_interface(target: Path) -> Resolved | None
actions_for(target: Path) -> list[dict]   # {id, name, inputs}, and self: True for the workflow's own page
```

### Pages

A page is one markdown file: frontmatter (`id`, `type: page`, `title`, `created`, `in`), then blocks. Its format is in the page type's README. The pages engine reads and changes pages for the writer, the watcher and accepted suggestions.

- **Where pages live.** In their home, `items/pages/<id without "page.">.md`, unless an instance declares them. Images go in `items/pages/files/<YYYY-MM>/`. **Now** is the page whose id is `page.now-<YYYY-MM-DD>` (`items/pages/now-<YYYY-MM-DD>.md`).
- **`in`** says where a page or some of its blocks belong: a list of context ids, or a map (`{project.ausna: all}`, `{project.ausna: [k3f9]}`). A page with no `in` belongs to `personal.main`.
- **New pages** are created through `POST /api/pages` (`api.md`): the daemon picks the path through `layout`, Now included. No interface code builds a path. A page is born where the principal is: *new page* gives it the open project (none from Now or from personal), and *turn into page* the context its block belonged to.
- **Placing by hand:** a page dragged onto a context leaves the one it was dragged from and joins that one. Only `in` changes; blocks placed on their own stay placed.
- **Links.** A page write that creates a page or changes its `in` rebuilds the `items.yaml` of each context involved (`layout.refresh_items`).

In code, `pages/lib.py`:

```python
@dataclass Block(index, kind, text, block_id, depth)
@dataclass Page(id, path, frontmatter, body, blocks)
read_page(path: Path) -> Page
write_page(path: Path, frontmatter: dict, body: str) -> None
ensure_block_id(page: Page, index: int) -> tuple[str, str]   # new body, id
diff_blocks(before: Page | None, after: Page) -> list[dict]   # act fields for insert, edit, move, delete
apply_act(act: Act) -> None                                   # applies an accepted content act to its page
about_map(page: Page) -> dict                                 # the page's in, as a map
page_dirs(principal: str | None = None) -> list[Path]         # every declared page collection (layout.collections("page"))
```

`diff_blocks` matches blocks by id, then by position and text, so a dragged block is one `move` and a changed line is one `edit`.

## 9. The growth loop

```
your acts (activity) → patterns Jah notices → a suggestion: workflow · interface · type patch · rule · preference
       ↑                                                                         ↓
       └──────────────────────── you accept: your Jah grows ←────────────────────┘
```

- **What it notices.** Most mornings the principal turns Now notes into a checklist: Jah suggests a workflow, which then shows as a button on Now. They keep sorting a project's tasks by status: a board interface for them. Their pages keep the same three headings: a template, or a type. They reject one kind of suggestion every time: a preference, so Jah stops making it.
- **When it runs.** In a session's Capture step (`proactive_capture.md`), and in a review workflow the principal runs when they choose. It is not a background mind inside the interface. Jah is the agent the principal already runs.
- **How it lands.** As a suggestion like any other, citing the acts it rests on (`evidence: [2026-12-20.12, 2026-12-21.40, 2026-12-22.7]`), so the principal can see why. Accepting creates the workflow, interface, rule or preference at the level it needs (`permission_model.md`). A new type is L4, so for a type the suggestion is itself the question.

Jah learns from what the principal does, not only from what they tell it.

## Data root and time

In code, `env.py`:

```python
repo_root()                                   # honours JAH_ROOT
now() -> datetime                             # honours JAH_NOW
machine_dir(principal: str | None = None) -> Path   # honours JAH_STATE
```

- **`JAH_ROOT`:** when set, `repo_root()` returns that folder, resolved. Code still loads from its own checkout; `jah.yaml`, `users/` and `system/agent/` are read from `JAH_ROOT`. Tests and read-only checks use it.
- **`JAH_NOW`:** when set (ISO 8601), `now()` returns it instead of the local time. Everything that says "today" or "the last 3 days" uses `now()`.
- **`JAH_STATE`:** per-machine state (`daemon.json`) lives in `machine_dir()`: `$JAH_STATE/<principal>-<hash>/` when `JAH_STATE` is set, else `~/.jah/<principal>-<hash>/`, where `<hash>` is the first 8 hex digits of the SHA-256 of the resolved Jah root. It is outside the repo, and a copy or clone of a Jah never shares a running daemon's folder. Tests set `JAH_STATE` to a temporary folder.

## Commands

Run via `python3 system/engines/cli.py <command>`.

| Command | Module | What it does |
|---------|--------|--------------|
| `act` | `activity.cli:act_main` | Appends one act: JSON fields on stdin, or `--op --at …` |
| `activity` | `activity.cli:activity_main` | `activity [--since ID] [--note HOST --cap N [--advance]]`: prints acts, or a host's note; `--advance` moves `seen` (through `/api/seen` when the daemon runs, otherwise directly) |
| `rebuild-current` | `activity.cli:rebuild_main` | Rebuilds `current.yaml` from the record, keeping `seen` |
| `resolve-id` | `addresses.cli:main` | Prints the path an id resolves to |
| `resolve-interface` | `interfaces.cli:resolve_main` | Prints the interface that opens a path, and its alternatives |
| `list-actions` | `interfaces.cli:actions_main` | Prints the workflows that are a path's buttons |

## Do not

- Rewrite or delete a line of the record. Correct with a new act.
- Write to the activity store beside a running daemon. Go through its API.
- Build a path from folder names. Find where a thing lives through declarations (`layout.py`, the id index), and create pages through `POST /api/pages`.
- Put content in an act about a sensitive instance.
- Change a page Jah was not asked to change. Suggest it.
- Accept, reject or answer on the principal's behalf.
- Walk every file under the principal root. Use declared structure (`tracked_file`, `watch_roots`, the id index).
- Put protocol logic in a renderer, a hook or the daemon. Call the engines.

## Related docs

- `system/interface/api.md` — the daemon's routes, credentials and events
- `system/interface/README.md` — the interface layer and how to test it
- `agency.md` — a request in words is the approval
- `permission_model.md` — levels; what lands directly
- `type_system.md` — types, `requires_approval`, `sensitivity`
- `storage_rules.md` — where things live: the storage rule, the layout, `in`, `items.yaml`
- `knowledge_base.md` — knowledge, the other core store beside activity
- `improvement_protocol.md` — where workflows live
- `proactive_capture.md` — Capture, where the growth loop runs
- `context_compilation.md` — Recent activity and Related pages

## References

- https://code.claude.com/docs/en/hooks.md — `UserPromptSubmit` and `PostToolUse` context, and the hook output cap
- https://learn.chatgpt.com/docs/hooks.md — Codex hooks and their cap
