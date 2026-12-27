"""Tests for addresses.index on the shared fixture, in the layout `JAH_TEST_LAYOUT` selects.

The general tests follow the selected layout (`PLACES` holds each layout's
answers); `NewLayoutTest` always runs on `root-v1` (moved things, derived
`items.yaml`), so it runs under either setting.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

from fixtures import PRINCIPAL, RootTestCase, selected_layout

from addresses.grammar import Address, parse_address
from addresses.index import (
    build_index,
    catalog_entries,
    declared_folder,
    moved_id,
    moved_path,
    path_for,
    resolve_id,
    resolve_path,
    scan_index,
    search_ids,
    tracked_file,
    watch_roots,
)

READING = "projects/demo/program/readings/files/program/first-reading.md"

# Each layout's answers. Ids are the same on both, except the session ids (switch-plan §1.3).
PLACES = {
    "v0": {
        "session": "session.2026-12-22-001",
        "ids": {
            "page.issue-0-thoughts": "personal/pages/issue-0-thoughts.md",
            "page.demo-notes": "projects/demo/pages/demo-notes.md",
            "page.now-2026-12-22": "personal/now/2026-12-22.md",
            "project.demo": "projects/demo",
            "project.club": "projects/demo/program/projects/club",
            "context.demo": "projects/demo/context.md",
            "workflow.demo.expand_page": "projects/demo/workflows/expand-page",
            "task.demo.walk_demo": "projects/demo/tasks/walk-demo",
            "task.demo.collect_feedback": "projects/demo/tasks/collect-feedback",
            "session.2026-12-22-001": "projects/demo/sessions/2026-12-22-001",
            "session.2026-12-20-001": "projects/demo/program/projects/club/sessions/2026-12-20-001",
            "interface.outline": "projects/demo/interfaces/outline",
            "interface.writer": "types/page/interfaces/writer",
            "interface.reader": "types/document/interfaces/reader",
            "interface.fields": "types/base/interfaces/fields",
            "interface.collection": "types/directory/interfaces/collection",
            "interface.session": "types/session/interfaces/session",
            "profile.main": "personal/profile.md",
            "preference.health": "personal/preferences/health",
            "personal.main": "personal",
            "principal.test": ".",
            "type.page": "types/page",
            "directory.now.personal": "personal/now",
            "source.demo.first_reading": READING,
        },
        "page_dirs": ["personal/now", "personal/pages", "projects/demo/pages"],
        "roots": (".", "personal", "personal/now", "personal/pages", "personal/documents", "projects",
                  "projects/demo", "projects/demo/pages", "projects/demo/sessions/2026-12-22-001",
                  "projects/demo/workflows/expand-page", "types", "types/page", "types/page/interfaces/writer"),
        "activity": "activity",
        "tracked": {
            "personal/pages/issue-0-thoughts.md": "page.issue-0-thoughts",
            "personal/now/2026-12-22.md": "page.now-2026-12-22",
            "projects/demo/pages/demo-notes.md": "page.demo-notes",
            "projects/demo/context.md": "context.demo",
            "personal/profile.md": "profile.main",
            "projects/demo/instance.yaml": "project.demo",
            "projects/demo/interfaces/outline/instance.yaml": "interface.outline",
            "projects/demo/sessions/2026-12-22-001/instance.yaml": "session.2026-12-22-001",
            "projects/demo/sessions/2026-12-22-001/trace.md": "projects/demo/sessions/2026-12-22-001/trace.md",
            "projects/demo/workflows/expand-page/workflow.md": "projects/demo/workflows/expand-page/workflow.md",
            "projects/demo/tasks/index.md": "projects/demo/tasks/index.md",
            "projects/demo/tasks/walk-demo/description.md": "projects/demo/tasks/walk-demo/description.md",
            "projects/demo/program/readings/index.md": "projects/demo/program/readings/index.md",
            "personal/documents/insurance.md": "personal/documents/insurance.md",
            "personal/preferences/health/general.md": "personal/preferences/health/general.md",
            "registry.yaml": "registry.yaml",
            "instance.yaml": "principal.test",
            "types/page/type.yaml": "types/page/type.yaml",
            "types/page/README.md": "types/page/README.md",
            "types/page/interfaces/writer/instance.yaml": "interface.writer",
        },
        "ignored": ("activity/2026-12-22.jsonl", "activity/current.yaml", "personal/pages/files/2026-12/9f2c1a.png",
                    "personal/pages/README.md", "personal/pages/.issue-0-thoughts.md.tmp", "personal/.DS_Store",
                    "projects/demo/sessions/2026-12-22-001/scratch.txt", "projects/demo/notes.txt"),
    },
    "v1": {
        "session": "session.demo.2026-12-22-001",
        "ids": {
            "page.issue-0-thoughts": "items/pages/issue-0-thoughts.md",
            "page.demo-notes": "items/pages/demo-notes.md",
            "page.now-2026-12-22": "items/pages/now-2026-12-22.md",
            "project.demo": "projects/demo",
            "project.club": "projects/demo/program/projects/club",
            "context.demo": "projects/demo/context.md",
            "workflow.demo.expand_page": "setup/workflows/expand-page",
            "workflow.personal.weekly_review": "setup/workflows/weekly-review",
            "task.demo.walk_demo": "items/tasks/walk-demo",
            "task.demo.collect_feedback": "items/tasks/collect-feedback",
            "session.demo.2026-12-22-001": "items/sessions/demo.2026-12-22-001",
            "session.club.2026-12-20-001": "items/sessions/club.2026-12-20-001",
            "interface.outline": "setup/interfaces/outline",
            "interface.writer": "setup/types/page/interfaces/writer",
            "interface.reader": "setup/types/document/interfaces/reader",
            "interface.fields": "setup/types/base/interfaces/fields",
            "interface.collection": "setup/types/directory/interfaces/collection",
            "interface.session": "setup/types/session/interfaces/session",
            "profile.main": "personal/profile.md",
            "preference.health": "setup/preferences/health",
            "rule.club.agenda_first": "setup/rules/meetings/agenda-first.yaml",
            "issue.demo.notes_lose_block_ids": "items/issues/notes-lose-block-ids",
            "personal.main": "personal",
            "principal.test": ".",
            "items.test": "items",
            "setup.test": "setup",
            "type.page": "setup/types/page",
            "type.act": "setup/types/act",
            "directory.pages.items": "items/pages",
            "directory.activity.items": "items/activity",
            "source.demo.first_reading": READING,
        },
        "page_dirs": ["items/pages"],
        "roots": (".", "personal", "personal/documents", "projects", "projects/demo", "items", "items/pages",
                  "items/sessions/demo.2026-12-22-001", "setup", "setup/workflows/expand-page", "setup/types",
                  "setup/types/page", "setup/types/page/interfaces/writer"),
        "activity": "items/activity",
        "tracked": {
            "items/pages/issue-0-thoughts.md": "page.issue-0-thoughts",
            "items/pages/now-2026-12-22.md": "page.now-2026-12-22",
            "items/pages/demo-notes.md": "page.demo-notes",
            "projects/demo/context.md": "context.demo",
            "personal/profile.md": "profile.main",
            "projects/demo/instance.yaml": "project.demo",
            "setup/interfaces/outline/instance.yaml": "interface.outline",
            "items/sessions/demo.2026-12-22-001/instance.yaml": "session.demo.2026-12-22-001",
            "items/sessions/demo.2026-12-22-001/trace.md": "items/sessions/demo.2026-12-22-001/trace.md",
            "setup/workflows/expand-page/workflow.md": "setup/workflows/expand-page/workflow.md",
            "items/tasks/index.md": "items/tasks/index.md",
            "items/tasks/walk-demo/description.md": "items/tasks/walk-demo/description.md",
            "projects/demo/program/readings/index.md": "projects/demo/program/readings/index.md",
            "personal/documents/insurance.md": "personal/documents/insurance.md",
            "setup/preferences/health/general.md": "setup/preferences/health/general.md",
            "setup/rules/writing/outline-first.yaml": "rule.demo.outline_first",
            "setup/registry.yaml": "setup/registry.yaml",
            "setup/moved.yaml": "setup/moved.yaml",
            "instance.yaml": "principal.test",
            "items/instance.yaml": "items.test",
            "setup/types/page/type.yaml": "setup/types/page/type.yaml",
            "setup/types/page/README.md": "setup/types/page/README.md",
            "setup/types/page/interfaces/writer/instance.yaml": "interface.writer",
        },
        "ignored": ("items/activity/2026-12-22.jsonl", "items/activity/current.yaml", "items/activity/instance.yaml",
                    "items/pages/files/2026-12/9f2c1a.png", "items/pages/README.md",
                    "items/pages/.issue-0-thoughts.md.tmp", "personal/.DS_Store", "personal/items.yaml",
                    "projects/demo/items.yaml", "projects/demo/program/projects/club/items.yaml",
                    "items/sessions/demo.2026-12-22-001/scratch.txt", "projects/demo/notes.txt"),
    },
}


def places() -> dict:
    return PLACES[selected_layout()]


def edit_yaml(path: Path, change) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


class _Index(RootTestCase):
    def rel(self, path: Path) -> str:
        return path.relative_to(self.principal_root).as_posix() or "."

    def at(self, id_: str) -> Path:
        return self.principal_root / places()["ids"][id_]


class IndexTest(_Index):
    def test_every_fixture_id_resolves(self) -> None:
        index = build_index()
        for id_, rel in places()["ids"].items():
            with self.subTest(id=id_):
                self.assertEqual(self.rel(index[id_]), rel)
                self.assertEqual(self.rel(resolve_id(id_)), rel)
        self.assertIsNone(resolve_id("page.nowhere"))
        self.assertIsNone(resolve_id(""))

    def test_the_brief_ids_resolve(self) -> None:
        for id_ in ("page.issue-0-thoughts", "context.demo", "workflow.demo.expand_page", "interface.outline",
                    "source.demo.first_reading"):
            with self.subTest(id=id_):
                self.assertTrue(resolve_id(id_).exists())

    def test_the_reading_inside_the_program_part_resolves(self) -> None:
        # A source is a catalog entry, not an instance folder: the index reads source catalogs.
        entry = scan_index().entries["source.demo.first_reading"]
        self.assertEqual((self.rel(entry.path), entry.type, entry.title, entry.kind),
                         (READING, "type.source", "First reading", "entry"))

    def test_resolve_path(self) -> None:
        issue, session = self.at("page.issue-0-thoughts"), self.at(places()["session"])
        self.assertEqual(resolve_path(parse_address("page.issue-0-thoughts#^k3f9:2-12")), issue)
        self.assertEqual(resolve_path(Address(places()["session"], field="trace")), session / "trace.md")
        self.assertEqual(self.rel(resolve_path(Address("project.demo", field="title"))), "projects/demo")
        self.assertEqual(self.rel(resolve_path(Address("personal/documents/insurance.md"))),
                         "personal/documents/insurance.md")
        self.assertIsNone(resolve_path(Address("personal/missing.md")))
        self.assertIsNone(resolve_path(Address("page.nowhere")))

    def test_duplicates_are_reported_and_the_first_wins(self) -> None:
        session_id = places()["session"]
        kept = self.at(session_id)
        copy = kept.parent / "zz-copy"
        copy.mkdir()
        (copy / "instance.yaml").write_text(f"id: {session_id}\ntype: session\nname: Same id\n", encoding="utf-8")
        scan = scan_index()
        self.assertEqual(scan.entries[session_id].path, kept)
        self.assertEqual(scan.duplicates, [(session_id, kept, copy)])
        self.assertEqual(resolve_id(session_id), kept)

    def test_the_fixture_declares_no_id_twice(self) -> None:
        self.assertEqual(scan_index().duplicates, [])

    def test_archived_projects_come_last(self) -> None:
        projects = self.principal_root / "projects"
        edit_yaml(projects / "instance.yaml", lambda d: d.setdefault("fields", {}).update(
            {"archive": {"id": "directory.archive.test", "type": "directory", "content_type": "project",
                         "kind": "project_archive", "storage": "archive/"}}))
        old = projects / "archive" / "demo-old"
        old.mkdir(parents=True)
        (projects / "archive" / "instance.yaml").write_text(
            "id: directory.archive.test\ntype: directory\ncontent_type: project\nkind: project_archive\n"
            "instances: <name>/instance.yaml\n", encoding="utf-8")
        (old / "instance.yaml").write_text("id: project.demo\ntype: project\nname: Old demo\nstatus: archived\n",
                                           encoding="utf-8")
        scan = scan_index()
        self.assertEqual(scan.entries["project.demo"].path, projects / "demo")
        self.assertIn(("project.demo", projects / "demo", old), scan.duplicates)
        self.assertIn("directory.archive.test", scan.entries)

    def test_the_index_never_enters_code_folders(self) -> None:
        demo = self.principal_root / "projects" / "demo"
        edit_yaml(demo / "instance.yaml", lambda d: d["fields"].update(
            {"platform": {"id": "part.platform.demo", "type": "base", "storage": "platform/"}}))
        for rel in ("platform/node_modules/pkg", "platform/src", "platform/.next/cache"):
            (demo / rel).mkdir(parents=True)
            (demo / rel / "instance.yaml").write_text(f"id: hidden.{rel.replace('/', '_')}\ntype: base\n",
                                                      encoding="utf-8")
        index = build_index()
        self.assertEqual(index["part.platform.demo"], demo / "platform")
        self.assertFalse([i for i in index if i.startswith("hidden.")])
        roots = watch_roots()
        self.assertNotIn(demo / "platform", roots)
        self.assertFalse([p for p in roots if "node_modules" in p.parts or ".next" in p.parts])

    def test_the_activity_store_is_never_entered(self) -> None:
        activity = self.principal_root / places()["activity"]
        (activity / "inner").mkdir()
        (activity / "inner" / "instance.yaml").write_text("id: hidden.activity\ntype: base\n", encoding="utf-8")
        self.assertNotIn("hidden.activity", build_index())
        roots = {self.rel(p) for p in watch_roots()}
        self.assertFalse([r for r in roots if r == places()["activity"] or r.startswith(places()["activity"] + "/")])

    def test_search(self) -> None:
        hits = search_ids("demo notes")
        self.assertEqual(hits[0], {"id": "page.demo-notes", "title": "Demo notes", "type": "type.page",
                                   "path": places()["ids"]["page.demo-notes"]})
        self.assertEqual(search_ids("context.demo")[0]["id"], "context.demo")
        self.assertEqual(search_ids("issue-0")[0]["id"], "page.issue-0-thoughts")
        self.assertEqual(search_ids("first reading")[0]["id"], "source.demo.first_reading")
        self.assertEqual(len(search_ids("interface", limit=3)), 3)
        self.assertEqual(search_ids("   "), [])
        self.assertEqual(search_ids("zzzz-nothing"), [])

    def test_page_dirs_and_watch_roots(self) -> None:
        scan = scan_index()
        self.assertEqual([self.rel(p) for p in scan.page_dirs], places()["page_dirs"])
        roots = {self.rel(p) for p in watch_roots()}
        for rel in places()["roots"]:
            self.assertIn(rel, roots)

    def test_every_tracked_fixture_file_sits_in_a_watch_root(self) -> None:
        roots = set(watch_roots())
        tracked = 0
        for path in self.principal_root.rglob("*"):
            if path.is_file() and tracked_file(path) is not None:
                tracked += 1
                self.assertIn(path.parent, roots, path)
        self.assertGreater(tracked, 40)


class CatalogTest(_Index):
    def test_bullet_and_table_catalogs(self) -> None:
        catalog = self.principal_root / "catalog-test.md"
        catalog.write_text(
            "# Sources Catalog\n\n## Files\n\n### First one\n\n- **id:** source.x.one\n"
            "- **path_or_url:** `files/one.pdf`\n- **summary:** made up\n\n### Second one\n\n"
            "- **id:** source.x.two\n- **title:** Two, titled\n- **path_or_url:** `https://example.com/two`\n\n"
            "| id | title | url | role |\n|----|----|----|----|\n| source.x.three | Three | https://example.com/3 | ref |\n"
            "| not an id | Nope | x | y |\n\n- **id:** not an id\n", encoding="utf-8")
        self.assertEqual(catalog_entries(catalog), [
            {"id": "source.x.one", "name": "First one", "path_or_url": "files/one.pdf"},
            {"id": "source.x.two", "name": "Two, titled", "path_or_url": "https://example.com/two"},
            {"id": "source.x.three", "name": "Three", "path_or_url": "https://example.com/3"},
        ])
        self.assertEqual(catalog_entries(self.principal_root / "missing.md"), [])

    def test_an_entry_without_a_local_file_resolves_to_its_catalog(self) -> None:
        catalog = self.principal_root / "projects/demo/program/readings/index.md"
        catalog.write_text(catalog.read_text(encoding="utf-8") + "\n### Online\n\n- **id:** source.demo.online\n"
                           "- **path_or_url:** `https://example.com/online`\n", encoding="utf-8")
        self.assertEqual(resolve_id("source.demo.online"), catalog)
        self.assertEqual(self.rel(resolve_id("source.demo.first_reading")), READING)


class TrackedFileTest(_Index):
    def tracked(self, rel: str) -> str | None:
        return tracked_file(self.principal_root / rel)

    def test_what_is_recorded(self) -> None:
        for rel, address in places()["tracked"].items():
            with self.subTest(file=rel):
                self.assertEqual(self.tracked(rel), address)

    def test_what_is_ignored(self) -> None:
        for rel in places()["ignored"]:
            with self.subTest(file=rel):
                self.assertIsNone(self.tracked(rel))
        self.assertIsNone(tracked_file(self.root / "jah.yaml"))
        self.assertIsNone(tracked_file(Path("/tmp/elsewhere.md")))

    def test_a_file_under_a_declared_code_folders_node_modules_is_ignored(self) -> None:
        demo = self.principal_root / "projects" / "demo"
        edit_yaml(demo / "instance.yaml", lambda d: d["fields"].update(
            {"platform": {"id": "part.platform.demo", "type": "base", "storage": "platform/"}}))
        (demo / "platform").mkdir()
        (demo / "platform" / "instance.yaml").write_text(
            "id: part.platform.demo\ntype: base\nname: Platform\nfields:\n"
            "  context:\n    id: context.platform.demo\n    type: context\n    storage: context.md\n", encoding="utf-8")
        (demo / "platform" / "context.md").write_text("# Platform\n", encoding="utf-8")
        pkg = demo / "platform" / "node_modules" / "left-pad"
        pkg.mkdir(parents=True)
        for name in ("index.js", "README.md", "instance.yaml", "context.md"):
            (pkg / name).write_text("x\n", encoding="utf-8")
        for name in ("index.js", "README.md", "instance.yaml", "context.md"):
            with self.subTest(file=name):
                self.assertIsNone(tracked_file(pkg / name))
        self.assertIsNone(self.tracked("projects/demo/platform/src/app.ts"))
        self.assertEqual(self.tracked("projects/demo/platform/context.md"), "context.platform.demo")
        self.assertEqual(self.tracked("projects/demo/platform/instance.yaml"), "part.platform.demo")
        self.assertTrue(declared_folder(demo / "platform"))
        self.assertFalse(declared_folder(pkg))

    def test_type_packages_are_declared_through_the_registry(self) -> None:
        page = self.at("type.page")
        self.assertTrue(declared_folder(page))
        self.assertTrue(declared_folder(page / "interfaces" / "writer"))

    def test_an_undeclared_instance_file_is_ignored(self) -> None:
        stray = self.principal_root / "projects" / "demo" / "notes" / "inner"
        stray.mkdir(parents=True)
        (stray / "instance.yaml").write_text("id: stray.one\ntype: base\n", encoding="utf-8")
        self.assertIsNone(tracked_file(stray / "instance.yaml"))
        self.assertFalse(declared_folder(stray))

    def test_relative_paths_and_deleted_files(self) -> None:
        self.assertEqual(tracked_file(Path("projects/demo/context.md")), "context.demo")
        page_rel = places()["ids"]["page.demo-notes"]
        page = self.principal_root / page_rel
        page.unlink()
        self.assertEqual(tracked_file(page), page_rel)

    def test_path_for(self) -> None:
        notes = self.at("page.demo-notes")
        self.assertEqual(path_for("page.demo-notes"), notes)
        self.assertEqual(path_for("users/test/projects/demo/context.md"), self.principal_root / "projects/demo/context.md")
        self.assertEqual(path_for("projects/demo/context.md"), self.principal_root / "projects/demo/context.md")
        self.assertIsNone(path_for("projects/demo/nothing.md"))
        self.assertIsNone(path_for(""))


class NewLayoutTest(_Index):
    """Only the new layout has a `moved` store and derived `items.yaml` files."""

    layout = "v1"

    def test_an_old_path_resolves_through_moved_yaml(self) -> None:
        expected = {
            "personal/pages/issue-0-thoughts.md": "items/pages/issue-0-thoughts.md",
            "personal/now/2026-12-22.md": "items/pages/now-2026-12-22.md",
            "projects/demo/pages/demo-notes.md": "items/pages/demo-notes.md",
            "projects/demo/sessions/2026-12-22-001": "items/sessions/demo.2026-12-22-001",
            "projects/demo/sessions/2026-12-22-001/trace.md": "items/sessions/demo.2026-12-22-001/trace.md",
            "projects/demo/interfaces/outline": "setup/interfaces/outline",
            "projects/demo/workflows/expand-page/workflow.md": "setup/workflows/expand-page/workflow.md",
            "knowledge-base/index.yaml": "items/knowledge/index.yaml",
            "registry.yaml": "setup/registry.yaml",
            "types/page": "setup/types/page",
        }
        for old, new in expected.items():
            with self.subTest(old=old):
                self.assertEqual(moved_path(old), new)
                self.assertEqual(self.rel(resolve_path(Address(old))), new)
                # Written from the Jah root, as much session history is.
                self.assertEqual(moved_path(f"users/{PRINCIPAL}/{old}"), new)
        self.assertEqual(self.rel(resolve_path(Address("projects/demo/sessions/2026-12-22-001", field="trace"))),
                         "items/sessions/demo.2026-12-22-001/trace.md")
        self.assertIsNone(moved_path("projects/demo/context.md"))
        self.assertIsNone(resolve_path(Address("personal/pages/never-was.md")))
        self.assertEqual(path_for("projects/demo/pages/demo-notes.md"), self.principal_root / "items/pages/demo-notes.md")
        self.assertEqual(path_for("users/test/personal/now/2026-12-22.md"),
                         self.principal_root / "items/pages/now-2026-12-22.md")

    def test_a_path_that_moved_twice_is_followed(self) -> None:
        moved = self.principal_root / "setup" / "moved.yaml"
        edit_yaml(moved, lambda d: d["paths"].update({"items/pages/demo-notes.md": "items/pages/demo-notes-2.md"}))
        self.assertEqual(moved_path("projects/demo/pages/demo-notes.md"), "items/pages/demo-notes-2.md")

    def test_a_retired_id_resolves_to_its_replacement(self) -> None:
        self.assertEqual(moved_id("directory.pages.demo"), "directory.pages.items")
        self.assertEqual(self.rel(resolve_id("directory.pages.demo")), "items/pages")
        self.assertEqual(self.rel(resolve_id("knowledge_base.test")), "items/knowledge")
        self.assertIsNone(moved_id("page.demo-notes"))
        self.assertNotIn("directory.pages.demo", build_index())  # the index itself stays truthful

    def test_derived_items_files_are_not_instances(self) -> None:
        scan = scan_index()
        derived = {self.principal_root / rel for rel in
                   ("personal/items.yaml", "projects/demo/items.yaml", "projects/demo/program/projects/club/items.yaml")}
        self.assertFalse([e.id for e in scan.entries.values() if e.path in derived])
        for path in derived:
            self.assertIsNone(tracked_file(path))


class OldLayoutTest(_Index):
    """The old layout has no `moved` store: nothing moves."""

    layout = "v0"

    def test_nothing_moved(self) -> None:
        self.assertIsNone(moved_path("personal/pages/issue-0-thoughts.md"))
        self.assertIsNone(moved_id("directory.pages.demo"))
        self.assertIsNone(resolve_path(Address("items/pages/issue-0-thoughts.md")))


if __name__ == "__main__":
    unittest.main()
