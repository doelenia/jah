"""Tests for addresses.index on the shared fixture."""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

from fixtures import RootTestCase, old_layout_only

from addresses.grammar import Address, parse_address
from addresses.index import (
    build_index,
    declared_folder,
    path_for,
    resolve_id,
    resolve_path,
    scan_index,
    search_ids,
    tracked_file,
    watch_roots,
)

FIXTURE_IDS = {
    "page.issue-0-thoughts": "personal/pages/issue-0-thoughts.md",
    "page.demo-notes": "projects/demo/pages/demo-notes.md",
    "page.now-2026-12-22": "personal/now/2026-12-22.md",
    "project.demo": "projects/demo",
    "context.demo": "projects/demo/context.md",
    "workflow.demo.expand_page": "projects/demo/workflows/expand-page",
    "task.demo.walk_demo": "projects/demo/tasks/walk-demo",
    "task.demo.collect_feedback": "projects/demo/tasks/collect-feedback",
    "session.2026-12-22-001": "projects/demo/sessions/2026-12-22-001",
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
}


def edit_yaml(path: Path, change) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


@old_layout_only
class IndexTest(RootTestCase):
    def rel(self, path: Path) -> str:
        return path.relative_to(self.principal_root).as_posix() or "."

    def test_every_fixture_id_resolves(self) -> None:
        index = build_index()
        for id_, rel in FIXTURE_IDS.items():
            with self.subTest(id=id_):
                self.assertEqual(self.rel(index[id_]), rel)
                self.assertEqual(self.rel(resolve_id(id_)), rel)
        self.assertIsNone(resolve_id("page.nowhere"))
        self.assertIsNone(resolve_id(""))

    def test_the_brief_ids_resolve(self) -> None:
        for id_ in ("page.issue-0-thoughts", "context.demo", "workflow.demo.expand_page", "interface.outline"):
            with self.subTest(id=id_):
                self.assertTrue(resolve_id(id_).exists())

    def test_resolve_path(self) -> None:
        self.assertEqual(self.rel(resolve_path(parse_address("page.issue-0-thoughts#^k3f9:2-12"))),
                         "personal/pages/issue-0-thoughts.md")
        self.assertEqual(self.rel(resolve_path(Address("session.2026-12-22-001", field="trace"))),
                         "projects/demo/sessions/2026-12-22-001/trace.md")
        self.assertEqual(self.rel(resolve_path(Address("project.demo", field="title"))), "projects/demo")
        self.assertEqual(self.rel(resolve_path(Address("personal/documents/insurance.md"))),
                         "personal/documents/insurance.md")
        self.assertIsNone(resolve_path(Address("personal/missing.md")))
        self.assertIsNone(resolve_path(Address("page.nowhere")))

    def test_duplicates_are_reported_and_the_first_wins(self) -> None:
        demo = self.principal_root / "projects" / "demo"
        other = self.principal_root / "projects" / "other"
        (other / "sessions" / "2026-12-22-001").mkdir(parents=True)
        (other / "instance.yaml").write_text(
            "id: project.other\ntype: project\nname: Other\nfields:\n"
            "  sessions:\n    id: directory.sessions.other\n    type: directory\n    content_type: session\n"
            "    storage: sessions/\n", encoding="utf-8")
        (other / "sessions" / "instance.yaml").write_text(
            "id: directory.sessions.other\ntype: directory\ncontent_type: session\n"
            "instances: YYYY-MM-DD-NNN/instance.yaml\n", encoding="utf-8")
        (other / "sessions" / "2026-12-22-001" / "instance.yaml").write_text(
            "id: session.2026-12-22-001\ntype: session\nname: Same id\n", encoding="utf-8")
        scan = scan_index()
        self.assertEqual(scan.entries["session.2026-12-22-001"].path, demo / "sessions" / "2026-12-22-001")
        self.assertEqual(scan.duplicates, [("session.2026-12-22-001", demo / "sessions" / "2026-12-22-001",
                                            other / "sessions" / "2026-12-22-001")])
        self.assertEqual(resolve_id("session.2026-12-22-001"), demo / "sessions" / "2026-12-22-001")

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

    def test_search(self) -> None:
        hits = search_ids("demo notes")
        self.assertEqual(hits[0], {"id": "page.demo-notes", "title": "Demo notes", "type": "type.page",
                                   "path": "projects/demo/pages/demo-notes.md"})
        self.assertEqual(search_ids("context.demo")[0]["id"], "context.demo")
        self.assertEqual(search_ids("issue-0")[0]["id"], "page.issue-0-thoughts")
        self.assertEqual(len(search_ids("interface", limit=3)), 3)
        self.assertEqual(search_ids("   "), [])
        self.assertEqual(search_ids("zzzz-nothing"), [])

    def test_page_dirs_and_watch_roots(self) -> None:
        scan = scan_index()
        self.assertEqual([self.rel(p) for p in scan.page_dirs], ["personal/now", "personal/pages", "projects/demo/pages"])
        roots = {self.rel(p) for p in watch_roots()}
        for rel in (".", "personal", "personal/now", "personal/pages", "personal/documents", "projects",
                    "projects/demo", "projects/demo/pages", "projects/demo/sessions/2026-12-22-001",
                    "projects/demo/workflows/expand-page", "types", "types/page", "types/page/interfaces/writer"):
            self.assertIn(rel, roots)
        self.assertNotIn("activity", roots)
        self.assertFalse([r for r in roots if r.startswith("activity")])

    def test_every_tracked_fixture_file_sits_in_a_watch_root(self) -> None:
        roots = set(watch_roots())
        tracked = 0
        for path in self.principal_root.rglob("*"):
            if path.is_file() and tracked_file(path) is not None:
                tracked += 1
                self.assertIn(path.parent, roots, path)
        self.assertGreater(tracked, 40)


@old_layout_only
class TrackedFileTest(RootTestCase):
    def tracked(self, rel: str) -> str | None:
        return tracked_file(self.principal_root / rel)

    def test_what_is_recorded(self) -> None:
        expected = {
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
            "personal/documents/insurance.md": "personal/documents/insurance.md",
            "personal/preferences/health/general.md": "personal/preferences/health/general.md",
            "registry.yaml": "registry.yaml",
            "instance.yaml": "principal.test",
            "types/page/type.yaml": "types/page/type.yaml",
            "types/page/README.md": "types/page/README.md",
            "types/page/interfaces/writer/instance.yaml": "interface.writer",
        }
        for rel, address in expected.items():
            with self.subTest(file=rel):
                self.assertEqual(self.tracked(rel), address)

    def test_what_is_ignored(self) -> None:
        for rel in ("activity/2026-12-22.jsonl", "activity/current.yaml", "personal/pages/files/2026-12/9f2c1a.png",
                    "personal/pages/README.md", "personal/pages/.issue-0-thoughts.md.tmp", "personal/.DS_Store",
                    "projects/demo/sessions/2026-12-22-001/scratch.txt", "projects/demo/notes.txt"):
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

    def test_an_undeclared_instance_file_is_ignored(self) -> None:
        stray = self.principal_root / "projects" / "demo" / "notes" / "inner"
        stray.mkdir(parents=True)
        (stray / "instance.yaml").write_text("id: stray.one\ntype: base\n", encoding="utf-8")
        self.assertIsNone(tracked_file(stray / "instance.yaml"))
        self.assertFalse(declared_folder(stray))

    def test_relative_paths_and_deleted_files(self) -> None:
        self.assertEqual(tracked_file(Path("projects/demo/context.md")), "context.demo")
        page = self.principal_root / "projects/demo/pages/demo-notes.md"
        page.unlink()
        self.assertEqual(tracked_file(page), "projects/demo/pages/demo-notes.md")

    def test_path_for(self) -> None:
        self.assertEqual(path_for("page.demo-notes"), self.principal_root / "projects/demo/pages/demo-notes.md")
        self.assertEqual(path_for("users/test/projects/demo/context.md"), self.principal_root / "projects/demo/context.md")
        self.assertEqual(path_for("projects/demo/context.md"), self.principal_root / "projects/demo/context.md")
        self.assertIsNone(path_for("projects/demo/nothing.md"))
        self.assertIsNone(path_for(""))


if __name__ == "__main__":
    unittest.main()
