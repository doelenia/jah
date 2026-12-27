"""The world routes (system/interface/api.md) on a root-v1 copy, through aiohttp's test client.

Skipped under JAH_TEST_LAYOUT=v0: the daemon's API runs only on the new layout.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import unittest

import aiohttp
import yaml

from daemon import views
from daemon.testkit import DaemonCase


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class CredentialsTest(DaemonCase):
    async def test_no_credential_is_refused(self) -> None:
        for method, path in (("GET", "/api/tree"), ("GET", "/api/current"), ("PUT", "/api/page"),
                             ("POST", "/api/pages"), ("POST", "/api/act"), ("GET", "/"), ("GET", "/ws")):
            with self.subTest(route=f"{method} {path}"):
                resp = await self.client.request(method, path)
                await resp.read()
                self.assertEqual(resp.status, 401)

    async def test_agent_cannot_accept_or_write_pages(self) -> None:
        resp = await self.agent("POST", "/api/act", json={"fields": {"op": "accept", "via": "claude-code", "ref": "2026-12-22.8"}})
        self.assertEqual(resp.status, 403, await resp.text())
        for method, path in (("PUT", "/api/page"), ("POST", "/api/pages"), ("POST", "/api/files")):
            with self.subTest(route=f"{method} {path}"):
                resp = await self.agent(method, path, json={})
                self.assertEqual(resp.status, 403)

    async def test_ui_cannot_seen_or_attribute(self) -> None:
        await self.sign_in()
        resp = await self.ui("POST", "/api/seen", json={"host": "codex", "act_id": "2026-12-22.1"})
        self.assertEqual(resp.status, 403)
        resp = await self.ui("POST", "/api/attribute", json={"path": "items/pages/demo-notes.md", "via": "codex"})
        self.assertEqual(resp.status, 403)


class ReadingTest(DaemonCase):
    async def test_a_type_kept_in_another_types_home_is_named_by_itself(self) -> None:
        home = {"name": "Sessions", "content_type": "session"}
        self.assertEqual(views._group_title(home, "session"), "Sessions")
        self.assertEqual(views._group_title(home, "thinking_session"), "Thinking sessions")
        self.assertEqual(views._group_title({}, "thinking-session"), "thinking-session")

    async def test_tree(self) -> None:
        tree = await self.ok(await self.agent("GET", "/api/tree"))
        self.assertEqual(tree["now"], "page.now-2026-12-22")
        roots = tree["roots"]
        self.assertEqual([r["address"] for r in roots], ["now", "personal.main", "project.demo"])
        now = roots[0]
        self.assertEqual((now["kind"], now["virtual"], now["in"], now["path"]), ("collection", True, [], "items/pages"))
        self.assertEqual([c["address"] for c in now["children"]], ["page.now-2026-12-22"])

        def find(nodes, address):
            for node in nodes:
                if node["address"] == address:
                    return node
                hit = find(node.get("children", []), address)
                if hit:
                    return hit
            return None

        demo = roots[2]
        self.assertEqual((demo["kind"], demo["in"]), ("context", []))
        pages = find(demo["children"], "project.demo/page")
        self.assertEqual((pages["kind"], pages["virtual"], pages["type"], pages["path"], pages["in"]),
                         ("collection", True, "type.page", "items/pages", ["project.demo"]))
        self.assertEqual([c["address"] for c in pages["children"]], ["page.demo-notes", "page.issue-0-thoughts"])
        self.assertEqual(find(demo["children"], "context.demo")["kind"], "part")
        club = find(demo["children"], "project.club")
        self.assertEqual((club["kind"], club["in"]), ("context", ["project.demo"]))
        self.assertIsNotNone(find(club["children"], "project.club/session"))
        personal = roots[1]
        self.assertIsNone(find(personal["children"], "page.now-2026-12-22"), "Now pages sit under the Now root only")
        for node in (find(personal["children"], "personal/documents/insurance.md"), find(demo["children"], "page.demo-notes")):
            self.assertIsInstance(node["in"], list)
            self.assertTrue(node["in"])

    async def test_sessions_are_called_by_their_goal_newest_first(self) -> None:
        for day, goal in (("2026-12-20", "Draft the call"), ("2026-12-21", "Check the\n  dates")):
            folder = self.p(f"items/sessions/demo.{day}-001")
            folder.mkdir(parents=True)
            (folder / "instance.yaml").write_text(json.dumps({
                "id": f"session.demo.{day}-001", "type": "session", "name": f"Session {day}-001", "goal": goal,
                "in": ["project.demo"]}), encoding="utf-8")
        tree = await self.ok(await self.agent("GET", "/api/tree"))
        demo = next(r for r in tree["roots"] if r["address"] == "project.demo")
        group = next(c for c in demo["children"] if c["address"] == "project.demo/session")
        groups = [c["address"] for c in demo["children"] if c.get("virtual")]
        self.assertEqual((groups[0], groups[-1]), ("project.demo/page", "project.demo/session"))
        titles = [c["title"] for c in group["children"]]
        self.assertEqual(titles[-2:], ["Check the dates", "Draft the call"])
        numbers = [c["address"].rsplit(".", 1)[-1] for c in group["children"]]
        self.assertEqual(numbers, sorted(numbers, reverse=True))
        hits = await self.ok(await self.agent("GET", "/api/search", params={"q": "check the dates"}))
        self.assertEqual(hits[0]["id"], "session.demo.2026-12-21-001")

    async def test_instance_view(self) -> None:
        view = await self.ok(await self.agent("GET", "/api/instance?address=page.demo-notes%23%5Ed1a2"))
        self.assertEqual(view["address"], "page.demo-notes#^d1a2")
        self.assertEqual((view["id"], view["type"], view["path"]), ("page.demo-notes", "type.page", "items/pages/demo-notes.md"))
        self.assertEqual(view["fields"]["in"], {"project.demo": "all"})
        self.assertTrue(view["content"].startswith("---\nid: page.demo-notes"))
        self.assertEqual(view["interface"]["id"], "interface.outline")
        self.assertIn("writer", [a["renderer"] for a in view["interface"]["alternatives"]])
        self.assertIn("workflow.demo.expand_page", [a["id"] for a in view["actions"]])

        now = await self.ok(await self.agent("GET", "/api/instance?address=page.now-2026-12-22"))
        self.assertEqual(now["interface"]["renderer"], "writer")

    async def test_directory_view_has_items(self) -> None:
        view = await self.ok(await self.agent("GET", "/api/instance?address=directory.pages.items"))
        self.assertEqual(view["type"], "type.directory")
        self.assertEqual([i["address"] for i in view["items"]], ["page.demo-notes", "page.issue-0-thoughts", "page.now-2026-12-22"])
        first = view["items"][0]
        self.assertEqual((first["title"], first["type"], first["path"]), ("Demo notes", "type.page", "items/pages/demo-notes.md"))
        self.assertEqual(first["fields"]["title"], "Demo notes")
        self.assertIn("title", view["item_fields"])

    async def test_unknown_and_bad_addresses(self) -> None:
        self.assertEqual((await self.agent("GET", "/api/instance?address=page.nope")).status, 404)
        self.assertEqual((await self.agent("GET", "/api/instance?address=project.demo/session")).status, 404)
        self.assertEqual((await self.agent("GET", "/api/instance?address=%23%23")).status, 400)
        self.assertEqual((await self.agent("GET", "/api/instance")).status, 400)
        self.assertEqual((await self.agent("GET", "/api/page?id=page.nope")).status, 404)

    async def test_page_and_document(self) -> None:
        page = await self.ok(await self.agent("GET", "/api/page?id=page.now-2026-12-22"))
        data = self.p("items/pages/now-2026-12-22.md").read_bytes()
        self.assertEqual(page["markdown"], data.decode())
        self.assertEqual(page["hash"], sha(data))
        self.assertEqual(page["frontmatter"]["title"], "2026-12-22")
        doc = await self.ok(await self.agent("GET", "/api/document?address=context.demo"))
        self.assertEqual(doc["path"], "projects/demo/context.md")
        self.assertEqual(doc["hash"], sha(self.p("projects/demo/context.md").read_bytes()))

    async def test_search(self) -> None:
        hits = await self.ok(await self.agent("GET", "/api/search?q=demo%20notes"))
        self.assertEqual(hits[0]["id"], "page.demo-notes")
        self.assertEqual(set(hits[0]), {"id", "title", "type", "path"})
        hits = await self.ok(await self.agent("GET", "/api/search?q=demo&limit=2"))
        self.assertEqual(len(hits), 2)

    async def test_current_has_device(self) -> None:
        current = await self.ok(await self.agent("GET", "/api/current"))
        self.assertEqual(current["device"], "mac")
        self.assertEqual(current["open_suggestions"], ["2026-12-22.8"])
        self.assertEqual(current["seen"], {"claude-code": "2026-12-21.18"})

    async def test_activity_since_is_a_position(self) -> None:
        today = await self.ok(await self.agent("GET", "/api/activity"))
        self.assertEqual(len(today), 23)
        self.assertEqual(today[0]["id"], "2026-12-22.1")
        after = await self.ok(await self.agent("GET", "/api/activity?since=2026-12-21.999999"))
        self.assertEqual([a["id"] for a in after], [a["id"] for a in today])
        tail = await self.ok(await self.agent("GET", "/api/activity?since=2026-12-22.20"))
        self.assertEqual([a["id"] for a in tail], ["2026-12-22.21", "2026-12-22.22", "2026-12-22.23"])
        self.assertEqual(await self.ok(await self.agent("GET", "/api/activity?since=2030-01-01.5")), [])
        self.assertEqual((await self.agent("GET", "/api/activity?since=yesterday")).status, 400)


class SavingTest(DaemonCase):
    async def read(self, page_id: str) -> dict:
        return await self.ok(await self.agent("GET", f"/api/page?id={page_id}"))

    async def test_stale_or_null_hash_is_409(self) -> None:
        await self.sign_in()
        page = await self.read("page.demo-notes")
        markdown = page["markdown"].replace("Collect feedback", "Gather feedback")
        for base in ("0" * 64, None):
            with self.subTest(base=base):
                resp = await self.ui("PUT", "/api/page", json={"id": "page.demo-notes", "markdown": markdown, "base_hash": base})
                body = await resp.json()
                self.assertEqual(resp.status, 409)
                self.assertEqual(body["hash"], page["hash"])
        self.assertEqual(self.p("items/pages/demo-notes.md").read_text(), page["markdown"])

    async def test_unknown_id_is_404_and_wrong_id_400(self) -> None:
        await self.sign_in()
        resp = await self.ui("PUT", "/api/page", json={"id": "page.nope", "markdown": "---\nid: page.nope\n---\n", "base_hash": None})
        self.assertEqual(resp.status, 404)
        self.assertFalse(self.p("items/pages/nope.md").exists())
        page = await self.read("page.demo-notes")
        resp = await self.ui("PUT", "/api/page", json={"id": "page.demo-notes", "markdown": page["markdown"].replace("id: page.demo-notes", "id: page.other"), "base_hash": page["hash"]})
        self.assertEqual(resp.status, 400)

    async def test_edit_writes_the_file_and_one_act_per_changed_block(self) -> None:
        await self.sign_in()
        before = len(self.acts())
        page = await self.read("page.demo-notes")
        markdown = page["markdown"].replace("Collect feedback after the walk", "Collect feedback right after the walk")
        markdown = markdown.replace("  - accept a suggestion\n", "  - accept a suggestion\n  - reject one\n")
        resp = await self.ui("PUT", "/api/page", json={"id": "page.demo-notes", "markdown": markdown,
                                                       "base_hash": page["hash"], "view": "mac.main"})
        body = await self.ok(resp)
        self.assertEqual(self.p("items/pages/demo-notes.md").read_text(), markdown)
        self.assertEqual(body["hash"], sha(markdown.encode()))
        new = self.new_acts(before)
        self.assertEqual([(a["op"], a["actor"], a["via"], a["view"]) for a in new],
                         [("edit", "principal", "writer@mac", "mac.main"), ("insert", "principal", "writer@mac", "mac.main")])
        self.assertEqual(new[0]["at"], "page.demo-notes#^d3b4")
        self.assertEqual((new[0]["before"], new[0]["after"]), ("Collect feedback after the walk", "Collect feedback right after the walk"))
        self.assertEqual(new[1]["after"], "reject one")

        # The new hash saves again; the old one is stale now.
        again = markdown.replace("reject one", "reject one, then accept")
        self.assertEqual((await self.ui("PUT", "/api/page", json={"id": "page.demo-notes", "markdown": again, "base_hash": page["hash"]})).status, 409)
        await self.ok(await self.ui("PUT", "/api/page", json={"id": "page.demo-notes", "markdown": again, "base_hash": body["hash"]}))

    async def test_changing_in_refreshes_both_contexts(self) -> None:
        await self.sign_in()
        page = await self.read("page.demo-notes")
        markdown = page["markdown"].replace("in:\n  project.demo: all\n", "in: [project.club]\n")
        await self.ok(await self.ui("PUT", "/api/page", json={"id": "page.demo-notes", "markdown": markdown, "base_hash": page["hash"]}))
        demo = yaml.safe_load(self.p("projects/demo/items.yaml").read_text())
        club = yaml.safe_load(self.p("projects/demo/program/projects/club/items.yaml").read_text())
        self.assertNotIn("page.demo-notes", [p["id"] for p in demo.get("pages", [])])
        self.assertIn("page.demo-notes", [p["id"] for p in club.get("pages", [])])
        self.assertTrue(any(a["op"] == "edit" and a["at"] == "page.demo-notes#in" for a in self.acts()))


class NewPagesTest(DaemonCase):
    async def test_now_twice_gives_one_page(self) -> None:
        await self.sign_in()
        self.world_now = "2026-12-23T08:30:00-03:00"
        import os

        os.environ["JAH_NOW"] = self.world_now
        before = len(self.acts("2026-12-23"))
        first = await self.ok(await self.ui("POST", "/api/pages", json={"now": True}))
        second = await self.ok(await self.ui("POST", "/api/pages", json={"now": True}))
        self.assertEqual(first, {"id": "page.now-2026-12-23", "path": "items/pages/now-2026-12-23.md", "created": True})
        self.assertEqual(second, {"id": "page.now-2026-12-23", "path": "items/pages/now-2026-12-23.md", "created": False})
        text = self.p("items/pages/now-2026-12-23.md").read_text()
        fm = yaml.safe_load(text.split("---\n")[1])
        self.assertEqual(fm, {"id": "page.now-2026-12-23", "type": "page", "title": "2026-12-23", "created": "2026-12-23T08:30-03:00"})
        creates = [a for a in self.new_acts(before, "2026-12-23") if a["op"] == "create"]
        self.assertEqual(len(creates), 1)
        self.assertEqual((creates[0]["at"], creates[0]["actor"], creates[0]["via"]), ("page.now-2026-12-23", "principal", "writer@mac"))
        self.assertNotIn("view", creates[0])
        personal = yaml.safe_load(self.p("personal/items.yaml").read_text())
        self.assertIn("page.now-2026-12-23", [p["id"] for p in personal["pages"]])

    async def test_today_exists_already(self) -> None:
        await self.sign_in()
        body = await self.ok(await self.ui("POST", "/api/pages", json={"now": True}))
        self.assertEqual(body, {"id": "page.now-2026-12-22", "path": "items/pages/now-2026-12-22.md", "created": False})

    async def test_titled_page_gets_a_free_slug_and_its_in(self) -> None:
        await self.sign_in()
        body = await self.ok(await self.ui("POST", "/api/pages", json={"title": "Demo notes", "in": ["project.demo"]}))
        self.assertEqual(body, {"id": "page.demo-notes-2", "path": "items/pages/demo-notes-2.md", "created": True})
        fm = yaml.safe_load(self.p("items/pages/demo-notes-2.md").read_text().split("---\n")[1])
        self.assertEqual((fm["title"], fm["in"], fm["type"]), ("Demo notes", ["project.demo"], "page"))
        demo = yaml.safe_load(self.p("projects/demo/items.yaml").read_text())
        self.assertIn("page.demo-notes-2", [p["id"] for p in demo["pages"]])
        third = await self.ok(await self.ui("POST", "/api/pages", json={"title": "Demo notes"}))
        self.assertEqual(third["id"], "page.demo-notes-3")
        plain = await self.ok(await self.ui("POST", "/api/pages", json={"title": "Café — plans!"}))
        self.assertEqual(plain["id"], "page.cafe-plans")
        untitled = await self.ok(await self.ui("POST", "/api/pages", json={}))
        self.assertEqual(untitled["id"], "page.untitled")
        not_now = await self.ok(await self.ui("POST", "/api/pages", json={"title": "now 2026-12-24"}))
        self.assertFalse(not_now["id"].startswith("page.now-"))

    async def test_a_block_turned_into_a_page_brings_its_text(self) -> None:
        await self.sign_in()
        before = len(self.acts())
        made = await self.ok(await self.ui("POST", "/api/pages", json={
            "title": "A bigger thought", "in": ["project.demo"], "body": "\nFirst.\n\n- one\n  - two\n\n"}))
        text = self.p(made["path"]).read_text(encoding="utf-8")
        self.assertTrue(text.endswith("---\n\nFirst.\n\n- one\n  - two\n"), text)
        acts = self.new_acts(before)
        self.assertEqual([(a["op"], a["actor"]) for a in acts], [("create", "principal")] + [("insert", "principal")] * 3)
        self.assertEqual([a["after"] for a in acts[1:]], ["First.", "one", "two"])
        for wrong in ({"title": "x", "body": 3}, {"now": True, "body": "text"}):
            self.assertEqual((await self.ui("POST", "/api/pages", json=wrong)).status, 400)

    async def test_a_title_in_another_script_keeps_its_letters(self) -> None:
        await self.sign_in()
        for title, slug in (("山田 さんの話", "山田-さんの話"), ("Café Zoë", "cafe-zoe"), ("한글", "한글"), ("?!", "untitled")):
            with self.subTest(title=title):
                made = await self.ok(await self.ui("POST", "/api/pages", json={"title": title}))
                self.assertEqual(made["id"], f"page.{slug}")
                self.assertEqual((await self.ok(await self.ui("GET", "/api/instance", params={"address": made["id"]})))["id"],
                                 made["id"])

    async def test_unknown_context_writes_nothing(self) -> None:
        await self.sign_in()
        resp = await self.ui("POST", "/api/pages", json={"title": "Lost", "in": ["project.nowhere"]})
        self.assertEqual(resp.status, 404)
        self.assertFalse(self.p("items/pages/lost.md").exists())


class FilesTest(DaemonCase):
    async def test_upload_lands_in_files_month_and_is_served(self) -> None:
        await self.sign_in()
        form = aiohttp.FormData()
        form.add_field("page_id", "page.demo-notes")
        form.add_field("file", b"\x89PNG fake image", filename="Whiteboard.PNG", content_type="image/png")
        body = await self.ok(await self.ui("POST", "/api/files", data=form))
        self.assertRegex(body["path"], r"^files/2026-12/[0-9a-f]{6}\.png$")
        stored = self.p("items/pages") / body["path"]
        self.assertEqual(stored.read_bytes(), b"\x89PNG fake image")
        resp = await self.ui("GET", f"/api/file?page_id=page.demo-notes&path={body['path']}")
        self.assertEqual(resp.status, 200)
        self.assertEqual(await resp.read(), b"\x89PNG fake image")
        self.assertEqual(resp.headers["Content-Type"], "image/png")
        self.assertIn("sandbox", resp.headers["Content-Security-Policy"])

    async def test_only_files_under_files(self) -> None:
        await self.sign_in()
        for path in ("../demo-notes.md", "demo-notes.md", "/etc/passwd", "files/../../activity/current.yaml", "files/../demo-notes.md"):
            with self.subTest(path=path):
                resp = await self.ui("GET", "/api/file", params={"page_id": "page.demo-notes", "path": path})
                self.assertEqual(resp.status, 403)
        resp = await self.ui("GET", "/api/file", params={"page_id": "page.demo-notes", "path": "files/2026-12/nope.png"})
        self.assertEqual(resp.status, 404)

    async def test_upload_needs_a_known_page(self) -> None:
        await self.sign_in()
        form = aiohttp.FormData()
        form.add_field("page_id", "page.nope")
        form.add_field("file", b"x", filename="a.png")
        self.assertEqual((await self.ui("POST", "/api/files", data=form)).status, 404)


class ActTest(DaemonCase):
    async def suggest(self) -> dict:
        """A suggestion this test makes itself (root-v1's recorded ones name `#about`, as recorded)."""
        fields = {"op": "suggest", "via": "claude-code", "at": "page.demo-notes#^e5f6", "why": "say what is timed",
                  "act": {"op": "edit", "at": "page.demo-notes#^e5f6", "before": "time each step", "after": "time each step of the walk"}}
        return await self.ok(await self.agent("POST", "/api/act", json={"fields": fields}))

    async def test_agent_ops(self) -> None:
        act = await self.suggest()
        self.assertEqual((act["actor"], act["op"]), ("jah", "suggest"))
        self.assertTrue(act["id"].startswith("2026-12-22."))
        current = await self.ok(await self.agent("GET", "/api/current"))
        self.assertIn(act["id"], current["open_suggestions"])
        resp = await self.agent("POST", "/api/act", json={"fields": {"op": "edit", "via": "codex", "at": "page.demo-notes#^e5f6", "before": "a", "after": "b"}})
        self.assertEqual(resp.status, 403)
        resp = await self.agent("POST", "/api/act", json={"fields": {"op": "open", "via": "codex", "actor": "principal", "at": "page.demo-notes", "view": "mac.main"}})
        self.assertEqual(resp.status, 400)
        resp = await self.agent("POST", "/api/act", json={"fields": {"op": "open", "via": "codex", "at": "page.demo-notes"}})
        body = await resp.json()
        self.assertEqual(resp.status, 400)
        self.assertTrue(body["issues"])

    async def test_accept_applies_and_closes(self) -> None:
        suggestion = await self.suggest()
        await self.sign_in()
        resp = await self.ui("POST", "/api/act", json={"fields": {"op": "accept", "ref": suggestion["id"], "via": "writer@mac"}})
        act = await self.ok(resp)
        self.assertEqual((act["actor"], act["op"], act["ref"]), ("principal", "accept", suggestion["id"]))
        self.assertIn("time each step of the walk ^e5f6", self.p("items/pages/demo-notes.md").read_text())
        current = await self.ok(await self.agent("GET", "/api/current"))
        self.assertNotIn(suggestion["id"], current["open_suggestions"])
        again = await self.ui("POST", "/api/act", json={"fields": {"op": "accept", "ref": suggestion["id"]}})
        self.assertEqual(again.status, 409)

    async def test_reject_and_unknown_refs(self) -> None:
        suggestion = await self.suggest()
        await self.sign_in()
        act = await self.ok(await self.ui("POST", "/api/act", json={"fields": {"op": "reject", "ref": suggestion["id"], "why": "not now"}}))
        self.assertEqual((act["op"], act["via"]), ("reject", "writer@mac"))
        self.assertNotIn("time each step of the walk", self.p("items/pages/demo-notes.md").read_text())
        self.assertEqual((await self.ui("POST", "/api/act", json={"fields": {"op": "accept", "ref": "2026-12-22.999"}})).status, 404)
        self.assertEqual((await self.ui("POST", "/api/act", json={"fields": {"op": "accept", "ref": "2026-12-22.1"}})).status, 409)

    async def test_stale_suggestion_is_409_and_stays_open(self) -> None:
        suggestion = await self.suggest()
        await self.sign_in()
        path = self.p("items/pages/demo-notes.md")
        path.write_text(path.read_text().replace("time each step", "measure each step"))
        resp = await self.ui("POST", "/api/act", json={"fields": {"op": "accept", "ref": suggestion["id"]}})
        self.assertEqual(resp.status, 409)
        current = await self.ok(await self.agent("GET", "/api/current"))
        self.assertIn(suggestion["id"], current["open_suggestions"])

    async def test_ui_ops(self) -> None:
        await self.sign_in()
        act = await self.ok(await self.ui("POST", "/api/act", json={"fields": {"op": "open", "via": "writer@mac", "at": "page.demo-notes", "view": "mac.side"}}))
        self.assertEqual(act["actor"], "principal")
        current = await self.ok(await self.agent("GET", "/api/current"))
        self.assertEqual(current["views"]["mac"]["side"], "page.demo-notes")
        self.assertEqual((await self.ui("POST", "/api/act", json={"fields": {"op": "answer", "ref": "r1", "after": "allow"}})).status, 400)
        self.assertEqual((await self.ui("POST", "/api/act", json={"fields": {"op": "suggest", "at": "page.demo-notes", "why": "x", "act": {"op": "edit"}}})).status, 403)
        self.assertEqual((await self.ui("POST", "/api/act", json={"fields": "open"})).status, 400)


class SeenAndAttributeTest(DaemonCase):
    async def test_seen_moves_forward_only(self) -> None:
        body = await self.ok(await self.agent("POST", "/api/seen", json={"host": "claude-code", "act_id": "2026-12-22.5"}))
        self.assertEqual(body["seen"]["claude-code"], "2026-12-22.5")
        body = await self.ok(await self.agent("POST", "/api/seen", json={"host": "claude-code", "act_id": "2026-12-21.3"}))
        self.assertEqual(body["seen"]["claude-code"], "2026-12-22.5")
        self.assertEqual((await self.agent("POST", "/api/seen", json={"host": "codex", "act_id": "2026-12-22.999"})).status, 404)
        self.assertEqual((await self.agent("POST", "/api/seen", json={"host": "codex", "act_id": "nope"})).status, 400)
        current = yaml.safe_load(self.p("items/activity/current.yaml").read_text())
        self.assertEqual(current["seen"]["claude-code"], "2026-12-22.5")

    async def test_attribute(self) -> None:
        absolute = str(self.p("items/pages/demo-notes.md"))
        resp = await self.agent("POST", "/api/attribute", json={"path": absolute, "via": "claude-code", "session": "session.demo.2026-12-22-001"})
        self.assertEqual(resp.status, 204)
        mark = self.world.marks()["items/pages/demo-notes.md"]
        self.assertEqual((mark.via, mark.session), ("claude-code", "session.demo.2026-12-22-001"))
        resp = await self.agent("POST", "/api/attribute", json={"path": "items/pages/issue-0-thoughts.md", "via": "codex"})
        self.assertEqual(resp.status, 204)
        self.assertIn("items/pages/issue-0-thoughts.md", self.world.marks())
        for bad in ({"path": "/etc/hosts", "via": "codex"}, {"path": "../../jah.yaml", "via": "codex"}, {"path": absolute}):
            with self.subTest(body=bad):
                self.assertEqual((await self.agent("POST", "/api/attribute", json=bad)).status, 400)


class EventsTest(DaemonCase):
    async def test_ui_socket_gets_act_and_current(self) -> None:
        await self.sign_in()
        async with self.client.ws_connect("/ws?role=ui", headers={"Origin": self.origin}) as ws:
            await asyncio.sleep(0.05)
            await self.ok(await self.ui("POST", "/api/act", json={"fields": {"op": "pin", "via": "writer@mac", "at": "page.demo-notes"}}))
            first = json.loads((await ws.receive(timeout=5)).data)
            second = json.loads((await ws.receive(timeout=5)).data)
        self.assertEqual((first["type"], first["act"]["op"]), ("act", "pin"))
        self.assertEqual(second["type"], "current")
        self.assertIn("page.demo-notes", second["current"]["pinned"])

    async def test_channel_gets_deliver_only(self) -> None:
        url = "/ws?role=channel&host=claude-code&thread=t-1&session=session.demo.2026-12-22-001"
        async with self.client.ws_connect(url, headers={"Authorization": "Bearer agent-token-for-daemon-tests"}) as ws:
            await asyncio.sleep(0.05)
            bus = self.app["bus"]
            self.assertEqual(len(bus.channels("claude-code")), 1)
            bus.publish({"type": "file", "path": "x"})
            self.assertIsNone(bus.deliver("claude-code", "session.demo.2026-12-22-002", "not here", thread="t-2"))
            self.assertIsNotNone(bus.deliver("claude-code", "session.demo.2026-12-22-002", "by its thread", thread="t-1"))
            self.assertEqual(json.loads((await ws.receive(timeout=5)).data)["text"], "by its thread")
            bus.deliver("claude-code", "session.demo.2026-12-22-001", "hello")
            frame = json.loads((await ws.receive(timeout=5)).data)
        self.assertEqual(frame, {"type": "deliver", "host": "claude-code", "session_id": "session.demo.2026-12-22-001", "text": "hello"})
        await asyncio.sleep(0.05)
        self.assertEqual(self.app["bus"].channels("claude-code"), [])

    async def test_roles_need_their_credential(self) -> None:
        await self.sign_in()
        self.assertEqual((await self.agent("GET", "/ws?role=ui", headers={"Upgrade": "websocket", "Connection": "Upgrade"})).status, 403)
        self.assertEqual((await self.ui("GET", "/ws?role=channel&host=claude-code")).status, 403)
        self.assertEqual((await self.agent("GET", "/ws?role=channel")).status, 400)
        self.assertEqual((await self.agent("GET", "/ws?role=channel&host=claude-code")).status, 400)  # no upgrade


class WebAppTest(DaemonCase):
    async def test_served_to_the_cookie(self) -> None:
        from daemon import static

        if not (static.DIST / "index.html").is_file():
            self.skipTest("web/dist is not built (npm run build)")
        await self.sign_in()
        resp = await self.client.get("/")
        self.assertEqual(resp.status, 200)
        html = await resp.text()
        self.assertIn("<html", html.lower())
        self.assertEqual((await self.client.get("/api/nope")).status, 404)
        self.assertEqual((await self.client.get("/../../jah.yaml")).status, 404)


if __name__ == "__main__":
    unittest.main()
