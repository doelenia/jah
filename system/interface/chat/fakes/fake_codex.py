#!/usr/bin/env python3
"""Stands in for `codex app-server`: replays a recorded exchange over stdio, one JSON message per line.

    fake_codex.py RECORDING.json [--log LOG.jsonl]

A recording is `{"note": "...", "steps": [...]}`. Each step is one of:

- `{"client": {...}}`: read the next message from the client. It must hold these keys and
  values; nested objects match the same way, and the string `"$any"` matches any value.
- `{"server": {...}}`: write this message. The string `"$id"` becomes the id of the last
  client message matched.
- `{"sleep": 0.05}`: wait that many seconds.
- `{"exit": 1}`: exit with that code now (an app-server that dies mid-turn).

After the last step it reads until stdin closes, then exits 0. Every message read goes to
the log as `{"got": message}`. A message that does not match is logged as
`{"mismatch": {"expected", "got", "step"}}` and written to stderr, and the fake exits 3.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

ANY = "$any"


def matches(expected: Any, actual: Any) -> bool:
    if expected == ANY:
        return True
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and matches(v, actual[k]) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(expected) == len(actual) and all(map(matches, expected, actual))
    return expected == actual


def fill(value: Any, last_id: Any) -> Any:
    if value == "$id":
        return last_id
    if isinstance(value, dict):
        return {k: fill(v, last_id) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, last_id) for v in value]
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recording")
    parser.add_argument("--log")
    args = parser.parse_args(argv)
    with open(args.recording, encoding="utf-8") as f:
        steps = json.load(f)["steps"]
    log = open(args.log, "a", encoding="utf-8") if args.log else None

    def record(entry: dict) -> None:
        if log:
            log.write(json.dumps(entry) + "\n")
            log.flush()

    def read() -> Any:
        while True:
            line = sys.stdin.readline()
            if not line:
                return None
            if line.strip():
                message = json.loads(line)
                record({"got": message})
                return message

    last_id: Any = None
    for index, step in enumerate(steps):
        if "client" in step:
            message = read()
            if message is None or not matches(step["client"], message):
                record({"mismatch": {"expected": step["client"], "got": message, "step": index}})
                print(f"fake_codex: step {index}: expected {step['client']}, got {message}", file=sys.stderr, flush=True)
                return 3
            if isinstance(message, dict) and "id" in message:
                last_id = message["id"]
        elif "server" in step:
            sys.stdout.write(json.dumps(fill(step["server"], last_id)) + "\n")
            sys.stdout.flush()
        elif "sleep" in step:
            time.sleep(step["sleep"])
        elif "exit" in step:
            return int(step["exit"])
    while read() is not None:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
