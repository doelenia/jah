"""activity/store.py on the shared fixture, in the layout `JAH_TEST_LAYOUT` selects: appending, reading,
sensitivity, the lock, daemon.json (in the machine folder). The `*LayoutTest` classes pick their layout."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
import unittest.mock
from datetime import date
from pathlib import Path

import yaml

from fixtures import PRINCIPAL, RootTestCase, selected_layout

import env
from activity import store
from activity.model import act_from_json, validate_act

ENGINES = Path(__file__).resolve().parents[1]

# Where the activity store is in each layout (the code finds it through layout.store_named).
ACTIVITY = {"v0": "activity", "v1": "items/activity"}[selected_layout()]
# Each layout's places for the sensitivity tests, from the principal root.
PLACES = {
    "v0": {"health": "personal/preferences/health", "issue": "personal/pages/issue-0-thoughts.md",
           "session": "projects/demo/sessions/2026-12-22-001", "pages": "personal/pages",
           "declares_activity": "instance.yaml", "moved_activity": "log"},
    "v1": {"health": "setup/preferences/health", "issue": "items/pages/issue-0-thoughts.md",
           "session": "items/sessions/demo.2026-12-22-001", "pages": "items/pages",
           "declares_activity": "items/instance.yaml", "moved_activity": "items/log"},
}
P = PLACES[selected_layout()]


def page(root: Path, rel: str) -> Path:
    return root / "users" / PRINCIPAL / rel


class ReadTest(RootTestCase):
    def test_activity_dir_is_the_declared_storage(self) -> None:
        self.assertEqual(store.activity_dir(), self.principal_root / ACTIVITY)
        self.assertEqual(store.activity_dir(PRINCIPAL), self.principal_root / ACTIVITY)

    def test_activity_dir_follows_another_storage(self) -> None:
        path = self.principal_root / P["declares_activity"]
        path.write_text(path.read_text(encoding="utf-8").replace("storage: activity/", "storage: log/"), encoding="utf-8")
        self.assertEqual(store.activity_dir(), self.principal_root / P["moved_activity"])

    def test_no_declared_store_assumes_no_folder(self) -> None:
        path = self.principal_root / P["declares_activity"]
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        del data["fields"]["activity"]
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        with self.assertRaises(store.NoActivityStore):
            store.activity_dir()
        self.assertEqual(list(store.read_acts()), [])
        with self.assertRaises(LookupError):
            store.append_act({"actor": "principal", "via": "writer@mac", "op": "pin", "at": "page.demo-notes"})

    def test_read_all_in_record_order(self) -> None:
        acts = list(store.read_acts())
        self.assertEqual(len(acts), 50)
        self.assertEqual(acts[0].id, "2026-12-20.1")
        self.assertEqual(acts[-1].id, "2026-12-22.23")
        self.assertEqual([a.id for a in acts[9:11]], ["2026-12-21.1", "2026-12-21.2"])

    def test_since_day_and_both(self) -> None:
        after = [a.id for a in store.read_acts(since="2026-12-21.18")]
        self.assertEqual(len(after), 23)
        self.assertEqual(after[0], "2026-12-22.1")
        self.assertEqual(len(list(store.read_acts(day=date(2026, 12, 21)))), 18)
        self.assertEqual(len(list(store.read_acts(day="2026-12-20"))), 9)
        both = [a.id for a in store.read_acts(since="2026-12-21.16", day=date(2026, 12, 21))]
        self.assertEqual(both, ["2026-12-21.17", "2026-12-21.18"])
        self.assertEqual(list(store.read_acts(since="2026-12-22.23")), [])
        # an id that is not in the record still orders
        self.assertEqual(len(list(store.read_acts(since="2026-12-21.99"))), 23)

    def test_bad_since_raises_at_once(self) -> None:
        with self.assertRaises(ValueError):
            store.read_acts(since="yesterday")

    def test_get_act(self) -> None:
        act = store.get_act("2026-12-21.5")
        self.assertIsNotNone(act)
        self.assertEqual(act.op, "suggest")
        self.assertIsNone(store.get_act("2026-12-21.99"))
        self.assertIsNone(store.get_act("2026-12-25.1"))
        self.assertIsNone(store.get_act("not-an-id"))

    def test_empty_principal_has_no_acts(self) -> None:
        for path in (self.principal_root / ACTIVITY).glob("*.jsonl"):
            path.unlink()
        self.assertEqual(list(store.read_acts()), [])
        self.assertIsNone(store.get_act("2026-12-22.1"))


class AppendTest(RootTestCase):
    def day(self, name: str = "2026-12-22") -> Path:
        return self.principal_root / ACTIVITY / f"{name}.jsonl"

    def test_append_sets_id_and_t_and_keeps_past_lines(self) -> None:
        before = self.day().read_bytes()
        act = store.append_act({"actor": "principal", "via": "writer@mac", "op": "pin", "at": "page.demo-notes"})
        self.assertEqual(act.id, "2026-12-22.24")
        self.assertEqual(act.t, "2026-12-22T18:00:00-03:00")
        after = self.day().read_bytes()
        self.assertTrue(after.startswith(before))
        tail = after[len(before):].decode("utf-8")
        self.assertTrue(tail.endswith("\n"))
        self.assertEqual(tail.count("\n"), 1)
        self.assertEqual(act_from_json(tail), act)
        self.assertEqual(store.get_act("2026-12-22.24"), act)
        second = store.append_act({"actor": "principal", "via": "writer@mac", "op": "unpin", "at": "page.demo-notes"})
        self.assertEqual(second.id, "2026-12-22.25")

    def test_a_new_day_starts_at_one(self) -> None:
        os.environ["JAH_NOW"] = "2026-12-23T00:00:05-03:00"
        act = store.append_act({"actor": "jah", "via": "codex", "op": "open", "at": "context.demo", "view": "mac.side"})
        self.assertEqual(act.id, "2026-12-23.1")
        self.assertTrue(self.day("2026-12-23").is_file())
        self.assertEqual(self.day("2026-12-23").stat().st_mode & 0o777, 0o600)

    def test_id_and_t_come_from_the_store(self) -> None:
        for extra in ({"id": "2026-12-22.99"}, {"t": "2026-12-22T00:00:00-03:00"}):
            with self.subTest(extra=extra), self.assertRaises(store.InvalidAct):
                store.append_act({"actor": "jah", "via": "codex", "op": "open", "at": "context.demo", "view": "mac.main", **extra})

    def test_invalid_act_writes_nothing(self) -> None:
        before = self.day().read_bytes()
        for fields in (
            {"actor": "jah", "via": "codex", "op": "open", "at": "context.demo"},  # no view
            {"actor": "robot", "via": "codex", "op": "pin", "at": "context.demo"},
            {"actor": "jah", "via": "codex", "op": "dance", "at": "context.demo"},
            {"via": "codex", "op": "pin", "at": "context.demo"},
        ):
            with self.subTest(fields=fields):
                with self.assertRaises(store.InvalidAct) as ctx:
                    store.append_act(fields)
                self.assertTrue(ctx.exception.issues)
                self.assertIsInstance(ctx.exception, ValueError)
        with self.assertRaises(store.InvalidAct):
            store.append_act(["not", "a", "mapping"])  # type: ignore[arg-type]
        self.assertEqual(self.day().read_bytes(), before)

    def test_an_agent_can_never_accept(self) -> None:
        for op in ("accept", "reject"):
            with self.subTest(op=op), self.assertRaises(store.InvalidAct) as ctx:
                store.append_act({"actor": "jah", "via": "claude-code", "op": op, "ref": "2026-12-22.8"})
            self.assertIn("agent can never", str(ctx.exception))
        with self.assertRaises(store.InvalidAct):
            store.append_act({"actor": "jah", "via": "codex", "op": "answer", "ref": "req-1", "after": "allow"})
        act = store.append_act({"actor": "principal", "via": "writer@mac", "op": "accept", "ref": "2026-12-22.8"})
        self.assertEqual(act.op, "accept")

    def test_a_large_diff_becomes_a_summary(self) -> None:
        diff = "--- a/projects/demo/context.md\n+++ b/projects/demo/context.md\n@@ -1 +1,2000 @@\n" + "+line\n" * 4000 + "-old\n"
        act = store.append_act({"actor": "external", "via": "file", "op": "edit", "at": "projects/demo/context.md", "diff": diff})
        self.assertNotIn("diff", act.fields)
        self.assertEqual(act.fields["summary"], "+4000 \u22121 lines")
        small = store.append_act({"actor": "external", "via": "file", "op": "edit", "at": "projects/demo/context.md", "diff": "+x\n"})
        self.assertEqual(small.fields["diff"], "+x\n")

    def test_a_broken_last_line_is_ended_not_rewritten(self) -> None:
        with self.day().open("ab") as fh:
            fh.write(b'{"id": "2026-12-22.24", "t": "2026-12-22T17:59')  # a crash mid-line
        before = self.day().read_bytes()
        act = store.append_act({"actor": "principal", "via": "writer@mac", "op": "pin", "at": "context.demo"})
        self.assertEqual(act.id, "2026-12-22.24")
        data = self.day().read_bytes()
        self.assertTrue(data.startswith(before))
        self.assertTrue(data.endswith(b"\n"))
        ids = [a.id for a in store.read_acts(day=date(2026, 12, 22))]
        self.assertEqual(ids[-1], "2026-12-22.24")
        self.assertEqual(len(ids), 24)


class SensitiveTest(RootTestCase):
    CONTENT = {"before": "old words", "after": "new words"}

    def edit(self, at: str, **content) -> store.Act:
        fields = {"actor": "external", "via": "file", "op": "edit", "at": at, **(content or self.CONTENT)}
        return store.append_act(fields)

    def assert_no_content(self, act) -> None:
        for key in ("before", "after", "diff"):
            self.assertNotIn(key, act.fields)
        self.assertEqual(validate_act(act), [])
        line = (self.principal_root / ACTIVITY / f"{act.id.split('.')[0]}.jsonl").read_text(encoding="utf-8").splitlines()[-1]
        self.assertNotIn("words", line)

    def test_by_place(self) -> None:
        self.assert_no_content(self.edit("personal/profile.md"))
        self.assert_no_content(self.edit("personal/documents/insurance.md"))
        self.assert_no_content(self.edit("personal/documents/insurance.md", diff="--- a\n+++ b\n+new words\n"))
        self.assert_no_content(self.edit("personal/documents/insurance.md#title"))
        created = store.append_act(
            {"actor": "external", "via": "file", "op": "create", "at": "personal/documents/new.md", "after": {"title": "words"}}
        )
        self.assert_no_content(created)

    def test_by_instance_yaml_and_inside_it(self) -> None:
        self.assert_no_content(self.edit(P["health"]))
        self.assert_no_content(self.edit(P["health"] + "/general.md"))

    def test_by_page_frontmatter(self) -> None:
        path = page(self.root, P["issue"])
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("type: page\n", "type: page\nsensitivity: high\n", 1), encoding="utf-8")
        self.assertIn("sensitivity: high", path.read_text(encoding="utf-8"))
        self.assert_no_content(self.edit(P["issue"] + "#^k3f9"))

    def test_id_targets_through_resolve_id(self) -> None:
        paths = {
            "profile.main": page(self.root, "personal/profile.md"),
            "preference.health": page(self.root, P["health"]),
            "page.issue-0-thoughts": page(self.root, P["issue"]),
        }
        with unittest.mock.patch("addresses.index.resolve_id", side_effect=paths.get):
            self.assert_no_content(self.edit("profile.main"))
            self.assert_no_content(self.edit("preference.health#content"))
            kept = self.edit("page.issue-0-thoughts#^k3f9")
            self.assertEqual(kept.fields["after"], "new words")
            unknown = self.edit("page.nowhere#^k3f9")
            self.assertEqual(unknown.fields["after"], "new words")

    def test_index_not_built_and_index_failing(self) -> None:
        # Before J6 lands, resolve_id is a stub: an id target cannot be placed and keeps its content.
        with unittest.mock.patch("addresses.index.resolve_id", side_effect=NotImplementedError("stub")):
            self.assertEqual(self.edit("page.demo-notes#^d1a2").fields["after"], "new words")
        # An index that fails is taken as sensitive: no content leaks.
        with unittest.mock.patch("addresses.index.resolve_id", side_effect=RuntimeError("broken")):
            self.assert_no_content(self.edit("page.demo-notes#^d1a2"))

    def test_plain_pages_keep_content(self) -> None:
        act = self.edit(P["issue"] + "#^k3f9")
        self.assertEqual(act.fields["before"], "old words")
        self.assertFalse(store.is_sensitive("projects/demo/context.md"))
        self.assertFalse(store.is_sensitive(P["pages"]))
        self.assertFalse(store.is_sensitive(P["session"] + "/trace.md"))
        self.assertTrue(store.is_sensitive("personal/documents"))
        self.assertFalse(store.is_sensitive("not an address#"))

    def test_a_compiled_context_records_no_content(self) -> None:
        # It embeds the profile: the session type marks the field sensitive (on the old layout, by rule).
        self.assert_no_content(self.edit(P["session"] + "/compiled_context.md"))
        self.assert_no_content(self.edit(P["session"] + "/compiled_context.md", diff="--- a\n+++ b\n+new words\n"))
        club = "items/sessions/club.2026-12-20-001" if selected_layout() == "v1" else \
            "projects/demo/program/projects/club/sessions/2026-12-20-001"
        self.assert_no_content(self.edit(club + "/compiled_context.md"))

    def test_a_path_written_from_the_jah_root(self) -> None:
        # Agents often write users/<id>/…; the content rule must not depend on the form.
        club = "items/sessions/club.2026-12-20-001" if selected_layout() == "v1" else \
            "projects/demo/program/projects/club/sessions/2026-12-20-001"
        self.assertTrue(store.path_is_sensitive(Path(f"users/{PRINCIPAL}/personal/profile.md")))
        self.assert_no_content(self.edit(f"users/{PRINCIPAL}/personal/documents/insurance.md"))
        self.assert_no_content(self.edit(f"users/{PRINCIPAL}/{club}/compiled_context.md"))
        self.assertFalse(store.path_is_sensitive(Path(f"users/{PRINCIPAL}/projects/demo/context.md")))

    def test_the_sensitive_path_rules_follow_declarations(self) -> None:
        # No path is named in code: mark a field sensitive where it is declared and its acts lose content.
        self.assertTrue(store.path_is_sensitive(Path("personal/profile.md")))
        self.assertTrue(store.path_is_sensitive(self.principal_root / "personal/documents/insurance.md"))
        self.assertFalse(store.path_is_sensitive(Path("projects/demo/context.md")))
        demo = self.principal_root / "projects/demo/instance.yaml"
        data = yaml.safe_load(demo.read_text(encoding="utf-8"))
        data["fields"]["context"]["sensitivity"] = "high"
        demo.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        self.assertTrue(store.path_is_sensitive(Path("projects/demo/context.md")))
        self.assert_no_content(self.edit("context.demo"))

    def test_a_suggestion_on_a_sensitive_target_carries_no_content(self) -> None:
        act = store.append_act(
            {
                "actor": "jah",
                "via": "claude-code",
                "op": "suggest",
                "at": "personal/profile.md",
                "act": {"op": "edit", "at": "personal/profile.md", "before": "old words", "after": "new words"},
                "why": "Keep the profile current.",
            }
        )
        self.assertEqual(act.fields["act"], {"op": "edit", "at": "personal/profile.md"})
        self.assertEqual(validate_act(act), [])

    def test_strip_content_leaves_the_input_alone(self) -> None:
        fields = {"actor": "external", "via": "file", "op": "edit", "at": "personal/profile.md", **self.CONTENT}
        out = store.strip_content(fields)
        self.assertNotIn("before", out)
        self.assertIn("before", fields)
        message = {"actor": "principal", "via": "writer@mac", "op": "message", "at": "personal/profile.md", "after": "hi"}
        self.assertEqual(store.strip_content(message), message)


_WRITER = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
from activity.store import append_act
start, name, count = float(sys.argv[2]), sys.argv[3], int(sys.argv[4])
diff = "--- a/projects/demo/context.md\n+++ b/projects/demo/context.md\n" + ("+" + name * 60 + "\n") * 100
while time.time() < start:
    time.sleep(0.001)
for i in range(count):
    append_act({"actor": "external", "via": "file", "op": "edit", "at": "projects/demo/context.md",
                "diff": diff, "why": f"{name}-{i}"})
"""


class ConcurrentAppendTest(RootTestCase):
    def test_two_processes_get_distinct_ids_and_whole_lines(self) -> None:
        count = 60
        start = time.time() + 1.5
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", _WRITER, str(ENGINES), str(start), name, str(count)],
                env=dict(os.environ),
                stderr=subprocess.PIPE,
                text=True,
            )
            for name in ("a", "b")
        ]
        for proc in procs:
            _, err = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, err)

        path = self.principal_root / ACTIVITY / "2026-12-22.jsonl"
        raw = path.read_bytes()
        self.assertTrue(raw.endswith(b"\n"))
        lines = raw.decode("utf-8").split("\n")[:-1]
        self.assertEqual(len(lines), 23 + 2 * count)
        acts = [act_from_json(line) for line in lines]  # every line whole: each parses
        ids = [a.id for a in acts]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertEqual(ids, [f"2026-12-22.{n}" for n in range(1, 24 + 2 * count)])
        written = [a.fields["why"] for a in acts[23:]]
        for name in ("a", "b"):
            mine = [w for w in written if w.startswith(name + "-")]
            self.assertEqual(mine, [f"{name}-{i}" for i in range(count)])
        for act in acts[23:]:
            self.assertEqual(validate_act(act), [])
            self.assertEqual(act.fields["diff"].count("\n"), 102)


class DaemonInfoTest(RootTestCase):
    def path(self) -> Path:
        path = store.daemon_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def test_daemon_json_is_in_the_machine_folder(self) -> None:
        path = store.daemon_file()
        self.assertEqual(path, env.machine_dir() / "daemon.json")
        state = Path(os.environ["JAH_STATE"])
        self.assertIn(state, path.parents)  # tests never write outside JAH_STATE
        self.assertNotIn(self.root, path.parents)  # never in the repo or the principal's tree

    def test_a_daemon_json_left_in_the_activity_store_is_not_read(self) -> None:
        info = {"port": 4321, "pid": os.getpid(), "agent_token": "t0k", "started": "2026-12-22T17:00:00-03:00"}
        (store.activity_dir() / "daemon.json").write_text(json.dumps(info), encoding="utf-8")
        self.assertIsNone(store.daemon_info())

    def test_no_file(self) -> None:
        self.assertIsNone(store.daemon_info())

    def test_live_pid(self) -> None:
        info = {"port": 4321, "pid": os.getpid(), "agent_token": "t0k", "started": "2026-12-22T17:00:00-03:00"}
        self.path().write_text(json.dumps(info), encoding="utf-8")
        self.assertEqual(store.daemon_info(), info)

    def test_dead_pid(self) -> None:
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        self.path().write_text(json.dumps({"port": 1, "pid": proc.pid, "agent_token": "x"}), encoding="utf-8")
        self.assertIsNone(store.daemon_info())

    def test_garbage(self) -> None:
        for text in ("not json", "[1, 2]", json.dumps({"pid": "12"}), json.dumps({"pid": True}), json.dumps({"pid": -4})):
            with self.subTest(text=text):
                self.path().write_text(text, encoding="utf-8")
                self.assertIsNone(store.daemon_info())


if __name__ == "__main__":
    unittest.main()
