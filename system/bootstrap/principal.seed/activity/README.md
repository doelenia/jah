# Activity

Everything that happens in Jah's interfaces and files: what changed, who changed it, and from which surface.

- `YYYY-MM-DD.jsonl` — the record, one act per line, append-only, kept forever
- `current.yaml` — what is open, selected and pending right now; a cache rebuilt from the record

Both are written by the Jah daemon (`system/interface/daemon/`), which is being built. Until it runs, this folder holds only this README.

Spec: `system/agent/interface.md`.

Local only: never synced or published. Acts on sensitive instances (the profile, `personal/documents/`, any instance with `sensitivity` set) record the address and op, never content.
