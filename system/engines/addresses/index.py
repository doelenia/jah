#!/usr/bin/env python3
"""Id index: instance ids and page ids to paths, from declared structure only.

Stub until lane J6. The index walks the principal's declared fields (those
with `id` and `storage`) from `instance.yaml` down, plus page frontmatter in
`pages.lib.page_dirs()`; it never walks every file. It is rebuilt, never
stored as truth. Spec: system/agent/interface.md.
"""

from __future__ import annotations

from pathlib import Path

from addresses.grammar import Address

_LANE = "J6"


def _not_built(name: str) -> NotImplementedError:
    return NotImplementedError(f"addresses.index.{name}: not built yet (lane {_LANE})")


def build_index(principal: str | None = None) -> dict[str, Path]:
    """Every id the principal declares, mapped to its path. Duplicates are reported; the first wins."""
    raise _not_built("build_index")


def resolve_id(id: str) -> Path | None:
    """The path of an instance or page id, or None."""
    raise _not_built("resolve_id")


def resolve_path(address: Address) -> Path | None:
    """The file or folder an address points at (an id through the index, or a path from the principal root)."""
    raise _not_built("resolve_path")


def search_ids(query: str, limit: int = 20) -> list[dict]:
    """Ids matching a query, as {id, title, type, path}."""
    raise _not_built("search_ids")


def tracked_file(path: Path) -> str | None:
    """The address to record for a changed file, or None to ignore it."""
    raise _not_built("tracked_file")


def watch_roots(principal: str | None = None) -> list[Path]:
    """Folders the daemon watches, pruning hidden folders, node_modules, .next, .venv, .git and activity/."""
    raise _not_built("watch_roots")
