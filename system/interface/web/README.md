# Jah web

The browser side of Jah's interface layer: the renderers that draw an instance, and (from lane J7) the shell around them. Local only: it is served by the daemon on `127.0.0.1`.

Being built (dev plan `sessions/2026-12-21-001/dev-plan.md`). Today: the writer, the page markdown, the renderer contract, stubs for the other renderers, and a dev page.

## Commands

Node 20.11 or newer. Built (`dist/`) and installed (`node_modules/`) files are never committed.

```bash
npm ci          # install from package-lock.json
npm test        # Vitest: markdown round trips, escaping, the writer in happy-dom
npm run build   # type-check, then build dist/
npm run dev     # Vite dev server; open /src/dev/writer.html
```

## Layout

| Path | What |
|------|------|
| `src/markdown/` | `parsePage(markdown) → {frontmatter, doc}` and `serializePage(frontmatter, doc) → string`: the page format of `types/page/README.md` ↔ the writer's ProseMirror JSON. Unedited blocks are written back byte for byte. `fixtures/` holds the round-trip pages |
| `src/renderers/types.ts` | `InstanceView`, `RendererApi`, `RendererProps`, `Renderer`: the contract between the shell and the renderers |
| `src/renderers/index.ts` | `renderers`: every renderer by the name an interface's `renderer` field gives |
| `src/renderers/fake-api.ts` | `createFakeApi()`: an in-memory `RendererApi` for dev pages and tests |
| `src/renderers/writer/` | The writer (Tiptap 3): blocks, the callout, checklists mixed with outlines, Tab and Shift-Tab, the drag handle, `[[` links, pasted images |
| `src/renderers/{reader,collection,fields,session}/` | Stubs ("not built yet") until lane J8 |
| `src/dev/` | Dev pages on the fake API |
| `src/styles/base.css` | The look: serif for writing, mono 11px for chrome, `#f8f7f5` |

## The writer and the shell

- `view.content` is the page's whole file; `onChange(markdown)` gives the whole file back, only when it changed.
- ⌘-click (Ctrl-click) on a `jah:` link dispatches a bubbling `jah:open` event (`{href, id, block}`) from the writer's root; the shell decides where to open it.
