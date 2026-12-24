#!/usr/bin/env python3
"""migrate-storage: move a Jah from the old layout (v0) to the new one (v1), and back.

    migrate-storage plan <root> --out <plan.json>
    migrate-storage apply <plan.json>
    migrate-storage reverse <manifest>

Not built yet: this is the stub the ground lays down (switch-plan §1.4). Lane
S7 builds it on `layout.py`; the names below keep their signatures.
Protocol: system/agent/storage_rules.md.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

NOT_BUILT = "migrate-storage: not built yet (switch-plan lane S7)"


def _not_built() -> NotImplementedError:
    return NotImplementedError(NOT_BUILT)


@dataclass
class Plan:
    """What `plan` found and `apply` will do (built by S7)."""

    root: Path
    moves: list = field(default_factory=list)

    def save(self, path: Path) -> None:
        raise _not_built()

    @classmethod
    def load(cls, path: Path) -> "Plan":
        raise _not_built()


def plan(root: Path) -> Plan:
    """Scan a Jah on the old layout and list every move and rewrite; writes nothing."""
    raise _not_built()


def apply(plan: Plan) -> Path:
    """Carry out a plan; returns the manifest written in `setup/migrations/`."""
    raise _not_built()


def reverse(manifest: Path) -> None:
    """Undo a manifest exactly."""
    raise _not_built()


def main() -> int:
    print(NOT_BUILT, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
