"""hooks/prompt_context.py: the note at each prompt, within each host's cap, and `seen` moved, daemon off and on."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from fixtures import RootTestCase

from activity import current as cur
from activity.note import CHARS_PER_TOKEN
from activity.store import daemon_file
from hooks import prompt_context
from interfaces.running import Running
from mcp_server.fake_daemon import FakeDaemon

ON = Running(True, url="http://127.0.0.1:5240/")
HOOK = Path(prompt_context.__file__).resolve()
CAPS = {"claude-code": 10_000, "codex": 10_000}   # Claude Code: 10,000 characters; Codex: about 2,500 tokens
TOKEN_CAPS = {"codex": 2_500}
HOOK_INPUT = {
    "session_id": "abc123",
    "transcript_path": "/tmp/t.jsonl",
    "cwd": "/tmp",
    "permission_mode": "default",
    "hook_event_name": "UserPromptSubmit",
    "prompt": "What did I select?",
}


def run_hook(*args: str, stdin: object = HOOK_INPUT) -> subprocess.CompletedProcess:
    text = stdin if isinstance(stdin, str) else json.dumps(stdin)
    return subprocess.run(
        [sys.executable, str(HOOK), *args], input=text, capture_output=True, text=True, env=dict(os.environ), timeout=60
    )


def context_of(stdout: str) -> str:
    """The note in the hook's stdout, after checking the JSON both hosts read."""
    data = json.loads(stdout)
    assert set(data) == {"hookSpecificOutput"}, data
    output = data["hookSpecificOutput"]
    assert output["hookEventName"] == "UserPromptSubmit", output
    return output["additionalContext"]


def add_acts(count: int, size: int = 300) -> None:
    """Grow today's record with long edits, so a note must be cut (daemon off)."""
    for n in range(count):
        cur.record_act({
            "actor": "principal", "via": "writer@mac", "op": "edit", "at": "page.demo-notes#^d1a2",
            "before": f"old {n} " + "x" * size, "after": f"new {n} " + "y" * size,
        })


class DaemonOffTest(RootTestCase):
    def test_prints_the_note_within_each_cap_and_moves_seen(self) -> None:
        add_acts(60)
        for host in ("claude-code", "codex"):
            with self.subTest(host=host):
                result = run_hook("--host", host)
                self.assertEqual(result.returncode, 0, result.stderr)
                note = context_of(result.stdout)
                self.assertTrue(note.startswith("# Jah activity"), note[:80])
                self.assertLessEqual(len(note), CAPS[host])
                if host in TOKEN_CAPS:
                    self.assertLessEqual(len(note) / CHARS_PER_TOKEN, TOKEN_CAPS[host])
                self.assertIn("not shown", note)           # cut: the oldest acts are named and pointed to
                self.assertIn("jah_activity(", note)
                self.assertIn("## Now", note)
                self.assertEqual(cur.load_current()["seen"][host], "2026-12-22.83")

    def test_seen_moves_from_the_fixture_mark_and_then_the_hook_is_silent(self) -> None:
        self.assertEqual(cur.load_current()["seen"]["claude-code"], "2026-12-21.18")
        first = run_hook("--host", "claude-code")
        self.assertEqual(first.returncode, 0, first.stderr)
        note = context_of(first.stdout)
        self.assertIn("since 2026-12-21.18", note)
        self.assertIn("page.issue-0-thoughts#^k3f9:2-12", note)   # the selection, first
        self.assertEqual(cur.load_current()["seen"]["claude-code"], "2026-12-22.23")

        again = run_hook("--host", "claude-code")
        self.assertEqual((again.returncode, again.stdout), (0, ""))

    def test_a_host_with_no_mark_hears_today(self) -> None:
        result = run_hook("--host", "codex")
        note = context_of(result.stdout)
        self.assertIn("23 new acts today", note)
        self.assertEqual(cur.load_current()["seen"]["codex"], "2026-12-22.23")

    def test_a_small_cap_is_kept(self) -> None:
        result = run_hook("--host", "codex", "--cap", "600")
        self.assertLessEqual(len(context_of(result.stdout)), 600)

    def test_bad_input_and_usage_never_block_the_prompt(self) -> None:
        mark = cur.load_current()["seen"]
        for args, stdin in (
            ((), HOOK_INPUT),                              # no --host
            (("--host", "cursor"), HOOK_INPUT),            # unknown host
            (("--host", "codex", "--cap", "0"), HOOK_INPUT),
            (("--host",), HOOK_INPUT),
            (("--frobnicate",), HOOK_INPUT),
        ):
            with self.subTest(args=args):
                result = run_hook(*args, stdin=stdin)
                self.assertEqual((result.returncode, result.stdout), (0, ""))
                self.assertIn("jah prompt hook:", result.stderr)
        self.assertEqual(cur.load_current()["seen"], mark)
        garbled = run_hook("--host", "claude-code", stdin="{not json")
        self.assertEqual(garbled.returncode, 0)
        self.assertTrue(context_of(garbled.stdout))       # stdin is not needed for the note

    def test_no_jah_says_nothing_and_exits_0(self) -> None:
        (self.root / "jah.yaml").write_text("active_principal: nobody\n", encoding="utf-8")
        result = run_hook("--host", "claude-code")
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        self.assertIn("no note", result.stderr)

    def test_main_in_process(self) -> None:
        out = io.StringIO()
        code = prompt_context.main(["--host", "claude-code"], stdin=io.StringIO(json.dumps(HOOK_INPUT)), stdout=out)
        self.assertEqual(code, 0)
        self.assertLessEqual(len(context_of(out.getvalue())), CAPS["claude-code"])
        self.assertEqual(prompt_context.build_output("n"), {
            "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "n"}})


class DaemonOnTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.daemon = FakeDaemon()
        self.addCleanup(self.daemon.close)
        self.path = self.daemon.write_daemon_json()
        self.store = cur.current_path().parent
        self.before = {p.name: p.read_bytes() for p in self.store.iterdir() if p.is_file()}

    def test_daemon_json_is_found_in_jah_state(self) -> None:
        self.assertEqual(self.path, daemon_file())
        self.assertTrue(str(self.path).startswith(os.environ["JAH_STATE"]))
        self.assertFalse(str(self.path).startswith(str(self.root)))

    def test_prints_the_note_and_moves_seen_through_the_api(self) -> None:
        for host in ("claude-code", "codex"):
            with self.subTest(host=host):
                result = run_hook("--host", host)
                self.assertEqual(result.returncode, 0, result.stderr)
                note = context_of(result.stdout)
                self.assertLessEqual(len(note), CAPS[host])
        self.assertEqual(
            [(r["auth"], r["body"]) for r in self.daemon.posts("/api/seen")],
            [("Bearer agent-t0k", {"host": "claude-code", "act_id": "2026-12-22.23"}),
             ("Bearer agent-t0k", {"host": "codex", "act_id": "2026-12-22.23"})],
        )
        self.assertEqual(self.daemon.seen, {"claude-code": "2026-12-22.23", "codex": "2026-12-22.23"})
        after = {p.name: p.read_bytes() for p in self.store.iterdir() if p.is_file()}
        self.assertEqual(after, self.before)               # beside the daemon, nothing is written directly

    def test_a_refusing_daemon_leaves_the_mark(self) -> None:
        self.daemon.answers["/api/seen"] = (404, {"error": "unknown act id"})
        result = run_hook("--host", "claude-code")
        self.assertEqual(result.returncode, 0)
        self.assertTrue(context_of(result.stdout))
        self.assertIn("not moved", result.stderr)
        self.assertEqual(cur.load_current()["seen"]["claude-code"], "2026-12-21.18")

    def test_a_stale_daemon_json_falls_back_to_the_engines(self) -> None:
        self.daemon.close()                                # daemon.json stays; nothing listens on its port
        result = run_hook("--host", "claude-code")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(context_of(result.stdout))
        self.assertEqual(cur.load_current()["seen"]["claude-code"], "2026-12-22.23")


class InterfaceFirstTest(RootTestCase):
    """The interface is on before anything else; a chat hears where it is when it opens, or when that changes."""

    def said(self, event: str, found: Running, *args: str) -> dict | None:
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"JAH_INTERFACE": ""}), mock.patch("interfaces.running.ensure", return_value=found) as ensure:
            code = prompt_context.main(["--host", "claude-code", *args], stdout=out,
                                       stdin=io.StringIO(json.dumps({**HOOK_INPUT, "hook_event_name": event})))
        self.assertEqual(code, 0)
        ensure.assert_called_once()
        self.assertLess(ensure.call_args.kwargs["wait"], 30 if event == "SessionStart" else 10)  # the hook's own timeout
        return json.loads(out.getvalue())["hookSpecificOutput"] if out.getvalue() else None

    def test_an_opening_chat_is_told_where_it_is(self) -> None:
        mark = cur.load_current()["seen"]
        self.assertEqual(self.said("SessionStart", ON), {
            "hookEventName": "SessionStart", "additionalContext": "Jah's interface is on: http://127.0.0.1:5240/"})
        self.assertEqual(cur.load_current()["seen"], mark)     # the acts wait for the first prompt

    def test_a_prompt_hears_only_a_change(self) -> None:
        self.assertTrue(self.said("UserPromptSubmit", ON)["additionalContext"].startswith("# Jah activity"))
        self.assertIsNone(self.said("UserPromptSubmit", ON))   # on, and nothing new
        off = self.said("UserPromptSubmit", Running(False, why="it fell over"))
        self.assertEqual(off["additionalContext"], "Jah's interface is off: it fell over")

    def test_the_line_and_the_note_share_the_cap(self) -> None:
        add_acts(60)
        text = self.said("UserPromptSubmit", replace(ON, started=True))["additionalContext"]
        line, _, note = text.partition("\n\n")
        self.assertEqual(line, "Jah's interface is on: http://127.0.0.1:5240/ (just started)")
        self.assertTrue(note.startswith("# Jah activity"))
        self.assertLessEqual(len(text), CAPS["claude-code"])


if __name__ == "__main__":
    unittest.main()
