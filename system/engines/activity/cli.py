#!/usr/bin/env python3
"""CLI: act, activity, rebuild-current. Stubs until lane J5."""

from __future__ import annotations

import sys


def _not_built(command: str) -> int:
    print(f"{command}: not built yet (lane J5)", file=sys.stderr)
    return 2


def act_main() -> int:
    """`act`: append one act (JSON fields on stdin, or --op --at …)."""
    return _not_built("act")


def activity_main() -> int:
    """`activity [--since ID] [--note HOST --cap N [--advance]]`."""
    return _not_built("activity")


def rebuild_main() -> int:
    """`rebuild-current`: rebuild current.yaml from the record."""
    return _not_built("rebuild-current")


if __name__ == "__main__":
    raise SystemExit(act_main())
