# Hooks

Chat host hooks that let Claude Code and Codex see what the principal does in Jah, and that mark an agent's file writes as Jah's. They call the engines (`system/engines/activity/`) and copy none of the protocol. Spec: `system/agent/interface.md` §4 and §6; the daemon routes they use: `system/interface/api.md`.

Nothing here is installed from this folder. The samples are installed into a host's config by hand: `system/interface/README.md`, Connect a chat host.

| File | Host event | What it does |
|------|------------|--------------|
| `prompt_context.py --host claude-code\|codex [--cap N]` | `SessionStart` (both hosts) | Makes sure the interface is on, starting it when it is off, and tells the chat where it is or why it is off. Waits at most 20 seconds. |
| the same | `UserPromptSubmit` (both hosts) | Checks the interface the same way (at most 6 seconds; says something only when it had to start it or it is off). Then prints the note of the acts after `seen[<host>]` as `hookSpecificOutput.additionalContext`, within the host's cap (Claude Code 10,000 characters; Codex about 2,500 tokens, counted as 10,000 characters), then moves `seen[<host>]`: through `POST /api/seen` when the daemon runs, otherwise directly. Prints nothing when nothing is new. |
| `post_tool_use.py --host claude-code\|codex` | `PostToolUse` | Sends `POST /api/attribute` for each file the call wrote (Claude Code `Write`, `Edit`, `MultiEdit`, `NotebookEdit`; Codex `apply_patch`), so the watcher records the change as `actor: jah`. Does nothing while the daemon is off. Adds `session` when `JAH_SESSION` names the Jah session. |
| `claude-settings.sample.json` | | The `hooks` block for the Jah root's `.claude/settings.json` |
| `codex-hooks.sample.json` | | The Jah root's `.codex/hooks.json` (Codex runs hooks with the session's folder as the working folder, so the paths are relative to the Jah root; use absolute paths if Codex may start elsewhere). Codex asks to trust each hook (`/hooks`) before it runs. |

A `SessionStart` hook and the first check are what keep the interface always on (`system/agent/interface.md`, Always on). Both hooks run with the interface environment's Python (`system/interface/.venv/bin/python`), because the engines need PyYAML. Both always exit 0, so a broken Jah never blocks a prompt (exit 2 would); problems go to stderr.

## Tests

`test_prompt_context.py`, `test_post_tool_use.py` and `test_samples.py`, on `make_root` copies, with the daemon off and with the fake daemon in `../mcp_server/fake_daemon.py` (built from `api.md`). `test_samples.py` runs each sample command through the shell as its host would.
