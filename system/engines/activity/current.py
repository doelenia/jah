#!/usr/bin/env python3
"""The present: `current.yaml` in the activity store (`layout.store_named("activity")`), a cache rebuilt from the record.

    views:
      <device>: {main: <address>, side: <address>, selection: <address>}
    recent: [<address>, …]        # newest first, at most 20
    pinned: [<address>, …]
    open_suggestions: [<act id>, …]
    seen: {<host>: <act id>}      # the last act that host was told about

Everything but `seen` is rebuilt from the record (`rebuild_current`) by
applying each act in turn (`apply_act`):

- views: the latest `open`, `close` and `select` per device. A `close`
  clears its pane only when the pane shows that instance. A selection is
  dropped when the instance it is in no longer shows in any pane of its device.
- recent: from `open` and `view`, newest first, no repeats, at most 20.
- pinned: from `pin` and `unpin`, in the order pinned.
- open_suggestions: `suggest` acts with no `accept` or `reject`, in record order.

`save_current` replaces the file in one step, so a reader never sees half of
it. Writers that load, change and save hold `current_lock()`; with the daemon
off, `record_act` appends an act and applies it under that lock, and
`advance_seen` moves a host's mark (`move_seen` is the same rule in memory). Spec: system/agent/interface.md (§5).
"""

from __future__ import annotations

import copy
import fcntl
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import yaml

from activity.model import PANES, Act, parse_act_id
from activity.store import InvalidAct, activity_dir, append_act, get_act, read_acts
from addresses.grammar import parse_address

CURRENT_FILE = "current.yaml"
SECTIONS = ("views", "recent", "pinned", "open_suggestions", "seen")
RECENT_MAX = 20


def current_path(principal: str | None = None) -> Path:
    """Where current.yaml lives."""
    return activity_dir(principal) / CURRENT_FILE


def empty_current() -> dict:
    """The present with nothing in it."""
    return {"views": {}, "recent": [], "pinned": [], "open_suggestions": [], "seen": {}}


def load_current(*, principal: str | None = None) -> dict:
    """current.yaml as a mapping (empty sections when it does not exist or does not parse)."""
    path = current_path(principal)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty_current()
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return empty_current()
    return _normalize(data if isinstance(data, dict) else {})


def save_current(current: dict, *, principal: str | None = None) -> None:
    """Write current.yaml, replacing the old file in one step."""
    data = _normalize(current or {})
    path = current_path(principal)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)
    fd, tmp = tempfile.mkstemp(prefix=f".{CURRENT_FILE}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def apply_act(current: dict, act: Act) -> dict:
    """The present after one more act. The mapping given is not changed."""
    out = _normalize(copy.deepcopy(current or {}))
    _apply(out, act)
    return out


def rebuild_current(*, principal: str | None = None) -> dict:
    """The present rebuilt from the whole record: everything except `seen`."""
    current = empty_current()
    for act in read_acts(principal=principal):
        _apply(current, act)
    current.pop("seen")
    return current


@contextmanager
def current_lock(principal: str | None = None) -> Iterator[None]:
    """Hold this around load_current … save_current so two writers do not lose each other's change.

    The lock is on the activity folder itself (no lock file is left behind).
    Lock order: this lock first, then a day file's lock (as `record_act` does).
    """
    directory = activity_dir(principal)
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def record_act(fields: dict, *, principal: str | None = None) -> Act:
    """Append one act (`append_act`) and apply it to current.yaml, under `current_lock()`.

    Both happen under the lock, so current.yaml sees acts in record order even
    when several writers run at once. With the daemon off, the CLI, the hooks
    and the MCP server call it directly. While the daemon runs they send the act
    through its API (`POST /api/act`) instead, and the daemon calls `record_act`
    for every act it writes (the watcher, the world routes, the session routes),
    then sends `act` and `current` events (`daemon.world.World.record`).

    A suggested change to a page is checked first (`pages.suggest.ready`): one
    that could never be accepted raises `InvalidAct` with what to correct.
    """
    if fields.get("op") == "suggest":
        from pages.suggest import ready

        try:
            fields = {**fields, "act": ready(fields.get("act"))} if "act" in fields else fields
        except ValueError as exc:
            raise InvalidAct([str(exc)]) from None
    with current_lock(principal):
        act = append_act(fields, principal=principal)
        current = load_current(principal=principal)
        _apply(current, act)
        save_current(current, principal=principal)
    return act


def advance_seen(host: str, act_id: str, *, principal: str | None = None) -> dict:
    """With the daemon off: move `seen[host]` to `act_id` and return the whole `seen` map.

    As `POST /api/seen`: an act id older than the current mark leaves it as it
    is. Raises ValueError when `act_id` is not an act id or `host` is empty,
    and LookupError when no such act is in the record.
    """
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host must name the chat host (claude-code, codex)")
    parse_act_id(act_id)
    if get_act(act_id, principal=principal) is None:
        raise LookupError(f"unknown act id: {act_id}")
    with current_lock(principal):
        present = load_current(principal=principal)
        moved = move_seen(present, host, act_id)
        if moved["seen"] != present["seen"]:
            save_current(moved, principal=principal)
        return dict(moved["seen"])


def move_seen(current: dict, host: str, act_id: str) -> dict:
    """The present with `seen[host]` moved to `act_id`, never back. The mapping given is not changed.

    For the daemon, which keeps the present in memory (`POST /api/seen`);
    it does not check that the act exists. Raises ValueError for a bad id.
    """
    key = parse_act_id(act_id)
    out = _normalize(copy.deepcopy(current or {}))
    old = out["seen"].get(host)
    try:
        keep = old is not None and parse_act_id(old) >= key
    except ValueError:
        keep = False
    if not keep:
        out["seen"][host] = act_id
    return out


# --- inside -------------------------------------------------------------------


def _normalize(data: dict) -> dict:
    """The sections in their order and shapes; other keys kept after them."""
    out: dict = {}
    views = data.get("views")
    out["views"] = {}
    if isinstance(views, dict):
        for device, panes in views.items():
            if isinstance(panes, dict):
                kept = {str(k): str(v) for k, v in panes.items() if v is not None}
                if kept:
                    out["views"][str(device)] = kept
    for key in ("recent", "pinned", "open_suggestions"):
        value = data.get(key)
        out[key] = [str(item) for item in value if item is not None] if isinstance(value, list) else []
    seen = data.get("seen")
    out["seen"] = (
        {str(host): str(act_id) for host, act_id in seen.items() if act_id is not None}
        if isinstance(seen, dict)
        else {}
    )
    for key, value in data.items():
        if key not in SECTIONS:
            out[key] = value
    return out


def _split_view(value: object) -> tuple[str, str] | None:
    if not isinstance(value, str) or "." not in value:
        return None
    device, pane = value.rsplit(".", 1)
    if not device or pane not in PANES:
        return None
    return device, pane


def _target(address: str) -> str:
    try:
        return parse_address(address).target
    except ValueError:
        return address


def _same_instance(a: object, b: object) -> bool:
    return isinstance(a, str) and isinstance(b, str) and _target(a) == _target(b)


def _drop_stale_selection(panes: dict) -> None:
    selection = panes.get("selection")
    if selection is None:
        return
    if not any(_same_instance(panes.get(pane), selection) for pane in PANES):
        del panes["selection"]


def _apply(current: dict, act: Act) -> None:
    """apply_act in place (rebuild folds the whole record with it)."""
    if act is None:
        return
    op = act.op
    fields = act.fields if isinstance(act.fields, dict) else {}
    at = fields.get("at")

    if op in ("open", "close", "select") and isinstance(at, str):
        place = _split_view(fields.get("view"))
        if place is not None:
            device, pane = place
            views = current["views"]
            panes = views.setdefault(device, {})
            if op == "open":
                panes[pane] = at
                _drop_stale_selection(panes)
            elif op == "close":
                if _same_instance(panes.get(pane), at):
                    del panes[pane]
                _drop_stale_selection(panes)
            else:
                panes["selection"] = at
            if not panes:
                del views[device]

    if op in ("open", "view") and isinstance(at, str):
        recent = current["recent"]
        if at in recent:
            recent.remove(at)
        recent.insert(0, at)
        del recent[RECENT_MAX:]
    elif op == "pin" and isinstance(at, str):
        if at not in current["pinned"]:
            current["pinned"].append(at)
    elif op == "unpin" and isinstance(at, str):
        current["pinned"] = [item for item in current["pinned"] if item != at]
    elif op == "suggest":
        if act.id not in current["open_suggestions"]:
            current["open_suggestions"].append(act.id)
    elif op in ("accept", "reject"):
        ref = fields.get("ref")
        current["open_suggestions"] = [item for item in current["open_suggestions"] if item != ref]
