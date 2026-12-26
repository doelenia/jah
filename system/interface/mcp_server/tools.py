#!/usr/bin/env python3
"""What the MCP server's tools do, over the engines. No MCP here: `server.py` wires these to the protocol.

- `activity(since=None)`: the note a prompt hook gives, in full (or the record
  lines). It reads files through the engines, with the daemon on or off, and
  never moves `seen`.
- `act(fields)`: makes an act as the agent (`actor: jah`, `via: <host>`),
  limited to `AGENT_OPS` (`open`, `close`, `suggest`, `message`). A change op
  (`edit`, `insert`, …) on a target where `permissions.requires_approval` is
  true goes in as a `suggest` of that change; on any other target it is
  refused, because an agent changes a file by writing it (the write hook
  attributes it). `accept`, `reject` and `answer` are always refused.
- `list_items(context, type_key=None)`: what is linked to a context
  (`layout.linked_items`), read-only.
- `reply(session_id, text)`: the channel's reply, a `message` act on the session.

While the daemon runs, acts go through `POST /api/act` with the agent
credential, so it stays the one writer; with the daemon off (or a stale
`daemon.json`), they are written through the engines (`current.record_act`).
Spec: system/agent/interface.md §3, §6, §7; system/interface/api.md.
"""

from __future__ import annotations

import os
from typing import Any

import env

FULL_CAP = 60_000          # characters of jah_activity's answer by default (about 15,000 tokens)
MAX_CAP = 400_000          # the most a caller may ask for
ACTIVITY_MARK = "jah_activity"  # a `seen` key no host uses: with no `since`, the note covers today's acts
FORMATS = ("note", "lines")
SESSION_ENV = "JAH_SESSION"     # the Jah session id, when whatever started the agent names one


class Refused(Exception):
    """An act or a request the tools will not carry out; `issues` lists why (shown to the agent)."""

    def __init__(self, message: str, issues: list[str] | None = None):
        self.issues = list(issues or [])
        super().__init__(message)


# --- jah_activity ---------------------------------------------------------------


def activity(since: str | None = None, *, cap: int = FULL_CAP, format: str = "note") -> str:
    """The acts after `since` (an act id, read as a position), or today's acts when it is not given.

    `format="note"` gives the prompt note's layout (Now first, then the acts
    by instance, in time order), cut to `cap` characters with the oldest acts
    left out first. `format="lines"` gives the record lines themselves (JSON,
    one act per line), the oldest left out first the same way. An empty
    answer says so.
    """
    from activity.model import act_to_json, parse_act_id
    from activity.note import render_note
    from activity.store import read_acts

    if since is not None:
        if not isinstance(since, str):
            raise Refused("since must be an act id such as 2026-12-22.7")
        try:
            parse_act_id(since)
        except ValueError:
            raise Refused(f"since must be an act id such as 2026-12-22.7, not {since!r}") from None
    if isinstance(cap, bool) or not isinstance(cap, int) or cap <= 0:
        raise Refused(f"cap must be a positive number of characters, not {cap!r}")
    cap = min(cap, MAX_CAP)
    if format not in FORMATS:
        raise Refused(f"format must be one of {', '.join(FORMATS)}, not {format!r}")

    if format == "note":
        text, _ = render_note(ACTIVITY_MARK, cap, since=since)
        return text or _nothing(since)

    acts = list(read_acts(since=since) if since else read_acts(day=env.now().date()))
    if not acts:
        return _nothing(since)
    lines = [act_to_json(act) for act in acts]
    kept: list[str] = []
    size = 0
    for line in reversed(lines):
        if size + len(line) + 1 > cap and kept:
            break
        kept.append(line)
        size += len(line) + 1
    kept.reverse()
    left = len(lines) - len(kept)
    if left:
        head = f"# {left} earlier acts left out ({acts[0].id} to {acts[left - 1].id}); ask again with a larger cap"
        kept.insert(0, head)
    return "\n".join(kept)


def _nothing(since: str | None) -> str:
    return f"No acts after {since}." if since else "No acts today."


# --- jah_act --------------------------------------------------------------------


def act(fields: Any, *, host: str) -> dict:
    """Make an act as the agent; return `{"act": <the act as written>, "through": "daemon"|"engines", "as": op}`.

    `actor` and `via` are set here (`jah`, the host). `session` defaults to
    `$JAH_SESSION` when the environment names one. Raises `Refused` with the
    reasons when the act may not be made or is not valid.
    """
    from activity.model import AGENT_OPS, CHANGE_OPS, PRINCIPAL_OPS

    if not isinstance(fields, dict):
        raise Refused("fields must be an object: an act without id, t and actor")
    data = dict(fields)
    preset = [key for key in ("id", "t") if key in data]
    if preset:
        raise Refused(f"{' and '.join(preset)} {'is' if len(preset) == 1 else 'are'} set by the store, not by the agent")
    actor = data.pop("actor", None)
    if actor not in (None, "jah"):
        raise Refused(f"an agent acts as jah, never as {actor!r}")
    data.pop("via", None)
    op = data.get("op")
    if not isinstance(op, str) or not op:
        raise Refused(f"fields.op is required: one of {', '.join(sorted(AGENT_OPS))}")
    if op in PRINCIPAL_OPS:
        raise Refused(
            f"{op} is the principal's answer: only the principal's click accepts, rejects or answers, "
            "and Jah never answers its own suggestion or request"
        )
    if op in CHANGE_OPS:
        data = _as_suggestion(data)
    elif op not in AGENT_OPS:
        raise Refused(f"an agent may make {', '.join(sorted(AGENT_OPS))} here, not {op!r}")
    session = os.environ.get(SESSION_ENV)
    if session and "session" not in data:
        data["session"] = session
    data["via"] = host
    written, through = _send(data)
    return {"act": written, "through": through, "as": data["op"]}


def _as_suggestion(change: dict) -> dict:
    """A change op from an agent: a `suggest` of it where the target requires approval; refused elsewhere."""
    from addresses.grammar import parse_address
    from addresses.index import resolve_path
    from permissions.lib import requires_approval

    op, at = change.get("op"), change.get("at")
    if not isinstance(at, str) or not at:
        raise Refused(f"{op} needs at: the address it changes")
    try:
        path = resolve_path(parse_address(at))
    except ValueError as exc:
        raise Refused(f"at is not an address: {exc}") from None
    if path is None or not requires_approval(path):
        raise Refused(
            f"jah_act makes open, close, suggest and message, not {op}. "
            f"{at} does not require approval: change it by writing the file (the write hook attributes it to you), "
            "or propose the change with op suggest"
        )
    why = change.get("why")
    if not isinstance(why, str) or not why.strip():
        raise Refused(
            f"{at} requires approval, so this {op} goes in as a suggestion, and a suggestion needs why: "
            "one line saying why the principal would want it"
        )
    proposed = {key: value for key, value in change.items() if key not in ("why", "evidence", "session", "view")}
    suggestion: dict[str, Any] = {"op": "suggest", "at": at, "act": proposed, "why": why}
    for key in ("evidence", "session"):
        if key in change:
            suggestion[key] = change[key]
    return suggestion


def _send(fields: dict) -> tuple[dict, str]:
    """Write the act: through the daemon when it runs, else through the engines. `fields` has no actor."""
    from activity.current import record_act
    from activity.model import act_to_dict
    from activity.store import DaemonError, InvalidAct, daemon_info, daemon_request

    info = daemon_info()
    if info:
        try:
            answer = daemon_request("POST", "/api/act", {"fields": fields}, info=info)
        except DaemonError as exc:
            if not exc.refused:
                body = exc.body if isinstance(exc.body, dict) else {}
                issues = [str(issue) for issue in body.get("issues") or []]
                if exc.status is None:
                    raise Refused(f"the daemon could not be reached: {exc}") from None
                raise Refused(f"the daemon refused ({exc.status}): {exc}", issues) from None
        else:
            return (answer if isinstance(answer, dict) else {"answer": answer}), "daemon"
    try:
        written = record_act({**fields, "actor": "jah"})
    except InvalidAct as exc:
        raise Refused("the act is not valid", exc.issues) from None
    return act_to_dict(written), "engines"


# --- jah_list_items -------------------------------------------------------------


def list_items(context: Any, type_key: Any = None) -> dict:
    """`{context, path, items}`: what is linked to a context, by type, live from the `in` fields.

    `context` is a context id (`project.demo`, `personal.main`), a project
    name or a path; `type_key` keeps one item type and its subtypes. Paths
    are from the principal root.
    """
    import layout

    if not isinstance(context, str) or not context.strip():
        raise Refused("context is required: a context id (project.demo, personal.main), a project name or a path")
    if type_key is not None and (not isinstance(type_key, str) or not type_key.strip()):
        raise Refused("type must be a type key such as page or session")
    found = layout.resolve_context(context)
    if found is None:
        raise Refused(f"no context matches {context!r} (a context id, a project name or a path)")
    context_id, path = found
    key = type_key.strip().removeprefix("type.") if isinstance(type_key, str) else None
    items = layout.linked_items(context_id, key)
    return {"context": context_id, "path": _from_principal(path), "items": items}


def _from_principal(path) -> str:
    root = env.principal_root().resolve()
    try:
        return path.resolve().relative_to(root).as_posix()
    except (OSError, ValueError):
        return str(path)


# --- the channel's reply --------------------------------------------------------


def reply(session_id: Any, text: Any, *, host: str) -> dict:
    """The channel's `reply`: a `message` act at the session, from the agent (`act`)."""
    if not isinstance(session_id, str) or not session_id.strip():
        raise Refused("session_id is required: the session_id of the <channel> tag being answered")
    if not isinstance(text, str) or not text.strip():
        raise Refused("text is required")
    return act({"op": "message", "at": session_id.strip(), "after": text}, host=host)
