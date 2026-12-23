# Daemon API

> **Being built.** Nothing here runs yet. This is the contract the daemon, the web app, the hooks and the MCP server are being built against. Until the daemon lands, `python3 system/interface/daemon/serve.py` prints "not built yet" and exits with code 2, and every route below answers 501. Until this note is removed, read this file as what the code must do, not as what it does.

The daemon (`jah serve`) is one local process. It watches the principal's declared files, writes acts, keeps `current.yaml`, serves the web app and this API, and drives chat sessions. It holds nothing that is not on disk: kill it at any time and nothing is lost; on start it rebuilds from files. It calls the engines and copies no protocol logic. The protocol itself (addresses, acts, `current.yaml`, suggestions, interfaces) is in `system/agent/interface.md`.

## Local only

- The daemon binds `127.0.0.1`, never another address.
- On start it writes `users/<id>/activity/daemon.json`:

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

- A cookie `jah_ui` (HttpOnly, `SameSite=Strict`), set only by `GET /open?key=<one-time key>`.
- `serve.py` makes the key at start, opens that link in the principal's browser, and never writes the key to disk. `GET /open` with the key sets the cookie and redirects to `/` (302). The key works once; after it is used, `GET /open` with it answers 403.
- The cookie also covers `<img>` (page images through `GET /api/file`) and `/ws`, where a browser cannot send a header.
- The cookie's secret lives in the daemon's memory, so a restart ends it. `serve.py` opens a new link on every start.
- **Site.** A request with the UI credential that the browser marks as coming from another site (`Sec-Fetch-Site` other than `same-origin` or `none`) answers 403.
- **Origin.** A request with the UI credential that changes something (any method but `GET`, `HEAD`, `OPTIONS`), and every `/ws?role=ui` connection, must come from the daemon's own origin: its `Origin` header equals `http://<Host>` (the host and port it was sent to), or, with no `Origin`, `Sec-Fetch-Site` is `same-origin`. Otherwise it answers 403.
- `PRINCIPAL_OPS` (`accept`, `reject`, `answer`), `PUT /api/page` and the approval route need the UI credential.

### The limit

This stops Jah from answering its own requests through the bridge: an agent holding the agent token cannot accept its own suggestion or allow its own tool call. It does not stop a hostile program running as the principal's user, which could drive the principal's browser.

### Which route takes which

| Route | Agent | UI |
|-------|:-----:|:--:|
| `GET /open` | — | sets the credential |
| every `GET /api/…` | yes | yes |
| `PUT /api/page`, `POST /api/files` | no | yes |
| `POST /api/act` | `AGENT_OPS` | the looking ops, `pin`, `unpin`, `accept`, `reject` |
| `POST /api/seen`, `POST /api/attribute` | yes | no |
| `POST /api/sessions`, `…/messages`, `…/stop` | no | yes |
| `POST /api/sessions/{id}/approvals/{request_id}` | no | yes |
| `/ws?role=ui` | no | yes |
| `/ws?role=channel&host=claude-code` | yes | no |
| the web app (`/`, its files) | no | yes (served only to the cookie, so `GET /open` comes first) |

## Requests and errors

- Request and response bodies are JSON (`Content-Type: application/json`), except `POST /api/files` (multipart) and `GET /api/file` (the file's bytes).
- Addresses are written as in `interface.md` §2. A path is always from the principal root (`projects/jah/design/README.md`), never absolute, unless a route says otherwise.
- An error answers with a status and `{"error": "<what went wrong>"}`, plus the fields a route names:

| Status | When |
|--------|------|
| 400 | a missing or malformed field; an act that fails `validate_act` (`{"error", "issues": [...]}`) |
| 401 | no credential |
| 403 | the wrong credential for the route or the op; a changing browser request from another origin; a spent `/open` key; a file path outside the page's `files/` |
| 404 | an unknown id, address, session or request |
| 409 | a stale `base_hash` (`{"error", "hash"}`, with the file's current hash); a suggestion already accepted or rejected; a message to a host that cannot take one now |
| 501 | the route is not built yet |
| 502 | a chat host could not start or answer |

## World routes

### Reading

**`GET /api/tree`** → the navigator: the principal's world as declared, with today's Now on top.

```ts
type TreeNode = {
  address: string;          // instance id when it has one, else path from the principal root
  title: string;
  type: string;             // type id, e.g. "type.page"
  path: string;             // from the principal root
  children?: TreeNode[];    // declared structure below it; omitted for a leaf
}
// response
{ now: string; roots: TreeNode[] }   // now: today's Now page id by env.now(), e.g. "page.now-2026-12-22"; roots: personal, then each project
```

The tree is built from declared structure only (the id index and directory listings of declared fields), never by walking every file. Pages appear in their scope. `now` is given even when today's page does not exist yet; `PUT /api/page` with `base_hash: null` creates it.

**`GET /api/instance?address=`** → `InstanceView`, everything a renderer needs to draw one instance:

```ts
InstanceView = {address, id, type, path, fields, content?, interface: {id, renderer, options?, alternatives}, actions: {id, name, inputs?}[]}
```

| Field | Value |
|-------|-------|
| `address` | the address asked for |
| `id` | the instance id, or `null` when the target is a path |
| `type` | the type id |
| `path` | from the principal root |
| `fields` | the instance's fields: a page's frontmatter, otherwise its `instance.yaml` fields |
| `content` | the text the instance holds, when it has one: a page's whole file (frontmatter included), a document's text |
| `interface` | from `resolve_interface`: `id`, `renderer`, `options` when set, and `alternatives`, each `{id, renderer, options?}` |
| `items` | for a directory only: its items, each `{address, id?, title?, type?, path?, fields?}`, from declared structure (pages from their frontmatter) |
| `item_fields` | for a directory only: the content type's `type.yaml` `fields`, which the collection uses for columns |
| `actions` | from `actions_for`: each workflow as `{id, name, inputs?}`, `inputs` as the workflow declares them |

**`GET /api/page?id=`** → `{frontmatter, markdown, hash}`

- `frontmatter`: the page's frontmatter as an object.
- `markdown`: the whole file, frontmatter included, exactly as on disk.
- `hash`: the SHA-256 of the file's bytes, in hex. `PUT /api/page` needs it back.

**`GET /api/document?address=`** → `{address, path, markdown, hash}`: a document file (Jah's writing, a declared document field such as `context.ausna`) for the reader. `markdown` is the file's text; `hash` as for pages.

**`GET /api/file?page_id=&path=`** → the file's bytes, with its content type.

- `path` is the path as the page writes it (`files/2026-12/9f2c1a.png`), relative to the page.
- Only files under that page directory's `files/` are served. Anything else (`..`, an absolute path, a file beside the page) answers 403.

**`GET /api/search?q=`** → `[{id, title, type, path}]`, from `search_ids(q)`, at most 20. An optional `limit` changes the cap. The writer's `[[` and the reader's `jah:` links use it.

**Saving.** Only pages are saved (`PUT /api/page`). In v1 a renderer's change to anything else is not saved: documents open read-only in the reader.

**`GET /api/current`** → `current.yaml` as a JSON object (`interface.md` §5), plus `device`: the daemon machine's short name (not stored in `current.yaml`), so the browser can name its device.

**`GET /api/activity?since=`** → `[act, …]`: the acts after `since` (an act id, not included), oldest first, each as its record line. Without `since`, today's acts by `env.now()`. **`since` is a position, not a lookup:** it need not exist (`2026-12-21.999999` means "from 2026-12-22 on"), and an unknown `since` never answers 404.

### Writing

**`PUT /api/page`** `{id, markdown, base_hash}` → `{hash}` or 409. UI only.

- `markdown` is the whole file, frontmatter included (what `serializePage` returns). Its frontmatter `id` must equal `id`, or it answers 400.
- `base_hash` is the `hash` the client last read. If the file changed since, it answers 409 with the current `hash`, and nothing is written.
- `base_hash: null` creates a page whose id is not taken: `page.now-YYYY-MM-DD` at `personal/now/YYYY-MM-DD.md`, any other id at `personal/pages/<slug>.md`, with a `create` act. If the id is taken, it answers 409.
- The daemon writes the file and one act per changed block (`pages.diff_blocks`), `actor: principal`, `via: writer@<device>`. The watcher does not record the same write again.
- An optional `view` (`<device>.main`) names the pane and the device. Without it, the device is the daemon's machine name.

**`POST /api/files`** (multipart: `page_id` and `file`) → `{path}`. UI only.

- The file is stored in the page directory's `files/YYYY-MM/`, under a short random name with the upload's extension.
- `path` is relative to the page (`files/2026-12/9f2c1a.png`), ready for `![alt](path)` and `GET /api/file`.

**`POST /api/act`** `{fields}` → the act, as written (with `id` and `t`).

- `fields` is an act without `id`, `t` and `actor`. The daemon sets `actor` from the credential: `principal` for the UI, `jah` for an agent. A different `actor` in `fields` answers 400.
- Which ops each credential may send:
  - the looking ops, `pin` and `unpin`, from the UI;
  - `AGENT_OPS` from an agent;
  - `PRINCIPAL_OPS` from the UI only.
- Content and instance ops do not come through here: they come from `PUT /api/page` and the watcher. Session ops come from the session routes.
- `accept`: the daemon applies the suggestion's `act` (`pages.apply_act`) and writes the `accept` line. A `ref` that is not an open suggestion answers 409; an unknown one, 404.
- `answer`: answer a running session through its approval route, which both reaches the host and writes the act. Here, `answer` answers 400.
- An agent's `suggest` carries `at`, `act`, `why` and, when it has them, `evidence`.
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

**`POST /api/sessions`** `{host, project?, workflow_id?, target?, prompt}` → `{session_id, thread}`

| Field | Value |
|-------|-------|
| `host` | `codex` or `claude-code` |
| `project` | the project's instance id (`project.ausna`). Required when the target is outside any project (Now, a personal page), since `new-session` needs one; otherwise the target's project |
| `workflow_id` | the workflow a button stands for (`workflow.…`), recorded on the session |
| `target` | the address the session works on: the open instance, for a workflow button |
| `prompt` | the first message |

- The answer: `session_id` and `thread`, the host's thread or session id, which is also kept in the session's `host_thread`. **`session_id` is the session's path from the principal root** (`projects/jah/sessions/2026-12-23-004`), because session ids repeat across projects (`interface.md` §2). In routes it is URL-encoded (`/api/sessions/projects%2Fjah%2Fsessions%2F2026-12-23-004`).
- It writes a `start` act (`at` the session id, `target`).
- No `project` and a target outside any project: 400. An unknown project or workflow: 404. A host that cannot start: 502.

**`POST /api/sessions/{id}/messages`** `{text, attach?}` → 202 `{}`

- `attach` is a list of addresses. The daemon sends each one with its text, so the host sees what the principal selected.
- It writes a `message` act (`after` the text, `attach`).
- While a turn runs, the message steers it (`Runner.steer`). A host that cannot steer answers 409.
- For `host: claude-code` with a channel attached (`Bus.channels("claude-code")` is not empty), the message goes out as a `deliver` event to the newest channel instead of a new `claude -p` process.

**`POST /api/sessions/{id}/stop`** → 202 `{}`: stops the running turn and writes a `stop` act.

**`POST /api/sessions/{id}/approvals/{request_id}`** `{allow}` → 200 `{}`. UI only.

- `allow` is `true` or `false`. The answer goes back to the host, and an `answer` act is written (`ref` the request id, `after` `allow` or `deny`).
- An unknown request: 404. One already answered: 409.
- Only Codex sends permission requests in v1. Claude Code sessions run under the principal's own Claude Code permission settings; a refused tool shows as an `error` event, and the panel says to continue in Claude Code.

**`GET /api/sessions/{id}`** → the session's state:

```ts
{
  session_id: string;
  host: "codex" | "claude-code";
  thread: string;
  path: string;                 // the session folder, from the principal root
  target?: string;
  workflow_id?: string;
  status: "running" | "idle";   // running while a turn is in progress
  pending_approvals: {request_id: string; data: object}[];
  events: {kind, thread, data}[];   // this daemon run's events for the session, oldest first
}
```

After a restart `events` starts empty; the panel then draws from the session folder and the session's `message` acts.

## WebSocket `/ws`

Two roles:

- `/ws?role=ui`: the web app, with the UI cookie.
- `/ws?role=channel&host=claude-code`: the MCP server running as a Claude Code channel, with the agent credential. The daemon registers it with `Bus.attach_channel` and removes it with `Bus.detach_channel` when it closes.

Every frame is one JSON object. **Clients send nothing;** a frame from a client is ignored.

Server → client, on `role=ui`:

| Event | When |
|-------|------|
| `{"type": "act", "act"}` | an act was written, from anywhere |
| `{"type": "current", "current"}` | `current.yaml` changed; `current` is all of it |
| `{"type": "file", "path"}` | a watched file changed on disk; `path` from the principal root |
| `{"type": "session", "session_id", "event"}` | a chat runner event, as `{kind, thread, data}` |

To the newest channel of that host only (`Bus.channels(host)[-1]`), on `role=channel`:

| Event | When |
|-------|------|
| `{"type": "deliver", "host", "session_id", "text"}` | a message from the interface for the running Claude Code session |

Session event kinds and the keys their `data` always has (a host may add more):

| `kind` | `data` |
|--------|--------|
| `text` | `text`: a piece of the reply, to append |
| `tool` | `name`: the tool the agent is using |
| `approval_request` | `request_id`, `description`: what the agent asks to do |
| `turn_end` | nothing required |
| `error` | `message` |

## When the daemon is off

The hooks, the MCP server and the CLI write through the engines directly, and the day file's lock serializes them. When it runs, they go through this API, so the daemon stays the one writer. Each decides by calling `daemon_info()`.

## Inside the daemon

`system/interface/daemon/`:

```python
# daemon/app.py
create_app() -> aiohttp.web.Application   # the auth middleware, app["bus"], routes_world.setup(app), routes_sessions.setup(app)

# daemon/auth.py
middleware              # finds the credential on each request
Credentials             # kind = "ui" or "agent"
require(kind)           # a route answers 401 or 403 unless the request carries that kind

# daemon/bus.py
Bus.publish(event: dict) -> None
Bus.subscribe() -> AsyncIterator[dict]
Bus.attach_channel(host: str) -> str      # the channel id
Bus.detach_channel(channel_id: str) -> None
Bus.channels(host: str) -> list[str]      # newest last

# daemon/routes_world.py, daemon/routes_sessions.py
setup(app) -> None      # adds the routes above; each answers 501 until built

# daemon/serve.py
main()                  # run as python3 system/interface/daemon/serve.py
```

`system/interface/chat/`, the runners that hold a chat:

```python
# chat/runner.py
@dataclass Event(kind: Literal["text","tool","approval_request","turn_end","error"], thread: str, data: dict)
class Runner(Protocol):
    host: str
    async start(cwd: Path, prompt: str, resume: str | None = None) -> str   # the thread id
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
- `ClaudePrintRunner` runs `claude -p --resume <id>` per message, one writer per session; `steer` and `answer` raise `NotSupported`.

## The web side

The web app lives in `system/interface/web/`. Its renderers draw an `InstanceView` and reach the daemon only through a `RendererApi`.

- **Where renderers live:** `system/interface/web/src/renderers/<name>/`. The `renderer` field of an interface names one of them (`types/interface/type.yaml`).
- `src/renderers/types.ts`:
  - `InstanceView = {address, id, type, path, fields, content?, interface: {id, renderer, options?, alternatives}, actions: {id, name, inputs?}[]}`
  - `RendererApi = {search(q); upload(file, pageId) -> path; fileUrl(pageId, relPath) -> string; act(fields); sessions: {start(req), message(id, text, attach?), stop(id), answer(id, requestId, allow), subscribe(id, onEvent) -> unsubscribe}}`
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
| `sessions.subscribe(id, onEvent) -> unsubscribe` | `session` events on `/ws?role=ui` for that `session_id` |

A renderer's `onChange(content)` gives the page's whole markdown; the shell saves it with `PUT /api/page`.

## Related docs

- `system/agent/interface.md` — the protocol: store, addresses, acts, `current.yaml`, suggestions, interfaces
- `system/interface/README.md` — the layer map, the environment and the tests
- `system/agent/agency.md` — why only the principal answers approvals

## References

- https://learn.chatgpt.com/docs/app-server.md — Codex app-server
- https://code.claude.com/docs/en/headless.md — `claude -p --resume`
- https://code.claude.com/docs/en/channels-reference.md — Claude Code channels
