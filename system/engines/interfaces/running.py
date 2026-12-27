#!/usr/bin/env python3
"""Whether the interface is on, and starting it when it is not: the first thing Jah checks.

    check-interface            is it on? If not, start it. Prints its address.
    check-interface --open     and open it in the principal's browser, signed in
    check-interface --look     only look; never start it

The interface is always on while Jah runs (system/agent/interface.md § Always on). So the
prompt hook, `new-session` and `compile-context` call `ensure` before anything else, and an
agent whose host has no hooks runs the command first. It runs on its own once started: closing
the chat that started it does not stop it.

`ensure` never raises and never blocks the work: when the interface cannot be on, it says why
and the work goes on. It restarts an interface left running from before a system update, when no
turn runs in it. `JAH_INTERFACE=off` keeps it from starting (tests).
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO

SYSTEM_DIR = Path(__file__).resolve().parents[2]
SERVE = SYSTEM_DIR / "interface" / "daemon" / "serve.py"
VENV_PYTHON = SYSTEM_DIR / "interface" / ".venv" / "bin" / "python"
SETTING = "JAH_INTERFACE"
WAIT = 20.0        # seconds the command waits for the interface to answer
ALREADY = 1        # serve.py's exit code when another one has the place
ASK_TIMEOUT = 2.0  # seconds for the interface to say how it is
SANDBOXES = ("CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED", "SANDBOX_RUNTIME")

# What a chat host puts in the environment of what it runs. The interface outlives that chat and starts
# chats of its own, so it gets none of it, except where the principal keeps each host's settings.
_HOSTS_OWN = re.compile(r"CLAUDE|CODEX_|MCP_|JAH_SESSION$|AI_AGENT$")
_PRINCIPALS = re.compile(r"CLAUDE_CONFIG_DIR$|CODEX_HOME$|CLAUDE_CODE_USE_")


@dataclass(frozen=True)
class Running:
    on: bool
    url: str = ""
    why: str = ""           # when it is off: why
    started: bool = False   # this check started it

    def line(self) -> str:
        """One line for the agent and the principal."""
        if self.on:
            return f"Jah's interface is on: {self.url}" + (" (just started)" if self.started else "")
        return f"Jah's interface is off: {self.why}"


def ensure(*, wait: float = WAIT, start: bool = True) -> Running:
    """The interface, on: found, or started now. Off, with the reason, when it cannot be."""
    try:
        return _ensure(wait, start)
    except SystemExit:  # how env says that no principal is set
        return Running(False, why="no Jah is set up here (jah.yaml names no principal)")
    except Exception as exc:  # noqa: BLE001 - Jah works without it; say why it is off
        return Running(False, why=str(exc) or type(exc).__name__)


def open_in_browser() -> None:
    """Ask the interface to open itself in the principal's browser, signed in. The link never comes back here."""
    from activity.store import daemon_request

    daemon_request("POST", "/api/interface/open", {})


def switched_off() -> bool:
    return os.environ.get(SETTING, "").strip().lower() == "off"


def hold_place() -> IO[str] | None:
    """The interface's place on this machine, or None when it is taken.

    `serve.py` holds it from its first moment to its last, so one runs at a time, however it was
    started and however long it takes to come up. It is free again when that process ends, killed or not.
    """
    import env

    folder = env.machine_dir()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    place = open(folder / "serve.lock", "w", encoding="utf-8")
    try:
        import fcntl

        fcntl.flock(place, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:  # no such lock on this system
        pass
    except OSError:
        place.close()
        return None
    return place


def main() -> int:
    """`check-interface [--open | --look]`. Exit 0 when it is on, 1 when it is off."""
    parser = argparse.ArgumentParser(prog="check-interface", description="Make sure Jah's interface is on.")
    parser.add_argument("--open", action="store_true", help="open it in the browser, signed in")
    parser.add_argument("--look", action="store_true", help="only look; do not start it")
    args = parser.parse_args()
    found = ensure(start=not args.look)
    print(found.line())
    if found.on and args.open:
        try:
            open_in_browser()
        except Exception as exc:  # noqa: BLE001 - it is on; only the browser did not open
            print(f"check-interface: could not open the browser: {exc}", file=sys.stderr)
            return 1
    return 0 if found.on else 1


# --- inside -------------------------------------------------------------------------------


def _ensure(wait: float, start: bool) -> Running:
    end = time.monotonic() + wait
    info, state = _look()
    if state is not None and not (start and _outdated(state)):
        return _on(info)
    why = _cannot_start() if start else "it is not running"
    if why:
        return Running(False, why=why) if state is None else _on(info)
    if state is not None:
        _stop(info["pid"], end)
    return _start(end)


def _look() -> tuple[dict | None, dict | None]:
    """`daemon.json`, and how the running interface is ({version, busy}); None when it is off."""
    from activity.store import DaemonError, daemon_info, daemon_request

    info = daemon_info()
    if not info:
        return None, None
    try:
        return info, daemon_request("GET", "/api/interface", info=info, timeout=ASK_TIMEOUT) or {}
    except DaemonError as exc:
        if exc.refused or exc.status:
            return info, None  # daemon.json outlived it, and nothing or something else has its port
        return info, {"version": _version()}  # it is there: slow, or this shell may not reach it


def _outdated(state: dict) -> bool:
    return state.get("version") != _version() and not state.get("busy")


def _version() -> str:
    return (SYSTEM_DIR / "release" / "VERSION").read_text(encoding="utf-8").strip()


def _on(info: dict | None, *, started: bool = False) -> Running:
    return Running(True, url=f"http://127.0.0.1:{(info or {}).get('port')}/", started=started)


def _cannot_start() -> str:
    """Why the interface cannot start here, or an empty string."""
    import layout

    if switched_off():
        return f"{SETTING} is off"
    if any(os.environ.get(name) for name in SANDBOXES):
        return "it is not running, and a sandboxed shell cannot start it"
    if layout.version() != "v1":
        return "this Jah is on the old layout (move it with migrate-storage)"
    if not VENV_PYTHON.is_file():
        return "its Python environment is not made yet (system/interface/README.md, Set up)"
    return ""


def _start(end: float) -> Running:
    import env

    folder = env.machine_dir()
    log = folder / "serve.log"
    proc: subprocess.Popen | None = None
    while True:
        info, state = _look()
        if state is not None:
            return _on(info, started=proc is not None and info["pid"] == proc.pid)
        if proc is None and (place := hold_place()):  # nobody else is starting it
            place.close()
            with open(os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
                proc = subprocess.Popen(
                    [str(VENV_PYTHON), str(SERVE), "--background", "--allow-real-jah"],
                    cwd=env.repo_root(), env=_own_env(), stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                    start_new_session=True,  # it stays when the chat that started it goes
                )
        elif proc is not None and proc.poll() is not None:
            if proc.returncode != ALREADY:
                said = log.read_text(encoding="utf-8", errors="replace").split("\n")
                return Running(False, why=" ".join(filter(None, said[-4:])) or f"it stopped at once (exit {proc.returncode})")
            proc = None  # another chat was first: wait for that one
        if time.monotonic() > end:
            return Running(False, why=f"it is still starting (its log: {log})")
        time.sleep(0.05)


def _stop(pid: int, end: float) -> None:
    """End an interface from before a system update; every act it took is already on disk."""
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGTERM)
    while time.monotonic() < end:
        if place := hold_place():
            place.close()
            return
        time.sleep(0.05)


def _own_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not _HOSTS_OWN.match(k) or _PRINCIPALS.match(k)}
