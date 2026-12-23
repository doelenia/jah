#!/usr/bin/env python3
"""Permissions: does a change by Jah to this target land as a suggestion?

Stub until lane J6. Spec: system/agent/interface.md (suggestion by permission).
"""

from __future__ import annotations

from pathlib import Path


def requires_approval(target: Path) -> bool:
    """True when `requires_approval: true` sits on the instance or along its type chain.

    A list there (as on session instances) names actions, not the content, and
    counts as false.
    """
    raise NotImplementedError("permissions.lib.requires_approval: not built yet (lane J6)")
