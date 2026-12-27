"""Fake chat hosts for tests: runners wired to scripts that replay recorded exchanges.

    from chat.fakes import codex_runner, claude_runner, collect, read_log

    runner = codex_runner("codex_approval.json", tmp / "log.jsonl")
    thread = await runner.start(tmp, "Run the tests and fix the typo.")
    events = await collect(runner, until="approval_request")

`fake_codex.py` stands in for `codex app-server`, `fake_claude.py` for `claude`; the
recordings are in `recordings/`, and `README.md` says where each message shape comes from.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Callable

from chat.runner import Event

FAKES_DIR = Path(__file__).resolve().parent
RECORDINGS = FAKES_DIR / "recordings"
FAKE_CODEX = FAKES_DIR / "fake_codex.py"
FAKE_CLAUDE = FAKES_DIR / "fake_claude.py"

# The keys every event's data must have, by kind (api.md, session event kinds).
REQUIRED_KEYS: dict[str, tuple[str, ...]] = {
    "text": ("text",),
    "tool": ("name",),
    "approval_request": ("request_id", "description"),
    "turn_end": (),
    "error": ("message",),
}


def recording(name: str) -> Path:
    path = RECORDINGS / name
    if not path.is_file():
        raise FileNotFoundError(f"no recording {name} in {RECORDINGS}")
    return path


def codex_command(name: str, log: Path) -> list[str]:
    """A command line that replays the Codex recording `name`, logging what it receives."""
    return [sys.executable, str(FAKE_CODEX), str(recording(name)), "--log", str(log)]


def claude_command(name: str, log: Path) -> list[str]:
    """A command line that replays one run of the Claude recording `name` per call."""
    return [sys.executable, str(FAKE_CLAUDE), "--script", str(recording(name)), "--log", str(log)]


def codex_runner(name: str, log: Path, **kwargs: Any):
    from chat.codex import CodexAppServerRunner

    return CodexAppServerRunner(command=codex_command(name, log), **kwargs)


def claude_runner(name: str, log: Path, **kwargs: Any):
    from chat.claude import ClaudePrintRunner

    return ClaudePrintRunner(command=claude_command(name, log), **kwargs)


def read_log(log: Path) -> list[dict]:
    """The fake's log: for Codex `{"got": message}` per message read, for Claude one `{"argv", "stdin", "cwd"}` per run."""
    if not Path(log).exists():
        return []
    return [json.loads(line) for line in Path(log).read_text(encoding="utf-8").splitlines() if line.strip()]


def read_answers(log: Path) -> list[dict]:
    """What the fake Claude was answered, request by request: `{"subtype", "request_id", "response"}`."""
    return read_log(Path(f"{log}.answers"))


def missing_keys(event: Event) -> list[str]:
    """The required data keys this event lacks (empty when it keeps the contract)."""
    return [key for key in REQUIRED_KEYS.get(event.kind, ()) if key not in event.data]


async def collect(runner: Any, until: str | Callable[[Event], bool] = "turn_end", timeout: float = 5.0) -> list[Event]:
    """Events from `runner.events()` up to and including the first that matches `until` (a kind or a test)."""
    test = (lambda e: e.kind == until) if isinstance(until, str) else until
    events: list[Event] = []
    stream = runner.events().__aiter__()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise AssertionError(f"no event matching {until!r} within {timeout}s; got {[(e.kind, e.data) for e in events]}")
        try:
            event = await asyncio.wait_for(stream.__anext__(), remaining)
        except (asyncio.TimeoutError, TimeoutError):
            raise AssertionError(f"no event matching {until!r} within {timeout}s; got {[(e.kind, e.data) for e in events]}") from None
        except StopAsyncIteration:
            raise AssertionError(f"events ended before {until!r}; got {[(e.kind, e.data) for e in events]}") from None
        events.append(event)
        if test(event):
            return events
