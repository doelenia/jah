#!/usr/bin/env python3
"""A session's conversation, kept so a restart loses none of it (system/interface/api.md, "Session routes").

What the session panel draws comes from two places, in one order:

- **The host's events** (`text`, `tool`, `approval_request`, `turn_end`,
  `error`). They are not acts, so the record does not hold them. The daemon
  appends each one to `sessions/<session id>.jsonl` in this machine's state
  folder (`env.machine_dir()`), beside `sessions.json`: a host's threads live
  on the machine that ran them, and so does what they said.
- **The session's `message` acts**, from the record: what the principal sent,
  and what Jah wrote to the session (a channel reply, `jah_act`). Each is drawn
  as an event of kind `message`, whose `data` holds the act's id.

`append` writes one event as it goes out; a reply comes in many pieces, and when
its turn ends the file is written again with each reply as one line. `load` gives the events back after a
restart, with the acts the file does not hold yet (written while the daemon was
off, or before anyone opened the session) put in by their time. An act is known
by its id, so it is there once.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Collection

FOLDER = "sessions"  # in env.machine_dir()

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_ANSWERS = frozenset({"text", "tool", "approval_request"})


def transcript_path(session_id: str) -> Path:
    import env

    return env.machine_dir() / FOLDER / f"{_UNSAFE.sub('-', session_id)}.jsonl"


def append(path: Path, payload: dict) -> None:
    """Add one event to a session's file (`transcript_path`), made with mode 0600."""
    import env

    line = json.dumps({"t": env.now().isoformat(timespec="milliseconds"), **payload}, ensure_ascii=False, default=str)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (line + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    if payload.get("kind") == "turn_end":
        _compact(path)


def _compact(path: Path) -> None:
    """Join the pieces of each reply in the file. The new file takes the old one's place whole, or not at all."""
    lines: list[str] = []
    last: dict | None = None
    for line in path.read_text(encoding="utf-8", errors="replace").split("\n")[:-1]:
        event = _event(line)
        if event is None:
            continue
        joined = _join(last, event)
        if joined is not None:
            lines.pop()
            event = joined
        last = event
        lines.append(json.dumps(event, ensure_ascii=False))
    new = path.with_name(path.name + ".new")
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    os.replace(new, path)


def message_event(act: Any, thread: str = "", **more: Any) -> dict:
    """A `message` act as a session event."""
    fields = act.fields
    data = {"id": act.id, "t": act.t, "actor": act.actor, "via": act.via, "text": str(fields.get("after") or "")}
    if isinstance(fields.get("attach"), list) and fields["attach"]:
        data["attach"] = [str(a) for a in fields["attach"]]
    return {"kind": "message", "thread": thread, "data": {**data, **more}}


def load(session_id: str, *, old_ids: Collection[str] = (), since: date | None = None, thread: str = "",
         limit: int | None = None) -> list[dict]:
    """The session's events so far, oldest first: its file, and its `message` acts the file does not hold.

    `old_ids` are ids the session had before (`moved.yaml`); `since` is the day
    it was made, so older day files are not read. Pieces of one reply come back
    as one `text` event. A turn that was still open when the daemon stopped is
    closed here with a `turn_end` whose status is `cut_short`, which is also written down.
    """
    from activity.store import session_messages

    lines = _read(session_id)
    if _left_open([payload for _, payload in lines]):
        closing = {"kind": "turn_end", "thread": thread, "data": {"status": "cut_short"}}
        append(transcript_path(session_id), closing)
        lines.append((lines[-1][0], closing))
    known = {payload["data"].get("id") for _, payload in lines if payload["kind"] == "message"}
    for act in session_messages({session_id, *old_ids}, since=since):
        if act.id in known:
            continue
        known.add(act.id)
        moment = _time(act.t)
        at = len(lines)
        while at and moment is not None and lines[at - 1][0] is not None and lines[at - 1][0] > moment:
            at -= 1
        lines.insert(at, (moment, message_event(act, thread)))
    events = _joined([payload for _, payload in lines])
    return events[-limit:] if limit else events


def _event(line: str) -> dict | None:
    """One line of the file, or None when it holds no event."""
    try:
        data = json.loads(line)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("kind"), str) or not isinstance(data.get("data"), dict):
        return None
    return data


def _read(session_id: str) -> list[tuple[datetime | None, dict]]:
    path = transcript_path(session_id)
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        if raw and not raw.endswith("\n"):  # the line being written at a kill: the next one starts on its own
            with path.open("a", encoding="utf-8") as out_file:
                out_file.write("\n")
    except OSError:
        return []
    out: list[tuple[datetime | None, dict]] = []
    for line in raw.split("\n"):
        data = _event(line)
        if data is None:
            continue
        out.append((_time(data.get("t")),
                    {"kind": data["kind"], "thread": str(data.get("thread") or ""), "data": data["data"]}))
    return out


def _time(value: Any) -> datetime | None:
    """A time to the second, as acts are written."""
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return moment.astimezone().replace(microsecond=0)


def _left_open(events: list[dict]) -> bool:
    running = False
    for event in events:
        if event["kind"] in _ANSWERS or (event["kind"] == "message" and event["data"].get("running")):
            running = True
        elif event["kind"] == "turn_end":
            running = False
    return running


def _joined(events: list[dict]) -> list[dict]:
    """The events with each run of `text` pieces from one thread as one."""
    out: list[dict] = []
    for event in events:
        joined = _join(out[-1] if out else None, event)
        if joined is None:
            out.append(event)
        else:
            out[-1] = joined
    return out


def _join(last: dict | None, event: dict) -> dict | None:
    """`event` added to `last` when both are pieces of one reply, else None."""
    if last is None or not event.get("kind") == last.get("kind") == "text" or event.get("thread") != last.get("thread"):
        return None
    text = str(last["data"].get("text") or "") + str(event["data"].get("text") or "")
    return {**last, "data": {**last["data"], "text": text}}
