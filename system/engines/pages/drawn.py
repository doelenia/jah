#!/usr/bin/env python3
"""A block's text as an interface draws it, and the words an address's range names.

A range within a block (`page.x#^k3f9:4-14`) counts the block's text **as
drawn** (system/agent/interface.md §2): emphasis marks, code ticks, link
targets, images and backslashes are not drawn, so they are not counted; a line
break inside the block counts as one character. The browser counts the same way
(`system/interface/web/src/shell/ranges.ts`). `Block.text` keeps the markdown,
so slicing it by such a range gives the wrong words as soon as a mark comes
first; use `drawn_text` or `range_text`.

`drawn_text` follows markdown-it as the web app configures it
(`web/src/markdown/md.ts`: CommonMark inline rules, `~~strike~~`, no HTML).
`system/tests/fixtures/drawn.json` holds cases both sides are tested on. One
case is left out: a reference link (`[text][ref]`) stays as written, since its
definition is another block.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from addresses.grammar import Address

INLINE_KINDS = frozenset({"heading", "paragraph", "bullet", "ordered", "todo", "quote"})

_PUNCT = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
_ENTITY_RE = re.compile(r"&(?:#[xX][0-9a-fA-F]{1,6}|#[0-9]{1,7}|[A-Za-z][A-Za-z0-9]{1,31});")
_AUTOLINK_RE = re.compile(r"<([A-Za-z][A-Za-z0-9+.\-]{1,31}:[^<>\x00-\x20]*)>")
_AUTOMAIL_RE = re.compile(
    r"<([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*)>"
)
_SPACE = " \t\n"


@dataclass
class _Run:
    """Emphasis characters not matched yet: `count` of them are still text."""

    char: str
    count: int
    length: int
    opens: bool
    closes: bool


@dataclass
class _Bracket:
    image: bool
    active: bool = True


def drawn_text(source: str) -> str:
    """A block's inline markdown (`Block.text`) as the words an interface draws."""
    out: list[Any] = []  # str, _Run, _Bracket
    brackets: list[int] = []  # places in `out` of the open brackets
    i, n = 0, len(source)
    while i < n:
        ch = source[i]
        if ch == "\\" and i + 1 < n and source[i + 1] in _PUNCT:
            out.append(source[i + 1])
            i += 2
        elif ch == "\n" or (ch == "\\" and i + 1 < n and source[i + 1] == "\n"):
            if ch == "\n" and out and isinstance(out[-1], str):
                out[-1] = out[-1].rstrip(" ")
            i += 1 if ch == "\n" else 2
            while i < n and source[i] in " \t":
                i += 1
            out.append("\n")
        elif ch == "`":
            i = _code(source, i, out)
        elif ch == "&" and (m := _ENTITY_RE.match(source, i)):
            out.append(html.unescape(m[0]))
            i = m.end()
        elif ch == "<" and (m := _AUTOLINK_RE.match(source, i) or _AUTOMAIL_RE.match(source, i)):
            out.append(m[1])
            i = m.end()
        elif ch in "*_~":
            j = i
            while j < n and source[j] == ch:
                j += 1
            opens, closes = _flanking(source, i, j, ch)
            if ch == "~" and j - i < 2:
                out.append(source[i:j])
            else:
                out.append(_Run(ch, j - i, j - i, opens, closes))
            i = j
        elif ch == "[" or (ch == "!" and i + 1 < n and source[i + 1] == "["):
            brackets.append(len(out))
            out.append(_Bracket(image=ch == "!"))
            i += 2 if ch == "!" else 1
        elif ch == "]" and brackets:
            at = brackets.pop()
            opener: _Bracket = out[at]
            end = _link_end(source, i + 1) if opener.active else None
            if end is None:
                out[at] = "![" if opener.image else "["
                out.append("]")
                i += 1
                continue
            inner = "" if opener.image else _flat(out[at + 1:])  # an image draws no words
            out[at:] = [inner]
            if not opener.image:  # a link holds no link
                for k in brackets:
                    if not out[k].image:
                        out[k].active = False
            i = end
        else:
            j = i + 1
            while j < n and source[j] not in "\\\n`&<*_~[]!":
                j += 1
            if out and isinstance(out[-1], str):
                out[-1] += source[i:j]
            else:
                out.append(source[i:j])
            i = j
    return _flat(out)


def _code(source: str, i: int, out: list[Any]) -> int:
    """A code span at `i`: its text, or the ticks themselves when nothing closes them. Returns where it ends."""
    j = i
    while j < len(source) and source[j] == "`":
        j += 1
    ticks = j - i
    for m in re.compile(r"`+").finditer(source, j):
        if len(m[0]) == ticks:
            text = source[j: m.start()].replace("\n", " ")
            if len(text) > 2 and text[0] == text[-1] == " " and text.strip(" "):
                text = text[1:-1]
            out += [text, ""]  # kept apart: a line break trims text before it, never code
            return m.end()
    out.append(source[i:j])
    return j


def _is_punct(ch: str) -> bool:
    return ch in _PUNCT or unicodedata.category(ch)[0] in "PS"


def _flanking(source: str, i: int, j: int, ch: str) -> tuple[bool, bool]:
    """Whether the run `source[i:j]` may open and may close emphasis (CommonMark, left and right flanking)."""
    before = source[i - 1] if i else " "
    after = source[j] if j < len(source) else " "
    space_before, space_after = before.isspace(), after.isspace()
    punct_before, punct_after = _is_punct(before), _is_punct(after)
    left = not space_after and (not punct_after or space_before or punct_before)
    right = not space_before and (not punct_before or space_after or punct_after)
    if ch == "_":
        return left and (not right or punct_before), right and (not left or punct_after)
    return left, right


def _link_end(source: str, i: int) -> int | None:
    """Where `(destination "title")` starting at `i` ends, or None when it is not one."""
    n = len(source)
    if i >= n or source[i] != "(":
        return None

    def skip(k: int) -> int:
        while k < n and source[k] in _SPACE:
            k += 1
        return k

    i = skip(i + 1)
    if i < n and source[i] == "<":
        i += 1
        while i < n and source[i] != ">":
            if source[i] in "<\n":
                return None
            i += 2 if source[i] == "\\" else 1
        if i >= n:
            return None
        i += 1
    else:
        depth = 0
        while i < n and not (source[i] in _SPACE or ord(source[i]) < 0x20):
            if source[i] == "\\" and i + 1 < n and source[i + 1] in _PUNCT:
                i += 2
                continue
            if source[i] == "(":
                depth += 1
            elif source[i] == ")":
                if depth == 0:
                    break
                depth -= 1
            i += 1
        if depth:
            return None
    after = skip(i)
    if after > i and after < n and source[after] in "\"'(":
        close = ")" if source[after] == "(" else source[after]
        k = after + 1
        while k < n and source[k] != close:
            k += 2 if source[k] == "\\" else 1
        if k >= n:
            return None
        after = skip(k + 1)
    return after + 1 if after < n and source[after] == ")" else None


def _flat(items: list[Any]) -> str:
    """The items' words, with matched emphasis marks gone (CommonMark's delimiter rules)."""
    runs = [x for x in items if isinstance(x, _Run)]
    c = 0
    while c < len(runs):
        closer = runs[c]
        while closer.closes and closer.count:
            o = c - 1
            while o >= 0 and not _pairs(runs[o], closer):
                o -= 1
            if o < 0:
                break
            opener = runs[o]
            used = 2 if closer.char == "~" or (opener.count >= 2 and closer.count >= 2) else 1
            opener.count -= used
            closer.count -= used
            for between in runs[o + 1: c]:  # marks inside a pair match nothing outside it
                between.opens = between.closes = False
        c += 1
    parts = []
    for x in items:
        if isinstance(x, _Run):
            parts.append(x.char * x.count)
        elif isinstance(x, _Bracket):
            parts.append("![" if x.image else "[")
        else:
            parts.append(x)
    return "".join(parts)


def _pairs(opener: _Run, closer: _Run) -> bool:
    if opener.char != closer.char or not opener.opens or not opener.count:
        return False
    if closer.char == "~":
        return opener.count >= 2 and closer.count >= 2
    if (opener.closes or closer.opens) and (opener.length + closer.length) % 3 == 0:
        return opener.length % 3 == 0 and closer.length % 3 == 0
    return True


def block_text(block: Any) -> str:
    """A `Block`'s text as drawn; code, rules and raw blocks are drawn as written."""
    return drawn_text(block.text) if block.kind in INLINE_KINDS else block.text


def range_text(page: Any, address: Address) -> str | None:
    """The words an address names in a `Page`: a block, or a range in it (as drawn) or in the body.

    None when the page has no such block, or the range runs past its text.
    """
    if address.block is not None:
        from pages.lib import find_block

        block = find_block(page, address.block)
        if block is None:
            return None
        text = block_text(block)
    else:
        text = page.body
    if address.start is None or address.end is None:
        return text
    return text[address.start: address.end] if address.end <= len(text) else None
