#!/usr/bin/env python3
"""Interfaces: which one opens an instance, and which workflows are its buttons.

Stub until lane J6, except the dataclass. Resolution order: the interface
type's README (most specific type, then nearest scope, then `default: true`).
Spec: system/agent/interface.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

_LANE = "J6"


@dataclass
class Resolved:
    interface_id: str
    renderer: str
    options: dict
    path: Path
    alternatives: list[dict] = field(default_factory=list)


def _not_built(name: str) -> NotImplementedError:
    return NotImplementedError(f"interfaces.lib.{name}: not built yet (lane {_LANE})")


def list_interfaces(scope: Path | None = None) -> list[dict]:
    """Active interfaces visible from a scope (a project folder), or everywhere."""
    raise _not_built("list_interfaces")


def resolve_interface(target: Path) -> Resolved | None:
    """The interface that opens the instance at `target`, with the others as alternatives."""
    raise _not_built("resolve_interface")


def actions_for(target: Path) -> list[dict]:
    """Active workflows whose operates_on is the instance's type or an ancestor, as {id, name, inputs}."""
    raise _not_built("actions_for")
