"""activity.current on the shared fixture: rebuild, apply, save, record_act, advance_seen."""

from __future__ import annotations

import copy
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

import yaml
from fixtures import RootTestCase, selected_layout

from activity import current as cur
from activity import store
from activity.model import Act

ENGINES = Path(__file__).resolve().parents[1]

# Where the activity store is in each layout (the code finds it through layout.store_named).
ACTIVITY = {"v0": "activity", "v1": "items/activity"}[selected_layout()]


def act(op: str, n: int = 1, **fields) -> Act:
    return Act(id=f"2026-12-23.{n}", t="2026-12-23T09:00:00-03:00", actor="principal", via="writer@mac", op=op, fields=fields)


class RebuildTest(RootTestCase):
    def fixture_current(self) -> dict:
        path = self.principal_root / ACTIVITY / "current.yaml"
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def test_rebuild_equals_the_fixture_apart_from_seen(self) -> None:
        expected = self.fixture_current()
        expected.pop("seen")
        rebuilt = cur.rebuild_current()
        self.assertNotIn("seen", rebuilt)
        self.assertEqual(rebuilt, expected)

    def test_folding_apply_act_gives_the_rebuild(self) -> None:
        present = cur.empty_current()
        for item in store.read_acts():
            frozen = copy.deepcopy(present)
            nxt = cur.apply_act(present, item)
            self.assertEqual(present, frozen)  # the mapping given is not changed
            present = nxt
        present.pop("seen")
        self.assertEqual(present, cur.rebuild_current())

    def test_load_the_fixture(self) -> None:
        loaded = cur.load_current()
        self.assertEqual(list(loaded), ["views", "recent", "pinned", "open_suggestions", "seen"])
        self.assertEqual(loaded["seen"], {"claude-code": "2026-12-21.18"})
        self.assertEqual(loaded["open_suggestions"], ["2026-12-22.8"])

    def test_load_missing_or_broken(self) -> None:
        path = cur.current_path()
        path.unlink()
        self.assertEqual(cur.load_current(), cur.empty_current())
        path.write_text("views: [unclosed\n", encoding="utf-8")
        self.assertEqual(cur.load_current(), cur.empty_current())
        path.write_text("- a list\n", encoding="utf-8")
        self.assertEqual(cur.load_current(), cur.empty_current())

    def test_save_round_trips_and_leaves_no_temp_file(self) -> None:
        present = cur.load_current()
        present["views"]["phone"] = {"main": "page.now-2026-12-22"}
        present["seen"]["codex"] = "2026-12-22.3"
        cur.save_current(present)
        self.assertEqual(cur.load_current(), present)
        folder = cur.current_path().parent
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name.startswith(".")), [])
        self.assertEqual(cur.current_path().stat().st_mode & 0o777, 0o600)
        # act ids stay strings through YAML
        self.assertIsInstance(yaml.safe_load(cur.current_path().read_text(encoding="utf-8"))["seen"]["codex"], str)


class ApplyTest(unittest.TestCase):
    def test_open_close_select(self) -> None:
        present = cur.empty_current()
        present = cur.apply_act(present, act("open", at="page.a", view="mac.main"))
        present = cur.apply_act(present, act("open", at="page.b", view="mac.side"))
        present = cur.apply_act(present, act("select", at="page.a#^ab12:0-4", view="mac.main"))
        self.assertEqual(present["views"], {"mac": {"main": "page.a", "side": "page.b", "selection": "page.a#^ab12:0-4"}})
        # closing what a pane does not show leaves it
        present = cur.apply_act(present, act("close", at="page.a", view="mac.side"))
        self.assertEqual(present["views"]["mac"]["side"], "page.b")
        # the selection stays while its instance shows in a pane of the device
        present = cur.apply_act(present, act("open", at="page.a", view="mac.side"))
        present = cur.apply_act(present, act("open", at="page.c", view="mac.main"))
        self.assertEqual(present["views"]["mac"]["selection"], "page.a#^ab12:0-4")
        # and goes when it shows nowhere
        present = cur.apply_act(present, act("close", at="page.a", view="mac.side"))
        self.assertEqual(present["views"], {"mac": {"main": "page.c"}})
        present = cur.apply_act(present, act("close", at="page.c", view="mac.main"))
        self.assertEqual(present["views"], {})

    def test_devices_are_apart(self) -> None:
        present = cur.empty_current()
        present = cur.apply_act(present, act("open", at="page.a", view="mac.main"))
        present = cur.apply_act(present, act("open", at="page.b", view="phone.main"))
        present = cur.apply_act(present, act("close", at="page.a", view="phone.main"))
        self.assertEqual(present["views"], {"mac": {"main": "page.a"}, "phone": {"main": "page.b"}})

    def test_recent_newest_first_no_repeats_at_most_20(self) -> None:
        present = cur.empty_current()
        for i in range(25):
            present = cur.apply_act(present, act("open", n=i + 1, at=f"page.p{i}", view="mac.main"))
        present = cur.apply_act(present, act("view", n=30, at="page.p10", **{"from": "2026-12-23T08:00:00-03:00", "to": "2026-12-23T08:10:00-03:00"}))
        self.assertEqual(len(present["recent"]), 20)
        self.assertEqual(present["recent"][:3], ["page.p10", "page.p24", "page.p23"])
        self.assertEqual(present["recent"].count("page.p10"), 1)
        self.assertNotIn("page.p4", present["recent"])

    def test_pins_and_suggestions(self) -> None:
        present = cur.empty_current()
        for item in (
            act("pin", 1, at="page.a"),
            act("pin", 2, at="page.b"),
            act("pin", 3, at="page.a"),
            act("unpin", 4, at="page.b"),
            act("suggest", 5, at="page.a#^ab12", act={"op": "edit"}, why="x"),
            act("suggest", 6, at="page.a#^ab12", act={"op": "edit"}, why="y"),
            act("suggest", 7, at="page.a#^ab12", act={"op": "edit"}, why="z"),
            act("accept", 8, ref="2026-12-23.5"),
            act("reject", 9, ref="2026-12-23.7"),
            act("edit", 10, at="page.a#^ab12", before="a", after="b"),
        ):
            present = cur.apply_act(present, item)
        self.assertEqual(present["pinned"], ["page.a"])
        self.assertEqual(present["open_suggestions"], ["2026-12-23.6"])
        self.assertEqual(present["recent"], [])
        self.assertEqual(present["views"], {})


class RecordTest(RootTestCase):
    def test_record_act_appends_and_applies(self) -> None:
        written = cur.record_act({"actor": "jah", "via": "codex", "op": "open", "at": "page.demo-notes", "view": "mac.side"})
        self.assertEqual(written.id, "2026-12-22.24")
        present = cur.load_current()
        self.assertEqual(present["views"]["mac"]["side"], "page.demo-notes")
        self.assertEqual(present["recent"][0], "page.demo-notes")
        self.assertEqual(present["seen"], {"claude-code": "2026-12-21.18"})

    def test_an_invalid_act_changes_nothing(self) -> None:
        before = cur.current_path().read_text(encoding="utf-8")
        with self.assertRaises(store.InvalidAct):
            cur.record_act({"actor": "jah", "via": "codex", "op": "open", "at": "page.demo-notes"})
        self.assertEqual(cur.current_path().read_text(encoding="utf-8"), before)

    def test_advance_seen(self) -> None:
        self.assertEqual(cur.advance_seen("claude-code", "2026-12-22.5"), {"claude-code": "2026-12-22.5"})
        # never back
        self.assertEqual(cur.advance_seen("claude-code", "2026-12-21.3"), {"claude-code": "2026-12-22.5"})
        self.assertEqual(cur.advance_seen("codex", "2026-12-20.9"), {"claude-code": "2026-12-22.5", "codex": "2026-12-20.9"})
        self.assertEqual(cur.load_current()["seen"], {"claude-code": "2026-12-22.5", "codex": "2026-12-20.9"})
        with self.assertRaises(LookupError):
            cur.advance_seen("codex", "2026-12-22.99")
        with self.assertRaises(ValueError):
            cur.advance_seen("codex", "latest")
        with self.assertRaises(ValueError):
            cur.advance_seen("", "2026-12-22.5")
        # the same rule in memory
        moved = cur.move_seen({"seen": {"codex": "2026-12-22.4"}}, "codex", "2026-12-22.2")
        self.assertEqual(moved["seen"], {"codex": "2026-12-22.4"})
        moved = cur.move_seen(moved, "claude-code", "2026-12-23.1")
        self.assertEqual(moved["seen"], {"codex": "2026-12-22.4", "claude-code": "2026-12-23.1"})
        with self.assertRaises(ValueError):
            cur.move_seen(moved, "codex", "nope")
        # the rest of current.yaml is untouched
        rest = cur.load_current()
        rest.pop("seen")
        self.assertEqual(rest, cur.rebuild_current())


_RECORDER = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
from activity.current import record_act
start, pane, count = float(sys.argv[2]), sys.argv[3], int(sys.argv[4])
while time.time() < start:
    time.sleep(0.001)
for i in range(count):
    record_act({"actor": "jah", "via": "codex", "op": "open", "at": f"page.{pane}-{i}", "view": f"mac.{pane}"})
"""


class ConcurrentRecordTest(RootTestCase):
    def test_current_follows_record_order(self) -> None:
        start = time.time() + 1.5
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", _RECORDER, str(ENGINES), str(start), pane, "25"],
                env=dict(os.environ),
                stderr=subprocess.PIPE,
                text=True,
            )
            for pane in ("main", "side")
        ]
        for proc in procs:
            _, err = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, err)
        present = cur.load_current()
        self.assertEqual(present.pop("seen"), {"claude-code": "2026-12-21.18"})
        self.assertEqual(present, cur.rebuild_current())
        self.assertEqual(present["views"]["mac"]["main"], "page.main-24")
        self.assertEqual(present["views"]["mac"]["side"], "page.side-24")


if __name__ == "__main__":
    unittest.main()
