#!/usr/bin/env python3
"""Where a program the interface starts (a chat host, npm) is: on the PATH, else where its installer or its desktop app puts it.

The interface starts by itself, without the principal's terminal, so the PATH may not have it.
Looked up at each start: a desktop app keeps its copy in a folder that changes with every update.
"""

from __future__ import annotations

import re
import shutil
from glob import glob
from pathlib import Path

PLACES: dict[str, tuple[str, ...]] = {
    "claude": (
        "~/.local/bin/claude", "~/.claude/local/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude",
        "~/Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude",
        "~/Library/Application Support/Claude/claude-code/*/claude.app/Contents/MacOS/claude",
    ),
    "npm": ("/opt/homebrew/bin/npm", "/usr/local/bin/npm"),
    "codex": (
        "~/.local/bin/codex", "/opt/homebrew/bin/codex", "/usr/local/bin/codex",
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",
        "/Applications/Codex.app/Contents/Resources/codex",
    ),
}


def find_program(name: str) -> str | None:
    """The program's path, or None. Of several versions in one place, the newest."""
    found = shutil.which(name)
    if found:
        return found
    for place in PLACES.get(name, ()):
        there = [p for p in glob(str(Path(place).expanduser())) if shutil.which(p)]
        if there:
            return max(there, key=_version)
    return None


def _version(path: str) -> list[int]:
    folder = re.search(r"/(\d+(?:\.\d+)+)/", path)
    return [int(n) for n in folder.group(1).split(".")] if folder else []
