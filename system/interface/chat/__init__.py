"""Chat hosts the daemon can drive, by host name. Runners are imported only when asked for."""

from __future__ import annotations

import importlib
from typing import Any

from chat.runner import Event, NotSupported, Runner

RUNNERS: dict[str, str] = {
    "codex": "chat.codex:CodexAppServerRunner",
    "claude-code": "chat.claude:ClaudePrintRunner",
}

__all__ = ["RUNNERS", "get_runner", "Event", "NotSupported", "Runner"]


def get_runner(host: str, **kwargs: Any) -> Runner:
    """A new runner for a chat host (`codex`, `claude-code`); keyword arguments go to its constructor."""
    spec = RUNNERS.get(host)
    if spec is None:
        raise ValueError(f"unknown chat host: {host!r} (known: {', '.join(sorted(RUNNERS))})")
    module_name, _, attr = spec.partition(":")
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            raise NotImplementedError(f"chat runner for {host}: not built yet ({spec})") from exc
        raise
    return getattr(module, attr)(**kwargs)
