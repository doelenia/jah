#!/usr/bin/env python3
"""The note a chat host gets at each prompt: what happened since it was last told.

`render_note(host, cap)` reads current.yaml and the acts after `seen[host]`
and writes a short note:

1. a header: how many new acts, which ids;
2. **Now**: each device's main and side panes and its selection (with the
   selected text as last recorded, when the record holds it), and the open
   suggestions;
3. the acts in time order, grouped by instance (groups in the order of their
   first act).

When the note would pass `cap_chars`, the oldest acts are left out first,
and one line says how many and points to `jah_activity` for them, so the
host always hears the newest. The note covers every act after the mark, so
the id it returns is the newest act; the caller moves `seen[host]` there
(`POST /api/seen` when the daemon runs, `current.advance_seen` otherwise).
When nothing is new it returns `("", None)`.

Caps: Claude Code takes 10,000 characters; Codex about 2,500 tokens, which
at 4 characters a token is the same 10,000 (`HOST_CAPS`).

It runs at every prompt, so it reads only current.yaml and day files, and
never builds the id index. Spec: system/agent/interface.md (§6).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import env
from activity.current import load_current
from activity.model import Act, parse_act_id
from activity.store import day_file, diff_summary, read_acts
from addresses.grammar import Address, parse_address

CHARS_PER_TOKEN = 4
HOST_CAPS = {"claude-code": 10_000, "codex": 2_500 * CHARS_PER_TOKEN}
DEFAULT_CAP = 10_000

VALUE_MAX = 160              # characters of one quoted value in a line
SUGGESTIONS_SHOWN = 5        # open suggestions named in Now
SELECTION_LOOKBACK_DAYS = 7  # day files searched for the selected block's text

_MISSING = object()


def render_note(
    host: str,
    cap_chars: int,
    *,
    since: str | None = None,
    principal: str | None = None,
) -> tuple[str, str | None]:
    """The note, and the last act id it covers (`("", None)` when there is nothing new).

    `since` overrides `seen[host]`. With neither, the host is told about
    today's acts (by `env.now()`).
    """
    if isinstance(cap_chars, bool) or not isinstance(cap_chars, int) or cap_chars <= 0:
        raise ValueError(f"cap_chars must be a positive number of characters, got {cap_chars!r}")
    current = load_current(principal=principal)
    mark = since if since is not None else current["seen"].get(host)
    acts: list[Act] = []
    if mark:
        try:
            acts = list(read_acts(since=mark, principal=principal))
        except ValueError:
            mark = None
    if not mark:
        acts = list(read_acts(day=env.now().date(), principal=principal))
    if not acts:
        return "", None
    lookup = _Lookup(acts, principal)
    return _compose(acts, mark, current, cap_chars, lookup), acts[-1].id


# --- composing ----------------------------------------------------------------


def _compose(acts: list[Act], mark: str | None, current: dict, cap: int, lookup: "_Lookup") -> str:
    count = len(acts)
    noun = "act" if count == 1 else "acts"
    span = acts[0].id if count == 1 else f"{acts[0].id} to {acts[-1].id}"
    after = f"since {mark}" if mark else "today"
    fixed = [
        "# Jah activity",
        f"{count} new {noun} {after} ({span}). Acts are the principal's unless marked [actor via …].",
        "",
        "## Now",
        *_now_lines(current, lookup),
        "",
        "## Acts by instance, in time order",
    ]
    open_ids = set(current["open_suggestions"])
    entries = [(_group(act, lookup), _act_line(act, open_ids)) for act in acts]
    pointer = f'jah_activity(since="{mark}")' if mark else "jah_activity()"

    def omitted(j: int) -> str:
        span = acts[0].id if j == 1 else f"{acts[0].id} to {acts[j - 1].id}"
        return f"- {j} earlier {'act' if j == 1 else 'acts'} not shown ({span}): {pointer}"

    fixed_len = sum(len(line) + 1 for line in fixed)
    keep_from = count
    content_len = 0
    groups: set[str] = set()
    for j in range(count - 1, -1, -1):
        key, line = entries[j]
        content_len += len(line) + 1
        if key not in groups:
            groups.add(key)
            content_len += len(_group_header(key)) + 1
        if fixed_len + content_len - 1 > cap:
            break
        total = fixed_len + content_len - 1 + (len(omitted(j)) + 1 if j else 0)
        if total <= cap:
            keep_from = j

    lines = list(fixed)
    if keep_from:
        lines.append(omitted(keep_from))
    grouped: dict[str, list[str]] = {}
    for key, line in entries[keep_from:]:
        grouped.setdefault(key, []).append(line)
    for key, group_lines in grouped.items():
        lines.append(_group_header(key))
        lines.extend(group_lines)
    text = "\n".join(lines)
    if len(text) > cap:
        text = text[: max(cap - 1, 0)].rstrip() + "…"
        text = text[:cap]
    return text


def _group_header(key: str) -> str:
    return f"### {key}"


def _now_lines(current: dict, lookup: "_Lookup") -> list[str]:
    lines: list[str] = []
    for device, panes in current["views"].items():
        for pane in ("main", "side"):
            if panes.get(pane):
                lines.append(f"- {device} {pane}: {panes[pane]}")
        selection = panes.get("selection")
        if selection:
            text = _selected_text(selection, lookup)
            shown = f" → {_value(text)}" if text else ""
            lines.append(f"- {device} selection: {selection}{shown}")
    if not lines:
        lines.append("- nothing open")
    open_ids = current["open_suggestions"]
    if open_ids:
        shown_ids = open_ids[-SUGGESTIONS_SHOWN:]
        parts = []
        for act_id in shown_ids:
            suggestion = lookup.get(act_id)
            at = suggestion.fields.get("at") if suggestion else None
            parts.append(f"{act_id} on {at}" if isinstance(at, str) else act_id)
        more = len(open_ids) - len(shown_ids)
        tail = f" and {more} earlier" if more else ""
        lines.append(f"- open suggestions: {', '.join(parts)}{tail}")
    return lines


def _group(act: Act, lookup: "_Lookup") -> str:
    fields = act.fields if isinstance(act.fields, dict) else {}
    at = fields.get("at")
    if isinstance(at, str):
        return _target(at)
    if act.op in ("accept", "reject"):
        suggestion = lookup.get(fields.get("ref"))
        target = suggestion.fields.get("at") if suggestion else None
        if isinstance(target, str):
            return _target(target)
    session = fields.get("session")
    if isinstance(session, str) and session:
        return session
    return "(no address)"


def format_act(act: Act, *, open_suggestions: "set[str] | list[str] | tuple[str, ...]" = ()) -> str:
    """One act as the note writes it, without the instance: `2026-12-22.3 09:13 insert ^n7c1: "…"`.

    Marks other actors (`[jah via codex, session…]`) and adds `why`. A
    suggestion whose id is in `open_suggestions` is marked `(open)`.
    """
    fields = act.fields if isinstance(act.fields, dict) else {}
    return f"{act.id} {_clock(act.t)} {_describe(act, fields, set(open_suggestions))}{_marks(act, fields)}"


def _act_line(act: Act, open_ids: set[str]) -> str:
    return f"- {format_act(act, open_suggestions=open_ids)}"


def _describe(act: Act, f: dict, open_ids: set[str]) -> str:
    op = act.op
    anchor = _anchor(f.get("at"))
    view = f.get("view")
    in_view = f" in {view}" if isinstance(view, str) else ""
    if op in ("create", "rename", "insert", "edit", "delete"):
        if op == "create" and isinstance(f.get("after"), dict):
            title = f["after"].get("title") or f["after"].get("name")
            if title:
                return f"create {_value(title)}"
        if op == "delete" and not anchor and "before" in f:
            return f"delete (was {_value(f['before'])})"
        return f"{op}{(' ' + anchor) if anchor else ''}{_content(f)}"
    if op == "move":
        return f"move{(' ' + anchor) if anchor else ''} {_value(f.get('before'))} → {_value(f.get('after'))}"
    if op in ("open", "close", "select"):
        return f"{op}{(' ' + anchor) if anchor else ''}{in_view}"
    if op == "view":
        return f"viewed {_duration(f.get('from'), f.get('to'))}{in_view}"
    if op in ("pin", "unpin", "stop"):
        return op
    if op == "start":
        target = f.get("target")
        return f"start on {target}" if isinstance(target, str) else "start"
    if op == "message":
        attach = f.get("attach")
        attached = f" (attached {', '.join(map(str, attach))})" if isinstance(attach, list) and attach else ""
        return f"message {_value(f.get('after'))}{attached}"
    if op == "answer":
        return f"answer {f.get('ref')}: {f.get('after')}"
    if op == "suggest":
        proposed = f.get("act") if isinstance(f.get("act"), dict) else {}
        p_anchor = _anchor(proposed.get("at", f.get("at")))
        state = " (open)" if act.id in open_ids else ""
        return f"suggest {proposed.get('op', '?')}{(' ' + p_anchor) if p_anchor else ''}{_content(proposed)}{state}"
    if op in ("accept", "reject"):
        return f"{op} {f.get('ref')}"
    return op


def _marks(act: Act, f: dict) -> str:
    out = ""
    if act.actor != "principal":
        parts = [f"{act.actor} via {act.via}"]
        session = f.get("session")
        if isinstance(session, str) and session and session != f.get("at"):
            parts.append(session)
        out += f" [{', '.join(parts)}]"
    why = f.get("why")
    if isinstance(why, str) and why.strip():
        out += f" — why: {_value(why)}"
    return out


def _content(f: dict) -> str:
    before, after = f.get("before", _MISSING), f.get("after", _MISSING)
    if isinstance(before, str) and isinstance(after, str):
        shown_before, shown_after = _around_change(before, after)
        return f": {_value(shown_before)} → {_value(shown_after)}"
    if before is not _MISSING and after is not _MISSING:
        return f": {_value(before)} → {_value(after)}"
    if after is not _MISSING:
        return f": {_value(after)}"
    if before is not _MISSING:
        return f": {_value(before)}"
    if isinstance(f.get("diff"), str):
        return f": diff {diff_summary(f['diff'])}"
    if isinstance(f.get("summary"), str):
        return f": {_trim(f['summary'])}"
    return " (content not recorded)"


# --- the selection ------------------------------------------------------------


def _selected_text(selection: str, lookup: "_Lookup") -> str | None:
    """The selected words: from the page's file, else from the block's text as last recorded.

    Ranges in a block count its text as drawn (`pages.drawn`). None when
    neither has the words, or the page is sensitive.
    """
    try:
        address = parse_address(selection)
    except ValueError:
        return None
    if address.start is None or address.end is None:
        return None
    from pages.drawn import drawn_text, range_text

    path = _page_file(address.target)
    if path is not None:
        import layout
        from pages.lib import read_page

        try:
            words = None if layout.is_sensitive(path) else range_text(read_page(path), address)
        except (OSError, ValueError):
            return None
        # A body range is the file's own text: leave out the ids at the ends of its lines.
        return (re.sub(r"[ \t]+\^[a-z0-9]{4}(?=\n|$)", "", words) if words and address.block is None else words) or None
    if address.block is None:
        return None
    recorded = lookup.block_text(Address(address.target, block=address.block))
    text = drawn_text(recorded) if recorded is not None else None
    if text is None or address.end > len(text):
        return None
    return text[address.start : address.end] or None


def _page_file(target: str) -> "Path | None":
    """The page's file in the page home, by its name alone: no id index, so it is quick at every prompt.

    None on the old layout, which has no page home, and for a page kept
    elsewhere or under another name.
    """
    import layout

    if not target.startswith("page.") or "/" in target:
        return None
    home = layout.store_for("page")
    path = home / f"{target.removeprefix('page.')}.md" if home is not None else None
    return path if path is not None and path.is_file() else None


# --- reading helpers ----------------------------------------------------------


class _Lookup:
    """Acts by id and block texts, reading each day file at most once."""

    def __init__(self, window: list[Act], principal: str | None):
        self.principal = principal
        self.by_id = {act.id: act for act in window}
        self.days: dict[date, list[Act]] = {}

    def _day(self, day: date) -> list[Act]:
        if day not in self.days:
            path = day_file(day, self.principal)
            self.days[day] = list(read_acts(day=day, principal=self.principal)) if path.is_file() else []
            for act in self.days[day]:
                self.by_id.setdefault(act.id, act)
        return self.days[day]

    def get(self, act_id: object) -> Act | None:
        if not isinstance(act_id, str):
            return None
        if act_id in self.by_id:
            return self.by_id[act_id]
        try:
            day, _ = parse_act_id(act_id)
        except ValueError:
            return None
        self._day(day)
        return self.by_id.get(act_id)

    def block_text(self, block: Address) -> str | None:
        target, block_id = block.target, block.block
        today = env.now().date()
        for back in range(SELECTION_LOOKBACK_DAYS):
            for act in reversed(self._day(today - timedelta(days=back))):
                at = act.fields.get("at") if isinstance(act.fields, dict) else None
                if not isinstance(at, str):
                    continue
                try:
                    address = parse_address(at)
                except ValueError:
                    continue
                if address.target != target or address.block != block_id:
                    continue
                if act.op == "delete":
                    return None
                if act.op in ("insert", "edit") and isinstance(act.fields.get("after"), str):
                    return act.fields["after"]
        return None


# --- formatting ---------------------------------------------------------------


def _target(address: str) -> str:
    try:
        return parse_address(address).target
    except ValueError:
        return address


def _anchor(address: object) -> str:
    """The part of an address after its target: `^k3f9`, `#about`, `^k3f9:2-12`, `:0-40`."""
    if not isinstance(address, str):
        return ""
    try:
        parsed = parse_address(address)
    except ValueError:
        return ""
    out = ""
    if parsed.block is not None:
        out = f"^{parsed.block}"
    elif parsed.field is not None:
        out = f"#{parsed.field}"
    if parsed.start is not None:
        out += f":{parsed.start}-{parsed.end}"
    return out


def _around_change(before: str, after: str, context: int = 30) -> tuple[str, str]:
    """Both texts cut to the part that changed, with some context, when they are too long to show whole."""
    b, a = " ".join(before.split()), " ".join(after.split())
    if len(b) <= VALUE_MAX and len(a) <= VALUE_MAX:
        return b, a
    shortest = min(len(b), len(a))
    prefix = 0
    while prefix < shortest and b[prefix] == a[prefix]:
        prefix += 1
    suffix = 0
    while suffix < shortest - prefix and b[-1 - suffix] == a[-1 - suffix]:
        suffix += 1
    start = max(0, prefix - context)

    def cut(text: str) -> str:
        stop = min(len(text), len(text) - suffix + context)
        return ("…" if start else "") + text[start:stop] + ("…" if stop < len(text) else "")

    return cut(b), cut(a)


def _trim(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= VALUE_MAX else flat[: VALUE_MAX - 1] + "…"


def _value(value: object) -> str:
    if value is None:
        return "nothing"
    if isinstance(value, str):
        return f'"{_trim(value)}"'
    if isinstance(value, (dict, list)):
        return _trim(json.dumps(value, ensure_ascii=False, separators=(", ", ": ")))
    return str(value)


def _time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _clock(t: str) -> str:
    moment = _time(t)
    return moment.strftime("%H:%M") if moment else str(t)


def _duration(start: object, end: object) -> str:
    a, b = _time(start), _time(end)
    if a is None or b is None:
        return "for a while"
    seconds = max(int((b - a).total_seconds()), 0)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"
