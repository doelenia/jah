#!/usr/bin/env python3
"""The prompt hook (Claude Code and Codex): make sure the interface is on, then tell the host what the principal did.

    system/interface/.venv/bin/python system/interface/hooks/prompt_context.py --host claude-code
    system/interface/.venv/bin/python system/interface/hooks/prompt_context.py --host codex [--cap N]

When a chat opens (`SessionStart`) and at each prompt (`UserPromptSubmit`)
the host runs this with the hook's JSON on stdin. The interface comes first
(`interfaces.running.ensure`): when it is off, this starts it. An opening
chat is always told where the interface is, or why it is off; a prompt only
when it had to be started or is off.

At a prompt it then renders the note of the acts after `seen[<host>]` (`activity.note.render_note`,
within the host's cap: Claude Code 10,000 characters, Codex about 2,500
tokens), prints both as

    {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "<note>"}}

and then moves `seen[<host>]` to the last act the note covers: through
`POST /api/seen` when `daemon_info()` finds the daemon's `daemon.json` in
`env.machine_dir()`, otherwise directly (`activity.current.advance_seen`).
When there is nothing to say it prints nothing.

Both hosts take the same JSON shape (Claude Code: hooks.md; Codex: its
hooks.md). The hook never blocks a prompt: a usage error or a failure is
written to stderr, and it exits 0 whatever happens (exit 2 would block the
prompt in both hosts). Spec: system/agent/interface.md §6.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import IO, Any

if __package__ in (None, ""):  # run as a script: reach the engines, not this folder's names
    _here = str(Path(__file__).resolve().parent)
    if sys.path and sys.path[0] == _here:
        sys.path.pop(0)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engines"))

EVENTS = ("UserPromptSubmit", "SessionStart")
DEFAULT_EVENT = "UserPromptSubmit"
SEEN_TIMEOUT = 3.0  # seconds for POST /api/seen; the host waits on this hook
START_WAIT = {"SessionStart": 20.0, "UserPromptSubmit": 6.0}  # seconds for the interface to come up (it goes on after that)


class UsageError(ValueError):
    """A bad command line; reported on stderr, never as a blocking exit code."""


def hosts() -> tuple[str, ...]:
    """The hosts with a cap (`activity.note.HOST_CAPS`): `claude-code`, `codex`."""
    from activity.note import HOST_CAPS

    return tuple(HOST_CAPS)


def note_for(host: str, cap: int | None = None, beside: str = "") -> tuple[str, str | None]:
    """The note for `host` within `cap` (the host's own cap by default), and the last act id it covers.

    `beside` is what goes out with it, and counts toward the cap.
    """
    from activity.note import HOST_CAPS, render_note

    limit = cap if cap is not None else HOST_CAPS[host]
    return render_note(host, max(limit - len(beside) - 2, 1) if beside else limit)


def interface_line(event: str) -> str:
    """The first check: the interface is on, started now if it was off. What to tell the host about it, or nothing."""
    from interfaces.running import ensure, switched_off

    if switched_off():
        return ""
    found = ensure(wait=START_WAIT[event])
    return found.line() if event == "SessionStart" or found.started or not found.on else ""


def build_output(note: str, event: str = DEFAULT_EVENT) -> dict:
    """The hook's stdout for a note: `hookSpecificOutput.additionalContext`, as both hosts read it."""
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": note}}


def advance(host: str, act_id: str) -> str:
    """Move `seen[host]` to `act_id`: `"daemon"` through `POST /api/seen`, or `"direct"` through the engines.

    A `daemon.json` whose daemon no longer listens (a refused connection)
    counts as the daemon being off. Any other daemon error is raised
    (`activity.store.DaemonError`), and nothing is written beside it.
    """
    from activity.current import advance_seen
    from activity.store import DaemonError, daemon_info, daemon_request

    info = daemon_info()
    if info:
        try:
            daemon_request("POST", "/api/seen", {"host": host, "act_id": act_id}, info=info, timeout=SEEN_TIMEOUT)
            return "daemon"
        except DaemonError as exc:
            if not exc.refused:
                raise
    advance_seen(host, act_id)
    return "direct"


def main(argv: list[str] | None = None, stdin: IO[str] | None = None, stdout: IO[str] | None = None) -> int:
    """Run the hook. Always returns 0: a prompt is never blocked by Jah."""
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    try:
        host, cap = _parse(list(sys.argv[1:] if argv is None else argv))
    except UsageError as exc:
        _warn(f"{exc}. Usage: prompt_context.py --host {{{'|'.join(_known_hosts())}}} [--cap N]")
        return 0
    event = _event(_read_input(stdin))
    line, note, last = "", "", None
    try:
        line = interface_line(event)
        if event == "UserPromptSubmit":
            note, last = note_for(host, cap, beside=line)
    except Exception as exc:  # noqa: BLE001 - no Jah here, or a broken store: say so, never block
        _warn(f"no note: {type(exc).__name__}: {exc}")
    said = "\n\n".join(part for part in (line, note if last else "") if part)
    if not said:
        return 0
    stdout.write(json.dumps(build_output(said, event), ensure_ascii=False))
    stdout.write("\n")
    stdout.flush()
    if not last:
        return 0
    try:
        advance(host, last)
    except Exception as exc:  # noqa: BLE001 - the note is out; the mark stays, so the next prompt repeats it
        _warn(f"seen[{host}] not moved: {type(exc).__name__}: {exc}")
    return 0


# --- inside -------------------------------------------------------------------


def _known_hosts() -> tuple[str, ...]:
    try:
        return hosts()
    except Exception:  # noqa: BLE001 - only for the usage line
        return ("claude-code", "codex")


def _parse(argv: list[str]) -> tuple[str, int | None]:
    host: str | None = None
    cap: int | None = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--host", "--cap"):
            if i + 1 >= len(argv):
                raise UsageError(f"{arg} needs a value")
            value = argv[i + 1]
            i += 2
        elif arg.startswith("--host=") or arg.startswith("--cap="):
            arg, value = arg.split("=", 1)
            i += 1
        else:
            raise UsageError(f"unknown argument {arg!r}")
        if arg == "--host":
            host = value
        else:
            try:
                cap = int(value)
            except ValueError:
                raise UsageError(f"--cap must be a number of characters, not {value!r}") from None
            if cap <= 0:
                raise UsageError("--cap must be positive")
    if host is None:
        raise UsageError("--host is required")
    if host not in _known_hosts():
        raise UsageError(f"unknown host {host!r}")
    return host, cap


def _read_input(stdin: IO[str]) -> dict[str, Any]:
    try:
        raw = stdin.read() if stdin is not None and not stdin.isatty() else ""
    except (OSError, ValueError):
        return {}
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _event(hook_input: dict[str, Any]) -> str:
    name = hook_input.get("hook_event_name")
    return name if name in EVENTS else DEFAULT_EVENT


def _warn(message: str) -> None:
    try:
        print(f"jah prompt hook: {message}", file=sys.stderr)
    except (OSError, ValueError):
        pass


if __name__ == "__main__":
    raise SystemExit(main())
