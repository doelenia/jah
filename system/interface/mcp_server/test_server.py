"""mcp_server/server.py over stdio, as a host runs it: the tools, and the channel against a fake daemon (api.md)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import queue
import subprocess
import sys
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

from fixtures import RootTestCase

from activity import current as cur
from activity.store import get_act
from mcp_server import server
from mcp_server.fake_daemon import FakeDaemon

SERVER = Path(server.__file__).resolve()
HANDSHAKE = "2025-11-25"


class McpProcess:
    """The server as a subprocess, spoken to in JSON-RPC lines like a host does."""

    def __init__(self, *args: str, argv: list[str] | None = None, cwd: str | Path | None = None):
        self.proc = subprocess.Popen(
            argv if argv is not None else [sys.executable, str(SERVER), *args], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=dict(os.environ), bufsize=1, cwd=cwd,
        )
        self.lines: queue.Queue[dict] = queue.Queue()
        self.notifications: list[dict] = []
        self.stderr: list[str] = []
        self._next = 0
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self) -> None:
        for line in self.proc.stdout:
            if line.strip():
                self.lines.put(json.loads(line))

    def _read_stderr(self) -> None:
        for line in self.proc.stderr:
            self.stderr.append(line)

    def send(self, message: dict) -> None:
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict | None = None, timeout: float = 30.0) -> dict:
        """Send a request and return its response (result or error), keeping notifications that arrive first."""
        self._next += 1
        message: dict = {"jsonrpc": "2.0", "id": self._next, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        deadline = time.monotonic() + timeout
        while True:
            item = self.lines.get(timeout=max(deadline - time.monotonic(), 0.01))
            if item.get("id") == self._next:
                return item
            if "method" in item and "id" not in item:
                self.notifications.append(item)

    def wait_notification(self, method: str, timeout: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            for item in self.notifications:
                if item["method"] == method:
                    return item
            item = self.lines.get(timeout=max(deadline - time.monotonic(), 0.01))
            if "method" in item and "id" not in item:
                self.notifications.append(item)

    def drain(self, seconds: float) -> None:
        """Collect what arrives within `seconds`."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                item = self.lines.get(timeout=max(deadline - time.monotonic(), 0.01))
            except queue.Empty:
                break
            if "method" in item and "id" not in item:
                self.notifications.append(item)

    def initialize(self) -> dict:
        answer = self.request("initialize", {
            "protocolVersion": HANDSHAKE, "capabilities": {}, "clientInfo": {"name": "test-host", "version": "1"}})
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return answer["result"]

    def call(self, name: str, arguments: dict) -> dict:
        return self.request("tools/call", {"name": name, "arguments": arguments})["result"]

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        for stream in (self.proc.stdout, self.proc.stderr):
            try:
                stream.close()
            except OSError:
                pass


def tool_names(proc: McpProcess) -> set[str]:
    return {tool["name"] for tool in proc.request("tools/list")["result"]["tools"]}


class ToolsOverStdioTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.proc = McpProcess("--host", "claude-code")
        self.addCleanup(self.proc.close)

    def test_the_tools(self) -> None:
        init = self.proc.initialize()
        self.assertEqual(init["serverInfo"]["name"], "jah")
        self.assertNotIn("experimental", init["capabilities"])           # no channel unless asked
        self.assertIn("jah_activity", init["instructions"])
        self.assertEqual(tool_names(self.proc), {"jah_activity", "jah_act", "jah_list_items"})

        refused = self.proc.call("jah_act", {"fields": {"op": "accept", "ref": "2026-12-22.8"}})
        self.assertTrue(refused["isError"])
        self.assertIn("principal's", refused["content"][0]["text"])

        suggested = self.proc.call("jah_act", {"fields": {
            "op": "suggest", "at": "page.demo-notes#^d1a2", "why": "Shorter.",
            "act": {"op": "edit", "at": "page.demo-notes#^d1a2", "before": "Outline the demo flow", "after": "Outline"},
        }})
        self.assertFalse(suggested.get("isError", False), suggested)
        act_id = suggested["structuredContent"]["act"]["id"]
        self.assertEqual(get_act(act_id).op, "suggest")
        self.assertEqual(get_act(act_id).via, "claude-code")
        self.assertIn(act_id, cur.load_current()["open_suggestions"])

        note = self.proc.call("jah_activity", {"since": "2026-12-22.20"})
        self.assertIn("4 new acts since 2026-12-22.20", note["content"][0]["text"])
        listed = self.proc.call("jah_list_items", {"context": "project.demo", "type": "page"})
        self.assertEqual(listed["structuredContent"]["context"], "project.demo")
        unknown = self.proc.call("reply", {"session_id": "s", "text": "x"})     # reply needs --channel
        self.assertTrue(unknown["isError"])

    def test_codex_acts_as_codex(self) -> None:
        proc = McpProcess("--host", "codex")
        self.addCleanup(proc.close)
        proc.initialize()
        opened = proc.call("jah_act", {"fields": {"op": "open", "at": "page.demo-notes", "view": "mac.side"}})
        self.assertEqual(opened["structuredContent"]["act"]["via"], "codex")


class ChannelTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.daemon = FakeDaemon()
        self.addCleanup(self.daemon.close)

    def start(self) -> McpProcess:
        proc = McpProcess("--host", "claude-code", "--channel")
        self.addCleanup(proc.close)
        return proc

    def test_one_deliver_becomes_one_notification(self) -> None:
        self.daemon.write_daemon_json()
        window = {"CLAUDE_CODE_SESSION_ID": "0f-thread", "JAH_SESSION": "session.demo.2026-12-22-001"}
        with unittest.mock.patch.dict(os.environ, window):
            proc = self.start()
        init = proc.initialize()
        self.assertEqual(init["protocolVersion"], HANDSHAKE)               # never the 2026-07-28 era
        self.assertEqual(init["capabilities"]["experimental"], {"claude/channel": {}})   # no permission relay
        self.assertIn("reply tool", init["instructions"])
        self.assertEqual(tool_names(proc), {"jah_activity", "jah_act", "jah_list_items", "reply"})

        self.assertTrue(self.daemon.wait_for_channel(), "".join(proc.stderr))
        connect = [r for r in self.daemon.requests if r["path"] == "/ws"][-1]
        self.assertEqual((connect["auth"], connect["query"]),
                         ("Bearer agent-t0k", {"role": "channel", "host": "claude-code", "thread": "0f-thread",
                                               "session": "session.demo.2026-12-22-001"}))

        self.daemon.send_raw({"type": "act", "act": {"id": "2026-12-22.24"}})   # not a deliver: ignored
        self.assertTrue(self.daemon.deliver("session.demo.2026-12-22-001", "Look at ^d1a2 again."))
        note = proc.wait_notification("notifications/claude/channel")
        self.assertEqual(note["params"], {"content": "Look at ^d1a2 again.",
                                          "meta": {"session_id": "session.demo.2026-12-22-001"}})
        proc.drain(0.7)
        self.assertEqual([n for n in proc.notifications if n["method"] == "notifications/claude/channel"], [note])

        answered = proc.call("reply", {"session_id": "session.demo.2026-12-22-001", "text": "On it."})
        self.assertFalse(answered.get("isError", False), answered)
        self.assertEqual(self.daemon.posts("/api/act")[-1]["body"], {"fields": {
            "op": "message", "at": "session.demo.2026-12-22-001", "after": "On it.", "via": "claude-code",
            "session": "session.demo.2026-12-22-001"}})

    def test_the_daemon_may_start_later(self) -> None:
        proc = self.start()
        proc.initialize()
        proc.drain(0.5)
        self.assertEqual(self.daemon.channels, [])                          # no daemon.json yet: nothing to reach
        self.daemon.write_daemon_json()
        self.assertTrue(self.daemon.wait_for_channel(timeout=15), "".join(proc.stderr))
        self.daemon.deliver(None, "Hello.")
        self.assertEqual(proc.wait_notification("notifications/claude/channel")["params"], {"content": "Hello."})

    def test_no_channel_before_the_handshake_and_no_modern_era(self) -> None:
        self.daemon.write_daemon_json()
        proc = self.start()
        time.sleep(1.0)
        self.assertEqual(self.daemon.channel_log, [])                       # waits for initialized
        discover = proc.request("server/discover", {})
        self.assertEqual(discover["error"]["code"], -32601)                  # a 2026-era client falls back to initialize


class ChannelParamsTest(unittest.TestCase):
    def test_only_delivers_for_the_host(self) -> None:
        self.assertEqual(server.channel_params({"type": "deliver", "host": "claude-code", "session_id": "s", "text": "t"}),
                         {"content": "t", "meta": {"session_id": "s"}})
        self.assertIsNone(server.channel_params({"type": "deliver", "host": "codex", "text": "t"}))
        self.assertIsNone(server.channel_params({"type": "act", "act": {}}))
        self.assertIsNone(server.channel_params({"type": "deliver", "host": "claude-code", "text": 3}))
        self.assertIsNone(server.channel_params("deliver"))

    def test_the_url_says_only_what_the_window_knows(self) -> None:
        base = "ws://127.0.0.1:8787/ws?role=channel&host=claude-code"
        for env, query in (({}, ""), ({"CLAUDE_CODE_SESSION_ID": "a b&c"}, "&thread=a+b%26c"), ({"JAH_SESSION": "session.x"}, "&session=session.x")):
            with self.subTest(env), unittest.mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "", "JAH_SESSION": "", **env}):
                self.assertEqual(server.channel_url({"port": 8787}), base + query)

    def test_channel_only_for_claude_code(self) -> None:
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            server.main(["--host", "codex", "--channel"])


if __name__ == "__main__":
    unittest.main()
