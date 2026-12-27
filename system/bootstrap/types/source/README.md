# Source Type

A **single** reusable reference — one catalog entry in `index.md`, or one binary under `files/`.

Sources live in **`items/sources/`**, the home of `source`: a **`type.directory` container** with `content_type: source`. Read `items/sources/instance.yaml` before storing anything.

**Agents:** read `items/sources/instance.yaml`, then this file. Schema: `setup/types/source/type.yaml`. Examples: `setup/types/source/examples.md`. The placement rule: `system/agent/storage_rules.md`.

## Where files live

```
users/<principal>/items/sources/
  instance.yaml       # type: directory, content_type: source — read before writing
  index.md            # catalog — one entry per source item, one section per context
  files/              # binary assets only
    <context-slug>/   # personal, or the project's folder name
      <group>/        # e.g. 2025/, identity/
        <name>.<ext>  # kebab-case descriptive filename
```

- **Which context a source belongs to:** the section of `index.md` it is listed in (personal first, then projects by slug), and the `files/<context-slug>/` folder its file sits in.
- External-only references (no local file) are cataloged in `index.md` with a URL instead of a `files/` path.
- **Declared collections:** a designed part may declare its own collection of sources (a course's `readings/`, with its own `instance.yaml` and `index.md`). Those stay inside the part. "All my sources" means the home plus every such collection.
- **Sensitive groups:** a `files/<context-slug>/` group may carry an `instance.yaml` with `sensitivity: high`; everything under it is then sensitive.

## When to use

| Situation | Location |
|-----------|----------|
| Reusable PDF, image, video, or audio for a project | `items/sources/files/<project>/<group>/` + entry in the project's section of `index.md` |
| Reusable personal file used across projects | `items/sources/files/personal/<group>/` + entry in the personal section |
| Reading that is part of a designed part (a course) | the part's own declared collection |
| External link (no local copy) | Entry in `index.md` with `path_or_url` as full URL |
| Session-only draft | Session folder; promote to `items/sources/` after user approval |

## Agent directory steps

1. **Read** `items/sources/instance.yaml` (type.directory) and this README.
2. **Classify** — reusable across sessions? Which context: a project, or personal? Part of a designed part?
3. **Ask** if approval is needed (default session is L2; writing to `items/sources/` is L3–L4).
4. **Save the file** under `items/sources/files/<context-slug>/<group>/<descriptive-name>.<ext>`.
5. **Catalog** — add a **source** entry in that context's section of `items/sources/index.md` (never store a reusable binary without one).
6. **Cite** the path in session `output.md`, `trace.md`, or `patch.md` when the file informed work.

## Catalog entry format

Each entry in `index.md` is one **source** item:

```markdown
### <Human-readable name>

- **id:** source.<slug>
- **media_type:** pdf | image | video | audio | markdown | other
- **source_type:** internal_file | external_url
- **path_or_url:** `files/2025/w2-minerva.pdf` or `https://...`
- **summary:** One-line description
- **sensitivity:** low | medium | high
- **tags:** optional, comma-separated
- **added:** YYYY-MM-DD
```

For `internal_file`, `path_or_url` is relative to the folder that holds the catalog (`items/sources/` for the home).

## Media types

| media_type | Typical extensions |
|------------|-------------------|
| pdf | `.pdf` |
| image | `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.heic` |
| video | `.mp4`, `.mov`, `.webm` |
| audio | `.mp3`, `.m4a`, `.wav` |
| markdown | `.md` |
| other | anything else — note format in summary |

## Scaffolding a new sources folder

The home, `items/sources/`, exists from the start. Scaffold a new collection only inside a designed part that owns its sources (never in a context):

1. Create the folder inside the part (e.g. `readings/`)
2. Copy `setup/types/directory/scaffold/source-container.yaml` → `<folder>/instance.yaml` and set `id`, `name`
3. Copy `setup/types/source/index.template.md` → `<folder>/index.md` and remove example entries
4. Create `<folder>/files/` (add `<group>/` subfolders as files arrive)
5. Register in the part's `instance.yaml` with `type: directory`, `content_type: source`

## Do not

- Set `type: source` on a sources folder's `instance.yaml` — the folder is `type: directory`
- Store binaries at the folder root — use `files/<context-slug>/<group>/`
- Add a `sources/` folder to a context
- Add catalog entries without a real file or URL
- Auto-write to `items/sources/` without user approval in a default session
