from __future__ import annotations

import json
import unittest
from datetime import date, datetime

from fixtures import RootTestCase, selected_layout

from activity.model import (
    AGENT_OPS,
    OPS,
    PRINCIPAL_OPS,
    Act,
    act_from_json,
    act_to_json,
    make_act_id,
    parse_act_id,
    validate_act,
)

# Where the activity store is in each layout (the code finds it through layout.store_named).
ACTIVITY = {"v0": "activity", "v1": "items/activity"}[selected_layout()]


def act(op: str, **fields: object) -> Act:
    return Act(id="2026-12-22.1", t="2026-12-22T09:13:00-03:00", actor="principal", via="writer@mac", op=op, fields=dict(fields))


class OpsTest(unittest.TestCase):
    def test_every_op_of_the_spec(self) -> None:
        self.assertEqual(
            set(OPS),
            {
                "create", "rename", "move", "delete", "insert", "edit",
                "open", "select", "view", "close", "pin", "unpin",
                "start", "message", "stop", "answer",
                "suggest", "accept", "reject",
            },
        )
        self.assertTrue(all(isinstance(v, frozenset) for v in OPS.values()))
        self.assertEqual(OPS["suggest"], frozenset({"at", "act", "why"}))
        self.assertEqual(OPS["view"], frozenset({"at", "from", "to"}))

    def test_agent_and_principal_ops(self) -> None:
        self.assertEqual(AGENT_OPS, frozenset({"open", "close", "suggest", "message"}))
        self.assertEqual(PRINCIPAL_OPS, frozenset({"accept", "reject", "answer"}))
        self.assertFalse(AGENT_OPS & PRINCIPAL_OPS)
        self.assertLessEqual(AGENT_OPS | PRINCIPAL_OPS, set(OPS))


class IdTest(unittest.TestCase):
    def test_make_and_parse(self) -> None:
        self.assertEqual(make_act_id(date(2026, 12, 22), 1), "2026-12-22.1")
        self.assertEqual(make_act_id(date(2026, 1, 2), 104), "2026-01-02.104")
        self.assertEqual(parse_act_id("2026-12-22.17"), (date(2026, 12, 22), 17))

    def test_datetime_counts_as_its_day(self) -> None:
        self.assertEqual(make_act_id(datetime(2026, 12, 22, 23, 59), 3), "2026-12-22.3")

    def test_ids_sort_by_parse(self) -> None:
        ids = ["2026-12-22.10", "2026-12-21.3", "2026-12-22.2"]
        self.assertEqual(sorted(ids, key=parse_act_id), ["2026-12-21.3", "2026-12-22.2", "2026-12-22.10"])

    def test_invalid(self) -> None:
        for bad in ("2026-12-22", "2026-12-22.0", "2026-12-22.-1", "2026-13-01.1", "2026-12-22.01", "x.1", "", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_act_id(bad)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            make_act_id(date(2026, 12, 22), 0)
        with self.assertRaises(ValueError):
            make_act_id("2026-12-22", 1)  # type: ignore[arg-type]


class JsonTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        a = act("insert", at="page.now-2026-12-22#^n7c1", after="Ask Lin — señal\nnext line", view="mac.main")
        line = act_to_json(a)
        self.assertNotIn("\n", line)
        self.assertIn("señal", line)  # not escaped
        self.assertEqual(act_from_json(line), a)

    def test_common_fields_first(self) -> None:
        line = act_to_json(act("pin", at="context.demo"))
        self.assertEqual(list(json.loads(line))[:6], ["id", "t", "actor", "via", "op", "at"])

    def test_bad_lines(self) -> None:
        for bad in ("", "{", "[]", '"x"', json.dumps({"id": "2026-12-22.1", "t": "x", "actor": "jah", "via": "cli"})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                act_from_json(bad)

    def test_fields_may_not_shadow_common_fields(self) -> None:
        with self.assertRaises(ValueError):
            act_to_json(Act("2026-12-22.1", "2026-12-22T09:13:00-03:00", "principal", "cli", "pin", {"at": "context.demo", "op": "unpin"}))


class ValidateTest(unittest.TestCase):
    def test_valid_acts(self) -> None:
        cases = [
            act("create", at="page.demo-notes", after={"title": "Demo notes"}),
            act("rename", at="page.demo-notes", before="Demo", after="Demo notes"),
            act("move", at="page.demo-notes#^d3b4", before=4, after=1),
            act("delete", at="page.now-2026-12-22#^n9e3", before="buy milk"),
            act("insert", at="page.now-2026-12-22#^n7c1", after="Ask Lin"),
            act("edit", at="page.now-2026-12-22#^n7c1", before="Ask", after="Ask Lin"),
            act("edit", at="context.demo", diff="@@ -1 +1 @@\n-a\n+b\n"),
            act("edit", at="projects/demo/big.md", summary="+12 −3 lines"),
            act("edit", at="profile.main"),  # sensitive: address and op only
            act("move", at="personal/documents/insurance.md"),  # sensitive
            act("open", at="page.demo-notes", view="mac.main"),
            act("select", at="page.issue-0-thoughts#^k3f9:2-12", view="mac.main"),
            act("view", at="page.demo-notes", **{"from": "2026-12-22T11:00:00-03:00", "to": "2026-12-22T11:05:00-03:00"}),
            act("close", at="session.2026-12-22-001", view="mac.side"),
            act("pin", at="page.issue-0-thoughts"),
            act("unpin", at="page.issue-0-thoughts"),
            act("start", at="session.2026-12-22-001", target="page.demo-notes#^d1a2"),
            act("start", at="session.2026-12-22-001"),
            act("message", at="session.2026-12-22-001", after="Go on.", attach=["page.demo-notes#^d1a2"]),
            act("stop", at="session.2026-12-22-001"),
            act("answer", ref="codex:req-7", after="deny"),
            act(
                "suggest",
                at="page.now-2026-12-22#about",
                act={"op": "edit", "at": "page.now-2026-12-22#about", "before": None, "after": {"project.demo": ["n7c1"]}},
                why="It belongs to the demo.",
                evidence=["2026-12-22.3"],
            ),
            act("accept", ref="2026-12-22.8"),
            act("reject", ref="2026-12-22.9", why="Keep my words."),
        ]
        for case in cases:
            with self.subTest(op=case.op, fields=case.fields):
                self.assertEqual(validate_act(case), [])

    def test_common_fields(self) -> None:
        a = act("pin", at="context.demo")
        for change, needle in (
            ({"id": "2026-12-22"}, "id"),
            ({"t": "2026-12-22T09:13:00"}, "t must"),  # no offset
            ({"t": "yesterday"}, "t must"),
            ({"actor": "agent"}, "actor"),
            ({"via": ""}, "via"),
            ({"via": "writer @mac"}, "via"),
            ({"op": "touch"}, "unknown op"),
        ):
            bad = Act(**{**a.__dict__, **change})
            with self.subTest(change=change):
                issues = validate_act(bad)
                self.assertTrue(any(needle in i for i in issues), issues)

    def test_z_offset_is_an_offset(self) -> None:
        self.assertEqual(validate_act(Act("2026-12-22.1", "2026-12-22T12:00:00Z", "jah", "cli", "pin", {"at": "context.demo"})), [])

    def test_missing_fields(self) -> None:
        for case, needle in (
            (act("open", at="page.demo-notes"), "open needs view"),
            (act("insert", at="page.x#^abcd", before="x"), "insert needs after"),
            (act("edit", at="page.x#^abcd", after="x"), "edit needs before"),
            (act("move", at="page.x#^abcd", before=1, diff="x"), None),  # diff waives before/after
            (act("suggest", at="page.x", act={"op": "edit"}), "suggest needs why"),
            (act("accept"), "accept needs ref"),
            (act("view", at="page.x"), "view needs from"),
        ):
            with self.subTest(op=case.op, fields=case.fields):
                issues = validate_act(case)
                if needle is None:
                    self.assertEqual(issues, [])
                else:
                    self.assertIn(needle, issues)

    def test_field_shapes(self) -> None:
        for case, needle in (
            (act("pin", at="page.x#^K3F9"), "at is not a valid address"),
            (act("open", at="page.x", view="mac"), "view must"),
            (act("open", at="page.x", view="mac.top"), "view must"),
            (act("select", at="page.x#^abcd", view="mac.main"), "select needs a range"),
            (act("view", at="page.x", **{"from": "2026-12-22T11:05:00-03:00", "to": "2026-12-22T11:00:00-03:00"}), "to is before from"),
            (act("answer", ref="r1", after="maybe"), "answer after"),
            (act("accept", ref="not-an-id"), "accept ref"),
            (act("suggest", at="page.x", act={"op": "edit", "id": "2026-12-22.1"}, why="w"), "suggest act may not carry id"),
            (act("suggest", at="page.x", act={"op": "frobnicate"}, why="w"), "unknown op"),
            (act("suggest", at="page.x", act="edit it", why="w"), "mapping"),
            (act("suggest", at="page.x", act={"op": "edit"}, why="w", evidence=["x"]), "evidence"),
            (act("message", at="session.x", after="hi", attach="page.x"), "attach must be a list"),
            (act("start", at="session.x", target="#^abcd"), "target is not a valid address"),
            (act("pin", at="page.x", id="2026-12-22.2"), "common field"),
        ):
            with self.subTest(op=case.op, fields=case.fields):
                issues = validate_act(case)
                self.assertTrue(any(needle in i for i in issues), issues)


class FixtureRecordTest(RootTestCase):
    """The shared fixture's record follows the model: valid acts, ids that name their files."""

    def test_fixture_acts(self) -> None:
        files = sorted((self.principal_root / ACTIVITY).glob("*.jsonl"))
        self.assertEqual([f.stem for f in files], ["2026-12-20", "2026-12-21", "2026-12-22"])
        ops = set()
        for path in files:
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                a = act_from_json(line)
                with self.subTest(id=a.id):
                    self.assertEqual(validate_act(a), [])
                    self.assertEqual(a.id, make_act_id(date.fromisoformat(path.stem), n))
                    self.assertTrue(a.t.startswith(path.stem))
                    self.assertEqual(act_to_json(a), line)
                ops.add(a.op)
        self.assertLessEqual({"create", "insert", "edit", "move", "delete", "open", "select", "view", "close",
                              "pin", "unpin", "start", "message", "stop", "suggest", "accept", "reject"}, ops)


if __name__ == "__main__":
    unittest.main()
