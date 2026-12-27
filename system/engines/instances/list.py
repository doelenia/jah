#!/usr/bin/env python3
"""List every instance.yaml under the active principal, as paths from the principal root.

Paths are from the principal root, as in a context's `items.yaml`, so the
list reads the same whichever folder holds the Jah. Folders the declarations
never enter (hidden ones, `node_modules`, `.venv`, `.git`, `.next`,
`__pycache__`: `layout.PRUNED_NAMES`) are skipped.
"""

import os
import sys
from pathlib import Path

import layout
from env import active_principal, principal_root


def instance_paths(root: Path) -> list[str]:
    """Every instance.yaml under `root`, from `root`, sorted."""
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in layout.PRUNED_NAMES]
        if "instance.yaml" in filenames:
            found.append((Path(dirpath) / "instance.yaml").relative_to(root).as_posix())
    return sorted(found)


def main() -> int:
    principal = active_principal()
    root = principal_root(principal)
    if not root.is_dir():
        print(f"Error: principal not found: {root}", file=sys.stderr)
        return 1

    for path in instance_paths(root):
        print(path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
