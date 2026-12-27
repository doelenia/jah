#!/usr/bin/env python3
"""Whether a chat host is here and signed in, and its own sign-in.

A host signs in by itself, in the principal's browser: Jah starts the host's own command
(`claude auth login`, `codex login`) and waits for it to end. Jah never sees a password, a code or
a token, and passes on none of what the command prints.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
from dataclasses import dataclass
from typing import Callable, Sequence

from chat.find import find_program

STATUS: dict[str, tuple[str, ...]] = {"claude-code": ("auth", "status"), "codex": ("login", "status")}
SIGN_IN: dict[str, tuple[str, ...]] = {"claude-code": ("auth", "login"), "codex": ("login",)}
STATUS_TIMEOUT = 10.0
SIGN_IN_TIMEOUT = 600.0  # a sign-in page left open this long is given up

# What Claude Code answers a turn with when it has no valid sign-in.
_SIGNED_OUT = re.compile(r"not logged in|please run /login|oauth token (?:has )?(?:expired|revoked)", re.IGNORECASE)


def says_signed_out(message: str) -> bool:
    """Whether a host's error means that it needs its sign-in."""
    return bool(_SIGNED_OUT.search(message))


@dataclass(frozen=True)
class Account:
    host: str
    installed: bool
    signed_in: bool | None = None  # None: the host does not say
    signing_in: bool = False       # its sign-in page is open now


class Accounts:
    """The hosts' sign-ins on this machine. `command(host)` is the command line a host is started with."""

    def __init__(self, command: Callable[[str], Sequence[str]]) -> None:
        self._command = command
        self._running: dict[str, asyncio.subprocess.Process] = {}
        self._waits: set[asyncio.Task] = set()

    async def all(self) -> list[Account]:
        return list(await asyncio.gather(*(self.of(host) for host in STATUS)))

    async def of(self, host: str) -> Account:
        base = self._base(host)
        if base is None:
            return Account(host, installed=False)
        return Account(host, True, await self._signed_in(host, base), signing_in=host in self._running)

    async def sign_in(self, host: str) -> None:
        """Open the host's own sign-in page in the principal's browser. LookupError when the host is not here."""
        base = self._base(host)
        if base is None:
            raise LookupError(f"{host} is not installed here")
        self._end(host)  # a page the principal closed: a new one
        proc = await asyncio.create_subprocess_exec(
            *base, *SIGN_IN[host], stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL)
        self._running[host] = proc
        wait = asyncio.create_task(self._wait(host, proc))
        self._waits.add(wait)
        wait.add_done_callback(self._waits.discard)

    async def close(self) -> None:
        for host in list(self._running):
            self._end(host)
        if self._waits:
            await asyncio.wait(set(self._waits), timeout=5)

    # --- inside

    def _base(self, host: str) -> list[str] | None:
        """The host's program with what comes before its subcommand, or None when it is not here."""
        command = [part for part in self._command(host) if part != "app-server"]
        program = find_program(command[0]) if command else None
        return [program, *command[1:]] if program else None

    async def _signed_in(self, host: str, base: list[str]) -> bool | None:
        try:
            proc = await asyncio.create_subprocess_exec(
                *base, *STATUS[host], stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, env=dict(os.environ))
        except OSError:
            return None
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), STATUS_TIMEOUT)
        except (asyncio.TimeoutError, TimeoutError):
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            return None
        text = out.decode(errors="replace")
        if host == "claude-code":
            try:
                said = json.loads(text).get("loggedIn")
            except (ValueError, AttributeError):
                return None
            return said if isinstance(said, bool) else None
        if proc.returncode == 0:
            return True
        return False if says_signed_out(text) else None

    def _end(self, host: str) -> None:
        proc = self._running.pop(host, None)
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.terminate()

    async def _wait(self, host: str, proc: asyncio.subprocess.Process) -> None:
        try:
            await asyncio.wait_for(proc.wait(), SIGN_IN_TIMEOUT)
        except (asyncio.TimeoutError, TimeoutError):
            with contextlib.suppress(ProcessLookupError):
                proc.terminate()
            await proc.wait()
        finally:
            if self._running.get(host) is proc:
                del self._running[host]
