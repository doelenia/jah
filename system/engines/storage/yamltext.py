#!/usr/bin/env python3
"""Edit block-style YAML as text, keeping every line the edit does not touch.

The migration changes a few keys in files the principal wrote (instance.yaml,
type.yaml, rule files, page frontmatter). Re-dumping them would lose comments,
quoting and order, so each change here is a line edit. Every edit is checked:
`apply_edits` also applies the same edits to the parsed data, and the edited
text must parse to exactly that. When it does not (a layout these helpers do
not read), the result is the parsed data dumped again, and the caller is told.

An edit is a JSON-able dict, so a plan can carry it and `apply` can run it again:

    {"op": "delete",  "path": [...]}                       remove an entry
    {"op": "rename",  "path": [...], "to": key}            rename a key, keep its value
    {"op": "replace", "path": [...], "text": block}        replace an entry by a block (same place)
    {"op": "set",     "path": [...], "value": flow}        set a key's value (one line)
    {"op": "insert_after",  "path": [...], "text": block}  add entries after an entry
    {"op": "insert_before", "path": [...], "text": block}  add entries before an entry
    {"op": "append",  "path": [...], "text": block}        add entries at the end of a mapping ([] = top)
    {"op": "set_child", "path": [...], "key": k, "value": flow}   set or add one child key
    {"op": "substitute", "path": [...], "old": s, "new": s}       replace text inside an entry's strings
    {"op": "values", "map": {old: new}}                     replace whole scalar values anywhere

`path` is a list of mapping keys from the top. `block` is YAML text at
indentation 0 (it is indented to the entry's level); `flow` is a one-line YAML value.
"""

from __future__ import annotations

import copy
import re
from typing import Any

import yaml

_KEY = re.compile(r"^(?P<ind> *)(?P<key>\"[^\"]*\"|'[^']*'|[^\s:#\"'\-][^:#]*?|-[^\s:#][^:#]*?) *:(?= |$)")
_FRONT = "---"


class EditError(Exception):
    """An edit names an entry that is not there."""


# ---------------------------------------------------------------- line helpers


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _blank(line: str) -> bool:
    text = line.strip()
    return not text or text.startswith("#")


def _key_of(line: str) -> tuple[int, str] | None:
    m = _KEY.match(line.rstrip("\r\n"))
    if not m:
        return None
    key = m.group("key").strip()
    if len(key) >= 2 and key[0] == key[-1] and key[0] in "\"'":
        key = key[1:-1]
    return len(m.group("ind")), key


def _value_text(line: str) -> str:
    m = _KEY.match(line.rstrip("\r\n"))
    return line[m.end():].strip() if m else ""


def _newline(lines: list[str]) -> str:
    for line in lines:
        if line.endswith("\r\n"):
            return "\r\n"
    return "\n"


def _span(lines: list[str], i: int) -> int:
    """The end (exclusive) of the entry whose key is on line i: deeper lines, and a block
    sequence written at the key's own indent; trailing blank and comment lines excluded."""
    ind = _indent(lines[i])
    empty_value = _value_text(lines[i]) == "" or _value_text(lines[i]).startswith("#")
    last = i
    j = i + 1
    while j < len(lines):
        line = lines[j]
        if _blank(line):
            j += 1
            continue
        lind = _indent(line)
        if lind > ind or (lind == ind and empty_value and line.lstrip(" ").startswith("- ")):
            last = j
            j += 1
            continue
        break
    return last + 1


def _child_indent(lines: list[str], start: int, end: int) -> int | None:
    for j in range(start, end):
        if not _blank(lines[j]):
            return _indent(lines[j])
    return None


def _find(lines: list[str], path: list[str]) -> tuple[int, int]:
    """(line, end) of the entry at `path`."""
    start, end, ind = 0, len(lines), _child_indent(lines, 0, len(lines)) or 0
    found = (-1, -1)
    for depth, key in enumerate(path):
        hit = -1
        for j in range(start, end):
            if _blank(lines[j]) or _indent(lines[j]) != ind:
                continue
            k = _key_of(lines[j])
            if k and k[1] == str(key):
                hit = j
                break
        if hit < 0:
            raise EditError(f"no entry {'.'.join(map(str, path[:depth + 1]))}")
        stop = _span(lines, hit)
        found = (hit, stop)
        if depth + 1 < len(path):
            start, end = hit + 1, stop
            child = _child_indent(lines, start, end)
            if child is None or child <= ind:
                raise EditError(f"entry {'.'.join(map(str, path[:depth + 1]))} is not a mapping")
            ind = child
    return found


def _block(text: str, indent: int, nl: str) -> list[str]:
    out = []
    for raw in text.splitlines():
        out.append((" " * indent + raw if raw.strip() else "") + nl)
    return out


def _ensure_newline(lines: list[str], nl: str) -> None:
    if lines and not lines[-1].endswith(("\n", "\r")):
        lines[-1] += nl


# ---------------------------------------------------------------- text edits


def _edit_text(lines: list[str], edit: dict) -> list[str]:
    op = edit["op"]
    nl = _newline(lines)
    path = list(edit.get("path") or [])
    lines = list(lines)
    _ensure_newline(lines, nl)
    if op == "values":
        return [_replace_values(line, edit["map"]) for line in lines]
    if op == "append":
        if path:
            i, end = _find(lines, path)
            child = _child_indent(lines, i + 1, end)
            indent = child if child is not None and child > _indent(lines[i]) else _indent(lines[i]) + 2
        else:
            end = len(lines)
            while end > 0 and _blank(lines[end - 1]) and not lines[end - 1].strip().startswith("#"):
                end -= 1
            indent = 0
        return lines[:end] + _block(edit["text"], indent, nl) + lines[end:]
    try:
        i, end = _find(lines, path)
    except EditError:
        if op == "substitute":  # the entry went with an earlier edit: nothing to rewrite
            return lines
        raise
    ind = _indent(lines[i])
    if op == "delete":
        return lines[:i] + lines[end:]
    if op == "rename":
        m = _KEY.match(lines[i])
        return lines[:i] + [m.group("ind") + str(edit["to"]) + lines[i][m.end("key"):]] + lines[i + 1:]
    if op == "replace":
        return lines[:i] + _block(edit["text"], ind, nl) + lines[end:]
    if op == "set":
        m = _KEY.match(lines[i])
        return lines[:i] + [lines[i][: m.end()] + " " + str(edit["value"]) + nl] + lines[end:]
    if op == "insert_after":
        return lines[:end] + _block(edit["text"], ind, nl) + lines[end:]
    if op == "insert_before":
        return lines[:i] + _block(edit["text"], ind, nl) + lines[i:]
    if op == "set_child":
        try:
            ci, cend = _find(lines, path + [edit["key"]])
        except EditError:
            return _edit_text(lines, {"op": "append", "path": path, "text": f"{edit['key']}: {edit['value']}"})
        m = _KEY.match(lines[ci])
        return lines[:ci] + [lines[ci][: m.end()] + " " + str(edit["value"]) + nl] + lines[cend:]
    if op == "substitute":
        seg = [_sub(line, edit["old"], edit["new"]) for line in lines[i:end]]
        return lines[:i] + seg + lines[end:]
    raise ValueError(f"unknown edit {op!r}")


def _replace_values(line: str, mapping: dict[str, str]) -> str:
    body = line.rstrip("\r\n")
    tail = line[len(body):]
    for old, new in mapping.items():
        if old not in body:
            continue
        q = re.escape(old)
        # key: value   or   - value   (optionally quoted, optionally a comment after)
        body = re.sub(r"^(\s*(?:-\s+)*(?:[^\s:#'\"][^:#]*?\s*:\s+)?)([\"']?)" + q + r"\2(\s*(?:#.*)?)$",
                      lambda m: m.group(1) + m.group(2) + new + m.group(2) + m.group(3), body)
        # items of a flow sequence: [a, old, b]
        body = re.sub(r"([\[,]\s*)([\"']?)" + q + r"\2(?=\s*[,\]])",
                      lambda m: m.group(1) + m.group(2) + new + m.group(2), body)
    return body + tail


# ---------------------------------------------------------------- the same edits on data


def _parse_block(text: str) -> dict:
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise EditError(f"block is not a mapping: {text!r}")
    return data


def _parent(data: Any, path: list[str]) -> dict:
    cur = data
    for key in path[:-1]:
        cur = cur[key]
    if not isinstance(cur, dict):
        raise EditError("not a mapping")
    return cur


def _rebuild(mapping: dict, key: str, items: list[tuple[str, Any]], keep: bool, after: bool) -> None:
    """Put `items` before or after `key` (dropping `key` unless keep) keeping order."""
    old = list(mapping.items())
    mapping.clear()
    for k, v in old:
        if k == key:
            if keep and after:
                mapping[k] = v
            for nk, nv in items:
                mapping[nk] = nv
            if keep and not after:
                mapping[k] = v
            continue
        mapping[k] = v


def _sub(text: str, old: str, new: str) -> str:
    """Replace `old` where it stands as a whole path or word (a path may go on after a `/`)."""
    return re.sub(r"(?<![\w.-])" + re.escape(old) + r"(?![\w.-])", lambda m: new, text)


def _subst(value: Any, old: str, new: str) -> Any:
    if isinstance(value, str):
        return _sub(value, old, new)
    if isinstance(value, list):
        return [_subst(v, old, new) for v in value]
    if isinstance(value, dict):
        return {k: _subst(v, old, new) for k, v in value.items()}
    return value


def _values(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, str):
        return mapping.get(value, value)
    if isinstance(value, list):
        return [_values(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: _values(v, mapping) for k, v in value.items()}
    return value


def _edit_data(data: Any, edit: dict) -> Any:
    op = edit["op"]
    path = list(edit.get("path") or [])
    if op == "values":
        return _values(data, edit["map"])
    if op == "append":
        target = data
        for key in path:
            target = target[key]
        if target is None and path:
            _parent(data, path)[path[-1]] = target = {}
        target.update(_parse_block(edit["text"]))
        return data
    try:
        parent = _parent(data, path)
    except (KeyError, TypeError, EditError):
        if op == "substitute":
            return data
        raise EditError(f"no entry {'.'.join(map(str, path))}")
    key = path[-1]
    if key not in parent:
        if op == "substitute":
            return data
        raise EditError(f"no entry {'.'.join(map(str, path))}")
    if op == "delete":
        del parent[key]
    elif op == "rename":
        _rebuild(parent, key, [(edit["to"], parent[key])], keep=False, after=True)
    elif op == "replace":
        _rebuild(parent, key, list(_parse_block(edit["text"]).items()), keep=False, after=True)
    elif op == "set":
        parent[key] = yaml.safe_load(str(edit["value"]))
    elif op in ("insert_after", "insert_before"):
        _rebuild(parent, key, list(_parse_block(edit["text"]).items()), keep=True, after=op == "insert_after")
    elif op == "set_child":
        if not isinstance(parent[key], dict):
            parent[key] = {}
        parent[key][edit["key"]] = yaml.safe_load(str(edit["value"]))
    elif op == "substitute":
        parent[key] = _subst(parent[key], edit["old"], edit["new"])
    else:
        raise ValueError(f"unknown edit {op!r}")
    return data


# ---------------------------------------------------------------- public


def apply_edits(text: str, edits: list[dict]) -> tuple[str, bool]:
    """Apply edits to YAML text. Returns (new text, kept): kept is False when the text had to be
    dumped again because a line edit did not give the expected data."""
    if not edits:
        return text, True
    data = yaml.safe_load(text) if text.strip() else {}
    expected = copy.deepcopy(data if data is not None else {})
    for edit in edits:
        expected = _edit_data(expected, edit)
    lines = text.splitlines(keepends=True)
    try:
        for edit in edits:
            lines = _edit_text(lines, edit)
        new_text = "".join(lines)
        if yaml.safe_load(new_text) == expected:
            return new_text, True
    except (EditError, yaml.YAMLError, AttributeError, IndexError, TypeError):
        pass
    return yaml.safe_dump(expected, sort_keys=False, allow_unicode=True, width=4096), False


def split_frontmatter(text: str) -> tuple[str, str, str] | None:
    """(opening, frontmatter yaml, rest) of a markdown file, or None when it has no frontmatter."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != _FRONT:
        return None
    for j in range(1, len(lines)):
        if lines[j].rstrip("\r\n") == _FRONT:
            return lines[0], "".join(lines[1:j]), "".join(lines[j:])
    return None


def apply_frontmatter_edits(text: str, edits: list[dict]) -> tuple[str, bool]:
    """apply_edits on a markdown file's frontmatter; the body is kept."""
    if not edits:
        return text, True
    parts = split_frontmatter(text)
    if parts is None:
        raise EditError("no frontmatter")
    head, front, rest = parts
    new_front, kept = apply_edits(front, edits)
    return head + new_front + rest, kept


def block_text(text: str, path: list[str]) -> str:
    """An entry's lines from a YAML text (key included), dedented to indentation 0."""
    lines = text.splitlines(keepends=True)
    i, end = _find(lines, path)
    ind = _indent(lines[i])
    out = []
    for line in lines[i:end]:
        out.append(line[ind:] if line[:ind].strip() == "" else line.lstrip(" "))
    return "".join(out).rstrip("\n") + "\n"


def has_entry(text: str, path: list[str]) -> bool:
    try:
        _find(text.splitlines(keepends=True), path)
        return True
    except EditError:
        return False
