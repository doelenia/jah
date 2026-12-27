# Page Type

The principal's own writing, big or small, in blocks: a way to record their voice.

System protocol: `system/agent/type_system.md` § Pages; how changes to a page are recorded and suggested: `system/agent/interface.md`.

## Page and document

| | page | document |
|---|---|---|
| Whose words | the principal's | Jah's |
| Interface | writer (reader beside it) | reader |
| When Jah changes it | a suggestion, unless asked in words | directly (L3), attributed |
| On disk | one markdown file with frontmatter | a file declared by its parent |

`page` extends `base`, not `document`, so the line between the principal's words and Jah's is in the type system. A page can be the outline that Jah's writing is produced from.

## Where pages live

Every page lives in `items/pages/`, the home of `page`, and says where it belongs with `in`:

| Page | File | `in` |
|------|------|------|
| **Now**: one page per day. The principal's inbox, the way a session is Jah's. No title to choose, no filing | `items/pages/now-<YYYY-MM-DD>.md` | usually none |
| A page not yet placed | `items/pages/<slug>.md` | none (personal) |
| A page that belongs to a project | `items/pages/<slug>.md` | `[project.<name>]`, or a map naming blocks |

The file name is the page's id without `page.`. A designed part may also declare a page as one of its own fields; that page lives inside the part. There is no separate page tree and there are no subpages: `in`, links and the explorer organize pages. Pages are created through the daemon (`POST /api/pages`) or the engines, which pick the path; no client builds one.

## File format

```markdown
---
id: page.issue-0-thoughts
type: page
title: Issue 0 — thoughts
created: 2026-12-21T10:02-03:00
in:
  project.demo: all
---

# Who the call is for

> [!callout] 💡
> The call is for people who already act on a conviction.
> - [ ] ask about the date
> - [x] draft the thesis line

- Thesis
  - a trajectory, not a description ^k3f9
  - invites everyone's own story

See [the demo context](jah:context.demo) and [the earlier draft](https://example.com/draft).

![whiteboard after the call](files/2026-12/9f2c1a.png)
```

- **File name:** the id without `page.`: the kebab-case slug of the title at birth (`issue-0-thoughts.md`), in the title's own script (`河流.md`); Now pages are `now-YYYY-MM-DD.md`. Renaming the title does not rename the file; the id is the identity.
- **id:** `page.<slug>`; Now pages `page.now-YYYY-MM-DD` (a page is Now exactly when its id starts with `page.now-`). Unique across the principal. It never changes, so placing a page keeps every link.
- **in:** a list of context ids (`[project.demo]`), or a map: `context id → all`, or `context id → [block ids]`. No `in` means personal.

## Formats

| Format | In the file |
|--------|-------------|
| Callout that holds blocks | `> [!callout] 💡`, then each inner line prefixed with `> ` |
| Title and headings | `title` in frontmatter; `#`, `##`, `###` in the body |
| Outlines (nested lists) | Nested `-` and `1.`, any depth |
| Checklists | `- [ ]` and `- [x]`, nestable, mixed with lists |
| Links | `[text](https://…)`; to Jah: `[text](jah:<id>)`, a block: `jah:<id>#^<block>` |
| Images | `![alt](files/YYYY-MM/<name>.<ext>)`, stored in `items/pages/files/` |
| Paragraphs, bold, italic | standard markdown |

Not in v1: tables, toggles, columns, databases inside pages, embeds, colors beyond the callout tint. `jah:` links do not resolve on GitHub or in Obsidian; the writer resolves them.

## Block ids

A block gets an id (`^k3f9`, four lowercase letters or digits, at the end of the block's line) only when something points at it: a link, an `in`, a suggestion.

## Placement is promotion

- A block in Now: Jah suggests where it belongs. Accepting adds the block id under that context in the page's `in`. The block stays in Now.
- A block that grew: *turn into page* (in the menu of its handle) extracts it into a page where it belongs, with what is nested under it or, for a heading, its section; a link stays in its place.
- A page with no `in`: Jah suggests a project for it. Accepting sets `in`; the file and the id stay. The principal does the same by dragging the page onto a project.

## Agent protocol

1. Read this README and `type.yaml`.
2. The page is the principal's voice. Change their words only when they ask for that change in words; otherwise propose it as a suggestion on the block (`jah_act`, `op: suggest`), which the writer shows them to accept.
3. Create pages only where the principal is working or asks: Now for small things; otherwise a page in `items/pages/` with `in` naming the current project (none when the principal is working in personal). Creating or re-placing a page rebuilds the `items.yaml` of each context involved.
4. Write frontmatter fields exactly as above; keep the body in the formats listed.
5. Link by id. Put images in `items/pages/files/YYYY-MM/`.
6. Log page changes in the session `trace.md`.

## Do not

- Rewrite, reorder or "clean up" the principal's words unasked.
- Create subpage folders or an `instance.yaml` per page.
- Link to Jah instances by relative path.
- Store images at the directory root.
