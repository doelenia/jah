#!/usr/bin/env python3
"""The activity store: append and read acts in `users/<id>/activity/`.

Stub until lane J5. Appends take the day file's lock, set `id` and `t`,
validate, and strip content for sensitive targets; past lines are never
rewritten. Spec: system/agent/interface.md (the store).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Iterator

from activity.model import Act

_LANE = "J5"


def _not_built(name: str) -> NotImplementedError:
    return NotImplementedError(f"activity.store.{name}: not built yet (lane {_LANE})")


def activity_dir(principal: str | None = None) -> Path:
    """`users/<id>/activity/` of the principal (the active one by default)."""
    raise _not_built("activity_dir")


def append_act(fields: dict) -> Act:
    """Append one act (fields without `id` and `t`) and return it as written."""
    raise _not_built("append_act")


def read_acts(since: str | None = None, day: date | None = None) -> Iterator[Act]:
    """Acts in record order: after act id `since`, or of one `day`, or all."""
    raise _not_built("read_acts")


def get_act(id: str) -> Act | None:
    """One act by id, or None."""
    raise _not_built("get_act")


def daemon_info() -> dict | None:
    """`daemon.json` ({port, pid, agent_token, started}) when its pid is alive, else None."""
    raise _not_built("daemon_info")
