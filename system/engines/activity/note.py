#!/usr/bin/env python3
"""The note a chat host gets at each prompt: what happened since it was last told.

Stub until lane J5. The acts after `seen[host]`, in time order, grouped by
instance, with the current view and selection first, cut to `cap_chars`. It
never builds the id index. Spec: system/agent/interface.md (reading activity).
"""

from __future__ import annotations

_LANE = "J5"


def render_note(host: str, cap_chars: int) -> tuple[str, str | None]:
    """The note, and the last act id it covers (None when there is nothing new)."""
    raise NotImplementedError(f"activity.note.render_note: not built yet (lane {_LANE})")
