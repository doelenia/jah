#!/usr/bin/env python3
"""Address grammar: how acts, links and selections point at things in Jah.

    address  = target [ "#" anchor ] [ ":" range ]
    target   = instance-id | path-from-principal-root
    anchor   = "^" block-id | field-name
    range    = start "-" end

Examples: `page.issue-0-thoughts`, `page.issue-0-thoughts#^k3f9:2-12`,
`page.issue-0-thoughts#about`, `projects/jah/design/README.md:0-40`.

Ranges are character offsets, 0-based, end exclusive: within the block when a
block is given, otherwise within the body. Spec: system/agent/interface.md.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Four lowercase letters or digits, written `^k3f9` at the end of a block's line.
# Unanchored, so callers can embed `BLOCK_ID_RE.pattern`; use fullmatch to check an id.
BLOCK_ID_RE = re.compile(r"[a-z0-9]{4}")

# `<type>.<name>`: a type key (lowercase, `-` and `_` allowed) and a name. The name's
# letters and digits may be of any script (`is_name_char`): a person's name is their name.
INSTANCE_ID_RE = re.compile(r"[a-z][a-z0-9_-]*\.([^\W_][^\s#:/\\]*)")

# Field names as instances write them (`in`, `title`, `trace`).
FIELD_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")

# A trailing `:<start>-<end>`.
_RANGE_RE = re.compile(r":(\d+)-(\d+)\Z")

# A target without `/` that ends in one of these is a file at the principal
# root (`registry.yaml`), not an instance id.
FILE_SUFFIXES = frozenset(
    {
        "md", "markdown", "txt", "yaml", "yml", "json", "jsonl", "csv",
        "pdf", "png", "jpg", "jpeg", "gif", "webp", "heic", "svg", "html",
    }
)


@dataclass(frozen=True)
class Address:
    target: str
    block: str | None = None
    field: str | None = None
    start: int | None = None
    end: int | None = None

    def __post_init__(self) -> None:
        _check_target(self.target)
        if self.block is not None and self.field is not None:
            raise ValueError("an address anchors to a block or a field, not both")
        if self.block is not None and not BLOCK_ID_RE.fullmatch(self.block):
            raise ValueError(f"invalid block id: {self.block!r} (four of a-z, 0-9)")
        if self.field is not None and not FIELD_NAME_RE.fullmatch(self.field):
            raise ValueError(f"invalid field name: {self.field!r}")
        if (self.start is None) != (self.end is None):
            raise ValueError("a range needs both start and end")
        if self.start is not None and self.end is not None:
            for name, value in (("start", self.start), ("end", self.end)):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ValueError(f"range {name} must be an integer, got {value!r}")
            if self.start < 0 or self.end < self.start:
                raise ValueError(f"invalid range {self.start}-{self.end}: need 0 <= start <= end")


def _check_target(target: object) -> None:
    if not isinstance(target, str) or not target:
        raise ValueError("an address needs a target")
    if target != target.strip():
        raise ValueError(f"target has surrounding whitespace: {target!r}")
    if "#" in target:
        raise ValueError(f"target may not contain '#': {target!r}")
    if any(ch in target for ch in "\n\r\t"):
        raise ValueError(f"target may not contain control characters: {target!r}")
    if target.startswith("/") or "\\" in target:
        raise ValueError(f"a path target is relative to the principal root: {target!r}")
    if any(part == ".." for part in target.split("/")):
        raise ValueError(f"a path target may not leave the principal root: {target!r}")
    if _RANGE_RE.search(target):
        raise ValueError(f"target may not end in a range: {target!r}")


def parse_address(s: str) -> Address:
    """Parse an address string. Raises ValueError when it does not follow the grammar."""
    if not isinstance(s, str):
        raise ValueError(f"an address is a string, got {type(s).__name__}")
    rest = s
    start = end = None
    match = _RANGE_RE.search(rest)
    if match:
        start, end = int(match.group(1)), int(match.group(2))
        rest = rest[: match.start()]
    block = field = None
    if "#" in rest:
        rest, anchor = rest.split("#", 1)
        if anchor.startswith("^"):
            block = anchor[1:]
            if not BLOCK_ID_RE.fullmatch(block):
                raise ValueError(f"invalid block id in {s!r}")
        else:
            field = anchor
            if not FIELD_NAME_RE.fullmatch(field):
                raise ValueError(f"invalid anchor in {s!r}")
    return Address(target=rest, block=block, field=field, start=start, end=end)


def format_address(a: Address) -> str:
    """The canonical string for an address; parse_address(format_address(a)) == a."""
    out = a.target
    if a.block is not None:
        out += f"#^{a.block}"
    elif a.field is not None:
        out += f"#{a.field}"
    if a.start is not None and a.end is not None:
        out += f":{a.start}-{a.end}"
    return out


def is_name_char(ch: str) -> bool:
    """A letter, a mark on one, or a digit, of any script; or `.`, `_`, `-`."""
    return ch in "._-" or unicodedata.category(ch)[0] in "LMN"


def is_instance_id(target: str) -> bool:
    """True when the target is an instance id (`context.ausna`), false for a path.

    A target with `/`, or one ending in a file suffix (`registry.yaml`), is a
    path from the principal root.
    """
    if not isinstance(target, str) or "/" in target:
        return False
    match = INSTANCE_ID_RE.fullmatch(target)
    if not match or not all(is_name_char(ch) for ch in match.group(1)):
        return False
    suffix = target.rsplit(".", 1)[-1].lower()
    return suffix not in FILE_SUFFIXES
