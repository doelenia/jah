#!/usr/bin/env python3
"""What the interface keeps between runs: `interface.json` in this machine's folder (`env.machine_dir()`).

    {"port": 5240, "signed_in": ["<sha-256>", ...]}

- `port`: so its address stays the same, and a bookmark works.
- `signed_in`: the browsers the principal signed in, so a restart does not sign them out. Only the
  SHA-256 of each cookie is kept; the cookie itself is in the browser alone.

Delete the file (with the interface off) to sign every browser out.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

PORT = 5240           # J-A-H on a telephone's keys, and a zero
PORTS_TRIED = 20      # the next ones, when another program has it
BROWSERS_MAX = 20


def write_private(path: Path, data: dict) -> None:
    """A JSON file, atomically, readable only by the principal's user."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class Kept:
    """`path` None keeps nothing on disk (tests, and an app no `serve.py` runs)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.port: int | None = None
        self.signed_in: list[str] = []  # digests, oldest first
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path else {}
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict):
            port, browsers = data.get("port"), data.get("signed_in")
            if isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536:
                self.port = port
            if isinstance(browsers, list):
                self.signed_in = [d for d in browsers if isinstance(d, str)][-BROWSERS_MAX:]

    def ports(self) -> list[int]:
        """The ports to try, in order; 0 is any free one."""
        first = [self.port] if self.port else []
        return [*first, *(p for p in range(PORT, PORT + PORTS_TRIED) if p != self.port), 0]

    def keep_port(self, port: int) -> None:
        """The first port it got is its address from then on."""
        if self.port is None:
            self.port = port
            self._save()

    def sign_in(self, digest: str) -> None:
        self.signed_in = [*self.signed_in, digest][-BROWSERS_MAX:]
        self._save()

    def _save(self) -> None:
        if self.path:
            write_private(self.path, {"port": self.port, "signed_in": self.signed_in})
