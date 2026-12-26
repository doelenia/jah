"""Classify write targets and advisory pre-approval checks.

Write levels come from `layout.level_for` (switch-plan §1.4): L5 under
`system/`, L4 for personal's profile field and the registry file, L2 inside
the current session, L3 elsewhere. A target is read like every path in Jah:
absolute as it is, from the Jah root when it starts with `users/` or
`system/`, else from the principal root.

A target where `requires_approval` is true (`permissions.requires_approval`:
on the instance or along its type chain, as on every page) gets the advisory
that a change by Jah lands as a suggestion unless the principal asked for this
change (system/agent/interface.md §7).
"""

from __future__ import annotations

import os
from pathlib import Path

import layout
from env import principal_root, repo_root


def target_path(target: str | Path) -> Path:
    """A write target as an absolute path (not followed through moved.yaml: it names where the write goes)."""
    text = str(target).strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    p = Path(text).expanduser()
    if p.is_absolute():
        return Path(os.path.abspath(p))
    if text.split("/", 1)[0] in ("users", "system"):
        return Path(os.path.abspath(repo_root() / p))
    return Path(os.path.abspath(principal_root() / p))


def _within(path: Path, folder: Path | None) -> bool:
    if folder is None:
        return False
    folder = Path(os.path.abspath(folder))
    return path == folder or folder in path.parents


def is_type_system_target(target: str) -> bool:
    """True when the write target involves types, the registry, or typed instances.

    The registry file and the types store (`layout`), any `type.yaml`, an
    `instance.yaml` under the principal, and a session's `patch.md`.
    """
    path = target_path(target)
    if path == Path(os.path.abspath(layout.registry_file())):
        return True
    if _within(path, layout.types_root()) or path.name == "type.yaml":
        return True
    if path.name == "instance.yaml" and _within(path, principal_root()):
        return True
    if path.name == "patch.md":
        return True
    return False


def classify_write_level(target: str, session_path: Path) -> str:
    """Return L2, L3, L4, or L5 for a target path (`layout.level_for`)."""
    return layout.level_for(target_path(target), session_path)


def has_pre_approval_checkpoint(trace_text: str) -> bool:
    """True if trace contains a Rule checkpoint with pre_approval trigger."""
    if "## Rule checkpoint" not in trace_text:
        return False
    blocks = trace_text.split("## Rule checkpoint")
    for block in blocks[1:]:
        if "pre_approval" in block.lower():
            return True
    return False


def has_type_coherence_review(trace_text: str, target: str) -> bool:
    """True if trace contains a Type coherence review for this target or any review."""
    if "## Type coherence review" not in trace_text:
        return False
    blocks = trace_text.split("## Type coherence review")
    target_norm = target.strip().replace("\\", "/")
    for block in blocks[1:]:
        if target_norm and target_norm in block:
            return True
    # Any type coherence review in session counts if target not specified in block
    return len(blocks) > 1


def target_requires_approval(target: str) -> bool:
    """True when a change by Jah to the target lands as a suggestion (`permissions.requires_approval`).

    A target that does not exist yet holds nothing, so it gives False.
    """
    from permissions.lib import requires_approval

    return requires_approval(target_path(target))


def approval_advisory(target: str, requires: bool) -> str | None:
    """The advisory for a target where `requires_approval` is true, else None."""
    if not requires:
        return None
    return (
        f"Advisory: `{target}` has `requires_approval`: a change by Jah lands as a suggestion "
        "unless the principal asked for this change. "
        "Record it as a `suggest` act, or quote the principal's request in trace.md "
        "(system/agent/interface.md § Suggestion by permission)."
    )


def advisory_message(level: str, target: str, has_checkpoint: bool) -> str | None:
    if level not in ("L4", "L5"):
        return None
    if has_checkpoint:
        return None
    return (
        f"Advisory: write to `{target}` is {level}. "
        "A clear request that names this action is the approval (`agency.md`). "
        "No `pre_approval` rule checkpoint found in trace.md. "
        "Run: resolve-rules --trigger pre_approval --target <path>; attest in trace."
    )


def type_coherence_advisory(target: str, has_review: bool) -> str | None:
    if not is_type_system_target(target):
        return None
    if has_review:
        return None
    return (
        f"Advisory: write to `{target}` is type-system work. "
        "No `## Type coherence review` found in trace.md. "
        "Survey registry (`list-types`), resolve rules, log review in trace.md "
        "(see system/agent/type_system.md § Type coherence review)."
    )
