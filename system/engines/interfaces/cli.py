#!/usr/bin/env python3
"""CLI: resolve-interface, list-actions. Stubs until lane J6."""

from __future__ import annotations

import sys


def _not_built(command: str) -> int:
    print(f"{command}: not built yet (lane J6)", file=sys.stderr)
    return 2


def resolve_main() -> int:
    """`resolve-interface <path>`: the interface that opens an instance, and its alternatives."""
    return _not_built("resolve-interface")


def actions_main() -> int:
    """`list-actions <path>`: the workflows that are an instance's buttons."""
    return _not_built("list-actions")


if __name__ == "__main__":
    raise SystemExit(resolve_main())
