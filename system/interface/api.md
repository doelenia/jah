# Daemon API

> **Tested so far** (2026-12-26): on fixture copies, and end to end on a migrated copy of a principal's Jah with a real Codex and a real Claude Code.

The daemon (`jah serve`) is one local process, always on while Jah runs (`interface.md`, Always on). It watches the principal's declared files, writes acts, keeps `current.yaml`, serves the web app and this API, and drives chat sessions. It holds nothing that is not on disk: kill it at any time and nothing is lost; on start it rebuilds from files. It calls the engines and copies no protocol logic. The protocol itself (addresses, acts, `current.yaml`, suggestions, interfaces) is in `system/agent/interface.md`.

## Local only

- The daemon binds `127.0.0.1`, never another address.
- On start it writes `daemon.json` in the machine folder, `env.machine_dir()`: `$JAH_STATE/<principal>-<hash>/` or `~/.jah/<principal>-<hash>/` (`interface.md`, Data root and time). It is outside the repo, never in the principal's tree:

| Field | Value |
|-------|-------|
| `port` | the port it listens on |
| `pid` | its process id |
| `agent_token` | the agent credential: a fresh random string at each start |
| `started` | when it started, ISO 8601 with offset |

- `activity.store.daemon_info()` returns this file's contents when its `pid` is alive, otherwise `None`. A client that gets `None` treats the daemon as off.

## Credentials

Every request needs one of two credentials, the web app's own files included. Only `GET /open` needs none.

**Every request** must name a loopback host (`127.0.0.1`, `localhost`, `::1`) in its `Host` header, or it answers 403. This turns away DNS rebinding.

### Agent

```
Authorization: Bearer <agent_token>
```

The hooks and the MCP server read `agent_token` from `daemon.json`. The agent credential may:

- read: every `GET` route;
- append `AGENT_OPS` (`open`, `close`, `suggest`, `message`) through `POST /api/act`;
- move `seen` (`POST /api/seen`);
- attribute writes (`POST /api/attribute`);
- connect to `/ws?role=channel&host=claude-code`.

It can never accept, reject or answer an approval. Nothing else is open to it.

### UI

- A cookie `jah_ui_<port>` (HttpOnly, `SameSite=Strict`, 400 days), set only by `GET /open?key=<one-time key>`.
- The daemon makes the key and opens that link in the principal's browser: at a start by hand, at any start while no browser is signed in, or when `POST /api/interface/open` asks. It never writes the key to disk and never puts it in an answer. `GET /open` with the key sets the cookie and redirects to `/` (302). The key works once; after it is used, `GET /open` with it answers 403.
- The cookie also covers `<img>` (page images through `GET /api/file`) and `/ws`, where a browser cannot send a header.
- It outlasts a restart: the daemon keeps the SHA-256 of each cookie (the last 20 browsers) and its port in `interface.json`, in the machine folder, mode 0600.
- A page load without the cookie gets a short page saying how to open Jah; anything else gets 401 in JSON.
- **Site.** A request with the UI credential that the browser marks as coming from another site (`Sec-Fetch-Site` other than `same-origin` or `none`) answers 403.
- **Origin.** A request with the UI credential that changes something (any method but `GET`, `HEAD`, `OPTIONS`), and every `/ws?role=ui` connection, must come from the daemon's own origin: its `Origin` header equals `http://<Host>` (the host and port it was sent to), or, with no `Origin`, `Sec-Fetch-Site` is `same-origin`. Otherwise it answers 403.
- `PRINCIPAL_OPS` (`accept`, `reject`, `answer`), `PUT /api/page`, `POST /api/pages` and the approval route need the UI credential.

### The limit

This stops Jah from answering its own requests through the bridge: an agent holding the agent token cannot accept its own suggestion or allow its own tool call. It does not stop a hostile program running as the principal's user, which could drive the principal's browser.

### Which route takes which

| Route | Agent | UI |
|-------|:-----:|:--:|
| `GET /open` | — | sets the credential |
| every `GET /api/…` | yes | yes |
| `PUT /api/page`, `POST /api/pages`, `POST /api/files` | no | yes |
| `POST /api/act` | `AGENT_OPS` | the looking ops, `pin`, `unpin`, `accept`, `reject` |
| `POST /api/seen`, `POST /api/attribute` | yes | no |
| `POST /api/interface/open` | yes | yes |
| `POST /api/sessions`, `…/messages`, `…/stop` | no | yes |
| `POST /api/sessions/{id}/approvals/{request_id}` | no | yes |
| `POST /api/hosts/{host}/sign-in` | no | yes |
| `/ws?role=ui` | no | yes |
| `/ws?role=channel&host=claude-code` | yes | no |
| the web app (`/`, its files) | no | yes (served only to the cookie, so `GET /open` comes first) |

## Requests and errors

- Request and response bodies are JSON (`Content-Type: application/json`), except `POST /api/files` (multipart) and `GET /api/file` (the file's bytes).
- Addresses are written as in `interface.md` §2. A path is always from the principal root (`projects/jah/design/README.md`), never absolute, unless a route says otherwise.
- **Clients never build a path.** The daemon finds every file through declarations (`layout.py`, the id index); a client sends ids and addresses, creates pages with `POST /api/pages`, and takes the context of an instance from its `in`, never from a pattern in its path.
- An error answers with a status and `{"error": "<what went wrong>"}`, plus the fields a route names:

| Status | When |
|--------|------|
| 400 | a missing or malformed field; an act that fails `validate_act` (`{"error", "issues": [...]}`) |
| 401 | no credential |
| 403 | the wrong credential for the route or the op; a changing browser request from another origin; a spent `/open` key; a file path outside the page's `files/` |
| 404 | an unknown id, address, session or request |
| 409 | a stale or null `base_hash` on an existing page (`{"error", "hash"}`, with the file's current hash); a suggestion already accepted or rejected; a message to a host that cannot take one now |
| 413 | a body too large: a JSON body over 32 MB, an upload over 64 MB |
| 500 | the engines failed (`compile-context` for a new session included), or there is no Jah to serve (no `jah.yaml` under the data root) |
| 502 | a chat host could not start or answer |

## World routes

### Reading

**`GET /api/tree`** → the navigator: Now on top, then the principal's contexts, each with what it declares and what is linked to it.

```ts
type TreeNode = {
  address: string;          // instance id when it has one, else path from the principal root; a virtual node's: "now" or "<context id>/<type key>"
  title: string;
  type: string;             // type id, e.g. "type.page"; a by-type group's is the type it groups
  path: string;             // from the principal root; a virtual node's is its type's home
  kind: "context" | "part" | "collection" | "item";
  in: string[];             // always context ids (below)
  virtual?: boolean;        // true on the Now root and the by-type groups: no instance stands behind them
  children?: TreeNode[];    // declared structure below it, then linked items by type; omitted for a leaf
}
// response
{ now: string; roots: TreeNode[] }   // now: today's Now page id by env.now(), e.g. "page.now-2026-12-22"
```

- **`kind`:** `context` for an instance whose type has `role: context` (personal, a project, at any depth); `part` for what a context or part declares besides collections (its single fields and designed parts, such as `context.md` or `program/`); `collection` for a directory, or a group of items; `item` for anything inside a collection.
- **Roots, in order:** `Now` first: the pages whose id starts with `page.now-`, newest first. Then the top-level contexts, personal first, then each project. Archived contexts are not roots.
- **Under each context:** its declared fields and designed parts, in declaration order (a nested context appears, as `kind: "context"`, under the part that declares it); then its items, grouped by type. The groups are virtual: a group lists the items whose `in` names the context (for personal, the items with no `in` or with `personal.main`), and is not a folder of the context. One group per item type that has linked items, pages first and sessions last (newest first). Now pages appear only under the `Now` root, never also in personal's group of pages.
- **`in` is always a list of context ids:** for an item, its resolved membership (a page's map reduced to its keys; an item with no membership gives `["personal.main"]`); for a part or a collection, its owner's context; for a nested context, its nearest enclosing context (`[]` for a top-level one).
- **Virtual nodes** (the `Now` root and the by-type groups) have `kind: "collection"` and `virtual: true`. The `Now` root: `address: "now"`, `title: "Now"`, `type: "type.page"`, the page home's `path`, `in: []`. A by-type group: `address: "<context id>/<type key>"` (`project.demo/session`), the home's name as `title`, `type` the type it groups (`type.session`), the home's `path` (`items/sessions`), `in` the context it is listed under. No instance stands behind a virtual node: the shell only folds it, and never sends its address to `/api/instance`.
- The tree is built from declared structure and the `in` fields only (the id index, the directory listings of declared fields, `layout.linked_items`), never by walking every file, and never from a context's `items.yaml`, which is derived.
- `now` is given even when today's page does not exist yet; `POST /api/pages` with `now: true` creates it.

**`GET /api/instance?address=`** → `InstanceView`, everything a renderer needs to draw one instance:

```ts
InstanceView = {address, id, type, path, fields, content?, interface: {id, renderer, options?, alternatives}, actions: {id, name, inputs?, self?}[]}
```

| Field | Value |
|-------|-------|
| `address` | the address asked for |
| `id` | the instance id, or `null` when the target is a path |
| `type` | the type id |
| `path` | from the principal root |
| `fields` | the instance's fields: a page's frontmatter, otherwise its `instance.yaml` fields. An item's context is `fields.in` (an item with none belongs to `personal.main`); a client never guesses a context from `path` |
| `content` | the text the instance holds, when it has one: a page's whole file (frontmatter included), a document's text |
| `interface` | from `resolve_interface`: `id`, `renderer`, `options` when set, and `alternatives`, each `{id, renderer, options?}`. When none resolves: `{id: "", renderer: "fields", alternatives: []}` |
| `items` | for a directory only: its items, each `{address, id?, title?, type?, path?, fields?}`, from declared structure (pages from their frontmatter) |
| `item_fields` | for a directory only: the content type's `type.yaml` `fields`, which the collection uses for columns |
| `actions` | from `actions_for`: each workflow as `{id, name, inputs?, self?}`, `inputs` as the workflow declares them. `self: true` when the instance is this workflow: it is started with no `target` (`interface.md`, Actions) |

**`GET /api/page?id=`** → `{frontmatter, markdown, hash}`

- `frontmatter`: the page's frontmatter as an object.
- `markdown`: the whole file, frontmatter included, exactly as on disk.
- `hash`: the SHA-256 of the file's bytes, in hex. `PUT /api/page` needs it back.

**`GET /api/document?address=`** → `{address, path, markdown, hash}`: a document file (Jah's writing, a declared document field such as `context.ausna`) for the reader. `markdown` is the file's text; `hash` as for pages.

**`GET /api/file?page_id=&path=`** → the file's bytes, with its content type.

- `path` is the path as the page writes it (`files/2026-12/9f2c1a.png`), relative to the page.
- Only files under that page directory's `files/` are served. Anything else (`..`, an absolute path, a file beside the page) answers 403.
- It is served with `X-Content-Type-Options: nosniff` and a sandboxing `Content-Security-Policy`, so an uploaded SVG or HTML file cannot run in the daemon's origin.

**`GET /api/search?q=`** → `[{id, title, type, path}]`, from `search_ids(q)`, at most 20. An optional `limit` changes the cap. The writer's `[[` and the reader's `jah:` links use it.

**Saving.** Only pages are saved (`PUT /api/page`), and only pages are created (`POST /api/pages`). In v1 a renderer's change to anything else is not saved: documents open read-only in the reader.

**`GET /api/interface`** → `{version, busy}`: the system version it runs, and whether a turn is running in it. `check-interface` asks this first.

**`POST /api/interface/open`** → 202 `{}`: opens the interface in the principal's own browser with a one-time link good for a minute. 500 when no browser could be opened.

**`GET /api/current`** → `current.yaml` as a JSON object (`interface.md` §5), plus `device`: the daemon machine's short name (`serve.py --device`, else `JAH_DEVICE`, else the host name before its first dot, lower case; not stored in `current.yaml`), so the browser can name its device, and `version`: the system version the daemon runs, so a page left open over a system update can say so.

**`GET /api/activity?since=`** → `[act, …]`: the acts after `since` (an act id, not included), oldest first, each as its record line. Without `since`, today's acts by `env.now()`. **`since` is a position, not a lookup:** it need not exist (`2026-12-21.999999` means "from 2026-12-22 on"), and an unknown `since` never answers 404.

### Writing

**`POST /api/pages`** `{title?: string, in?: string[], now?: boolean, body?: string}` → 200 `{id, path, created}`. UI only.

- The daemon picks the id and the path; the shell never builds either, a Now page included. The path comes from `layout`: the page's home, `items/pages/<id without "page.">.md`. `path` is from the principal root; the client opens the page by its `id`.
- **`now: true` is idempotent:** it answers with today's Now page (by `env.now()`): id `page.now-<YYYY-MM-DD>`, file `items/pages/now-<YYYY-MM-DD>.md`, titled with the date. It creates the page only if it is missing; `created` says which.
- **A titled page:** the id is `page.<slug>`, the slug made from `title` as the page type's README says (`Untitled` when there is no title). The daemon picks a free slug (`demo-notes-2` when `demo-notes` is taken) and never a Now id; it never answers 409 for a name. `created` is `true`.
- `in` is written as the page's `in`: context ids (`project.ausna`). An id that names no declared context answers 404, and nothing is written. Without `in`, the page belongs to `personal.main`.
- `body` is the page's text, in the page format: what *turn into page* takes out of another page. A Now page is made empty: `now` with a `body` answers 400.
- A new file holds frontmatter (`id`, `type: page`, `title`, `created`, and `in` when given), then `body`. The daemon writes it with a `create` act, and an `insert` act for each block of `body`, `actor: principal`, `via: writer@<device>`, no `view`; the watcher does not record it again. It then rebuilds the `items.yaml` of each context in `in` (`layout.refresh_items`).

**`PUT /api/page`** `{id, markdown, base_hash}` → `{hash}` or 409. UI only.

- It saves an existing page only; pages are created through `POST /api/pages`. An `id` with no page answers 404. A null `base_hash` on an existing page answers 409 with the current `hash`, like a stale one. Neither creates a page.
- `markdown` is the whole file, frontmatter included (what `serializePage` returns). Its frontmatter `id` must equal `id`, or it answers 400.
- The file is written as `markdown`, byte for byte, atomically.
- `base_hash` is the `hash` the client last read. If the file changed since, it answers 409 with the current `hash`, and nothing is written.
- The daemon writes the file and one act per changed block (`pages.diff_blocks`), `actor: principal`, `via: writer@<device>`. The watcher does not record the same write again. When the save changes the page's `in`, it rebuilds the `items.yaml` of each context added or removed (`layout.refresh_items`).
- An optional `view` (`<device>.main`) names the pane and the device. Without it, the device is the daemon's machine name.

**`POST /api/files`** (multipart: `page_id` and `file`) → `{path}`. UI only.

- The file is stored in the page directory's `files/YYYY-MM/`, under a short random name with the upload's extension.
- At most 64 MB (413 above). An extension that is not 1–10 letters or digits is stored as `.bin`.
- `path` is relative to the page (`files/2026-12/9f2c1a.png`), ready for `![alt](path)` and `GET /api/file`.

**`POST /api/act`** `{fields}` → the act, as written (with `id` and `t`).

- `fields` is an act without `id`, `t` and `actor`. The daemon sets `actor` from the credential: `principal` for the UI, `jah` for an agent. A different `actor` in `fields` answers 400.
- Which ops each credential may send:
  - the looking ops, `pin` and `unpin`, from the UI;
  - `AGENT_OPS` from an agent;
  - `PRINCIPAL_OPS` from the UI only.
- Content and instance ops do not come through here: they come from `PUT /api/page` and the watcher. Session ops come from the session routes.
- `accept`: the daemon applies the suggestion's `act` (`pages.apply_act`) and writes the `accept` line. A `ref` that is not an open suggestion answers 409; an unknown one, 404. One that no longer applies (its `before` changed) answers 409: nothing is written, and the suggestion stays open.
- From the UI, a missing `via` is `writer@<device>`.
- `answer`: answer a running session through its approval route, which both reaches the host and writes the act. Here, `answer` answers 400.
- An agent's `suggest` carries `at`, `act`, `why` and, when it has them, `evidence`. A suggested change to a page is checked first (`pages.suggest.ready`, `interface.md` §7): one that could never be accepted answers 400 with what to correct in `issues`; a missing `before` is filled in.
- Each written act goes out on `/ws` as an `act` event, and `current.yaml` as a `current` event.

**`POST /api/seen`** `{host, act_id}` → `{seen}` (the whole `seen` map after the change). Agent only.

- Moves `seen[host]` to `act_id`. An `act_id` older than the current mark leaves it as it is, so two prompts in a row cannot move it back.
- An unknown `act_id` answers 404.

**`POST /api/attribute`** `{path, via, session?}` → 204. Agent only.

- The next watched change on that path is recorded as `actor: jah`, with `via` (`claude-code`, `codex`) and `session` when given.
- `path` may be absolute (as a host's hook reports it) or from the principal root. Outside the principal root, it answers 400.
- It also covers a change the watcher has seen but not yet written (it waits about 2 seconds after a change before writing its acts), so a hook that reports right after the write still counts. A mark that no change uses within 60 seconds is dropped.

## Session routes

A session started here is a Jah session: a folder made by `new-session`, then `compile-context`, then a thread on a chat host. `host` is a key of `chat.RUNNERS`: `codex` or `claude-code`. All but `GET` are UI only.

**`POST /api/sessions`** `{host, context?, project?, workflow_id?, target?, prompt}` → `{session_id, thread}`

| Field | Value |
|-------|-------|
| `host` | `codex` or `claude-code` |
| `context` | the context the session belongs to: a context id (`project.ausna`, `personal.main`), a project name or a path, as `new-session` takes it |
| `project` | the older name for `context`, still accepted; used only when `context` is absent |
| `workflow_id` | the workflow a button stands for (`workflow.…`), recorded on the session |
| `target` | the address the session works on: the open instance, for a workflow button or "chat". An earlier session may be one: the new session is told to read what that one left (`input.md`, `output.md`, `trace.md`) |
| `prompt` | the first message |

- The session's context is, in order: `context`; else `project`; else the first context in the target's `in` (a target that is itself a context is its own); else `personal.main`. So a session started from Now or a personal page goes to `personal.main`, unless the panel names a context.
- The daemon makes the session as `new-session` does (in the sessions home, with `in: [<context>]`, `target` and `workflow_id`; the goal is the prompt's first line and `input.md` holds the whole prompt), runs `compile-context`, then starts a thread on the host in the Jah root. The host's first message is a short header naming the session folder and its `compiled_context.md`, then the prompt as written.
- The answer: `session_id` and `thread`, the host's thread or session id, which is also kept in the session's `host_thread`. **`session_id` is always the session's instance id** (`session.jah.2026-12-23-004`), unique across Jah (`interface.md` §2). The web app treats it as opaque: it never reads a context, a date or a path out of it. In routes it is URL-encoded (`/api/sessions/session.jah.2026-12-23-004`).
- It writes a `start` act (`at` the session id, `target`, `session`) once the folder is made and compiled, before the host starts. The files it writes are its own: the watcher does not record them.
- A missing or malformed field: 400. An unknown context, project, target or workflow: 404. An archived project: 409. `compile-context` failing: 500, with `session_id`. A host that is not signed in on this machine: 409 with `sign_in: true`, and nothing is made. A host that is not installed here: 502, and nothing is made. A host that cannot start the thread: 502, with `session_id` (the folder exists).

**`POST /api/sessions/{id}/messages`** `{text, attach?}` → 202 `{}`

- `attach` is a list of addresses. The daemon sends each one with its text, so the host sees what the principal selected.
- A sensitive attachment goes by address only; its text is not sent.
- It writes a `message` act (`after` the text, `attach`) once the host has the message (or the `deliver` event is out). A session with no thread on a host here answers 409.
- The act also goes out as a session event of kind `message`, before anything the host answers to it. So does every other `message` act on the session: one posted by an agent (the channel's `reply`), or sent from another device.
- While a turn runs, the message steers it (`Runner.steer`). A host that cannot steer answers 409.
- For `host: claude-code`, when a Claude Code window with the channel is open on this session, the message goes out as a `deliver` event to that window instead of a new `claude -p` process. A window is on the session when its conversation is the session's `thread` (`claude --resume <thread>`), or when it was started for it (`JAH_SESSION`). A window on another conversation gets nothing.

**`POST /api/sessions/{id}/stop`** → 202 `{}`: stops the running turn and writes a `stop` act.

**`POST /api/sessions/{id}/approvals/{request_id}`** `{allow}` → 200 `{}`. UI only.

- `allow` is `true` or `false`. The answer goes back to the host, and an `answer` act is written (`ref` the request id, `after` `allow` or `deny`).
- An unknown request: 404. One already answered: 409. One whose turn has ended: 409.
- What a host asks about: Codex, what its own settings say. Claude Code, everything but reading inside the Jah root and writing in the session's own folder, whatever the principal's Claude Code settings allow (`chat/approval.py`).
- What the principal's Claude Code settings deny is refused without asking: an `error` event with `refused: true`, `tool` and, when the host says it, `reason`. The panel shows each as a line and, when the turn ends, offers to continue in Claude Code.

**`GET /api/sessions/{id}`** → the session's state:

```ts
{
  session_id: string;
  host: "codex" | "claude-code" | null;
  thread: string;
  path: string;                 // the session folder, from the principal root (items/sessions/jah.2026-12-23-004)
  target?: string;
  workflow_id?: string;
  status: "running" | "idle";   // running while a turn is in progress
  pending_approvals: {request_id: string; data: object}[];
  events: {kind, thread, data}[];   // the conversation so far, oldest first
  resume_command?: string;      // claude-code only: what goes on with this session in a terminal
}
```

`host` is `null` for a session no chat host has run on this machine. The daemon keeps each session's host and thread in `sessions.json` in the machine folder (`env.machine_dir()`), so after a restart a message resumes the thread.

`events` holds the host's events and the session's `message` acts, each once. The daemon appends every event to `sessions/<session_id>.jsonl` in the machine folder, so a restart loses none of them; an act written while the daemon was off, or before anyone opened the session, is put in by its time. A turn that was running when the daemon stopped is closed with a `turn_end` whose `status` is `cut_short`. What a host answered is kept only there, on the machine that ran it: a host's replies are not acts, and the record does not hold them.

**`GET /api/hosts`** → `{hosts: {host, installed, signed_in, signing_in}[]}`: each chat host on this machine, asked of the host itself (`claude auth status`, `codex login status`). `signed_in` is `null` when the host does not say; `signing_in` is `true` while its sign-in page waits.

**`POST /api/hosts/{host}/sign-in`** → 202 `{}`. UI only. It starts the host's own sign-in (`claude auth login`, `codex login`), which opens the host's page in the browser. The principal signs in there; Jah never sees a password or a code. An unknown host: 404. One that is not installed: 502. A turn that fails because the host is signed out ends with an `error` event that carries `sign_in: true`.

## WebSocket `/ws`

Two roles:

- `/ws?role=ui`: the web app, with the UI cookie.
- `/ws?role=channel&host=claude-code&thread=<id>&session=<id>`: the MCP server running as a Claude Code channel, with the agent credential. `thread` is the window's conversation and `session` the Jah session it was started for, each when known. The daemon registers it with `Bus.attach_channel` and removes it with `Bus.detach_channel` when it closes.

Every frame is one JSON object. **Clients send nothing;** a frame from a client is ignored. A request without a WebSocket upgrade, or with another `role`, answers 400; the wrong credential for its role, 403.

Server → client, on `role=ui`:

| Event | When |
|-------|------|
| `{"type": "act", "act"}` | an act was written, from anywhere |
| `{"type": "current", "current"}` | `current.yaml` changed; `current` is all of it |
| `{"type": "file", "path"}` | a watched file changed on disk; `path` from the principal root |
| `{"type": "session", "session_id", "event"}` | an event of a session's conversation, as `{kind, thread, data}` |

To the channel that is in that session only (the newest, when more are), on `role=channel`:

| Event | When |
|-------|------|
| `{"type": "deliver", "host", "session_id", "text"}` | a message from the interface for the session this window is in |

The channel answers with its `reply` tool: `POST /api/act` `{op: "message", at: <session_id>, after: <text>}` with the agent credential, published as an `act` event and as a session event of kind `message`.

Session event kinds and the keys their `data` always has (a host may add more):

| `kind` | `data` |
|--------|--------|
| `text` | `text`: a piece of the reply, to append |
| `tool` | `name`: the tool the agent is using, and `detail` when the host says what on: the command, the file, the search |
| `approval_request` | `request_id`, `description`: what the agent asks to do. For a command also `command` (whole), `cwd` and, if the agent gave one, `reason`; otherwise `detail` when there is more to read: the change to a file, or what a tool is given |
| `turn_end` | `status`: `completed`, `interrupted` (the principal stopped it), `failed`, or `cut_short` (the daemon went off during it) |
| `error` | `message`; for a refused tool also `refused: true`, `tool`, `reason?` |
| `message` | a `message` act on the session: `id`, `t`, `actor`, `via`, `text`, `attach` if any, and `running`: whether a turn runs here now (absent on one read back after a restart). A message a channel took starts no turn here |

## When the daemon is off

The hooks, the MCP server and the CLI write through the engines directly, and the day file's lock serializes them. When it runs, they go through this API, so the daemon stays the one writer. Each decides by calling `daemon_info()`.

## Inside the daemon

`system/interface/daemon/`:

```python
# daemon/app.py
create_app(...) -> aiohttp.web.Application   # the auth middleware, app["bus"], app["world"], the world and session routes, then the web app

# daemon/auth.py
middleware              # finds the credential on each request
Credentials             # kind = "ui" or "agent"
require(kind)           # a route answers 401 or 403 unless the request carries that kind

# daemon/bus.py
Bus.publish(event: dict) -> None
Bus.subscribe() -> AsyncIterator[dict]
Bus.attach_channel(host: str, thread=None, session=None) -> str   # the channel id
Bus.detach_channel(channel_id: str) -> None
Bus.channels(host: str) -> list[str]      # newest last
Bus.deliver(host, session_id, text, thread=None) -> str | None   # the channel that got it, None when no window is in the session

# daemon/routes_world.py, daemon/routes_sessions.py
setup(app) -> None      # adds the routes above

# daemon/world.py
World.record(fields) -> Act              # the daemon's one writer: record_act, then `act` and `current` events
World.note_written(*paths) -> None       # files the daemon wrote itself, so the watcher does not record them

# daemon/sessions.py
SessionManager          # the session routes' work, on chat.get_runner

# daemon/conversation.py
append(path, event) -> None              # keep a session event on this machine
load(session_id, ...) -> list[dict]      # the conversation after a restart: the kept events and the `message` acts

# daemon/serve.py
main()                  # run as python3 system/interface/daemon/serve.py
```

`system/interface/chat/`, the runners that hold a chat:

```python
# chat/runner.py
@dataclass Event(kind: Literal["text","tool","approval_request","turn_end","error"], thread: str, data: dict)
class Runner(Protocol):
    host: str
    async start(cwd: Path, prompt: str, resume: str | None = None, *, session: str | None = None) -> str   # the thread id; session: the Jah session id
    async send(thread, text)
    async steer(thread, text)                 # may raise NotSupported
    async stop(thread)
    async answer(thread, request_id, allow: bool)   # may raise NotSupported
    events() -> AsyncIterator[Event]
class NotSupported(Exception)

# chat/__init__.py
RUNNERS = {"codex": "chat.codex:CodexAppServerRunner", "claude-code": "chat.claude:ClaudePrintRunner"}
get_runner(host: str) -> Runner           # imports the runner only when asked
```

- `CodexAppServerRunner` drives `codex app-server` over JSON-RPC on stdio; its approval requests become `approval_request` events.
- `ClaudePrintRunner` runs `claude -p --resume <id>` per message, one writer per session; `steer` and `answer` raise `NotSupported`. Each run gets the session's id as `JAH_SESSION`, which the hooks and the MCP server put on what the agent does. Codex runs every thread in one process, so its acts carry no session.

## The web side

The web app lives in `system/interface/web/`. Its renderers draw an `InstanceView` and reach the daemon only through a `RendererApi`.

- **Where renderers live:** `system/interface/web/src/renderers/<name>/`. The `renderer` field of an interface names one of them (the `interface` type's `type.yaml`).
- **The shell builds no path:** it creates pages, today's Now included, with `POST /api/pages`; it takes an instance's context from `fields.in`, never from a pattern in its path; it treats `session_id` as opaque.
- **Ranges:** the client writes and reads ranges in code points (`interface.md` §2), converting from the DOM's UTF-16 offsets. A block's range counts its text as drawn. A body range is joined to what is drawn by its words (`src/markdown/drawn.ts` gives each drawn character its place in the body), so a selection may run across marks, links, line breaks and blocks.
- `src/renderers/types.ts`:
  - `InstanceView = {address, id, type, path, fields, content?, interface: {id, renderer, options?, alternatives}, actions: {id, name, inputs?, self?}[], items?, item_fields?}` (`items` and `item_fields` for a directory only)
  - `RendererApi = {search(q); upload(file, pageId) -> path; fileUrl(pageId, relPath) -> string; act(fields); sessions: {start(req), message(id, text, attach?), stop(id), answer(id, requestId, allow), subscribe(id, onEvent) -> unsubscribe, get?(id)}; createPage?(page); document?(address); hosts?: {list(), signIn(host)}}`
  - `RendererProps = {view: InstanceView; api: RendererApi; onChange(content: string): void}`
  - `Renderer = {name: string; mount(el: HTMLElement, props: RendererProps): {update(view: InstanceView): void; destroy(): void}}`
- `src/renderers/index.ts`: `renderers: Record<string, Renderer>`, registering `writer`, `reader`, `collection`, `fields`, `session`.
- `src/renderers/fake-api.ts`: an in-memory `RendererApi` for dev pages and tests.
- `src/markdown/parse.ts`, `serialize.ts`: `parsePage(markdown) -> {frontmatter, doc}`, `serializePage(frontmatter, doc) -> string`.

How `RendererApi` maps onto this API:

| `RendererApi` | Route |
|---------------|-------|
| `search(q)` | `GET /api/search?q=` |
| `upload(file, pageId) -> path` | `POST /api/files` |
| `fileUrl(pageId, relPath) -> string` | `/api/file?page_id=<pageId>&path=<relPath>` |
| `act(fields)` | `POST /api/act` |
| `sessions.start(req)` | `POST /api/sessions` |
| `sessions.message(id, text, attach?)` | `POST /api/sessions/{id}/messages` |
| `sessions.stop(id)` | `POST /api/sessions/{id}/stop` |
| `sessions.answer(id, requestId, allow)` | `POST /api/sessions/{id}/approvals/{request_id}` |
| `sessions.get(id)` | `GET /api/sessions/{id}` |
| `createPage(page)` | `POST /api/pages` |
| `document(address)` | `GET /api/document?address=` |
| `hosts.list()`, `hosts.signIn(host)` | `GET /api/hosts`, `POST /api/hosts/{host}/sign-in` |
| `sessions.subscribe(id, onEvent) -> unsubscribe` | `session` events on `/ws?role=ui` for that `session_id` |

A renderer's `onChange(content)` gives the page's whole markdown; the shell saves it with `PUT /api/page`. A new page is made first with `POST /api/pages`: by the shell ("+ new page", Now), and by the writer for *turn into page*. A renderer asks the shell for the rest with bubbling events: `jah:open` (open an address), `jah:chat` (start a chat on one), `jah:say` (tell the principal something).

## Related docs

- `system/agent/interface.md` — the protocol: store, addresses, acts, `current.yaml`, suggestions, interfaces
- `system/interface/README.md` — the layer map, the environment and the tests
- `system/agent/agency.md` — why only the principal answers approvals

## References

- https://learn.chatgpt.com/docs/app-server.md — Codex app-server
- https://code.claude.com/docs/en/headless.md — `claude -p --resume`
- https://code.claude.com/docs/en/channels-reference.md — Claude Code channels
