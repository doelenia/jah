#!/usr/bin/env python3
"""The contract every chat host's runner keeps (Codex app-server, Claude Code headless).

Contract only: the runners are lane J9's (`chat/codex.py`, `chat/claude.py`);
the daemon's session side (lane J11) drives them through this interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Literal, Protocol, runtime_checkable

EventKind = Literal["text", "tool", "approval_request", "turn_end", "error"]
EVENT_KINDS: frozenset[str] = frozenset({"text", "tool", "approval_request", "turn_end", "error"})


class NotSupported(Exception):
    """The host cannot do this (e.g. `steer` on Claude Code headless)."""


@dataclass
class Event:
    kind: EventKind
    thread: str
    data: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in EVENT_KINDS:
            raise ValueError(f"unknown event kind: {self.kind!r} (one of {sorted(EVENT_KINDS)})")


@runtime_checkable
class Runner(Protocol):
    host: str

    async def start(self, cwd: Path, prompt: str, resume: str | None = None, *, session: str | None = None,
                    folder: Path | None = None) -> str:
        """Start (or resume) a thread in `cwd` with a first prompt; returns the host's thread id.

        `session` is the Jah session id. A host that runs each chat in a process of its own gets it as
        `JAH_SESSION`, so what the agent does there is recorded as done in that session. `folder` is that
        session's folder: Claude Code writes there without asking (`approval.py`).
        """
        ...

    async def send(self, thread: str, text: str) -> None:
        """Send a message as the next turn of a thread."""
        ...

    async def steer(self, thread: str, text: str) -> None:
        """Add to the turn that is running. May raise NotSupported."""
        ...

    async def stop(self, thread: str) -> None:
        """Stop the running turn."""
        ...

    async def answer(self, thread: str, request_id: str, allow: bool) -> None:
        """Answer an approval request. KeyError when it is no longer waiting. May raise NotSupported."""
        ...

    def events(self) -> AsyncIterator[Event]:
        """Every event from every thread this runner drives."""
        ...
