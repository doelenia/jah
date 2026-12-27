"""activity/cli.py on a fixture copy: act, activity, rebuild-current, with the daemon off and on (a fake)."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml
from fixtures import RootTestCase, selected_layout

from activity import current as cur
from activity import store

CLI = Path(__file__).resolve().parents[1] / "cli.py"

# Where the activity store is in each layout (the code finds it through layout.store_named).
ACTIVITY = {"v0": "activity", "v1": "items/activity"}[selected_layout()]


def write_daemon_json(info: dict) -> None:
    """daemon.json where the daemon writes it: the machine folder (JAH_STATE in tests), never the principal's tree."""
    path = store.daemon_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(info), encoding="utf-8")


def run(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        input=stdin if stdin is not None else "",
        capture_output=True,
        text=True,
        env=dict(os.environ),
        timeout=120,
    )


class DaemonOffTest(RootTestCase):
    def day(self) -> Path:
        return self.principal_root / ACTIVITY / "2026-12-22.jsonl"

    def test_act_then_activity_round_trips(self) -> None:
        result = run("act", "--op", "open", "--at", "page.demo-notes", "--view", "mac.side")
        self.assertEqual(result.returncode, 0, result.stderr)
        written = json.loads(result.stdout)
        self.assertEqual(written["id"], "2026-12-22.24")
        self.assertEqual((written["actor"], written["via"], written["op"]), ("jah", "cli", "open"))

        listed = run("activity", "--since", "2026-12-22.23")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual([json.loads(line) for line in listed.stdout.splitlines()], [written])

        today = run("activity")
        self.assertEqual(len(today.stdout.splitlines()), 24)
        self.assertEqual(len(run("activity", "--all").stdout.splitlines()), 51)
        self.assertEqual(len(run("activity", "--day", "2026-12-20").stdout.splitlines()), 9)

        present = cur.load_current()
        self.assertEqual(present["views"]["mac"]["side"], "page.demo-notes")
        self.assertEqual(present["recent"][0], "page.demo-notes")

    def test_act_from_stdin(self) -> None:
        fields = {
            "op": "suggest",
            "at": "page.demo-notes#^d1a2",
            "act": {"op": "edit", "at": "page.demo-notes#^d1a2", "before": "Outline the demo flow", "after": "Outline the demo, step by step"},
            "why": "More precise.",
            "evidence": ["2026-12-20.7"],
            "session": "session.2026-12-22-001",
        }
        result = run("act", stdin=json.dumps(fields))
        self.assertEqual(result.returncode, 0, result.stderr)
        written = json.loads(result.stdout)
        self.assertEqual(written["act"], fields["act"])
        self.assertEqual(cur.load_current()["open_suggestions"], ["2026-12-22.8", written["id"]])

        message = run("act", "--op", "message", "--at", "session.2026-12-22-001", "--after", "Go on.", "--attach", "page.demo-notes#^d1a2")
        self.assertEqual(message.returncode, 0, message.stderr)
        self.assertEqual(json.loads(message.stdout)["attach"], ["page.demo-notes#^d1a2"])

        flagged = run(
            "act", "--op", "suggest", "--at", "page.demo-notes#^d3b4", "--why", "Shorter.",
            "--act", json.dumps({"op": "edit", "at": "page.demo-notes#^d3b4", "before": "Collect feedback after the walk", "after": "Collect feedback"}),
            "--evidence", "2026-12-20.6",
        )
        self.assertEqual(flagged.returncode, 0, flagged.stderr)
        self.assertEqual(json.loads(flagged.stdout)["evidence"], ["2026-12-20.6"])

    def test_the_principal_looks(self) -> None:
        result = run("act", "--actor", "principal", "--via", "writer@mac", "--op", "pin", "--at", "page.demo-notes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(cur.load_current()["pinned"], ["page.issue-0-thoughts", "page.demo-notes"])

    def test_refusals_write_nothing(self) -> None:
        before = self.day().read_bytes()
        cases = [
            (("act", "--op", "accept", "--ref", "2026-12-22.8"), None, "principal's answer"),
            (("act", "--actor", "principal", "--op", "reject", "--ref", "2026-12-22.8"), None, "principal's answer"),
            (("act", "--op", "pin", "--at", "page.demo-notes"), None, "actor jah may append"),
            (("act", "--actor", "principal", "--op", "edit", "--at", "page.demo-notes#^d1a2", "--before", "a", "--after", "b"), None, "actor principal may append"),
            (("act",), json.dumps({"actor": "external", "via": "file", "op": "edit", "at": "x.md"}), "watcher"),
            (("act", "--op", "open", "--at", "page.demo-notes"), None, "open needs view"),
            (("act",), "", "stdin is empty"),
            (("act",), "[1]", "one JSON object"),
            (("act",), "{nope", "not JSON"),
            (("act", "--op", "suggest", "--at", "page.demo-notes", "--why", "x", "--act", "{bad"), None, "--act is not JSON"),
        ]
        for args, stdin, message in cases:
            with self.subTest(args=args, stdin=stdin):
                result = run(*args, stdin=stdin)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(message, result.stderr)
        self.assertEqual(self.day().read_bytes(), before)

    def test_note_and_advance(self) -> None:
        result = run("activity", "--note", "claude-code", "--cap", "10000")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("# Jah activity"))
        self.assertLessEqual(len(result.stdout.rstrip("\n")), 10_000)
        self.assertEqual(cur.load_current()["seen"]["claude-code"], "2026-12-21.18")  # no --advance, no move

        advanced = run("activity", "--note", "claude-code", "--advance")
        self.assertEqual(advanced.returncode, 0, advanced.stderr)
        self.assertEqual(advanced.stdout, result.stdout)
        self.assertEqual(cur.load_current()["seen"]["claude-code"], "2026-12-22.23")

        again = run("activity", "--note", "claude-code", "--advance")
        self.assertEqual((again.returncode, again.stdout), (0, ""))

        small = run("activity", "--note", "codex", "--cap", "500", "--advance")
        self.assertLessEqual(len(small.stdout.rstrip("\n")), 500)
        self.assertIn("not shown", small.stdout)
        self.assertEqual(cur.load_current()["seen"]["codex"], "2026-12-22.23")

    def test_activity_usage_errors(self) -> None:
        self.assertEqual(run("activity", "--since", "soon").returncode, 1)
        self.assertEqual(run("activity", "--advance").returncode, 2)
        self.assertEqual(run("activity", "--note", "codex", "--cap", "0").returncode, 1)

    def test_rebuild_current(self) -> None:
        check = run("rebuild-current", "--check")
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.assertIn("matches", check.stdout)

        path = cur.current_path()
        fixture = yaml.safe_load(path.read_text(encoding="utf-8"))
        path.write_text(yaml.safe_dump({"pinned": ["page.wrong"], "seen": {"claude-code": "2026-12-22.3"}}), encoding="utf-8")
        differ = run("rebuild-current", "--check")
        self.assertEqual(differ.returncode, 1)
        self.assertIn("pinned", differ.stdout)

        printed = run("rebuild-current", "--print")
        self.assertEqual(printed.returncode, 0, printed.stderr)
        self.assertEqual(yaml.safe_load(printed.stdout)["seen"], {"claude-code": "2026-12-22.3"})
        self.assertEqual(yaml.safe_load(path.read_text(encoding="utf-8"))["pinned"], ["page.wrong"])  # --print writes nothing

        rebuilt = run("rebuild-current")
        self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
        expected = dict(fixture, seen={"claude-code": "2026-12-22.3"})
        self.assertEqual(yaml.safe_load(path.read_text(encoding="utf-8")), expected)


class FakeDaemon:
    """A loopback HTTP server that records requests and answers like the daemon's routes."""

    def __init__(self, token: str = "agent-t0k"):
        self.token = token
        self.requests: list[dict] = []
        self.answers: dict[str, tuple[int, object]] = {}
        daemon = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"null")
                daemon.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
                status, answer = daemon.answers.get(self.path, (200, {}))
                data = json.dumps(answer).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def info(self) -> dict:
        return {"port": self.port, "pid": os.getpid(), "agent_token": self.token, "started": "2026-12-22T17:00:00-03:00"}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class DaemonOnTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.daemon = FakeDaemon()
        self.addCleanup(self.daemon.close)
        write_daemon_json(self.daemon.info())
        self.day = self.principal_root / ACTIVITY / "2026-12-22.jsonl"
        self.record = self.day.read_bytes()
        self.present = cur.current_path().read_text(encoding="utf-8")

    def assert_untouched(self) -> None:
        self.assertEqual(self.day.read_bytes(), self.record)
        self.assertEqual(cur.current_path().read_text(encoding="utf-8"), self.present)

    def test_daemon_info_sees_it(self) -> None:
        self.assertEqual(store.daemon_info(), self.daemon.info())

    def test_act_goes_through_the_api(self) -> None:
        answer = {"id": "2026-12-22.24", "t": "2026-12-22T18:00:00-03:00", "actor": "jah", "via": "cli", "op": "open",
                  "at": "page.demo-notes", "view": "mac.side"}
        self.daemon.answers["/api/act"] = (200, answer)
        result = run("act", "--op", "open", "--at", "page.demo-notes", "--view", "mac.side")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), answer)
        self.assertEqual(
            self.daemon.requests,
            [{"path": "/api/act", "auth": "Bearer agent-t0k",
              "body": {"fields": {"op": "open", "at": "page.demo-notes", "view": "mac.side", "via": "cli"}}}],
        )
        self.assert_untouched()

    def test_the_daemon_refuses(self) -> None:
        self.daemon.answers["/api/act"] = (400, {"error": "act is not valid", "issues": ["suggest needs why"]})
        result = run("act", "--op", "suggest", "--at", "page.demo-notes", "--act", '{"op": "edit"}', "--why", "x")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the daemon refused (400): act is not valid", result.stderr)
        self.assertIn("suggest needs why", result.stderr)
        self.assert_untouched()

    def test_the_principal_cannot_act_through_the_agent_credential(self) -> None:
        result = run("act", "--actor", "principal", "--op", "pin", "--at", "page.demo-notes")
        self.assertEqual(result.returncode, 1)
        self.assertIn("agent credential", result.stderr)
        self.assertEqual(self.daemon.requests, [])
        self.assert_untouched()

    def test_advance_goes_through_the_api(self) -> None:
        self.daemon.answers["/api/seen"] = (200, {"seen": {"claude-code": "2026-12-22.23"}})
        result = run("activity", "--note", "claude-code", "--advance")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("# Jah activity"))
        self.assertEqual(
            self.daemon.requests,
            [{"path": "/api/seen", "auth": "Bearer agent-t0k", "body": {"host": "claude-code", "act_id": "2026-12-22.23"}}],
        )
        self.assert_untouched()

    def test_rebuild_refuses_beside_the_daemon(self) -> None:
        result = run("rebuild-current")
        self.assertEqual(result.returncode, 1)
        self.assertIn("daemon is running", result.stderr)
        self.assertEqual(run("rebuild-current", "--check").returncode, 0)
        self.assert_untouched()

    def test_daemon_request_errors(self) -> None:
        self.daemon.answers["/api/seen"] = (404, {"error": "unknown act id"})
        with self.assertRaises(store.DaemonError) as ctx:
            store.daemon_request("POST", "/api/seen", {"host": "codex", "act_id": "2026-12-22.99"})
        self.assertEqual((ctx.exception.status, str(ctx.exception), ctx.exception.refused), (404, "unknown act id", False))


class StaleDaemonTest(RootTestCase):
    """daemon.json names a live pid (this test's), but nothing listens on its port."""

    def setUp(self) -> None:
        super().setUp()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        info = {"port": port, "pid": os.getpid(), "agent_token": "x", "started": "2026-12-20T09:00:00-03:00"}
        write_daemon_json(info)

    def test_refused_connection_falls_back_to_the_engines(self) -> None:
        with self.assertRaises(store.DaemonError) as ctx:
            store.daemon_request("POST", "/api/seen", {})
        self.assertTrue(ctx.exception.refused)
        self.assertIsNone(ctx.exception.status)

        result = run("act", "--op", "close", "--at", "context.demo", "--view", "mac.side")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("stale", result.stderr)
        self.assertEqual(json.loads(result.stdout)["id"], "2026-12-22.24")

        advanced = run("activity", "--note", "codex", "--advance")
        self.assertEqual(advanced.returncode, 0, advanced.stderr)
        self.assertEqual(cur.load_current()["seen"]["codex"], "2026-12-22.24")


if __name__ == "__main__":
    unittest.main()
