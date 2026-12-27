"""The hook sample configs run as their host would run them, on a fixture copy (nothing is installed)."""

from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path

from fixtures import RootTestCase

from activity import current as cur
from mcp_server.fake_daemon import FakeDaemon

HOOKS = Path(__file__).resolve().parent
REPO = HOOKS.parents[2]   # the checkout: where a host's project folder would be


def commands(sample: str, event: str) -> list[dict]:
    data = json.loads((HOOKS / sample).read_text(encoding="utf-8"))
    return [hook for group in data["hooks"][event] for hook in group["hooks"]]


def run_shell(command: str, stdin: dict, *, cwd: Path, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, **(extra_env or {}))
    return subprocess.run(["/bin/sh", "-c", command], input=json.dumps(stdin), capture_output=True, text=True,
                          cwd=cwd, env=env, timeout=60)


class ClaudeSampleTest(RootTestCase):
    """`.claude/settings.json`: commands through the shell, with $CLAUDE_PROJECT_DIR (this checkout's path has a space)."""

    def test_shape(self) -> None:
        data = json.loads((HOOKS / "claude-settings.sample.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data["hooks"]), {"SessionStart", "UserPromptSubmit", "PostToolUse"})
        self.assertEqual(data["hooks"]["PostToolUse"][0]["matcher"], "Write|Edit|MultiEdit|NotebookEdit")
        for event in data["hooks"]:
            for hook in commands("claude-settings.sample.json", event):
                self.assertEqual(hook["type"], "command")
                self.assertLessEqual(hook["timeout"], 30)

    def test_the_prompt_hook_runs(self) -> None:
        (hook,) = commands("claude-settings.sample.json", "UserPromptSubmit")
        result = run_shell(hook["command"], {"hook_event_name": "UserPromptSubmit", "prompt": "hi"},
                           cwd=Path("/"), extra_env={"CLAUDE_PROJECT_DIR": str(REPO)})
        self.assertEqual(result.returncode, 0, result.stderr)
        note = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(note), 10_000)
        self.assertEqual(cur.load_current()["seen"]["claude-code"], "2026-12-22.23")

    def test_an_opening_chat_finds_the_interface(self) -> None:
        daemon = FakeDaemon()
        self.addCleanup(daemon.close)
        daemon.write_daemon_json()
        for sample, cwd in (("claude-settings.sample.json", Path("/")), ("codex-hooks.sample.json", REPO)):
            with self.subTest(sample=sample):
                (hook,) = commands(sample, "SessionStart")
                result = run_shell(hook["command"], {"hook_event_name": "SessionStart", "source": "startup"}, cwd=cwd,
                                   extra_env={"CLAUDE_PROJECT_DIR": str(REPO), "JAH_INTERFACE": ""})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"http://127.0.0.1:{daemon.port}/", json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"])

    def test_the_write_hook_runs(self) -> None:
        daemon = FakeDaemon()
        self.addCleanup(daemon.close)
        daemon.write_daemon_json()
        (hook,) = commands("claude-settings.sample.json", "PostToolUse")
        page = self.principal_root / "items" / "pages" / "demo-notes.md"
        result = run_shell(hook["command"], {"hook_event_name": "PostToolUse", "tool_name": "Edit",
                                             "tool_input": {"file_path": str(page)}, "tool_response": {}},
                           cwd=Path("/"), extra_env={"CLAUDE_PROJECT_DIR": str(REPO)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(daemon.posts("/api/attribute")), 1)


class CodexSampleTest(RootTestCase):
    """`.codex/hooks.json`: commands relative to the session's cwd, which is the Jah root."""

    def test_the_prompt_hook_runs(self) -> None:
        (hook,) = commands("codex-hooks.sample.json", "UserPromptSubmit")
        result = run_shell(hook["command"], {"hook_event_name": "UserPromptSubmit", "turn_id": "t1", "prompt": "hi"},
                           cwd=REPO)
        self.assertEqual(result.returncode, 0, result.stderr)
        note = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(note) / 4, 2_500)
        self.assertEqual(cur.load_current()["seen"]["codex"], "2026-12-22.23")

    def test_the_patch_hook_runs(self) -> None:
        daemon = FakeDaemon()
        self.addCleanup(daemon.close)
        daemon.write_daemon_json()
        (hook,) = commands("codex-hooks.sample.json", "PostToolUse")
        patch = "*** Begin Patch\n*** Update File: items/pages/demo-notes.md\n@@\n-a\n+b\n*** End Patch\n"
        result = run_shell(hook["command"], {"hook_event_name": "PostToolUse", "tool_name": "apply_patch",
                                             "cwd": str(self.principal_root), "tool_input": {"command": patch}},
                           cwd=REPO)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([r["body"]["via"] for r in daemon.posts("/api/attribute")], ["codex"])


if __name__ == "__main__":
    unittest.main()
