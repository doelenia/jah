"""hooks/post_tool_use.py: a file an agent wrote is attributed through POST /api/attribute, only while the daemon runs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from fixtures import RootTestCase

from activity.current import current_path
from hooks import post_tool_use
from mcp_server.fake_daemon import FakeDaemon

HOOK = Path(post_tool_use.__file__).resolve()

CODEX_PATCH = """*** Begin Patch
*** Update File: items/pages/demo-notes.md
@@
-Outline the demo flow
+Outline the demo, step by step
*** Add File: items/pages/new-idea.md
+---
+id: page.new-idea
+---
*** Update File: projects/demo/context.md
*** Move to: projects/demo/context-2.md
*** Delete File: /etc/hosts
*** End Patch
"""


def run_hook(*args: str, stdin: object, env: dict | None = None) -> subprocess.CompletedProcess:
    text = stdin if isinstance(stdin, str) else json.dumps(stdin)
    return subprocess.run(
        [sys.executable, str(HOOK), *args], input=text, capture_output=True, text=True,
        env=env if env is not None else dict(os.environ), timeout=60,
    )


def claude_write(path: str, tool: str = "Write", cwd: str = "/tmp", response: object = None) -> dict:
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    return {
        "session_id": "abc123", "cwd": cwd, "hook_event_name": "PostToolUse", "tool_name": tool,
        "tool_input": {key: path, "content": "x"},
        "tool_response": response if response is not None else {"filePath": path, "type": "update"},
        "tool_use_id": "toolu_01",
    }


class WrittenPathsTest(RootTestCase):
    def test_claude_code_tools(self) -> None:
        page = str(self.principal_root / "items" / "pages" / "demo-notes.md")
        for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            with self.subTest(tool=tool):
                self.assertEqual(post_tool_use.written_paths(claude_write(page, tool)), [Path(page)])
        self.assertEqual(post_tool_use.written_paths(claude_write(page, "Read")), [])
        self.assertEqual(post_tool_use.written_paths(claude_write(page, "Bash")), [])
        self.assertEqual(post_tool_use.written_paths(claude_write(page, response="Error: file not found")), [])

    def test_a_relative_path_is_read_from_cwd(self) -> None:
        found = post_tool_use.written_paths(claude_write("items/pages/demo-notes.md", cwd=str(self.principal_root)))
        self.assertEqual(found, [self.principal_root / "items" / "pages" / "demo-notes.md"])

    def test_codex_apply_patch(self) -> None:
        hook_input = {"cwd": str(self.principal_root), "hook_event_name": "PostToolUse", "tool_name": "apply_patch",
                      "turn_id": "t1", "tool_input": {"command": CODEX_PATCH}, "tool_response": {}}
        found = post_tool_use.written_paths(hook_input)
        self.assertEqual(found, [
            self.principal_root / "items/pages/demo-notes.md",
            self.principal_root / "items/pages/new-idea.md",
            self.principal_root / "projects/demo/context.md",
            self.principal_root / "projects/demo/context-2.md",
            Path("/etc/hosts"),
        ])
        listed = dict(hook_input, tool_input={"command": ["apply_patch", CODEX_PATCH]})
        self.assertEqual(post_tool_use.written_paths(listed), found)


class DaemonOnTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.daemon = FakeDaemon()
        self.addCleanup(self.daemon.close)
        self.daemon.write_daemon_json()
        self.page = self.principal_root / "items" / "pages" / "demo-notes.md"

    def test_a_claude_code_write_is_attributed(self) -> None:
        result = run_hook("--host", "claude-code", stdin=claude_write(str(self.page)))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(
            [(r["auth"], r["body"]) for r in self.daemon.posts("/api/attribute")],
            [("Bearer agent-t0k", {"path": str(self.page.resolve()), "via": "claude-code"})],
        )

    def test_the_jah_session_goes_along_when_named(self) -> None:
        env = dict(os.environ, JAH_SESSION="session.demo.2026-12-22-001")
        run_hook("--host", "claude-code", stdin=claude_write(str(self.page)), env=env)
        self.assertEqual(self.daemon.posts("/api/attribute")[0]["body"]["session"], "session.demo.2026-12-22-001")

    def test_a_codex_patch_attributes_each_file_inside_the_principal(self) -> None:
        hook_input = {"cwd": str(self.principal_root), "hook_event_name": "PostToolUse", "tool_name": "apply_patch",
                      "tool_input": {"command": CODEX_PATCH}}
        result = run_hook("--host", "codex", stdin=hook_input)
        self.assertEqual(result.returncode, 0, result.stderr)
        sent = [r["body"] for r in self.daemon.posts("/api/attribute")]
        self.assertEqual([b["via"] for b in sent], ["codex"] * 4)
        self.assertEqual([Path(b["path"]).name for b in sent],
                         ["demo-notes.md", "new-idea.md", "context.md", "context-2.md"])  # /etc/hosts is outside

    def test_outside_the_principal_and_other_tools_send_nothing(self) -> None:
        run_hook("--host", "claude-code", stdin=claude_write("/etc/hosts"))
        run_hook("--host", "claude-code", stdin=claude_write(str(self.page), tool="Read"))
        run_hook("--host", "claude-code", stdin=claude_write(str(self.root / "jah.yaml")))
        self.assertEqual(self.daemon.posts("/api/attribute"), [])

    def test_a_daemon_error_is_reported_never_blocking(self) -> None:
        self.daemon.answers["/api/attribute"] = (400, {"error": "outside the principal root"})
        result = run_hook("--host", "claude-code", stdin=claude_write(str(self.page)))
        self.assertEqual(result.returncode, 0)
        self.assertIn("not attributed", result.stderr)


class DaemonOffTest(RootTestCase):
    def test_nothing_happens(self) -> None:
        page = self.principal_root / "items" / "pages" / "demo-notes.md"
        store = current_path().parent                      # the activity store, wherever the layout puts it
        record = sorted(p.read_bytes() for p in store.iterdir())
        result = run_hook("--host", "claude-code", stdin=claude_write(str(page)))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(sorted(p.read_bytes() for p in store.iterdir()), record)

    def test_usage_errors_never_block(self) -> None:
        for args in ((), ("--host", "cursor"), ("--host",), ("--nope",)):
            with self.subTest(args=args):
                result = run_hook(*args, stdin="{}")
                self.assertEqual(result.returncode, 0)
                self.assertIn("jah write hook:", result.stderr)


if __name__ == "__main__":
    unittest.main()
