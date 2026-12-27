#!/usr/bin/env python3
"""CLI: act, activity, rebuild-current.

    python3 system/engines/cli.py act --op open --at page.demo-notes --view mac.side
    echo '{"op": "suggest", "at": "…", "act": {…}, "why": "…"}' | python3 system/engines/cli.py act
    python3 system/engines/cli.py activity [--since ID | --day YYYY-MM-DD | --all]
    python3 system/engines/cli.py activity --note claude-code [--cap 10000] [--advance]
    python3 system/engines/cli.py rebuild-current [--check | --print]

`act` takes what `POST /api/act` takes (api.md): as the agent (`actor: jah`,
the default) the `AGENT_OPS`; as the principal (`--actor principal`) the
looking ops, `pin` and `unpin`. `accept` and `reject` apply a suggestion and
`answer` reaches a chat host, so they go through the daemon from the
interface, not here. While the daemon runs, `act` and `--advance` go through
its API with the agent credential; otherwise they write through the engines
(`current.record_act`, `current.advance_seen`). Reading never needs the daemon.
Spec: system/agent/interface.md (Commands).
"""

from __future__ import annotations

import argparse
import json
import sys

import yaml

import env
from activity.current import (
    advance_seen,
    current_lock,
    current_path,
    load_current,
    rebuild_current,
    record_act,
    save_current,
)
from activity.model import AGENT_OPS, LOOKING_OPS, PRINCIPAL_OPS, act_to_json
from activity.note import DEFAULT_CAP, HOST_CAPS, render_note
from activity.store import DaemonError, InvalidAct, daemon_info, daemon_request, read_acts

# What the CLI may append, by actor: what POST /api/act takes from each credential,
# without accept and reject (applying a suggestion needs the daemon).
CLI_OPS = {"jah": AGENT_OPS, "principal": LOOKING_OPS}


def act_main(argv: list[str] | None = None) -> int:
    """`act`: append one act (JSON fields on stdin, or --op --at …)."""
    parser = argparse.ArgumentParser(
        prog="cli.py act",
        description="Append one act. Fields as a JSON object on stdin, or as flags starting with --op.",
    )
    parser.add_argument("--op", help="the op (open, close, select, view, pin, unpin, suggest, message, …)")
    parser.add_argument("--at", help="the address acted on")
    parser.add_argument("--view", help="the pane: <device>.main or <device>.side")
    parser.add_argument("--why", help="the reason, one line")
    parser.add_argument("--session", help="the Jah session id, when the act comes from one")
    parser.add_argument("--ref", help="the act or request an act refers to")
    parser.add_argument("--target", help="start: the address the session works on")
    parser.add_argument("--before", help="the value before (text)")
    parser.add_argument("--after", help="the value after (text); a message's text")
    parser.add_argument("--from", dest="from_", metavar="FROM", help="view: when the visit began (ISO 8601)")
    parser.add_argument("--to", help="view: when the visit ended (ISO 8601)")
    parser.add_argument("--attach", action="append", metavar="ADDRESS", help="message: an attached address (repeat)")
    parser.add_argument("--evidence", action="append", metavar="ACT_ID", help="suggest: an act it rests on (repeat)")
    parser.add_argument("--act", dest="proposed", metavar="JSON", help="suggest: the proposed act as JSON")
    parser.add_argument("--actor", choices=sorted(CLI_OPS), help="who acts (default jah)")
    parser.add_argument("--via", help="the surface (default cli)")
    args = parser.parse_args(argv)

    try:
        fields = _fields_from_flags(args) if args.op else _fields_from_stdin()
    except ValueError as exc:
        print(f"act: {exc}", file=sys.stderr)
        return 1
    if args.actor:
        fields["actor"] = args.actor
    if args.via:
        fields["via"] = args.via
    fields.setdefault("actor", "jah")
    fields.setdefault("via", "cli")

    refusal = _refusal(fields)
    if refusal:
        print(f"act: {refusal}", file=sys.stderr)
        return 1

    info = daemon_info()
    if info:
        if fields["actor"] != "jah":
            print(
                "act: the daemon is running, and the CLI acts through it with the agent credential (actor jah); "
                "the principal's acts come from the interface",
                file=sys.stderr,
            )
            return 1
        body = {key: value for key, value in fields.items() if key != "actor"}
        try:
            answer = daemon_request("POST", "/api/act", {"fields": body}, info=info)
        except DaemonError as exc:
            if not exc.refused:
                _print_daemon_error("act", exc)
                return 1
            print(f"act: {exc}; daemon.json is stale, writing directly", file=sys.stderr)
        else:
            print(json.dumps(answer, ensure_ascii=False))
            return 0

    try:
        act = record_act(fields)
    except InvalidAct as exc:
        print("act: not written:", file=sys.stderr)
        for issue in exc.issues:
            print(f"  - {issue}", file=sys.stderr)
        return 1
    print(act_to_json(act))
    return 0


def activity_main(argv: list[str] | None = None) -> int:
    """`activity [--since ID] [--note HOST --cap N [--advance]]`."""
    parser = argparse.ArgumentParser(
        prog="cli.py activity",
        description=(
            "Print acts as record lines (today's by default), or the note a chat host gets. "
            "--advance moves seen[HOST] to the last act the note covers."
        ),
    )
    which = parser.add_mutually_exclusive_group()
    parser.add_argument("--since", metavar="ID", help="acts after this act id (not included)")
    which.add_argument("--day", metavar="YYYY-MM-DD", help="the acts of one day")
    which.add_argument("--all", action="store_true", help="the whole record")
    parser.add_argument("--note", metavar="HOST", help="print HOST's note (claude-code, codex) instead of acts")
    parser.add_argument("--cap", type=int, metavar="N", help="the note's cap in characters (default by host, 10000)")
    parser.add_argument("--advance", action="store_true", help="with --note: move seen[HOST] to the last act covered")
    args = parser.parse_args(argv)

    if args.note is None and (args.cap is not None or args.advance):
        parser.error("--cap and --advance go with --note HOST")
    if args.note is not None:
        if args.day or args.all:
            parser.error("--day and --all do not go with --note")
        return _note(args.note, args.cap, args.since, args.advance)

    try:
        if args.all:
            acts = read_acts(since=args.since)
        elif args.day:
            acts = read_acts(since=args.since, day=args.day)
        elif args.since:
            acts = read_acts(since=args.since)
        else:
            acts = read_acts(day=env.now().date())
        for act in acts:
            print(act_to_json(act))
    except ValueError as exc:
        print(f"activity: {exc}", file=sys.stderr)
        return 1
    return 0


def rebuild_main(argv: list[str] | None = None) -> int:
    """`rebuild-current`: rebuild current.yaml from the record."""
    parser = argparse.ArgumentParser(
        prog="cli.py rebuild-current",
        description="Rebuild current.yaml from the record, keeping seen.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="compare with current.yaml (except seen); write nothing")
    mode.add_argument("--print", dest="print_only", action="store_true", help="print the rebuilt file; write nothing")
    args = parser.parse_args(argv)

    if args.check:
        rebuilt = rebuild_current()
        present = load_current()
        present.pop("seen", None)
        differ = [key for key in sorted(set(rebuilt) | set(present)) if rebuilt.get(key) != present.get(key)]
        if not differ:
            print("current.yaml matches the record (seen not compared).")
            return 0
        print("current.yaml differs from the record in: " + ", ".join(differ))
        for key in differ:
            print(f"\n{key} in current.yaml:\n" + _yaml({key: present.get(key)}), end="")
            print(f"{key} from the record:\n" + _yaml({key: rebuilt.get(key)}), end="")
        return 1

    if args.print_only:
        rebuilt = rebuild_current()
        rebuilt["seen"] = load_current()["seen"]
        print(_yaml(rebuilt), end="")
        return 0

    if daemon_info():
        print(
            "rebuild-current: the daemon is running and keeps current.yaml; it rebuilds it when it starts. "
            "Use --check or --print to look without writing.",
            file=sys.stderr,
        )
        return 1
    with current_lock():
        rebuilt = rebuild_current()
        rebuilt["seen"] = load_current()["seen"]
        save_current(rebuilt)
    print(f"Rebuilt {current_path()} from the record (seen kept).")
    return 0


# --- inside -------------------------------------------------------------------


def _fields_from_flags(args: argparse.Namespace) -> dict:
    fields: dict = {"op": args.op}
    for key, value in (
        ("at", args.at),
        ("view", args.view),
        ("why", args.why),
        ("session", args.session),
        ("ref", args.ref),
        ("target", args.target),
        ("before", args.before),
        ("after", args.after),
        ("from", args.from_),
        ("to", args.to),
        ("attach", args.attach),
        ("evidence", args.evidence),
    ):
        if value is not None:
            fields[key] = value
    if args.proposed is not None:
        try:
            fields["act"] = json.loads(args.proposed)
        except ValueError as exc:
            raise ValueError(f"--act is not JSON: {exc}") from exc
    return fields


def _fields_from_stdin() -> dict:
    if sys.stdin is None or sys.stdin.isatty():
        raise ValueError("give the act's fields as a JSON object on stdin, or as flags starting with --op")
    raw = sys.stdin.read()
    if not raw.strip():
        raise ValueError("stdin is empty: give the act's fields as a JSON object, or flags starting with --op")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError(f"stdin is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("stdin must hold one JSON object: the act's fields")
    return data


def _refusal(fields: dict) -> str | None:
    actor, op = fields.get("actor"), fields.get("op")
    if op in PRINCIPAL_OPS:
        return (
            f"{op} is the principal's answer and goes through the daemon from the interface "
            "(it applies the suggestion or reaches the chat host); the CLI does not make it"
        )
    allowed = CLI_OPS.get(actor) if isinstance(actor, str) else None
    if allowed is None:
        return f"actor must be one of {', '.join(sorted(CLI_OPS))}; external acts come from the daemon's watcher"
    if op not in allowed:
        return f"actor {actor} may append {', '.join(sorted(allowed))} here, not {op!r}"
    return None


def _note(host: str, cap: int | None, since: str | None, advance: bool) -> int:
    limit = cap if cap is not None else HOST_CAPS.get(host, DEFAULT_CAP)
    try:
        text, last = render_note(host, limit, since=since)
    except ValueError as exc:
        print(f"activity: {exc}", file=sys.stderr)
        return 1
    if text:
        print(text)
    if advance and last:
        return _advance(host, last)
    return 0


def _advance(host: str, act_id: str) -> int:
    info = daemon_info()
    if info:
        try:
            daemon_request("POST", "/api/seen", {"host": host, "act_id": act_id}, info=info)
            return 0
        except DaemonError as exc:
            if not exc.refused:
                _print_daemon_error("activity --advance", exc)
                return 1
            print(f"activity --advance: {exc}; daemon.json is stale, moving seen directly", file=sys.stderr)
    try:
        advance_seen(host, act_id)
    except (ValueError, LookupError) as exc:
        print(f"activity --advance: {exc}", file=sys.stderr)
        return 1
    return 0


def _print_daemon_error(command: str, exc: DaemonError) -> None:
    if exc.status is None:
        print(f"{command}: {exc}", file=sys.stderr)
        return
    print(f"{command}: the daemon refused ({exc.status}): {exc}", file=sys.stderr)
    body = exc.body if isinstance(exc.body, dict) else {}
    for issue in body.get("issues") or []:
        print(f"  - {issue}", file=sys.stderr)


def _yaml(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)


if __name__ == "__main__":
    raise SystemExit(act_main())
