"""mcp_server/tools.py: jah_activity, jah_act (AGENT_OPS only; a page change becomes a suggest), jah_list_items, reply."""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from fixtures import RootTestCase

from activity import current as cur
from activity.store import get_act, read_acts
from mcp_server import tools
from mcp_server.fake_daemon import FakeDaemon

EDIT = {"op": "edit", "at": "page.demo-notes#^d1a2", "before": "Outline the demo flow",
        "after": "Outline the demo, step by step"}
SUGGEST = {"op": "suggest", "at": "page.demo-notes#^d1a2", "act": EDIT, "why": "More precise.",
           "evidence": ["2026-12-20.7"]}


def record() -> list[str]:
    return [a.id for a in read_acts()]


class ActDaemonOffTest(RootTestCase):
    def test_principal_only_ops_are_refused(self) -> None:
        before = record()
        for fields in ({"op": "accept", "ref": "2026-12-22.8"},
                       {"op": "reject", "ref": "2026-12-22.8", "why": "no"},
                       {"op": "answer", "ref": "req-1", "after": "allow"}):
            with self.subTest(op=fields["op"]):
                with self.assertRaises(tools.Refused) as ctx:
                    tools.act(fields, host="claude-code")
                self.assertIn("principal's", str(ctx.exception))
        self.assertEqual(record(), before)
        self.assertEqual(cur.load_current()["open_suggestions"], ["2026-12-22.8"])

    def test_a_suggest_lands_as_a_suggestion(self) -> None:
        result = tools.act(SUGGEST, host="claude-code")
        self.assertEqual((result["through"], result["as"]), ("engines", "suggest"))
        written = result["act"]
        self.assertEqual((written["id"], written["actor"], written["via"]), ("2026-12-22.24", "jah", "claude-code"))
        self.assertEqual(written["act"], EDIT)
        self.assertEqual(get_act("2026-12-22.24").fields["why"], "More precise.")
        self.assertEqual(cur.load_current()["open_suggestions"], ["2026-12-22.8", "2026-12-22.24"])

    def test_a_page_change_goes_in_as_a_suggest(self) -> None:
        result = tools.act(dict(EDIT, why="Clearer.", session="session.demo.2026-12-22-001"), host="codex")
        written = result["act"]
        self.assertEqual((written["op"], written["via"], written["why"]), ("suggest", "codex", "Clearer."))
        self.assertEqual(written["act"], EDIT)                       # the change itself, without why or session
        self.assertEqual(written["session"], "session.demo.2026-12-22-001")
        self.assertIn(written["id"], cur.load_current()["open_suggestions"])

        with self.assertRaises(tools.Refused) as ctx:
            tools.act(EDIT, host="codex")                            # a suggestion needs why
        self.assertIn("needs why", str(ctx.exception))

    def test_a_change_where_no_approval_is_needed_is_written_as_a_file_instead(self) -> None:
        with self.assertRaises(tools.Refused) as ctx:
            tools.act({"op": "edit", "at": "context.demo#summary", "before": "a", "after": "b", "why": "x"},
                      host="claude-code")
        self.assertIn("writing the file", str(ctx.exception))
        with self.assertRaises(tools.Refused):
            tools.act({"op": "insert", "at": "page.nowhere#^zz99", "after": "x", "why": "x"}, host="claude-code")

    def test_other_refusals(self) -> None:
        cases = [
            ({"op": "pin", "at": "page.demo-notes"}, "not 'pin'"),
            ({"op": "select", "at": "page.demo-notes:0-3", "view": "mac.main"}, "not 'select'"),
            ({"op": "open", "at": "page.demo-notes", "view": "mac.side", "actor": "principal"}, "acts as jah"),
            ({"op": "open", "at": "page.demo-notes", "view": "mac.side", "id": "2026-12-22.99"}, "set by the store"),
            ({"at": "page.demo-notes"}, "op is required"),
            ("open page.demo-notes", "must be an object"),
        ]
        for fields, message in cases:
            with self.subTest(fields=fields):
                with self.assertRaises(tools.Refused) as ctx:
                    tools.act(fields, host="claude-code")
                self.assertIn(message, str(ctx.exception))

    def test_an_invalid_act_says_why(self) -> None:
        with self.assertRaises(tools.Refused) as ctx:
            tools.act({"op": "open", "at": "page.demo-notes"}, host="claude-code")   # open needs view
        self.assertTrue(ctx.exception.issues)
        self.assertIn("view", " ".join(ctx.exception.issues))

    def test_open_close_message_and_the_session_from_the_environment(self) -> None:
        opened = tools.act({"op": "open", "at": "page.demo-notes", "view": "mac.side"}, host="claude-code")["act"]
        self.assertEqual(cur.load_current()["views"]["mac"]["side"], "page.demo-notes")
        self.assertNotIn("session", opened)
        with mock.patch.dict(os.environ, {"JAH_SESSION": "session.demo.2026-12-22-001"}):
            closed = tools.act({"op": "close", "at": "page.demo-notes", "view": "mac.side"}, host="claude-code")["act"]
            said = tools.reply("session.demo.2026-12-22-001", "Done: see ^d1a2.", host="claude-code")["act"]
        self.assertEqual(closed["session"], "session.demo.2026-12-22-001")
        self.assertEqual((said["op"], said["at"], said["after"]), ("message", "session.demo.2026-12-22-001",
                                                                   "Done: see ^d1a2."))
        with self.assertRaises(tools.Refused):
            tools.reply("", "x", host="claude-code")


class ActDaemonOnTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.daemon = FakeDaemon()
        self.addCleanup(self.daemon.close)
        self.daemon.write_daemon_json()
        self.store = cur.current_path().parent
        self.before = {p.name: p.read_bytes() for p in self.store.iterdir() if p.is_file()}

    def assert_untouched(self) -> None:
        self.assertEqual({p.name: p.read_bytes() for p in self.store.iterdir() if p.is_file()}, self.before)

    def test_a_suggest_goes_through_the_api(self) -> None:
        result = tools.act(SUGGEST, host="claude-code")
        self.assertEqual(result["through"], "daemon")
        self.assertEqual(
            [(r["auth"], r["body"]) for r in self.daemon.posts("/api/act")],
            [("Bearer agent-t0k", {"fields": dict(SUGGEST, via="claude-code")})],   # no actor: the daemon sets it
        )
        self.assertEqual(result["act"]["actor"], "jah")
        self.assert_untouched()

    def test_refusals_never_reach_the_daemon(self) -> None:
        with self.assertRaises(tools.Refused):
            tools.act({"op": "accept", "ref": "2026-12-22.8"}, host="claude-code")
        self.assertEqual(self.daemon.posts("/api/act"), [])

    def test_the_daemon_refusing_is_reported(self) -> None:
        self.daemon.answers["/api/act"] = (400, {"error": "act is not valid", "issues": ["suggest needs why"]})
        with self.assertRaises(tools.Refused) as ctx:
            tools.act(SUGGEST, host="claude-code")
        self.assertIn("refused (400)", str(ctx.exception))
        self.assertEqual(ctx.exception.issues, ["suggest needs why"])
        self.assert_untouched()

    def test_a_stale_daemon_json_writes_through_the_engines(self) -> None:
        self.daemon.close()
        result = tools.act(SUGGEST, host="claude-code")
        self.assertEqual((result["through"], result["act"]["id"]), ("engines", "2026-12-22.24"))


class ActivityTest(RootTestCase):
    def test_the_note_in_full(self) -> None:
        text = tools.activity("2026-12-21.18")
        self.assertTrue(text.startswith("# Jah activity"))
        self.assertIn("23 new acts since 2026-12-21.18", text)
        self.assertIn("## Now", text)
        self.assertNotIn("not shown", text)
        self.assertEqual(cur.load_current()["seen"], {"claude-code": "2026-12-21.18"})   # reading moves no mark

    def test_today_by_default_and_since_as_a_position(self) -> None:
        self.assertIn("23 new acts today", tools.activity())
        self.assertIn("23 new acts since 2026-12-21.999", tools.activity("2026-12-21.999"))
        self.assertEqual(tools.activity("2026-12-22.23"), "No acts after 2026-12-22.23.")

    def test_record_lines(self) -> None:
        lines = tools.activity("2026-12-22.20", format="lines").splitlines()
        self.assertEqual([json.loads(line)["id"] for line in lines], ["2026-12-22.21", "2026-12-22.22", "2026-12-22.23"])
        cut = tools.activity(format="lines", cap=400).splitlines()
        self.assertTrue(cut[0].startswith("# ") and "left out" in cut[0], cut[0])
        self.assertEqual(json.loads(cut[-1])["id"], "2026-12-22.23")

    def test_a_cap_is_kept_and_bad_arguments_refused(self) -> None:
        self.assertLessEqual(len(tools.activity("2026-12-19.1", cap=1500)), 1500)
        for kwargs in ({"since": "yesterday"}, {"since": 7}, {"cap": 0}, {"cap": "big"}, {"format": "xml"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(tools.Refused):
                    tools.activity(**kwargs)


class ListItemsTest(RootTestCase):
    def test_what_links_to_demo(self) -> None:
        listed = tools.list_items("project.demo")
        self.assertEqual(listed["context"], "project.demo")
        pages = [entry["id"] for entry in listed["items"].get("page", [])]
        self.assertIn("page.demo-notes", pages)
        by_name = tools.list_items("demo", "type.page")
        self.assertEqual(set(by_name["items"]), {"page"})
        self.assertEqual(by_name["items"]["page"], listed["items"]["page"])

    def test_unknown_context_is_refused(self) -> None:
        for args in (("project.nowhere",), ("",), (None,), ("project.demo", "")):
            with self.subTest(args=args):
                with self.assertRaises(tools.Refused):
                    tools.list_items(*args)


if __name__ == "__main__":
    unittest.main()
