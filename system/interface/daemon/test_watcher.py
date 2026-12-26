"""The watcher and the live world on a root-v1 copy (polling observer, short debounce).

Skipped under JAH_TEST_LAYOUT=v0: the daemon runs only on the new layout.
"""

from __future__ import annotations

import asyncio
import json
import os
import unittest

import yaml

from daemon.testkit import DaemonCase


class LiveCase(DaemonCase):
    live = True

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.assertIsNotNone(self.world.watcher, "the live world starts its watcher")
        await asyncio.wait_for(self.world.watcher.ready.wait(), 15)

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.p(rel)
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new))

    def items_ids(self, rel: str, key: str) -> list[str]:
        data = yaml.safe_load(self.p(rel).read_text()) or {}
        return [entry["id"] for entry in data.get(key, [])]


class ExternalEditTest(LiveCase):
    async def test_page_edited_on_disk_becomes_external_acts(self) -> None:
        before = len(self.acts())
        self.edit("items/pages/demo-notes.md", "time each step", "time every step")
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([(a["op"], a["actor"], a["via"], a["at"]) for a in new],
                         [("edit", "external", "file", "page.demo-notes#^e5f6")])
        self.assertEqual((new[0]["before"], new[0]["after"]), ("time each step", "time every step"))

    async def test_attributed_change_is_jahs(self) -> None:
        before = len(self.acts())
        resp = await self.agent("POST", "/api/attribute", json={
            "path": str(self.p("items/pages/issue-0-thoughts.md")), "via": "claude-code",
            "session": "session.demo.2026-12-22-001"})
        self.assertEqual(resp.status, 204)
        self.edit("items/pages/issue-0-thoughts.md", "invites everyone's own story", "invites each reader's own story")
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([(a["op"], a["actor"], a["via"], a.get("session")) for a in new],
                         [("edit", "jah", "claude-code", "session.demo.2026-12-22-001")])
        # The mark is used up: the next change is external again.
        self.edit("items/pages/issue-0-thoughts.md", "each reader's", "every reader's")
        await self.settle()
        self.assertEqual(self.acts()[-1]["actor"], "external")

    async def test_mark_set_just_after_the_write_still_counts(self) -> None:
        before = len(self.acts())
        self.edit("items/pages/demo-notes.md", "Outline the demo flow", "Outline the whole demo flow")
        await self.agent("POST", "/api/attribute", json={"path": "items/pages/demo-notes.md", "via": "codex"})
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([(a["actor"], a["via"]) for a in new], [("jah", "codex")])

    async def test_other_files_are_recorded_by_file(self) -> None:
        before = len(self.acts())
        self.edit("projects/demo/context.md", "## Goals", "## Goals for the week")
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([(a["op"], a["at"], a["actor"]) for a in new], [("edit", "context.demo", "external")])
        self.assertIn("+## Goals for the week", new[0]["diff"])
        self.assertNotIn("before", new[0])

    async def test_a_file_over_the_limit_is_a_summary(self) -> None:
        from daemon.watcher import TEXT_LIMIT

        path = self.p("projects/demo/context.md")
        before = len(self.acts())
        path.write_text(path.read_text() + "x" * (TEXT_LIMIT + 10))
        await self.settle()
        path.write_text(path.read_text() + "more\n")
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([(a["op"], a["at"]) for a in new], [("edit", "context.demo"), ("edit", "context.demo")])
        for act in new:
            self.assertIn("summary", act)
            self.assertNotIn("diff", act)
        self.assertTrue(self.world.watcher.baseline[str(path)].hash.startswith("stat:"))

    async def test_sensitive_file_records_no_content(self) -> None:
        before = len(self.acts())
        self.edit("personal/profile.md", "\n", "\nA line about me.\n")
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["at"], "profile.main")
        for key in ("diff", "before", "after"):
            self.assertNotIn(key, new[0])

    async def test_new_and_deleted_pages(self) -> None:
        before = len(self.acts())
        path = self.p("items/pages/walk-plan.md")
        path.write_text("---\nid: page.walk-plan\ntype: page\ntitle: Walk plan\ncreated: 2026-12-22T17:00-03:00\n"
                        "in: [project.demo]\n---\n\n- first step\n- second step\n")
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([a["op"] for a in new], ["create", "insert", "insert"])
        self.assertEqual(new[0]["at"], "page.walk-plan")
        self.assertIn("page.walk-plan", self.items_ids("projects/demo/items.yaml", "pages"))
        tree = await self.ok(await self.agent("GET", "/api/tree"))
        self.assertIn("page.walk-plan", json.dumps(tree))

        before = len(self.acts())
        path.unlink()
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([(a["op"], a["at"], a["before"]) for a in new],
                         [("delete", "page.walk-plan", "items/pages/walk-plan.md")])
        self.assertNotIn("page.walk-plan", self.items_ids("projects/demo/items.yaml", "pages"))

    async def test_renamed_page_file_is_one_move(self) -> None:
        before = len(self.acts())
        os.rename(self.p("items/pages/demo-notes.md"), self.p("items/pages/demo-notes-old.md"))
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([(a["op"], a["at"], a["before"], a["after"]) for a in new],
                         [("move", "page.demo-notes", "items/pages/demo-notes.md", "items/pages/demo-notes-old.md")])


class IgnoredTest(LiveCase):
    async def test_node_modules_and_hidden_and_derived_make_no_act(self) -> None:
        before = len(self.acts())
        for rel in ("projects/demo/node_modules/pkg/README.md", "items/pages/node_modules/x.md",
                    "items/pages/.draft.md", "projects/demo/.git/HEAD"):
            path = self.p(rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("---\nid: page.not-tracked\ntype: page\n---\n\n- x\n")
        (self.p("projects/demo/items.yaml")).write_text("# hand edit\ncontext: project.demo\n")
        self.p("items/activity/current.yaml").write_text(self.p("items/activity/current.yaml").read_text() + "\n")
        await asyncio.sleep(0.3)
        await self.settle()
        self.assertEqual(self.new_acts(before), [])


class RecursiveFilterTest(LiveCase):
    """The recursive mode's string filter (FSEvents on macOS), driven by hand: FSEvents itself
    delivers nothing inside some sandboxes, so the tests watch by polling."""

    async def test_only_files_directly_in_declared_folders_pass(self) -> None:
        watcher = self.world.watcher
        watcher.mode = "recursive"
        watcher._pending.clear()
        root = str(self.principal_root)
        cases = {
            f"{root}/items/pages/demo-notes.md": True,                 # in a declared folder
            f"{root}/projects/demo/program/projects/club/new/instance.yaml": True,  # new structure
            f"{root}/projects/demo/platform/src/app.ts": False,         # an undeclared code folder
            f"{root}/projects/demo/node_modules/x/index.md": False,     # pruned
            f"{root}/items/pages/.demo-notes.md.x1.tmp": False,          # a hidden temp file
            f"{root}/items/activity/2026-12-22.jsonl": False,           # the activity store
            "/somewhere/else/file.md": False,                           # outside the principal root
        }
        for path in cases:
            watcher._from_observer(path, False, "modified")
        await asyncio.sleep(0.05)
        self.assertEqual(set(watcher._pending), {p for p, passes in cases.items() if passes})
        watcher._pending.clear()


class OwnWritesTest(LiveCase):
    async def test_a_save_from_the_writer_is_recorded_once(self) -> None:
        await self.sign_in()
        page = await self.ok(await self.agent("GET", "/api/page?id=page.demo-notes"))
        before = len(self.acts())
        markdown = page["markdown"].replace("accept a suggestion", "accept one suggestion")
        await self.ok(await self.ui("PUT", "/api/page", json={"id": "page.demo-notes", "markdown": markdown, "base_hash": page["hash"]}))
        await asyncio.sleep(0.3)
        await self.settle()
        new = self.new_acts(before)
        self.assertEqual([(a["op"], a["actor"]) for a in new], [("edit", "principal")])

    async def test_new_page_and_accept_are_recorded_once(self) -> None:
        await self.sign_in()
        before = len(self.acts())
        await self.ok(await self.ui("POST", "/api/pages", json={"title": "Fresh", "in": ["project.demo"]}))
        fields = {"op": "suggest", "via": "claude-code", "at": "page.demo-notes#^e5f6", "why": "clearer",
                  "act": {"op": "edit", "at": "page.demo-notes#^e5f6", "before": "time each step", "after": "time each step twice"}}
        suggestion = await self.ok(await self.agent("POST", "/api/act", json={"fields": fields}))
        await self.ok(await self.ui("POST", "/api/act", json={"fields": {"op": "accept", "ref": suggestion["id"]}}))
        await asyncio.sleep(0.3)
        await self.settle()
        self.assertEqual([a["op"] for a in self.new_acts(before)], ["create", "suggest", "accept"])


class LinksTest(LiveCase):
    async def test_editing_in_on_disk_refreshes_both_contexts(self) -> None:
        self.assertIn("page.demo-notes", self.items_ids("projects/demo/items.yaml", "pages"))
        self.edit("items/pages/demo-notes.md", "in:\n  project.demo: all\n", "in: [project.club]\n")
        await self.settle()
        self.assertNotIn("page.demo-notes", self.items_ids("projects/demo/items.yaml", "pages"))
        self.assertIn("page.demo-notes", self.items_ids("projects/demo/program/projects/club/items.yaml", "pages"))

    async def test_new_item_folder_is_created_and_linked(self) -> None:
        before = len(self.acts())
        folder = self.p("items/tasks/write-notes")
        folder.mkdir()
        (folder / "instance.yaml").write_text("id: task.demo.write_notes\ntype: task\nname: Write notes\nin: [project.demo]\n")
        await asyncio.sleep(0.3)
        await self.settle()
        creates = [a for a in self.new_acts(before) if a["op"] == "create"]
        self.assertEqual([a["at"] for a in creates], ["task.demo.write_notes"])
        self.assertEqual(creates[0]["after"]["name"], "Write notes")
        self.assertIn("task.demo.write_notes", self.items_ids("projects/demo/items.yaml", "tasks"))


class TreeCacheTest(LiveCase):
    async def test_cached_tree_follows_changes(self) -> None:
        first = json.dumps(await self.ok(await self.agent("GET", "/api/tree")))
        self.assertEqual(json.dumps(await self.ok(await self.agent("GET", "/api/tree"))), first)
        self.assertIsNotNone(self.world._tree_cache)
        self.p("items/pages/fresh-ideas.md").write_text("---\nid: page.fresh-ideas\ntype: page\ntitle: Fresh ideas\n---\n")
        await self.settle()
        self.assertIn("page.fresh-ideas", json.dumps(await self.ok(await self.agent("GET", "/api/tree"))))
        await self.sign_in()
        made = await self.ok(await self.ui("POST", "/api/pages", json={"title": "From the writer"}))
        self.assertIn(made["id"], json.dumps(await self.ok(await self.agent("GET", "/api/tree"))))


class EventsTest(LiveCase):
    async def test_external_change_sends_file_and_act(self) -> None:
        await self.sign_in()
        async with self.client.ws_connect("/ws?role=ui", headers={"Origin": self.origin}) as ws:
            await asyncio.sleep(0.05)
            self.edit("items/pages/now-2026-12-22.md", "Ask Lin", "Ask Lin and Sam")
            seen: list[dict] = []
            while not any(e["type"] == "file" for e in seen):
                seen.append(json.loads((await ws.receive(timeout=8)).data))
        kinds = [e["type"] for e in seen]
        self.assertIn("act", kinds)
        self.assertIn("current", kinds)
        self.assertEqual([e["path"] for e in seen if e["type"] == "file"], ["items/pages/now-2026-12-22.md"])


class RestartTest(DaemonCase):
    live = True

    async def test_current_is_rebuilt_on_start(self) -> None:
        from activity.current import load_current, rebuild_current

        await self.sign_in()
        await self.ok(await self.ui("POST", "/api/act", json={"fields": {"op": "pin", "via": "writer@mac", "at": "page.demo-notes"}}))
        await self.ok(await self.agent("POST", "/api/seen", json={"host": "codex", "act_id": "2026-12-22.3"}))
        await self.client.close()  # the daemon is gone

        # As after a kill in the middle of a write: current.yaml lost its views and pins.
        path = self.p("items/activity/current.yaml")
        stale = yaml.safe_load(path.read_text())
        stale["views"], stale["pinned"], stale["recent"] = {}, [], ["junk"]
        path.write_text(yaml.safe_dump(stale))

        self.app = self.make_app()
        self.world = self.app["world"]
        from aiohttp.test_utils import TestClient, TestServer

        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        expected = rebuild_current()
        expected["seen"] = {"claude-code": "2026-12-21.18", "codex": "2026-12-22.3"}
        self.assertEqual(load_current(), expected)
        self.assertIn("page.demo-notes", load_current()["pinned"])


if __name__ == "__main__":
    unittest.main()
