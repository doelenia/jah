# Page Type

The principal's own writing, big or small, in blocks: a way to record their voice. This is the Notion replacement's unit.

## Page, document, writings

| | page | document | writings |
|---|---|---|---|
| Whose words | the principal's | Jah's | Jah's, from an outline |
| Interface | writer (reader beside it) | reader | reader |
| When Jah changes it | a suggestion, unless asked in words | directly (L3), attributed | directly, by its workflow |
| On disk | one markdown file with frontmatter | a file declared by its parent | a folder with `content.md` |

`page` extends `base`, not `document`, so the line between the principal's words and Jah's is in the type system. A page can be the outline a `writings` instance is produced from.

## Where pages live

| Directory | Holds |
|-----------|-------|
| `personal/now/` | **Now**: one page per day, `YYYY-MM-DD.md`. The principal's inbox, the way a session is Jah's. No title to choose, no filing |
| `personal/pages/` | Pages not yet placed |
| `projects/<name>/pages/` | Pages that belong to a project. The project grows this field the first time it needs one |

Each is a `type.directory` with `content_type: page`. There is no separate page tree and there are no subpages: directories and links organize pages.

## File format

```markdown
---
id: page.issue-0-thoughts
type: page
title: Issue 0 — thoughts
created: 2026-12-21T10:02-03:00
about:
  project.ausna: all
---

# Who the call is for

> [!callout] 💡
> The call is for people who already act on a conviction.
> - [ ] ask about the date
> - [x] draft the thesis line

- Thesis
  - a trajectory, not a description ^k3f9
  - invites everyone's own story

See [Ausna context](jah:context.ausna) and [the earlier draft](https://example.com/draft).

![whiteboard after the call](files/2026-12/9f2c1a.png)
```

- **File name:** kebab-case slug of the title at birth (`issue-0-thoughts.md`); Now pages are `YYYY-MM-DD.md`. Renaming the title does not rename the file; the id is the identity.
- **id:** `page.<slug>`; Now pages `page.now-YYYY-MM-DD`. Unique across the principal. It never changes, so moving a page keeps every link.
- **about:** `instance id → all`, or `instance id → [block ids]`.

## Formats

| Format | In the file |
|--------|-------------|
| Callout that holds blocks | `> [!callout] 💡`, then each inner line prefixed with `> ` |
| Title and headings | `title` in frontmatter; `#`, `##`, `###` in the body |
| Outlines (nested lists) | Nested `-` and `1.`, any depth |
| Checklists | `- [ ]` and `- [x]`, nestable, mixed with lists |
| Links | `[text](https://…)`; to Jah: `[text](jah:<id>)`, a block: `jah:<id>#^<block>` |
| Images | `![alt](files/YYYY-MM/<name>.<ext>)`, stored in the page directory's `files/` |
| Paragraphs, bold, italic | standard markdown |

Not in v1: tables, toggles, columns, databases inside pages, embeds, colors beyond the callout tint. `jah:` links do not resolve on GitHub or in Obsidian; the writer resolves them.

## Block ids

A block gets an id (`^k3f9`, four lowercase letters or digits, at the end of the block's line) only when something points at it: a link, an `about`, a suggestion.

## Placement is promotion

- A block in Now: Jah suggests where it belongs. Accepting adds the block id under that instance in `about`. The block stays in Now.
- A block that grew: *turn into page* extracts it into a page where it belongs; Now keeps a link in its place.
- A page in `personal/pages/`: Jah suggests moving it into a project. The id stays.

## Agent protocol

1. Read this README and `type.yaml`.
2. The page is the principal's voice. Change their words only when they ask for that change in words; otherwise propose it as a suggestion (in chat or the session until the writer exists).
3. Create pages only where the principal is working or asks: Now for small things, the current project's `pages/` (grow the field if missing), else `personal/pages/`.
4. Write frontmatter fields exactly as above; keep the body in the formats listed.
5. Link by id. Put images in `files/YYYY-MM/`.
6. Log page changes in the session `trace.md`.

## Do not

- Rewrite, reorder or "clean up" the principal's words unasked.
- Create subpage folders or an `instance.yaml` per page.
- Link to Jah instances by relative path.
- Store images at the directory root.
