#!/usr/bin/env python3
"""The act: one line of the activity record (`YYYY-MM-DD.jsonl` in the activity store, `layout.store_named("activity")`).

Every act carries the common fields `id`, `t`, `actor`, `via`, `op`; the rest
depend on the op (`OPS`). Past lines never change: a correction is a new act.
Spec: system/agent/interface.md (the record).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from addresses.grammar import parse_address

COMMON_FIELDS: tuple[str, ...] = ("id", "t", "actor", "via", "op")

ACTORS = frozenset({"principal", "jah", "external"})

# op -> fields required beyond the common ones. `move` and `delete` serve both
# instances and blocks, with the same fields.
OPS: dict[str, frozenset[str]] = {
    # instances
    "create": frozenset({"at", "after"}),
    "rename": frozenset({"at", "before", "after"}),
    "move": frozenset({"at", "before", "after"}),
    "delete": frozenset({"at", "before"}),
    # content
    "insert": frozenset({"at", "after"}),
    "edit": frozenset({"at", "before", "after"}),
    # looking
    "open": frozenset({"at", "view"}),
    "select": frozenset({"at", "view"}),
    "view": frozenset({"at", "from", "to"}),
    "close": frozenset({"at", "view"}),
    "pin": frozenset({"at"}),
    "unpin": frozenset({"at"}),
    # sessions
    "start": frozenset({"at"}),
    "message": frozenset({"at", "after"}),
    "stop": frozenset({"at"}),
    "answer": frozenset({"ref", "after"}),
    # suggestions
    "suggest": frozenset({"at", "act", "why"}),
    "accept": frozenset({"ref"}),
    "reject": frozenset({"ref"}),
}

# What an agent credential may append, and what only the principal may.
AGENT_OPS = frozenset({"open", "close", "suggest", "message"})
PRINCIPAL_OPS = frozenset({"accept", "reject", "answer"})

# The spec's groups.
CHANGE_OPS = frozenset({"create", "rename", "move", "delete", "insert", "edit"})
LOOKING_OPS = frozenset({"open", "select", "view", "close", "pin", "unpin"})
SESSION_OPS = frozenset({"start", "message", "stop", "answer"})
SUGGESTION_OPS = frozenset({"suggest", "accept", "reject"})

# Fields that carry content. Pages carry `before`/`after` (the block's text);
# other files carry `diff` (unified, up to 20 KB) or, above that, `summary`;
# a sensitive target's act carries none of them (address and op only).
CONTENT_FIELDS = frozenset({"before", "after", "diff", "summary"})

ANSWERS = frozenset({"allow", "deny"})
PANES = frozenset({"main", "side"})

_ACT_ID_RE = re.compile(r"(\d{4}-\d{2}-\d{2})\.([1-9]\d*)")


@dataclass
class Act:
    id: str
    t: str
    actor: str
    via: str
    op: str
    fields: dict = field(default_factory=dict)


def act_to_dict(act: Act) -> dict[str, Any]:
    """The act as one flat mapping, common fields first."""
    clash = [key for key in COMMON_FIELDS if key in act.fields]
    if clash:
        raise ValueError(f"act fields repeat common fields: {', '.join(clash)}")
    return {
        "id": act.id,
        "t": act.t,
        "actor": act.actor,
        "via": act.via,
        "op": act.op,
        **act.fields,
    }


def act_from_dict(data: dict[str, Any]) -> Act:
    """An act from a flat mapping. Raises ValueError when a common field is missing."""
    if not isinstance(data, dict):
        raise ValueError(f"an act is a JSON object, got {type(data).__name__}")
    missing = [key for key in COMMON_FIELDS if key not in data]
    if missing:
        raise ValueError(f"act is missing common fields: {', '.join(missing)}")
    rest = {key: value for key, value in data.items() if key not in COMMON_FIELDS}
    return Act(
        id=data["id"],
        t=data["t"],
        actor=data["actor"],
        via=data["via"],
        op=data["op"],
        fields=rest,
    )


def act_from_json(line: str) -> Act:
    """Parse one record line. Raises ValueError on bad JSON or a missing common field."""
    try:
        data = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ValueError(f"act line is not JSON: {exc}") from exc
    return act_from_dict(data)


def act_to_json(act: Act) -> str:
    """One record line, without the newline. Never contains a newline."""
    return json.dumps(act_to_dict(act), ensure_ascii=False)


def make_act_id(day: date, n: int) -> str:
    """`<YYYY-MM-DD>.<n>`, n counting from 1 in that day's file."""
    if isinstance(day, datetime):
        day = day.date()
    if not isinstance(day, date):
        raise ValueError(f"day must be a date, got {type(day).__name__}")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"act number counts from 1, got {n!r}")
    return f"{day.isoformat()}.{n}"


def parse_act_id(id: str) -> tuple[date, int]:
    """The day and number of an act id. Raises ValueError when it is not `<YYYY-MM-DD>.<n>`."""
    match = _ACT_ID_RE.fullmatch(id) if isinstance(id, str) else None
    if not match:
        raise ValueError(f"invalid act id: {id!r}")
    try:
        day = date.fromisoformat(match.group(1))
    except ValueError as exc:
        raise ValueError(f"invalid act id date: {id!r}") from exc
    return day, int(match.group(2))


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _address_issue(name: str, value: object) -> str | None:
    if not isinstance(value, str):
        return f"{name} must be an address string"
    try:
        parse_address(value)
    except ValueError as exc:
        return f"{name} is not a valid address: {exc}"
    return None


def _is_act_id(value: object) -> bool:
    try:
        parse_act_id(value)  # type: ignore[arg-type]
    except ValueError:
        return False
    return True


def _view_issue(value: object) -> str | None:
    if not isinstance(value, str) or "." not in value:
        return "view must be '<device>.main' or '<device>.side'"
    device, pane = value.rsplit(".", 1)
    if not device or pane not in PANES:
        return "view must be '<device>.main' or '<device>.side'"
    return None


def validate_act(act: Act) -> list[str]:
    """Everything wrong with an act, as messages; empty when it follows the spec."""
    issues: list[str] = []
    if not isinstance(act.fields, dict):
        return ["fields must be a mapping"]
    f = act.fields

    if not _is_act_id(act.id):
        issues.append(f"id must be '<YYYY-MM-DD>.<n>', got {act.id!r}")
    if _parse_time(act.t) is None:
        issues.append(f"t must be ISO 8601 with an offset, got {act.t!r}")
    if act.actor not in ACTORS:
        issues.append(f"actor must be one of {sorted(ACTORS)}, got {act.actor!r}")
    if not isinstance(act.via, str) or not act.via or any(ch.isspace() for ch in act.via):
        issues.append(f"via must name the surface (e.g. writer@mac, claude-code, cli, file), got {act.via!r}")
    for key in COMMON_FIELDS:
        if key in f:
            issues.append(f"{key} is a common field and may not repeat in fields")

    required = OPS.get(act.op) if isinstance(act.op, str) else None
    if required is None:
        issues.append(f"unknown op: {act.op!r}")
        return issues

    needed = set(required)
    if act.op in CHANGE_OPS:
        present = CONTENT_FIELDS & f.keys()
        if not present or present & {"diff", "summary"}:
            # A sensitive target (no content at all) or a non-page file (diff or summary).
            needed -= {"before", "after"}
    for key in sorted(needed):
        if key not in f:
            issues.append(f"{act.op} needs {key}")

    if "at" in f:
        issue = _address_issue("at", f["at"])
        if issue:
            issues.append(issue)
    if "view" in f:
        issue = _view_issue(f["view"])
        if issue:
            issues.append(issue)
    if "session" in f and not (isinstance(f["session"], str) and f["session"]):
        issues.append("session must be a session id")
    if "why" in f and not isinstance(f["why"], str):
        issues.append("why must be one line of text")
    if "diff" in f and not isinstance(f["diff"], str):
        issues.append("diff must be text")
    if "summary" in f and not isinstance(f["summary"], str):
        issues.append("summary must be text")

    op = act.op
    if op == "select" and isinstance(f.get("at"), str) and not _address_issue("at", f["at"]):
        if parse_address(f["at"]).start is None:
            issues.append("select needs a range in at (…:start-end)")
    if op == "view":
        start, end = _parse_time(f.get("from")), _parse_time(f.get("to"))
        if "from" in f and start is None:
            issues.append("from must be ISO 8601 with an offset")
        if "to" in f and end is None:
            issues.append("to must be ISO 8601 with an offset")
        if start and end and end < start:
            issues.append("to is before from")
    if op == "start" and "target" in f:
        issue = _address_issue("target", f["target"])
        if issue:
            issues.append(issue)
    if op == "message":
        if "after" in f and not isinstance(f["after"], str):
            issues.append("message after must be the text sent")
        attach = f.get("attach")
        if attach is not None:
            if not isinstance(attach, list):
                issues.append("attach must be a list of addresses")
            else:
                for item in attach:
                    issue = _address_issue("attach item", item)
                    if issue:
                        issues.append(issue)
    if op == "answer" and "after" in f and f["after"] not in ANSWERS:
        issues.append("answer after must be 'allow' or 'deny'")
    if op in ("accept", "reject") and "ref" in f and not _is_act_id(f["ref"]):
        issues.append(f"{op} ref must be the act id of a suggest")
    if op == "answer" and "ref" in f and not (isinstance(f["ref"], str) and f["ref"]):
        issues.append("answer ref must name the permission request")
    if op == "suggest":
        proposed = f.get("act")
        if "act" in f:
            if not isinstance(proposed, dict):
                issues.append("suggest act must be the proposed act as a mapping")
            else:
                if proposed.get("op") not in OPS:
                    issues.append(f"suggest act has unknown op: {proposed.get('op')!r}")
                for key in ("id", "t", "actor"):
                    if key in proposed:
                        issues.append(f"suggest act may not carry {key}")
        evidence = f.get("evidence")
        if evidence is not None:
            if not isinstance(evidence, list) or not all(_is_act_id(item) for item in evidence):
                issues.append("evidence must be a list of act ids")
    return issues
