#!/usr/bin/env python3
"""Pages: the principal's own writing, one markdown file with frontmatter.

Stub until lane J6, except the dataclasses. Formats: the page type's README
(callouts that hold blocks, headings, nested lists, checklists, links,
images, block ids `^xxxx`). Spec: system/agent/interface.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from activity.model import Act

_LANE = "J6"


@dataclass
class Block:
    index: int
    kind: str
    text: str
    block_id: str | None
    depth: int


@dataclass
class Page:
    id: str
    path: Path
    frontmatter: dict
    body: str
    blocks: list[Block] = field(default_factory=list)


def _not_built(name: str) -> NotImplementedError:
    return NotImplementedError(f"pages.lib.{name}: not built yet (lane {_LANE})")


def read_page(path: Path) -> Page:
    """Parse a page file into frontmatter, body and blocks."""
    raise _not_built("read_page")


def write_page(path: Path, frontmatter: dict, body: str) -> None:
    """Write a page file."""
    raise _not_built("write_page")


def ensure_block_id(page: Page, index: int) -> tuple[str, str]:
    """Give block `index` an id if it has none: (new body, id)."""
    raise _not_built("ensure_block_id")


def diff_blocks(before: Page | None, after: Page) -> list[dict]:
    """Act fields for `insert`, `edit`, `move`, `delete` between two versions of a page."""
    raise _not_built("diff_blocks")


def apply_act(act: Act) -> None:
    """Apply an accepted content act to its page."""
    raise _not_built("apply_act")


def about_map(page: Page) -> dict:
    """The page's `about`: instance id -> 'all' or a list of block ids."""
    raise _not_built("about_map")


def page_dirs(principal: str | None = None) -> list[Path]:
    """Directories whose content_type is page (Now, personal pages, project pages)."""
    raise _not_built("page_dirs")
