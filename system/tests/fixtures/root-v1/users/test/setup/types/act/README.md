# Act Type

One act: something that happened in Jah's interfaces or files (what changed, who changed it, from which surface). Spec: `system/agent/interface.md` § Activity.

**Agents:** read the spec before reading or reasoning over activity. Agents do not write acts by hand; the Jah daemon and the engines do.

## Where acts live

```
users/<id>/items/activity/
  instance.yaml       # type: directory, content_type: act
  <YYYY-MM-DD>.jsonl  # one act per line, append-only, kept forever
  current.yaml        # what is open, selected and pending now; a cache rebuilt from the record
```

`items/activity/` is the home of `act`. An act is a line, not a file: the folder declares that layout, as `rules/` declares one YAML file per rule.

## Privacy

Local only: never synced or published. An act on a sensitive file (the profile, `personal/documents/`, every session's `compiled_context.md`, anything under an `instance.yaml` with `sensitivity` set) records the address and the op, never content.

Per-machine state, such as the daemon's `daemon.json`, is not activity and lives outside the repo, in the machine folder (`~/.jah/<principal>-<hash>/`).

## Do not

- Edit or delete a line of a `.jsonl` file.
- Write content of a sensitive file into an act.
