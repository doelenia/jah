# Jah web

The browser side of Jah's interface layer: the shell (the screen of `interface-v3.md` §7) and the renderers that draw an instance inside it. Local only: it is served by the daemon on `127.0.0.1`.

Being built (dev plan `sessions/2026-12-21-001/dev-plan.md`). Today: the shell, the client for the daemon API, a mock daemon, the writer, the page markdown, the renderer contract, the reader, collection, fields and session renderers, and dev pages.

## Commands

Node 20.11 or newer. Built (`dist/`) and installed (`node_modules/`) files are never committed.

```bash
npm ci          # install from package-lock.json
npm test        # Vitest: markdown, the writer, the client against the mock, the shell in happy-dom
npm run build   # type-check, then build dist/
npm run dev     # Vite dev server: / is the shell on the mock daemon; /src/dev/writer.html, /src/dev/renderers.html
```

On `npm run dev`, `/` runs the shell on the mock daemon with the shared fixture in the new layout (`system/tests/fixtures/root-v1/users/test/`), at the fixture's clock (2026-12-22 18:00 -03:00). `?api=http` uses a real daemon instead; `?now=2026-12-23T09:00:00-03:00` moves the mock's clock to a day with no Now page yet; `?demo=0` drops the four extra suggestions on `page.issue-0-thoughts`. The strip at the foot of the navigator plays Jah's side (a suggestion, an open). The built app (`dist/`) always speaks to the daemon.

## Layout

| Path | What |
|------|------|
| `src/main.ts` | Starts the shell: on the daemon, or on the mock under `npm run dev` |
| `src/shell/` | The shell: `shell.ts` (`mountShell`), the navigator with Now on top, the main and side panes (`pane.ts`: header with the alternative interfaces and the workflow buttons, saving, following changes on disk), margin chips (`chips.ts`, at most three per view), the looking acts (`looking.ts`: `open`, `view` after 5 s, `select` after 3 s, `close`), page saving (`saver.ts`: one `PUT` per pause, conflicts), the session form (`session-start.ts`: sends `context`), ranges both ways (`ranges.ts`, `selection.ts`: code points, in a block or in the body) |
| `src/api/` | `createHttpApi()` (`http.ts`): every route of `system/interface/api.md` as a `ShellApi` (a `RendererApi` plus the shell's routes) with the UI cookie and `/ws?role=ui`; the shapes in `types.ts` |
| `src/mock/` | `createMockDaemon()`: every route and `/ws` event in memory, through its own `fetch` and `WebSocket`, on copies of the fixture's pages, record and `current.yaml` (`fixture/`) |
| `src/markdown/` | `parsePage(markdown) → {frontmatter, doc}` and `serializePage(frontmatter, doc) → string`: the page format of the page type's README (`system/bootstrap/types/page/README.md`) ↔ the writer's ProseMirror JSON. Unedited blocks are written back byte for byte. `fixtures/` holds the round-trip pages |
| `src/renderers/types.ts` | `InstanceView`, `RendererApi`, `RendererProps`, `Renderer`: the contract between the shell and the renderers |
| `src/renderers/index.ts` | `renderers`: every renderer by the name an interface's `renderer` field gives; `resolveRenderer(name)`, which opens a path or an unknown name in `fields` (Q13) |
| `src/renderers/fake-api.ts` | `createFakeApi()`: an in-memory `RendererApi` for dev pages and tests |
| `src/renderers/writer/` | The writer (Tiptap 3): blocks, the callout, checklists mixed with outlines, Tab and Shift-Tab, the drag handle, `[[` links, pasted images |
| `src/renderers/{reader,collection,fields,session}/` | The other four renderers (lane J8), each with its own `dev.html` and tests |
| `src/dev/` | Dev pages on the fake API (`writer.html`, `renderers.html`: every renderer slot), and the mock wiring for `npm run dev` (`mock-shell.ts`) |
| `src/util/` | Addresses, record times, and code points against UTF-16 offsets (`codepoints.ts`) |
| `src/styles/base.css` | The look: serif for writing, mono 11px for chrome, `#f8f7f5` |

## The renderers and the shell

- The shell builds no path. It creates a page, today's Now included, with `POST /api/pages` and opens it by the id it gets back; it takes an instance's context from its `in`, never from its path; it treats `session_id` as opaque (`system/interface/api.md`).
- The navigator draws `GET /api/tree`: Now on top, then each context with its designed parts and its linked items grouped by type (each node's `kind` and `in`).
- The shell mounts the renderer the view's interface names (`resolveRenderer`), passing the view with `interface` set to the one chosen in the header and the others as its `alternatives`.
- `view.content` is the page's whole file; `onChange(markdown)` gives the whole file back, only when it changed. The shell saves a page through `PUT /api/page` after 2 s without a change, or when the caret leaves the block, the page or the tab. A change from a renderer on anything but a page has no route yet and is not saved.
- ⌘-click (Ctrl-click) on a `jah:` link dispatches a bubbling `jah:open` event (`{href, id, block}`) from the writer's root. The shell opens it in the main pane (a session on the side) and scrolls to the block. A plain click on an `<a href="jah:…">` outside an editor (the reader) is followed the same way unless the renderer called `preventDefault`.
- The shell finds blocks by `data-block-id` (the writer) or `data-block` (the reader) for chip placement, selections and scrolling, so a renderer that draws blocks should keep one of them.
- Ranges in addresses count Unicode code points, as `pages.lib` does; the DOM counts UTF-16 units. A selection is written in code points; an address with a range (opened, followed, or a chip's `at`) is found in what is drawn, scrolled to and marked with the CSS Custom Highlight API (`::highlight(jah-target-main)`), which never touches the selection. A body range is joined to the drawn text by its words, the same occurrence on both sides.
- The session panel reads `GET /api/sessions/{id}` through `api.sessions.get` (optional in `RendererApi`, always given by `createHttpApi`) for its host, status, pending approvals and events. A directory's `InstanceView` carries `items` and `item_fields`, which the collection draws. The device acts name comes from `?device=`, then `localStorage['jah.device']`, then `device` in `GET /api/current`, then the guesses.
- Selections become `select` acts: `<id>#^<block>:<start>-<end>` in one block with an id (offsets in its text as drawn), otherwise `<id>:<start>-<end>` in the page body.
