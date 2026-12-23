#!/usr/bin/env python3
"""The present: `users/<id>/activity/current.yaml`, a cache rebuilt from the record.

Stub until lane J5. Holds views, recent, pinned, open_suggestions and seen.
Everything but `seen` can be rebuilt from the record.
Spec: system/agent/interface.md (the present).
"""

from __future__ import annotations

from activity.model import Act

_LANE = "J5"


def _not_built(name: str) -> NotImplementedError:
    return NotImplementedError(f"activity.current.{name}: not built yet (lane {_LANE})")


def load_current() -> dict:
    """current.yaml as a mapping (empty sections when it does not exist)."""
    raise _not_built("load_current")


def save_current(current: dict) -> None:
    """Write current.yaml."""
    raise _not_built("save_current")


def apply_act(current: dict, act: Act) -> dict:
    """The present after one more act."""
    raise _not_built("apply_act")


def rebuild_current() -> dict:
    """The present rebuilt from the whole record: everything except `seen`."""
    raise _not_built("rebuild_current")
