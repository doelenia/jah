#!/usr/bin/env python3
"""Stands in for `claude -p ... --input-format stream-json --output-format stream-json`: replays one recorded run per call.

    fake_claude.py --script RECORDING.json --log LOG.jsonl [claude's own arguments...]

A recording is `{"note": "...", "runs": [run, ...]}`. Call n (counted by the lines already
in the log) replays `runs[n]`. A run is `{"steps": [...], "ignore": ["SIGINT", ...]}`;
`ignore` names signals the run does not end on. Each step is one of:

- `{"out": {...}}`: write this stream-json message to stdout. The string `"$session_id"`
  becomes the id after `--resume` or `--session-id`, and `"$cwd"` the working directory.
- `{"ask": {...}, "id": "req-1", "allow": [...], "deny": [...]}`: send this `can_use_tool` request, wait for
  its answer on stdin, add the answer to `LOG.answers`, then replay the steps for it.
- `{"stderr": "text"}`: write a line to stderr.
- `{"sleep": 0.05}`: wait that many seconds.
- `{"wait_signal": true}`: wait until a signal the run does not ignore arrives.
- `{"exit": 1}`: exit with that code now.

Before replaying it reads one message from stdin, then logs `{"argv", "stdin", "cwd", "jah_session"}`
as one line (`stdin` is the message's text). After its steps it ends only when stdin is closed, like the
real one. SIGINT exits 130 and SIGTERM 143, unless ignored.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from typing import Any


def fill(value: Any, names: dict[str, str]) -> Any:
    if isinstance(value, str) and value in names:
        return names[value]
    if isinstance(value, dict):
        return {k: fill(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, names) for v in value]
    return value


def flag_value(argv: list[str], flag: str) -> str | None:
    if flag in argv and argv.index(flag) + 1 < len(argv):
        return argv[argv.index(flag) + 1]
    return None


def replay(steps: list[dict], names: dict[str, str], answers: str) -> int | None:
    """Play the steps; the exit code when one says so."""
    for step in steps:
        if "out" in step:
            write(fill(step["out"], names))
        elif "ask" in step:
            write({"type": "control_request", "request_id": step["id"], "request": {"subtype": "can_use_tool", **fill(step["ask"], names)}})
            answer = json.loads(sys.stdin.readline())["response"]
            if answer["request_id"] != step["id"]:
                raise ValueError(f"an answer to {answer['request_id']}, not to {step['id']}")
            with open(answers, "a", encoding="utf-8") as f:
                f.write(json.dumps(answer) + "\n")
            code = replay(step.get(answer["response"]["behavior"], []), names, answers)
            if code is not None:
                return code
        elif "stderr" in step:
            print(step["stderr"], file=sys.stderr, flush=True)
        elif "sleep" in step:
            time.sleep(step["sleep"])
        elif step.get("wait_signal"):
            while True:
                time.sleep(0.05)
        elif "exit" in step:
            return int(step["exit"])
    return None


def write(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--script", required=True)
    parser.add_argument("--log", required=True)
    args, claude_argv = parser.parse_known_args()
    with open(args.script, encoding="utf-8") as f:
        runs = json.load(f)["runs"]
    try:
        with open(args.log, encoding="utf-8") as f:
            index = sum(1 for line in f if line.strip())
    except FileNotFoundError:
        index = 0
    prompt = json.loads(sys.stdin.readline())["message"]["content"]
    with open(args.log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": claude_argv, "stdin": prompt, "cwd": os.getcwd(), "jah_session": os.environ.get("JAH_SESSION")}) + "\n")
    if index >= len(runs):
        print(f"fake_claude: no run {index} in {args.script}", file=sys.stderr, flush=True)
        return 2
    run = runs[index]

    ignored = set(run.get("ignore", []))
    codes = {"SIGINT": 130, "SIGTERM": 143}
    for name, code in codes.items():
        sig = getattr(signal, name)
        if name in ignored:
            signal.signal(sig, signal.SIG_IGN)
        else:
            signal.signal(sig, lambda *_ , code=code: os._exit(code))

    session = flag_value(claude_argv, "--resume") or flag_value(claude_argv, "--session-id") or ""
    names = {"$session_id": session, "$cwd": os.getcwd()}
    code = replay(run["steps"], names, args.log + ".answers")
    if code is not None:
        return code
    sys.stdin.read()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
