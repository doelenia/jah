# Knowledge Type

One curated knowledge entry: an audited claim, principle or finding the principal wants Jah to reuse. Full protocol: `system/agent/knowledge_base.md`.

**Agents:** read that protocol and `setup/types/knowledge/type.yaml` before creating, auditing or changing an entry.

## Where entries live

```
users/<id>/items/knowledge/
  instance.yaml       # type: directory, content_type: knowledge
  index.yaml          # catalog: every entry by id, with its path
  topics.yaml         # the topic tree entries are placed on
  entries/<domain>/<slug>.yaml
```

`items/knowledge/` is the home of `knowledge`. Entries are records with ids; they link to what they are about with `applies_to` and to what they rest on with `grounded_in`.

## Fields

`topic`, `status`, `maturity`, `audit`, `provenance`, `summary`, `grounded_in`, `applies_to`, `related_topics`, `related_entries`, `created`, `updated`, as declared in `type.yaml`. Paths inside an entry (`canonical_path`, `grounded_in`) are written from the principal root; an old path is found through `setup/moved.yaml`.

## Knowledge and activity

Activity (`act`) is what happened: raw, append-only, never edited. Knowledge is what you believe: curated, audited, edited. An entry may cite acts in `grounded_in`.

## Do not

- Store an entry outside `items/knowledge/entries/`, or leave it out of `index.yaml`.
- Copy source files into an entry: cite the source by id.
