#!/usr/bin/env python3
"""The write hook (`PostToolUse`): tell the daemon that a file the agent just wrote is Jah's.

    system/interface/.venv/bin/python system/interface/hooks/post_tool_use.py --host claude-code
    system/interface/.venv/bin/python system/interface/hooks/post_tool_use.py --host codex

The host runs this after a tool call, with the hook's JSON on stdin. For a
file the call wrote, it sends `POST /api/attribute {path, via, session?}`, so
the daemon's watcher records the change as `actor: jah`, `via: <host>`
instead of `external` (api.md). It reads:

- Claude Code: `Write`, `Edit`, `MultiEdit` (`tool_input.file_path`) and
  `NotebookEdit` (`tool_input.notebook_path`); a failed call, whose
  `tool_response` is an error string, is skipped;
- Codex: `apply_patch`, whose patch text is `tool_input.command`; the files
  are its `*** Add File:`, `*** Update File:`, `*** Delete File:` and
  `*** Move to:` lines, relative to the session's `cwd`.

`session` is the Jah session id when the environment names one
(`JAH_SESSION`, set by whatever started the agent for a Jah session);
otherwise it is left out.

With the daemon off it does nothing: the watcher runs only inside the
daemon, so there is nothing to attribute (interface.md §4). Paths outside
the principal root are skipped. Like the prompt hook, it exits 0 whatever
happens, writing any failure to stderr. Spec: system/agent/interface.md §4.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import IO, Any

if __package__ in (None, ""):  # run as a script: reach the engines, not this folder's names
    _here = str(Path(__file__).resolve().parent)
    if sys.path and sys.path[0] == _here:
        sys.path.pop(0)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engines"))

HOSTS = ("claude-code", "codex")
PATH_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
PATCH_TOOLS = frozenset({"apply_patch"})
PATCH_FILE_RE = re.compile(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+?)\s*$", re.MULTILINE)
SESSION_ENV = "JAH_SESSION"
ATTRIBUTE_TIMEOUT = 2.0  # seconds per POST /api/attribute; the host waits on this hook


class UsageError(ValueError):
    """A bad command line; reported on stderr, never as a blocking exit code."""


def written_paths(hook_input: dict[str, Any]) -> list[Path]:
    """The absolute paths a tool call wrote, as its hook input names them (none for other tools).

    Relative paths are read from the hook's `cwd` (the session's working
    folder). Order is kept, repeats dropped.
    """
    tool = hook_input.get("tool_name")
    tool_input = hook_input.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    raw: list[str] = []
    if tool in PATH_TOOLS:
        if isinstance(hook_input.get("tool_response"), str):
            return []  # a failed call: Claude Code gives the error as a string
        value = tool_input.get(PATH_TOOLS[tool]) or tool_input.get("file_path")
        if isinstance(value, str) and value:
            raw.append(value)
    elif tool in PATCH_TOOLS:
        for text in _patch_texts(tool_input):
            raw.extend(match.group(1) for match in PATCH_FILE_RE.finditer(text))
    cwd = hook_input.get("cwd")
    base = Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()
    out: list[Path] = []
    for value in raw:
        path = Path(value).expanduser()
        path = path if path.is_absolute() else base / path
        path = Path(os.path.normpath(path))
        if path not in out:
            out.append(path)
    return out


def inside_principal(path: Path) -> bool:
    """True when the path is under the principal root (the daemon answers 400 for anything else)."""
    import env

    root = env.principal_root().resolve()
    try:
        _resolved(path).relative_to(root)
    except ValueError:
        return False
    return True


def attribute(paths: list[Path], host: str, session: str | None = None) -> list[str]:
    """Send `POST /api/attribute` for each path inside the principal root; return the paths sent.

    Does nothing when the daemon is off (`daemon_info()` is None) or its
    `daemon.json` is stale. Raises `activity.store.DaemonError` when the
    daemon answers an error.
    """
    from activity.store import DaemonError, daemon_info, daemon_request

    info = daemon_info()
    if not info:
        return []
    sent: list[str] = []
    for path in paths:
        if not inside_principal(path):
            continue
        path = _resolved(path)  # the form env.repo_root() takes (macOS: /private/var, not /var)
        body: dict[str, Any] = {"path": str(path), "via": host}
        if session:
            body["session"] = session
        try:
            daemon_request("POST", "/api/attribute", body, info=info, timeout=ATTRIBUTE_TIMEOUT)
        except DaemonError as exc:
            if exc.refused:
                return sent  # daemon.json outlived its daemon: the daemon is off
            raise
        sent.append(str(path))
    return sent


def main(argv: list[str] | None = None, stdin: IO[str] | None = None) -> int:
    """Run the hook. Always returns 0."""
    stdin = stdin if stdin is not None else sys.stdin
    try:
        host = _parse(list(sys.argv[1:] if argv is None else argv))
    except UsageError as exc:
        _warn(f"{exc}. Usage: post_tool_use.py --host {{{'|'.join(HOSTS)}}}")
        return 0
    hook_input = _read_input(stdin)
    try:
        paths = written_paths(hook_input)
        if paths:
            attribute(paths, host, os.environ.get(SESSION_ENV) or None)
    except Exception as exc:  # noqa: BLE001 - attribution is best effort; the change is then `external`
        _warn(f"not attributed: {type(exc).__name__}: {exc}")
    return 0


# --- inside -------------------------------------------------------------------


def _patch_texts(tool_input: dict[str, Any]) -> list[str]:
    texts: list[str] = []
    for key in ("command", "patch", "input"):
        value = tool_input.get(key)
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, list):
            texts.extend(item for item in value if isinstance(item, str))
    return texts


def _resolved(path: Path) -> Path:
    """The path resolved, even when it no longer exists (a deleted file): resolve the nearest parent."""
    try:
        return path.resolve()
    except OSError:
        return path


def _parse(argv: list[str]) -> str:
    host: str | None = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--host":
            if i + 1 >= len(argv):
                raise UsageError("--host needs a value")
            host = argv[i + 1]
            i += 2
        elif arg.startswith("--host="):
            host = arg.split("=", 1)[1]
            i += 1
        else:
            raise UsageError(f"unknown argument {arg!r}")
    if host is None:
        raise UsageError("--host is required")
    if host not in HOSTS:
        raise UsageError(f"unknown host {host!r}")
    return host


def _read_input(stdin: IO[str]) -> dict[str, Any]:
    try:
        raw = stdin.read() if stdin is not None and not stdin.isatty() else ""
    except (OSError, ValueError):
        return {}
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _warn(message: str) -> None:
    try:
        print(f"jah write hook: {message}", file=sys.stderr)
    except (OSError, ValueError):
        pass


if __name__ == "__main__":
    raise SystemExit(main())
