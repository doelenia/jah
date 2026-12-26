#!/usr/bin/env python3
"""Pages: the principal's own writing, one markdown file with frontmatter.

Formats: the page type's README (callouts that hold blocks, headings, nested
lists, checklists, links, images, block ids `^xxxx`). The writer implements
the same format in `system/interface/web/src/markdown/`; this parser follows
it line by line. Spec: system/agent/interface.md §8.

Where pages live
----------------
Found through declarations only (`layout`): `page_dirs()` is every declared
page collection (`layout.collections("page")`), and `page_path(id)` where a
page with that id lives or would be created. On the new layout that is the
page home, `<id without "page.">.md`; **Now** is the page whose id is
`page.now-<YYYY-MM-DD>` (`now_id`), in the home as `now-<YYYY-MM-DD>.md`. On
the old layout a Now page sits in personal's dated page collection as
`<YYYY-MM-DD>.md`, and other new pages in personal's other page collection.

A page's contexts are its frontmatter's `in` (a list of context ids, or a
map of id to `all` or block ids; `about_map`); on the old layout a page with
no `in` is read through `about`. `write_page` keeps each context's generated
`items.yaml` current: when a write creates a page or changes its `in` (or
the id or title its listing shows), it calls `layout.refresh_items` for
every context the page leaves or joins.

Blocks
------
A page body is a list of blocks in document order. `Block.index` counts them
from 0; blank lines are not blocks.

| kind | from | `text` |
|---|---|---|
| `heading` | `#`…`######`, or a setext underline | the words, without `#` (`level` holds the level) |
| `paragraph` | lines up to a blank line | the lines, joined by `\\n` |
| `bullet`, `ordered` | `- x`, `* x`, `+ x`, `1. x`, `1) x` | the item's own words, without its marker |
| `todo` | `- [ ] x`, `- [x] x` | the words, without marker or box (`checked` holds the box) |
| `callout` | `> [!callout] 💡` | the icon |
| `quote` | `> x` (not a callout) | the quoted lines, without `> ` |
| `code` | a fence or an indented block | the code |
| `rule` | `---`, `***`, `___` | `""` |
| `raw` | a table or a link definition | the lines as written |

`depth` is the nesting: a list item's depth among list items, a block inside
a list item one more than the item, a block inside a callout one more than
the callout. `parent` is the index of that item or callout.

A trailing ` ^k3f9` on a block's last text line is its `block_id`; it is not
part of `text`. Code, rules and raw blocks cannot carry an id.

Acts from `diff_blocks`
-----------------------
Every act's `at` names the page (its id, else its path from the principal
root) and the block: `page.x#^k3f9` when the block has an id, otherwise the
block's character range in the body, `page.x:120-148` (in the version the
block lives in: the new one for insert, edit and move, the old one for
delete). Ranges count Unicode code points.

- `insert`: `after` (text), plus `index`, `depth` and `md` (the block's own
  markdown, without its indentation or id), which `apply_act` uses to place it.
- `edit`: `before`, `after` (text). When only the block's shape changed (a box
  ticked, a heading level, bullet to number), both carry the block's own
  markdown instead (`- [ ] x` → `- [x] x`).
- `move`: `before`, `after`: the block's index in the old and the new page.
  When its depth changed, also `depth_before`, `depth_after`. A block that
  moved with its parent (an item dragged with its children) makes no act.
- `delete`: `before` (text), plus `index` and `md`.
- Frontmatter: a changed `title` is a `rename` of the page; any other changed
  key is an `edit` at `page.x#<key>` with the old and new values. A new page
  (`before` is None) is a `create` (its frontmatter without `id`) and then one
  `insert` per block.
"""

from __future__ import annotations

import difflib
import os
import re
import secrets
import tempfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from activity.model import Act
from addresses.grammar import BLOCK_ID_RE, FIELD_NAME_RE, Address, format_address, is_instance_id, parse_address


@dataclass
class Block:
    index: int
    kind: str
    text: str
    block_id: str | None
    depth: int

    # Set by the parser. Plain attributes, not dataclass fields, so the
    # contract's five fields stay exactly as they are.
    checked = None   # bool | None: a todo's box
    level = None     # int | None: a heading's level
    start = 0        # first body line (0-based)
    end = 0          # one past its last line
    parent = None    # int | None: index of the list item or callout holding it

    def as_dict(self) -> dict:
        """The five fields and the parser's attributes, for JSON."""
        return {"index": self.index, "kind": self.kind, "text": self.text, "block_id": self.block_id,
                "depth": self.depth, "checked": self.checked, "level": self.level, "start": self.start,
                "end": self.end, "parent": self.parent}


@dataclass
class Page:
    id: str
    path: Path
    frontmatter: dict
    body: str
    blocks: list[Block] = field(default_factory=list)


# ---------------------------------------------------------------- YAML

_BaseLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class _Loader(_BaseLoader):  # type: ignore[misc, valid-type]
    """Safe YAML without timestamps: `created: 2026-12-21T10:02:00-03:00` stays a string, as in the writer."""


_Loader.yaml_implicit_resolvers = {
    key: [(tag, rx) for tag, rx in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for key, resolvers in _BaseLoader.yaml_implicit_resolvers.items()
}


def load_yaml(text: str) -> Any:
    """Parse YAML safely, keeping timestamps as strings (the C loader when PyYAML has it)."""
    return yaml.load(text, Loader=_Loader)


def _dump_yaml(data: dict) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False, width=10**9)


# ---------------------------------------------------------------- frontmatter

_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n((?:.*?\r?\n)?)---[ \t]*(?:\r?\n|\Z)", re.S)


def split_frontmatter(text: str) -> tuple[str, str | None, str]:
    """(the frontmatter block with both fences, its YAML or None, the body)."""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return "", None, text
    return match.group(0), match.group(1), text[match.end():]


def parse_frontmatter(yaml_text: str | None) -> dict:
    if yaml_text is None:
        return {}
    try:
        value = load_yaml(yaml_text)
    except yaml.YAMLError:
        return {}
    return value if isinstance(value, dict) else {}


def read_frontmatter(path: Path, limit: int = 65536) -> dict:
    """A page's frontmatter only, reading at most `limit` bytes (for indexes)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(limit)
    except OSError:
        return {}
    text = head.decode("utf-8", errors="replace")
    return parse_frontmatter(split_frontmatter(text)[1])


_TOP_KEY_RE = re.compile(r"""^(?:'([^']*)'|"([^"]*)"|([^\s#'"\-?:][^:]*?)):(?:[ \t]|\r?$)""")


def _yaml_chunks(yaml_text: str) -> list[tuple[str | None, str]]:
    chunks: list[tuple[str | None, str]] = []
    for line in yaml_text.splitlines(keepends=True):
        match = _TOP_KEY_RE.match(line)
        if match:
            key = next(g for g in match.groups() if g is not None)
            chunks.append((key, line))
        elif chunks:
            key, text = chunks[-1]
            chunks[-1] = (key, text + line)
        else:
            chunks.append((None, line))
    return chunks


def _frontmatter_text(path: Path, frontmatter: dict) -> str:
    """The frontmatter block to write: the file's own text when unchanged, else only the changed keys rewritten."""
    old_head, old_yaml = "", None
    try:
        old_head, old_yaml, _ = split_frontmatter(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        pass
    if old_yaml is not None:
        old = parse_frontmatter(old_yaml)
        if old == frontmatter:
            return old_head
        if old or not old_yaml.strip():
            chunks = _yaml_chunks(old_yaml)
            out: list[str] = []
            written: set[str] = set()
            for key, text in chunks:
                if key is None:
                    out.append(text)
                    continue
                if key in written or key not in frontmatter:
                    continue
                written.add(key)
                if key in old and old[key] == frontmatter[key]:
                    out.append(text if text.endswith("\n") else text + "\n")
                else:
                    out.append(_dump_yaml({key: frontmatter[key]}))
            for key, value in frontmatter.items():
                if key not in written:
                    out.append(_dump_yaml({key: value}))
            return "---\n" + "".join(out) + "---\n"
    if not frontmatter:
        return ""
    return "---\n" + _dump_yaml(dict(frontmatter)) + "---\n"


# ---------------------------------------------------------------- block parsing

_LIST_RE = re.compile(r"^( *)([-+*]|\d{1,9}[.)])(?:([ \t]+)(.*)|[ \t]*)$")
_TASK_RE = re.compile(r"^\[([ xX])\](?:[ \t]+|$)")
_ATX_RE = re.compile(r"^( {0,3})(#{1,6})(?:[ \t]+|$)")
_ATX_CLOSE_RE = re.compile(r"(?:^|[ \t]+)#+[ \t]*$")
_FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
_HR_RE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_QUOTE_RE = re.compile(r"^ {0,3}> ?")
_CALLOUT_RE = re.compile(r"^\[!callout\](?:[ \t]+(.*?))?[ \t]*$", re.I)
_CALLOUT_ID_RE = re.compile(r"(?:^|[ \t]+)\^([a-z0-9]{4})$")
_TRAILING_ID_RE = re.compile(r"[ \t]+\^([a-z0-9]{4})$")
_REFDEF_RE = re.compile(r"^ {0,3}\[[^\]]+\]:[ \t]*\S")

LIST_KINDS = frozenset({"bullet", "ordered", "todo"})
_NO_ID_KINDS = frozenset({"code", "rule", "raw"})


@dataclass
class _Raw:
    """Where a block sits in the body, so it can be changed in place."""

    block: Block
    first: int                 # first body line it owns
    last: int                  # one past the last line it owns
    head: str                  # the raw text before its words on the first text line
    cont: str                  # the prefix for its further text lines
    pre: list[str]             # whole lines before its text lines (an opening fence)
    tail: list[str]            # whole lines after its text lines (a setext underline, a closing fence)
    text_lines: list[str]      # its words, line by line, without prefixes or id
    id_line: int | None        # the body line that holds (or would hold) its id
    container: str             # the callout prefix of its lines ("" at the top level)
    indent: str                # its own leading spaces, after the container
    col: int                   # where its content starts, relative to the container (list items)


def _indent(text: str) -> int:
    width = 0
    for ch in text:
        if ch == " ":
            width += 1
        elif ch == "\t":
            width += 4 - width % 4
        else:
            break
    return width


def _strip_cols(text: str, cols: int) -> int:
    """How many leading characters of `text` make up at most `cols` columns of spaces."""
    count = width = 0
    for ch in text:
        if width >= cols or ch not in " \t":
            break
        width += 1 if ch == " " else 4 - width % 4
        count += 1
    return count


def _take_id(text: str) -> tuple[str, str | None]:
    match = _TRAILING_ID_RE.search(text)
    if not match:
        return text, None
    return text[: match.start()], match.group(1)


class _Parser:
    def __init__(self, body: str) -> None:
        self.body = body
        self.raw_lines = body.split("\n")
        self.raws: list[_Raw] = []

    def parse(self) -> list[_Raw]:
        lines = [(n, line.rstrip("\r"), 0) for n, line in enumerate(self.raw_lines)]
        self._parse(lines, 0, None, "")
        return self.raws

    # One container: the body, or a callout's inner lines.
    def _parse(self, lines: list[tuple[int, str, int]], depth0: int, parent0: int | None, container: str) -> None:
        stack: list[tuple[int, int]] = []  # (content column, block index) of open list items
        i, n = 0, len(lines)
        while i < n:
            text = lines[i][1]
            if not text.strip():
                i += 1
                continue
            ind = _indent(text)
            while stack and ind < stack[-1][0]:
                stack.pop()
            depth = depth0 + len(stack)
            parent = stack[-1][1] if stack else parent0
            rel = stack[-1][0] if stack else 0
            item = self._list_item(text)
            if item is not None and ind - rel < 4:
                i = self._item(lines, i, item, depth, parent, container, stack)
            else:
                i = self._block(lines, i, rel, depth, parent, container, bool(stack))

    @staticmethod
    def _list_item(text: str) -> re.Match | None:
        if _HR_RE.match(text):
            return None
        return _LIST_RE.match(text)

    @staticmethod
    def _interrupts(text: str, in_list: bool) -> bool:
        """Does this line start a new block instead of continuing a paragraph?"""
        if not text.strip():
            return True
        if _ATX_RE.match(text) or _FENCE_RE.match(text) or _QUOTE_RE.match(text) or _HR_RE.match(text):
            return True
        item = _LIST_RE.match(text)
        if item:
            if in_list:
                return True
            content = item.group(4)
            if content and content.strip():
                marker = item.group(2)
                return not marker[0].isdigit() or marker[:-1] == "1"
        return False

    def _line(self, lineno: int) -> str:
        return self.raw_lines[lineno].rstrip("\r")

    def _add(self, raw: _Raw) -> int:
        raw.block.index = len(self.raws)
        self.raws.append(raw)
        return raw.block.index

    def _item(self, lines, i, m, depth, parent, container, stack) -> int:
        lineno, text, off = lines[i]
        lead, marker, gap, rest = m.group(1), m.group(2), m.group(3) or "", m.group(4) or ""
        kind = "ordered" if marker[0].isdigit() else "bullet"
        col = len(lead) + len(marker) + (len(gap) if 1 <= len(gap) <= 4 else 1)
        start = len(lead) + len(marker) + (len(gap) if len(gap) <= 4 else 1)
        checked = None
        task = _TASK_RE.match(rest) if len(gap) <= 4 else None
        if task:
            kind, checked = "todo", task.group(1) != " "
            rest = rest[task.end():]
            start += task.end()
        text_lines = [rest]
        cols = [off + start]
        j = i + 1
        while j < len(lines):
            t = lines[j][1]
            if self._interrupts(t, True):
                break
            lead_ws = len(t) - len(t.lstrip(" \t"))
            text_lines.append(t[lead_ws:])
            cols.append(lines[j][2] + lead_ws)
            j += 1
        text_lines[-1], block_id = _take_id(text_lines[-1])
        first_raw = self._line(lineno)
        cont = self._line(lines[i + 1][0])[: cols[1]] if len(cols) > 1 else first_raw[:off] + " " * col
        block = _block(0, kind, _join(text_lines), block_id, depth, checked=checked,
                      start=lineno, end=lines[j - 1][0] + 1, parent=parent)
        index = self._add(_Raw(block, lineno, lines[j - 1][0] + 1, first_raw[: cols[0]], cont, [], [],
                               text_lines, lines[j - 1][0], container, lead, col))
        stack.append((col, index))
        return j

    def _block(self, lines, i, rel, depth, parent, container, in_list) -> int:
        lineno, text, off = lines[i]
        k = _strip_cols(text, rel)
        u = text[k:]
        base = off + k
        raw_line = self._line(lineno)
        indent = text[: len(text) - len(text.lstrip(" \t"))]

        if _indent(u) >= 4:
            return self._indented_code(lines, i, rel, depth, parent, container)

        fence = _FENCE_RE.match(u)
        if fence:
            return self._fence(lines, i, rel, fence, depth, parent, container)

        atx = _ATX_RE.match(u)
        if atx:
            content = u[atx.end():]
            content = _ATX_CLOSE_RE.sub("", content) if content.strip("# \t") else ""
            content, block_id = _take_id(content.rstrip())
            block = _block(0, "heading", content, block_id, depth, level=len(atx.group(2)),
                          start=lineno, end=lineno + 1, parent=parent)
            self._add(_Raw(block, lineno, lineno + 1, raw_line[: base + atx.end()], "", [], [],
                           [content], lineno, container, indent, 0))
            return i + 1

        if _HR_RE.match(u):
            block = _block(0, "rule", "", None, depth, start=lineno, end=lineno + 1, parent=parent)
            self._add(_Raw(block, lineno, lineno + 1, raw_line, "", [], [], [], None, container, indent, 0))
            return i + 1

        if _QUOTE_RE.match(u):
            return self._quote(lines, i, rel, depth, parent, container)

        if u.lstrip().startswith("|") or _REFDEF_RE.match(u):
            j = i + 1
            if u.lstrip().startswith("|"):
                while j < len(lines) and lines[j][1].strip().startswith("|"):
                    j += 1
            texts = [lines[x][1][_strip_cols(lines[x][1], rel):] for x in range(i, j)]
            block = _block(0, "raw", "\n".join(texts), None, depth, start=lineno, end=lines[j - 1][0] + 1, parent=parent)
            self._add(_Raw(block, lineno, lines[j - 1][0] + 1, "", "", [], [], texts, None, container, indent, 0))
            return j

        # A paragraph, or a setext heading.
        lead_ws = len(u) - len(u.lstrip(" \t"))
        text_lines = [u[lead_ws:]]
        cols = [base + lead_ws]
        tail: list[str] = []
        level = None
        j = i + 1
        while j < len(lines):
            t = lines[j][1]
            tk = t[_strip_cols(t, rel):]
            setext = _SETEXT_RE.match(tk)
            if setext and t.strip():
                level = 1 if setext.group(1)[0] == "=" else 2
                tail = [self._line(lines[j][0])]
                j += 1
                break
            if self._interrupts(tk, in_list):
                break
            ws = len(t) - len(t.lstrip(" \t"))
            text_lines.append(t[ws:])
            cols.append(lines[j][2] + ws)
            j += 1
        last_text = lines[j - 1 - len(tail)][0]
        text_lines[-1], block_id = _take_id(text_lines[-1].rstrip())
        cont = self._line(lines[i + 1][0])[: cols[1]] if len(cols) > 1 else raw_line[:base]
        block = _block(0, "heading" if level else "paragraph", _join(text_lines), block_id, depth, level=level,
                      start=lineno, end=lines[j - 1][0] + 1, parent=parent)
        self._add(_Raw(block, lineno, lines[j - 1][0] + 1, raw_line[: cols[0]], cont, [], tail,
                       text_lines, last_text, container, indent, 0))
        return j

    def _indented_code(self, lines, i, rel, depth, parent, container) -> int:
        j = i
        last = i
        while j < len(lines):
            t = lines[j][1]
            if t.strip():
                if _indent(t) - rel < 4:
                    break
                last = j
            j += 1
        texts = []
        for x in range(i, last + 1):
            t = lines[x][1]
            texts.append(t[_strip_cols(t, rel + 4):])
        lineno = lines[i][0]
        block = _block(0, "code", "\n".join(texts), None, depth, start=lineno, end=lines[last][0] + 1, parent=parent)
        self._add(_Raw(block, lineno, lines[last][0] + 1, "", "", [], [], texts, None, container, "", 0))
        return last + 1

    def _fence(self, lines, i, rel, fence, depth, parent, container) -> int:
        lineno = lines[i][0]
        fence_indent = len(fence.group(1))
        mark = fence.group(2)
        j = i + 1
        texts: list[str] = []
        closed = False
        while j < len(lines):
            t = lines[j][1]
            tk = t[_strip_cols(t, rel):]
            close = re.match(r"^ {0,3}(" + re.escape(mark[0]) + "{" + str(len(mark)) + r",})[ \t]*$", tk)
            if close:
                closed = True
                break
            texts.append(tk[_strip_cols(tk, fence_indent):])
            j += 1
        end = j if closed else j - 1
        last_line = lines[end][0] if end >= i else lineno
        block = _block(0, "code", "\n".join(texts), None, depth, start=lineno, end=last_line + 1, parent=parent)
        tail = [self._line(lines[j][0])] if closed else []
        self._add(_Raw(block, lineno, last_line + 1, "", "", [self._line(lineno)], tail, texts, None,
                       container, "", 0))
        return (j + 1) if closed else j

    def _quote(self, lines, i, rel, depth, parent, container) -> int:
        inner: list[tuple[int, str, int]] = []
        j = i
        while j < len(lines):
            lineno, t, off = lines[j]
            k = _strip_cols(t, rel)
            q = _QUOTE_RE.match(t[k:])
            if not q:
                break
            cut = k + q.end()
            inner.append((lineno, t[cut:], off + cut))
            j += 1
        first_no, first_text, first_off = inner[0]
        raw_line = self._line(first_no)
        prefix = raw_line[:first_off]
        callout = _CALLOUT_RE.match(first_text)
        if callout:
            icon = callout.group(1) or ""
            block_id = None
            idm = _CALLOUT_ID_RE.search(icon)
            if idm:
                block_id = idm.group(1)
                icon = icon[: idm.start()]
            icon_at = raw_line.find(icon, first_off) if icon else len(raw_line.rstrip())
            head = raw_line[:icon_at] if icon else raw_line.rstrip() + " "
            block = _block(0, "callout", icon, block_id, depth, start=first_no, end=first_no + 1, parent=parent)
            index = self._add(_Raw(block, first_no, first_no + 1, head, "", [], [], [icon], first_no,
                                   container, "", 0))
            self._parse(inner[1:], depth + 1, index, prefix)
            return j
        texts = [t for _, t, _ in inner]
        texts[-1], block_id = _take_id(texts[-1].rstrip())
        cont = self._line(inner[1][0])[: inner[1][2]] if len(inner) > 1 else prefix
        block = _block(0, "quote", _join(texts), block_id, depth, start=first_no, end=inner[-1][0] + 1, parent=parent)
        self._add(_Raw(block, first_no, inner[-1][0] + 1, prefix, cont, [], [], texts, inner[-1][0],
                       container, "", 0))
        return j


def _block(index: int, kind: str, text: str, block_id: str | None, depth: int, **attrs: Any) -> Block:
    block = Block(index, kind, text, block_id, depth)
    for key, value in attrs.items():
        setattr(block, key, value)
    return block


def _join(text_lines: list[str]) -> str:
    lines = list(text_lines)
    if lines:
        lines[-1] = lines[-1].rstrip()
    return "\n".join(lines)


def _parse_raw(body: str) -> list[_Raw]:
    return _Parser(body).parse()


def parse_blocks(body: str) -> list[Block]:
    """The blocks of a page body (see the module docstring)."""
    return [raw.block for raw in _parse_raw(body)]


# ---------------------------------------------------------------- reading and writing

def read_page(path: Path) -> Page:
    """Parse a page file into frontmatter, body and blocks."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    return page_from_text(text, path)


def page_from_text(text: str, path: Path | None = None) -> Page:
    """A Page from a file's text (for the writer's `PUT /api/page`, before it is written)."""
    _, yaml_text, body = split_frontmatter(text)
    frontmatter = parse_frontmatter(yaml_text)
    page_id = frontmatter.get("id")
    return Page(
        id=page_id if isinstance(page_id, str) else "",
        path=Path(path) if path is not None else Path(),
        frontmatter=frontmatter,
        body=body,
        blocks=parse_blocks(body),
    )


def write_page(path: Path, frontmatter: dict, body: str) -> None:
    """Write a page file, atomically.

    When `frontmatter` equals the file's current frontmatter, its text is kept
    byte for byte; otherwise only the keys that changed are rewritten, so the
    order, comments and quoting of the rest survive.

    When the write creates the page, or changes its `in` (or its id or
    title, which its context's `items.yaml` lists), the `items.yaml` of each
    context it leaves or joins is rebuilt (`layout.refresh_items`; nothing on
    the old layout, or for a file outside the principal's tree).
    """
    path = Path(path)
    before = read_frontmatter(path) if path.is_file() else None
    _write_text(path, _frontmatter_text(path, frontmatter) + body)
    _refresh_links(path, before, frontmatter)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------- block ids

def _new_block_id(taken: set[str]) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    while True:
        candidate = "".join(secrets.choice(alphabet) for _ in range(4))
        if candidate not in taken and not candidate.isdigit():
            return candidate


def _with_id(line: str, block_id: str) -> str:
    stripped = line.rstrip()
    if stripped.endswith("\\"):
        stripped = stripped[:-1].rstrip()
    return f"{stripped} ^{block_id}"


def ensure_block_id(page: Page, index: int) -> tuple[str, str]:
    """Give block `index` an id if it has none: (new body, id). The file is not written."""
    raws = _parse_raw(page.body)
    if not 0 <= index < len(raws):
        raise IndexError(f"page has no block {index} ({len(raws)} blocks)")
    raw = raws[index]
    if raw.block.block_id:
        return page.body, raw.block.block_id
    if raw.block.kind in _NO_ID_KINDS or raw.id_line is None:
        raise ValueError(f"a {raw.block.kind} block cannot carry an id")
    block_id = _new_block_id({r.block.block_id for r in raws if r.block.block_id})
    lines = page.body.split("\n")
    line = lines[raw.id_line]
    cr = "\r" if line.endswith("\r") else ""
    lines[raw.id_line] = _with_id(line.rstrip("\r"), block_id) + cr
    return "\n".join(lines), block_id


def find_block(page: Page, block_id: str) -> Block | None:
    """The first block of the page with this id."""
    return next((b for b in page.blocks if b.block_id == block_id), None)


# ---------------------------------------------------------------- in, and where pages live

NOW_PREFIX = "page.now-"
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _old_layout() -> bool:
    """True on the old layout (and when no Jah can be read), where a page's contexts may be in `about`."""
    try:
        import layout

        return layout.version() == "v0"
    except (SystemExit, OSError):
        return True


def about_map(page: Page) -> dict:
    """The page's `in` as a map: context id -> 'all' or a list of block ids.

    `in` may be a list of context ids (each `all`) or a map. On the old
    layout a page with no `in` is read through `about`, its field before the
    storage switch. A page with neither gives {} (it belongs to personal).
    """
    frontmatter = page.frontmatter if isinstance(getattr(page, "frontmatter", None), dict) else {}
    if "in" in frontmatter:
        raw = frontmatter.get("in")
    elif _old_layout():
        raw = frontmatter.get("about")
    else:
        raw = None
    if isinstance(raw, str):
        raw = [raw]
    if isinstance(raw, list):
        return {key: "all" for key in dict.fromkeys(raw) if isinstance(key, str) and key}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not key:
            continue
        if value == "all" or value is True:
            out[key] = "all"
        elif isinstance(value, str) and BLOCK_ID_RE.fullmatch(value):
            out[key] = [value]
        elif isinstance(value, list):
            ids = [str(v) for v in value if isinstance(v, str) and BLOCK_ID_RE.fullmatch(v)]
            out[key] = ids
    return out


def page_dirs(principal: str | None = None) -> list[Path]:
    """Every declared page collection: the page home first, then any other (`layout.collections("page")`).

    On the old layout: personal's Now and pages, each project's pages. For a
    principal other than the active one, the id index's walk of its declarations.
    """
    import env
    import layout

    if principal is not None and principal != env.active_principal():
        from addresses.index import scan_index

        return list(scan_index(principal).page_dirs)
    return layout.collections("page")


def now_id(day: date | None = None) -> str:
    """The id of a day's Now page, `page.now-<YYYY-MM-DD>` (today by `env.now()` when not given)."""
    if day is None:
        import env

        day = env.now().date()
    return f"{NOW_PREFIX}{day.isoformat()}"


def is_now(page_id: object) -> bool:
    """True for a Now page's id (it starts with `page.now-`)."""
    return isinstance(page_id, str) and page_id.startswith(NOW_PREFIX) and len(page_id) > len(NOW_PREFIX)


def _instance_pattern(folder: Path) -> str:
    from addresses.index import read_yaml

    return str(read_yaml(folder / "instance.yaml").get("instances") or "")


def _personal() -> tuple[str, Path] | None:
    """The personal context (id, folder): the first context whose type is personal."""
    import layout
    from addresses.index import read_yaml

    found = layout.contexts()
    for cid, folder in found:
        if str(read_yaml(folder / "instance.yaml").get("type") or "").removeprefix("type.") == "personal":
            return cid, folder
    return found[0] if found else None


def page_path(page_id: str) -> Path | None:
    """Where the page with this id lives, or would be created: None when no collection can hold it.

    An existing page is where the id index finds it. A new one goes to the
    page home (new layout): `<id without "page.">.md`, Now pages as
    `now-<YYYY-MM-DD>.md`. On the old layout a Now page goes to personal's
    dated page collection (`instances: "<YYYY-MM-DD>.md"`) as
    `<YYYY-MM-DD>.md`, and any other page to personal's other page collection.
    """
    import layout
    from addresses.index import resolve_id

    if not isinstance(page_id, str) or not page_id.startswith("page.") or not is_instance_id(page_id):
        raise ValueError(f"not a page id: {page_id!r}")
    found = resolve_id(page_id)
    if found is not None:
        return found
    name = page_id.removeprefix("page.")
    home = layout.store_for("page")
    if home is not None:
        return home / f"{name}.md"
    personal = _personal()
    if personal is None:
        return None
    day = page_id.removeprefix(NOW_PREFIX) if is_now(page_id) else None
    for folder in layout.collections("page"):
        owner = layout.owner_of(folder)
        if owner is None or owner[1] != personal[1]:
            continue
        dated = _instance_pattern(folder).startswith("<YYYY-MM-DD>")
        if day is not None and dated and _DATE_RE.fullmatch(day):
            return folder / f"{day}.md"
        if day is None and not dated:
            return folder / f"{name}.md"
    return None


def _listing(path: Path, frontmatter: dict | None) -> tuple | None:
    """What a context's items.yaml shows of a page: (id, title, its contexts)."""
    import layout

    if frontmatter is None:
        return None
    return frontmatter.get("id"), frontmatter.get("title"), tuple(layout.membership(frontmatter, path))


def _refresh_links(path: Path, before: dict | None, after: dict) -> None:
    """Rebuild the items.yaml of each context a page joins or leaves, when its listing changed (new layout)."""
    import env
    import layout

    try:
        root = env.principal_root().resolve()
        inside = root in path.resolve().parents
    except (SystemExit, OSError):
        return
    if not inside or layout.version() != "v1":
        return
    old, new = _listing(path, before), _listing(path, after if isinstance(after, dict) else {})
    if old == new:
        return
    personal = _personal()
    contexts: list[str] = []
    for listing in (old, new):
        if listing is None:
            continue
        ids = list(listing[2]) or ([personal[0]] if personal else [])
        contexts += [cid for cid in ids if cid not in contexts]
    for cid in contexts:
        try:
            layout.refresh_items(cid)
        except OSError:
            continue  # the page is written; validate-structure reports the stale items.yaml


# ---------------------------------------------------------------- diff

def page_target(page: Page) -> str:
    """The address target for a page: its id, else its path from the principal root."""
    if page.id:
        return page.id
    if not Path(page.path).name:
        raise ValueError("a page needs an id or a path to be addressed")
    try:
        from env import principal_root

        return Path(page.path).resolve().relative_to(principal_root().resolve()).as_posix()
    except (ValueError, OSError, SystemExit):
        return Path(page.path).name


def _span(body: str, block: Block) -> tuple[int, int]:
    lines = body.split("\n")
    start = sum(len(line) + 1 for line in lines[: block.start])
    end = start + sum(len(line) + 1 for line in lines[block.start: block.end]) - 1
    return start, max(start, end)


def _block_at(target: str, page: Page, block: Block) -> str:
    if block.block_id:
        return format_address(Address(target, block=block.block_id))
    start, end = _span(page.body, block)
    return format_address(Address(target, start=start, end=end))


def _own_md(raw: _Raw, body_lines: list[str]) -> str:
    """A block's own markdown: its lines without the container prefix, its indentation or its id."""
    out = []
    for n in range(raw.first, raw.last):
        line = body_lines[n].rstrip("\r")
        if raw.container and line.startswith(raw.container.rstrip()):
            q = _QUOTE_RE.match(line)
            line = line[q.end():] if q else line
        out.append(line)
    if raw.indent and out:
        width = len(raw.indent)
        out = [line[_strip_cols(line, width):] for line in out]
    if raw.block.block_id and raw.id_line is not None:
        k = raw.id_line - raw.first
        if 0 <= k < len(out):
            out[k] = _take_id(out[k].rstrip())[0]
    return "\n".join(out)


def _shape(b: Block) -> tuple:
    return (b.kind, b.checked, b.level)


def _signature(b: Block) -> tuple:
    return (b.kind, b.checked, b.level, b.text)


def _lis(seq: list[int]) -> set[int]:
    """Positions in `seq` that form a longest increasing subsequence."""
    if not seq:
        return set()
    tails: list[int] = []
    tails_at: list[int] = []
    prev = [-1] * len(seq)
    import bisect

    for i, value in enumerate(seq):
        k = bisect.bisect_left(tails, value)
        if k == len(tails):
            tails.append(value)
            tails_at.append(i)
        else:
            tails[k] = value
            tails_at[k] = i
        prev[i] = tails_at[k - 1] if k > 0 else -1
    out = set()
    i = tails_at[-1]
    while i >= 0:
        out.add(i)
        i = prev[i]
    return out


def _heaviest_increasing(values: list[int], weights: list[int]) -> set[int]:
    """Positions of the increasing subsequence of `values` (distinct) with the largest total weight."""
    n = len(values)
    if not n:
        return set()
    rank = {v: r + 1 for r, v in enumerate(sorted(values))}
    tree: list[tuple[int, int]] = [(0, -1)] * (n + 1)
    best = [0] * n
    prev = [-1] * n
    for i, value in enumerate(values):
        r = rank[value] - 1
        top = (0, -1)
        while r > 0:
            if tree[r][0] > top[0]:
                top = tree[r]
            r -= r & -r
        best[i] = top[0] + weights[i]
        prev[i] = top[1]
        r = rank[value]
        while r <= n:
            if best[i] > tree[r][0]:
                tree[r] = (best[i], i)
            r += r & -r
    i = max(range(n), key=lambda k: (best[k], -k))
    out = set()
    while i >= 0:
        out.add(i)
        i = prev[i]
    return out


def _moved(old: list[Block], new: list[Block], pairs: dict[int, int]) -> set[int]:
    """Old indexes of blocks that changed place: a new parent, or a new order among their siblings.

    A block that keeps its parent and its order among its siblings did not
    move, even when its parent did: it was carried. Among siblings, the
    blocks that stay are the heaviest in-order set, each weighing its subtree,
    so dragging one line past a long item moves the line, not the item.
    """
    def same_parent(o: int) -> bool:
        op, np_ = old[o].parent, new[pairs[o]].parent
        return (op is None and np_ is None) or (op is not None and np_ is not None and pairs.get(op) == np_)

    # Each block weighs itself and the descendants that came along with it.
    size = [1] * len(old)
    for b in reversed(old):
        if b.parent is not None and b.index in pairs and same_parent(b.index):
            size[b.parent] += size[b.index]
    def settle(groups: dict[int | None, list[int]]) -> set[int]:
        out: set[int] = set()
        for members in groups.values():
            members.sort(key=lambda o: pairs[o])
            keep = _heaviest_increasing(members, [size[o] for o in members])
            out.update(o for k, o in enumerate(members) if k not in keep)
        return out

    moved: set[int] = set()
    groups: dict[int | None, list[int]] = {}
    reparented: list[int] = []
    for o, nw in pairs.items():
        if same_parent(o):
            groups.setdefault(new[nw].parent, []).append(o)
        else:
            moved.add(o)
            reparented.append(o)
    moved |= settle(groups)
    # Left behind: a block whose parent moved away without it, at the same depth,
    # now under the block above. If it is still in order there, it did not move.
    left = [o for o in reparented
            if old[o].depth == new[pairs[o]].depth and old[o].parent is not None and old[o].parent in moved]
    if left:
        regroup: dict[int | None, list[int]] = {}
        for o, nw in pairs.items():
            if o not in moved or o in left:
                regroup.setdefault(new[nw].parent, []).append(o)
        still = settle(regroup)
        moved -= {o for o in left if o not in still}
    return moved


def _similarity(a: Block, b: Block) -> float:
    if not a.text and not b.text:
        return 1.0 if a.kind == b.kind else 0.5
    return difflib.SequenceMatcher(None, a.text, b.text, autojunk=False).ratio()


def _match(old: list[Block], new: list[Block]) -> dict[int, int]:
    """old index -> new index: by id, then by position and text."""
    pairs: dict[int, int] = {}
    new_by_id: dict[str, int] = {}
    for b in new:
        if b.block_id and b.block_id not in new_by_id:
            new_by_id[b.block_id] = b.index
    old_ids = set()
    for b in old:
        if b.block_id and b.block_id not in old_ids:
            old_ids.add(b.block_id)
            if b.block_id in new_by_id:
                pairs[b.index] = new_by_id[b.block_id]
    both_ids = old_ids & set(new_by_id)

    def free_old(b: Block) -> bool:
        return b.index not in pairs and not (b.block_id in both_ids)

    taken = set(pairs.values())

    def free_new(b: Block) -> bool:
        return b.index not in taken and not (b.block_id in both_ids)

    # Same text, in order.
    rest_old = [b for b in old if free_old(b)]
    rest_new = [b for b in new if free_new(b)]
    matcher = difflib.SequenceMatcher(None, [_signature(b) for b in rest_old], [_signature(b) for b in rest_new],
                                      autojunk=False)
    for blk in matcher.get_matching_blocks():
        for k in range(blk.size):
            o, nw = rest_old[blk.a + k], rest_new[blk.b + k]
            pairs[o.index] = nw.index
            taken.add(nw.index)
    # Same text, out of order (a dragged block without an id).
    waiting: dict[tuple, list[int]] = {}
    for b in new:
        if free_new(b):
            waiting.setdefault(_signature(b), []).append(b.index)
    for b in old:
        if free_old(b):
            queue = waiting.get(_signature(b))
            if queue:
                nw = queue.pop(0)
                pairs[b.index] = nw
                taken.add(nw)
    # By position, between blocks that stayed in order.
    ordered = sorted(pairs.items())
    stable = _lis([nw for _, nw in ordered])
    anchors = [(-1, -1)] + [ordered[k] for k in sorted(stable)] + [(len(old), len(new))]
    for (o0, n0), (o1, n1) in zip(anchors, anchors[1:]):
        gap_old = [b for b in old[o0 + 1: o1] if free_old(b)]
        gap_new = [b for b in new[n0 + 1: n1] if free_new(b)]
        if not gap_old or not gap_new:
            continue
        if len(gap_old) == len(gap_new):
            for a, b in zip(gap_old, gap_new):
                pairs[a.index] = b.index
                taken.add(b.index)
            continue
        for a, b in _align(gap_old, gap_new):
            pairs[a.index] = b.index
            taken.add(b.index)
    return pairs


def _align(old: list[Block], new: list[Block], threshold: float = 0.5) -> list[tuple[Block, Block]]:
    """In-order pairs of similar blocks (a small weighted LCS)."""
    m, n = len(old), len(new)
    score = [[0.0] * (n + 1) for _ in range(m + 1)]
    for i in range(m - 1, -1, -1):
        for j in range(n - 1, -1, -1):
            best = max(score[i + 1][j], score[i][j + 1])
            sim = _similarity(old[i], new[j])
            if sim >= threshold:
                best = max(best, sim + score[i + 1][j + 1])
            score[i][j] = best
    out = []
    i = j = 0
    while i < m and j < n:
        sim = _similarity(old[i], new[j])
        if sim >= threshold and abs(score[i][j] - (sim + score[i + 1][j + 1])) < 1e-9:
            out.append((old[i], new[j]))
            i += 1
            j += 1
        elif score[i + 1][j] >= score[i][j + 1]:
            i += 1
        else:
            j += 1
    return out


def _frontmatter_acts(target: str, old: dict, new: dict) -> list[dict]:
    acts: list[dict] = []
    if old.get("title") != new.get("title"):
        acts.append({"op": "rename", "at": target, "before": old.get("title"), "after": new.get("title")})
    for key in list(old) + [k for k in new if k not in old]:
        if key in ("id", "title") or not isinstance(key, str) or not FIELD_NAME_RE.fullmatch(key):
            continue
        if old.get(key) != new.get(key):
            acts.append({"op": "edit", "at": f"{target}#{key}", "before": old.get(key), "after": new.get(key)})
    return acts


def diff_blocks(before: Page | None, after: Page) -> list[dict]:
    """Act fields for `insert`, `edit`, `move`, `delete` between two versions of a page.

    Blocks are matched by id, then by text and position, so a dragged block
    is one `move` and a changed line is one `edit`. See the module docstring
    for the fields of each act. The caller adds `actor`, `via` and the rest.
    """
    if after.id or before is None or not before.id:
        target = page_target(after)
    else:
        target = page_target(before)
    new_raws = _parse_raw(after.body)
    new_lines = after.body.split("\n")
    new_blocks = [r.block for r in new_raws]

    def insert(raw: _Raw) -> dict:
        b = raw.block
        return {"op": "insert", "at": _block_at(target, after, b), "after": b.text,
                "index": b.index, "depth": b.depth, "md": _own_md(raw, new_lines)}

    if before is None:
        acts = [{"op": "create", "at": target,
                 "after": {k: v for k, v in after.frontmatter.items() if k != "id"}}]
        return acts + [insert(r) for r in new_raws]

    old_raws = _parse_raw(before.body)
    old_lines = before.body.split("\n")
    old_blocks = [r.block for r in old_raws]
    acts = _frontmatter_acts(target, before.frontmatter, after.frontmatter)

    pairs = _match(old_blocks, new_blocks)
    moved = _moved(old_blocks, new_blocks, pairs)

    deletes = []
    for b in old_blocks:
        if b.index not in pairs:
            raw = old_raws[b.index]
            deletes.append({"op": "delete", "at": _block_at(target, before, b), "before": b.text,
                            "index": b.index, "md": _own_md(raw, old_lines)})
    acts.extend(deletes)

    by_new = {nw: o for o, nw in pairs.items()}
    for nb in new_blocks:
        o = by_new.get(nb.index)
        if o is None:
            acts.append(insert(new_raws[nb.index]))
            continue
        ob = old_blocks[o]
        at = _block_at(target, after, nb)
        if o in moved:
            act = {"op": "move", "at": at, "before": ob.index, "after": nb.index}
            if ob.depth != nb.depth:
                act["depth_before"], act["depth_after"] = ob.depth, nb.depth
            acts.append(act)
        if _signature(ob) != _signature(nb):
            if _shape(ob) == _shape(nb):
                acts.append({"op": "edit", "at": at, "before": ob.text, "after": nb.text})
            else:
                acts.append({"op": "edit", "at": at, "before": _own_md(old_raws[o], old_lines),
                             "after": _own_md(new_raws[nb.index], new_lines)})
    return acts


# ---------------------------------------------------------------- apply

def _page_path(target: str) -> Path:
    if is_instance_id(target):
        from addresses.index import resolve_id

        path = resolve_id(target)
        if path is None:
            raise LookupError(f"no page with id {target}")
        return path
    from addresses.index import moved_path
    from env import principal_root

    path = principal_root() / target
    if not path.exists():
        moved = moved_path(target)
        if moved:
            return principal_root() / moved
    return path


def _locate(raws: list[_Raw], body: str, address: Address) -> _Raw:
    if address.block:
        for raw in raws:
            if raw.block.block_id == address.block:
                return raw
        raise LookupError(f"no block ^{address.block} in {address.target}")
    if address.start is not None:
        for raw in raws:
            start, end = _span(body, raw.block)
            if start == address.start and end == address.end:
                return raw
        for raw in raws:
            start, end = _span(body, raw.block)
            if start <= address.start < max(end, start + 1):
                return raw
        raise LookupError(f"no block at {address.start}-{address.end} in {address.target}")
    raise ValueError("a content act needs a block (#^id) or a range in its address")


def _render(raw: _Raw, text: str, block_id: str | None) -> list[str]:
    words = text.split("\n") if text else [""]
    lines = list(raw.pre)
    lines.append(raw.head + words[0])
    lines.extend(raw.cont + w for w in words[1:])
    if block_id:
        lines[-1] = _with_id(lines[-1], block_id)
    return lines + list(raw.tail)


def _render_md(md: str, container: str, indent: str, block_id: str | None) -> list[str]:
    words = md.split("\n") if md else [""]
    lines = [container + indent + words[0]]
    for w in words[1:]:
        lines.append(container + indent + w if w.strip() else container.rstrip())
    if block_id:
        parsed = _parse_raw("\n".join(words))
        if parsed and parsed[0].id_line is not None and parsed[0].block.kind not in _NO_ID_KINDS:
            k = min(parsed[0].id_line, len(lines) - 1)
            lines[k] = _with_id(lines[k], block_id)
    return lines


def _blank(container: str) -> str:
    return container.rstrip()


def _tight(a: _Raw | None, b: _Raw | None) -> bool:
    """Two list items in one container sit on adjacent lines."""
    return bool(a and b and a.container == b.container and a.block.kind in LIST_KINDS and b.block.kind in LIST_KINDS)


def _insert_lines(lines: list[str], at: int, new: list[str], before: _Raw | None, after: _Raw | None,
                  shape: _Raw | None, container: str) -> list[str]:
    """Insert `new` at line `at`, between the blocks `before` and `after`, with blank lines where they are needed."""
    head: list[str] = []
    tail: list[str] = []
    if before is not None and not _tight(before, shape):
        if at == 0 or lines[at - 1].strip() not in ("", ">"):
            head = [_blank(container)]
    if after is not None and not _tight(shape, after):
        if at >= len(lines) or lines[at].strip() not in ("", ">"):
            tail = [_blank(after.container)]
    return lines[:at] + head + new + tail + lines[at:]


def _callout_of(raws: list[_Raw], raw: _Raw) -> _Raw | None:
    """The callout whose inner lines hold this block."""
    parent = raw.block.parent
    while parent is not None and raws[parent].container == raw.container:
        parent = raws[parent].block.parent
    return raws[parent] if parent is not None else None


def _place(raws: list[_Raw], lines: list[str], index: int, depth: int) -> tuple[int, str, _Raw | None, _Raw | None]:
    """Where a block of this depth goes so that it becomes block `index`: (line, container, before, after)."""
    after_raw = raws[index] if index < len(raws) else None
    before_raw = raws[index - 1] if index > 0 else None
    if after_raw is not None and after_raw.container:
        holder = _callout_of(raws, after_raw)
        if before_raw is not None and (before_raw.container == after_raw.container or before_raw is holder):
            return after_raw.first, after_raw.container, before_raw, after_raw
    if before_raw is not None:
        if before_raw.block.kind == "callout" and depth > before_raw.block.depth:
            return before_raw.last, before_raw.container + "> ", before_raw, after_raw
        holder = _callout_of(raws, before_raw) if before_raw.container else None
        if holder is not None and depth > holder.block.depth:
            return before_raw.last, before_raw.container, before_raw, after_raw
    if after_raw is not None:
        return after_raw.first, after_raw.container, before_raw, after_raw
    at = len(lines)
    while at > 0 and not lines[at - 1].strip():
        at -= 1
    return at, "", before_raw, None


def _squeeze(lines: list[str]) -> list[str]:
    """Drop a blank line that follows another blank line of the same kind."""
    out: list[str] = []
    for line in lines:
        if out and not line.strip() and not out[-1].strip():
            continue
        if out and line.strip() == ">" and out[-1].strip() == ">":
            continue
        out.append(line)
    return out


def _fields_of(act: Act | dict) -> dict:
    if isinstance(act, Act):
        return dict(act.fields, op=act.op)
    if isinstance(act, dict):
        return dict(act)
    raise TypeError("apply_act takes an Act or a dict of act fields")


def apply_act(act: Act) -> None:
    """Apply an accepted content act to its page, as written.

    Takes an Act or a suggestion's `act` (a dict of fields with `op`). Content
    ops (`insert`, `edit`, `move`, `delete`) address a block by id or range; an
    `edit` at `page#<field>` changes a frontmatter key, and a `rename` the title.
    `before` must still match the page, else ValueError: the act is stale.
    """
    f = _fields_of(act)
    op = f.get("op")
    address = parse_address(str(f.get("at", "")))
    path = _page_path(address.target)
    page = read_page(path)
    frontmatter = dict(page.frontmatter)

    if op == "rename" and address.block is None and address.field is None:
        if f.get("before") is not None and frontmatter.get("title") != f.get("before"):
            raise ValueError("stale act: the title changed since")
        frontmatter["title"] = f.get("after")
        write_page(path, frontmatter, page.body)
        return
    if address.field is not None:
        if op != "edit":
            raise ValueError(f"{op} cannot address a field")
        if address.field == "about" and not _old_layout():
            raise ValueError("stale act: where a page belongs is its `in`")
        current = frontmatter.get(address.field)
        if current != f.get("before"):
            raise ValueError(f"stale act: {address.field} changed since")
        after, body = f.get("after"), page.body
        if address.field == "in":
            from pages.suggest import settle

            after, body = settle(page, f)  # a block named by its range gets its id now
        if after is None:
            frontmatter.pop(address.field, None)
        else:
            frontmatter[address.field] = after
        write_page(path, frontmatter, body)
        return

    body = page.body
    raws = _parse_raw(body)
    lines = body.split("\n")

    if op == "insert":
        index = f.get("index")
        if not isinstance(index, int) or isinstance(index, bool) or index < 0:
            index = len(raws)
        index = min(index, len(raws))
        depth = f.get("depth") if isinstance(f.get("depth"), int) else 0
        at, container, before_raw, after_raw = _place(raws, lines, index, depth)
        md = f.get("md") if isinstance(f.get("md"), str) else str(f.get("after") or "")
        shape_raws = _parse_raw(md)
        shape = shape_raws[0] if shape_raws else None
        if shape is not None:
            shape.container = container
        indent = _indent_for(raws, index, depth, container)
        new = _render_md(md, container, indent, address.block)
        lines = _insert_lines(lines, at, new, before_raw, after_raw, shape, container)
        if after_raw is None and (not lines or lines[-1] != ""):
            lines.append("")
        write_page(path, frontmatter, "\n".join(lines))
        return

    raw = _locate(raws, body, address)
    if op == "edit":
        before = f.get("before")
        after = f.get("after")
        if not isinstance(after, str):
            raise ValueError("a block edit needs after as text")
        own = _own_md(raw, lines)
        if before is None or before == raw.block.text:
            new = _render(raw, after, raw.block.block_id)
        elif before == own:
            new = _render_md(after, raw.container, raw.indent, raw.block.block_id)
        else:
            raise ValueError("stale act: the block changed since")
        lines[raw.first: raw.last] = new
        write_page(path, frontmatter, "\n".join(lines))
        return

    if op == "delete":
        before = f.get("before")
        if before is not None and before not in (raw.block.text, _own_md(raw, lines)):
            raise ValueError("stale act: the block changed since")
        del lines[raw.first: raw.last]
        write_page(path, frontmatter, "\n".join(_squeeze(lines)))
        return

    if op == "move":
        target_index = f.get("after")
        if not isinstance(target_index, int) or isinstance(target_index, bool):
            raise ValueError("a block move needs after as the block's new index")
        index = raw.block.index
        last = index
        while last + 1 < len(raws) and _descends(raws, last + 1, index):
            last += 1
        moved_lines = lines[raw.first: raws[last].last]
        depth_before, depth_after = f.get("depth_before"), f.get("depth_after")
        if isinstance(depth_before, int) and isinstance(depth_after, int) and depth_after != depth_before:
            moved_lines = _reindent(moved_lines, raw.container, (depth_after - depth_before) * 2)
        remaining = lines[: raw.first] + lines[raws[last].last:]
        rest = _parse_raw("\n".join(remaining))
        target_index = max(0, min(target_index, len(rest)))
        depth = depth_after if isinstance(depth_after, int) else raw.block.depth
        at, container, before_raw, after_raw = _place(rest, remaining, target_index, depth)
        while moved_lines and not moved_lines[-1].strip():
            moved_lines.pop()
        out = _insert_lines(remaining, at, moved_lines, before_raw, after_raw, raw, raw.container)
        out = _squeeze(out)
        if out and out[-1] != "" and body.endswith("\n"):
            out.append("")
        write_page(path, frontmatter, "\n".join(out))
        return

    raise ValueError(f"apply_act does not apply {op!r}")


def _descends(raws: list[_Raw], k: int, root: int) -> bool:
    parent = raws[k].block.parent
    while parent is not None:
        if parent == root:
            return True
        parent = raws[parent].block.parent
    return False


def _reindent(lines: list[str], container: str, delta: int) -> list[str]:
    out = []
    for line in lines:
        prefix = ""
        rest = line
        if container and line.startswith(container.rstrip()):
            q = _QUOTE_RE.match(line)
            if q:
                prefix, rest = line[: q.end()], line[q.end():]
        if not rest.strip():
            out.append(line)
        elif delta > 0:
            out.append(prefix + " " * delta + rest)
        else:
            out.append(prefix + rest[_strip_cols(rest, -delta):])
    return out


def _indent_for(raws: list[_Raw], index: int, depth: int, container: str) -> str:
    """Indentation for a new block of this depth at `index`: a neighbour's, or its parent's content column."""
    for k in range(index - 1, -1, -1):
        raw = raws[k]
        if raw.container != container:
            continue
        if raw.block.depth == depth:
            return raw.indent
        if raw.block.depth < depth and raw.block.kind in LIST_KINDS:
            return " " * raw.col
        if raw.block.depth < depth:
            break
    return ""
