"""layout.py on both fixtures (every switch-plan §1.4 name), env's layout changes, and the test mechanism.

Every class here picks its layout explicitly, so the whole file runs under
either `JAH_TEST_LAYOUT`.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path
from unittest import mock

import yaml

import env
import layout
from fixtures import (
    FIXTURE_ROOTS,
    PRINCIPAL,
    RootTestCase,
    fixture_root,
    make_root,
    old_layout_only,
    remove_root,
    selected_layout,
    use_root,
)

CLI = Path(__file__).resolve().parent / "cli.py"
CLUB = "projects/demo/program/projects/club"


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    return yaml.safe_load(text.split("---\n")[1])


def edit_yaml(path: Path, change) -> None:
    data = load(path)
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


class _Layout(RootTestCase):
    """Helpers shared by the two layouts' tests."""

    def p(self, rel: str) -> Path:
        return self.principal_root / rel

    def rel(self, path: Path | None) -> str | None:
        if path is None:
            return None
        return path.relative_to(self.principal_root).as_posix() or "."

    def rels(self, paths) -> list[str]:
        return [self.rel(p) for p in paths]

    def ids(self, linked: dict) -> dict[str, list[str]]:
        return {key: [e["id"] for e in entries] for key, entries in linked.items()}


# ---------------------------------------------------------------- the old layout


class OldLayoutTest(_Layout):
    layout = "v0"
    session = "projects/demo/sessions/2026-12-22-001"
    club_session = f"{CLUB}/sessions/2026-12-20-001"

    def test_version_and_principal(self) -> None:
        self.assertEqual(layout.version(), "v0")
        self.assertEqual(layout.principal_doc()["id"], "principal.test")
        self.assertIsNone(layout.items_root())
        self.assertIsNone(layout.setup_root())

    def test_field_path(self) -> None:
        self.assertEqual(self.rel(layout.field_path(self.principal_root, "personal")), "personal")
        self.assertEqual(self.rel(layout.field_path(self.p("projects/demo"), "context")), "projects/demo/context.md")
        self.assertEqual(self.rel(layout.field_path(self.p("projects/demo/instance.yaml"), "sessions")),
                         "projects/demo/sessions")
        # a list-form field: the folder that holds its items
        self.assertEqual(self.rel(layout.field_path(self.p("projects/demo"), "workflows")), "projects/demo/workflows")
        self.assertEqual(self.rel(layout.field_path(self.p("personal"), "preferences")), "personal/preferences")
        self.assertIsNone(layout.field_path(self.p("projects/demo"), "nothing"))

    def test_stores(self) -> None:
        expected = {"registry": "registry.yaml", "types": "types", "activity": "activity",
                    "knowledge": "knowledge-base", "connectors": "connectors", "moved": None, "migrations": None}
        for name, rel in expected.items():
            with self.subTest(store=name):
                self.assertEqual(self.rel(layout.store_named(name)), rel)
        with self.assertRaises(ValueError):
            layout.store_named("pages")
        self.assertEqual(self.rel(layout.registry_file()), "registry.yaml")
        self.assertEqual(self.rel(layout.types_root()), "types")

    def test_an_undeclared_store_is_none_and_the_registry_falls_back(self) -> None:
        edit_yaml(self.p("instance.yaml"), lambda d: [d["fields"].pop(k) for k in ("registry", "connectors")])
        self.assertIsNone(layout.store_named("connectors"))
        self.assertEqual(self.rel(layout.registry_file()), "registry.yaml")

    def test_no_homes(self) -> None:
        for key in ("session", "task", "page", "rule", "workflow", "type_package"):
            self.assertIsNone(layout.store_for(key))

    def test_collections(self) -> None:
        expected = {
            "session": ["projects/demo/sessions", f"{CLUB}/sessions"],
            "rule": ["personal/rules", "projects/demo/rules", f"{CLUB}/rules"],
            "workflow": ["personal/workflows", "projects/demo/workflows", f"{CLUB}/workflows"],
            "source": ["personal/sources", "projects/demo/sources", "projects/demo/program/readings", f"{CLUB}/sources"],
            "page": ["personal/now", "personal/pages", "projects/demo/pages"],
            "interface": ["personal/interfaces", "projects/demo/interfaces"],
            "preference": ["personal/preferences"],
            "task": ["projects/demo/tasks"],
            "issue": ["projects/demo/issues"],
            "type_package": [],
        }
        for key, rels in expected.items():
            with self.subTest(type=key):
                self.assertEqual(self.rels(layout.collections(key)), rels)
        self.assertEqual(self.rels(layout.collections("type.session")), expected["session"])

    def test_contexts(self) -> None:
        self.assertEqual([(cid, self.rel(p)) for cid, p in layout.contexts()],
                         [("personal.main", "personal"), ("project.demo", "projects/demo"), ("project.club", CLUB)])
        self.assertEqual(self.rel(layout.context_path("project.club")), CLUB)
        self.assertIsNone(layout.context_path("project.nowhere"))
        self.assertEqual(layout.context_slug("project.demo"), "demo")
        self.assertEqual(layout.context_slug("project.club"), "club")
        self.assertEqual(layout.context_slug("personal.main"), "personal")
        self.assertEqual(layout.context_slug("project.nowhere"), "nowhere")

    def test_resolve_context(self) -> None:
        for ref in ("demo", "project.demo", "users/test/projects/demo", "projects/demo",
                    str(self.p("projects/demo")), "users/test/projects/demo/"):
            with self.subTest(ref=ref):
                self.assertEqual(layout.resolve_context(ref)[0], "project.demo")
        self.assertEqual(layout.resolve_context("club")[0], "project.club")
        self.assertEqual(layout.resolve_context("personal")[0], "personal.main")
        self.assertEqual(layout.resolve_context("personal.main")[0], "personal.main")
        self.assertIsNone(layout.resolve_context("nowhere"))
        self.assertIsNone(layout.resolve_context(""))

    def test_owner_of(self) -> None:
        cases = {
            self.session: ("project.demo", "projects/demo"),
            f"{self.session}/trace.md": ("session.2026-12-22-001", self.session),
            "personal/profile.md": ("personal.main", "personal"),
            "personal/documents/insurance.md": ("personal.main", "personal"),
            "personal/now/2026-12-22.md": ("personal.main", "personal"),
            "projects/demo/workflows/expand-page": ("project.demo", "projects/demo"),
            "projects/demo/workflows/index.md": ("project.demo", "projects/demo"),
            "projects/demo/program/readings/files/program/first-reading.md": ("part.program.demo", "projects/demo/program"),
            CLUB: ("part.program.demo", "projects/demo/program"),
            "projects/demo": ("principal.test", "."),
            "registry.yaml": ("principal.test", "."),
            "activity/2026-12-20.jsonl": ("principal.test", "."),
        }
        for rel, (oid, orel) in cases.items():
            with self.subTest(path=rel):
                found = layout.owner_of(self.p(rel))
                self.assertEqual((found[0], self.rel(found[1])), (oid, orel))
        self.assertIsNone(layout.owner_of(self.principal_root))
        self.assertIsNone(layout.owner_of(self.p("projects/demo/stray.txt")))
        self.assertIsNone(layout.owner_of(self.root / "jah.yaml"))
        # a relative path is read from the principal root (or the Jah root for users/…)
        self.assertEqual(layout.owner_of(Path("personal/profile.md"))[0], "personal.main")
        self.assertEqual(layout.owner_of(Path("users/test/personal/profile.md"))[0], "personal.main")

    def test_membership(self) -> None:
        session = load(self.p(f"{self.session}/instance.yaml"))
        self.assertEqual(layout.membership(session), ["project.demo"])
        self.assertEqual(layout.membership(load(self.p(f"{self.club_session}/instance.yaml"))), ["project.club"])
        self.assertEqual(layout.membership(load(self.p("projects/demo/tasks/walk-demo/instance.yaml"))),
                         ["project.demo"])
        rule = self.p("projects/demo/rules/writing/outline-first.yaml")
        self.assertEqual(layout.membership(load(rule)), [])  # no field: implied by place only
        self.assertEqual(layout.membership(load(rule), rule), ["project.demo"])
        personal_rule = self.p("personal/rules/general/plain-words.yaml")
        self.assertEqual(layout.membership(load(personal_rule), personal_rule), ["personal.main"])
        club_rule = self.p(f"{CLUB}/rules/meetings/agenda-first.yaml")
        self.assertEqual(layout.membership(load(club_rule), club_rule), ["project.club"])
        self.assertEqual(layout.membership(frontmatter(self.p("projects/demo/pages/demo-notes.md"))), ["project.demo"])
        thoughts = self.p("personal/pages/issue-0-thoughts.md")
        self.assertEqual(layout.membership(frontmatter(thoughts), thoughts), ["project.demo"])  # about wins over place
        now = self.p("personal/now/2026-12-22.md")
        self.assertEqual(layout.membership(frontmatter(now), now), ["personal.main"])
        reading = self.p("projects/demo/program/readings/files/program/first-reading.md")
        self.assertEqual(layout.membership({}, reading), ["project.demo"])  # through the part
        self.assertEqual(layout.membership({"about": {"page.demo-notes": "all"}}), [])  # not a context

    def test_main_instance_in_every_form(self) -> None:
        for value in ("users/test/projects/demo", "projects/demo", str(self.p("projects/demo")),
                      "/Volumes/elsewhere/jah/users/test/projects/demo", "users/test/projects/demo/"):
            with self.subTest(main_instance=value):
                self.assertEqual(layout.membership({"main_instance": value}), ["project.demo"])
        self.assertEqual(layout.membership({"main_instance": "users/test/projects/gone"}), [])
        self.assertEqual(layout.membership({"in": ["project.club"], "main_instance": "projects/demo"}), ["project.club"])

    def test_in_scope(self) -> None:
        personal_rule = self.p("personal/rules/general/plain-words.yaml")
        demo_rule = self.p("projects/demo/rules/writing/outline-first.yaml")
        club_rule = self.p(f"{CLUB}/rules/meetings/agenda-first.yaml")
        p, d, c = load(personal_rule), load(demo_rule), load(club_rule)
        cases = [
            (p, personal_rule, "project.demo", True), (p, personal_rule, "project.club", True),
            (p, personal_rule, "personal.main", True),
            (d, demo_rule, "project.demo", True), (d, demo_rule, "project.club", False),
            (d, demo_rule, "personal.main", False),
            (c, club_rule, "project.club", True), (c, club_rule, "project.demo", False),
            (dict(p, applies_to=["project.demo"]), personal_rule, "project.demo", True),
            (dict(p, applies_to=["project.demo"]), personal_rule, "project.club", False),
            (dict(p, applies_to=["dev plan"]), personal_rule, "project.club", True),
            (dict(d, applies_to=["project.club"]), demo_rule, "project.club", True),
        ]
        for data, path, context, expected in cases:
            with self.subTest(rule=data["id"], context=context, applies_to=data.get("applies_to")):
                self.assertIs(layout.in_scope(data, context, path), expected)
        task = load(self.p("projects/demo/tasks/walk-demo/instance.yaml"))
        self.assertTrue(layout.in_scope(task, "project.demo"))
        self.assertFalse(layout.in_scope(task, "personal.main"))
        now = self.p("personal/now/2026-12-22.md")
        self.assertTrue(layout.in_scope(frontmatter(now), "personal.main", now))
        self.assertFalse(layout.in_scope(frontmatter(now), "project.demo", now))  # a page is not setup
        self.assertTrue(layout.in_scope({"type": "workflow", "scope": "personal"}, "project.club"))
        self.assertTrue(layout.in_scope({"type": "page"}, "personal.main"))

    def test_session_context(self) -> None:
        found = layout.session_context(self.p(self.session))
        self.assertEqual((found.context_id, self.rel(found.context_path)), ("project.demo", "projects/demo"))
        self.assertEqual(found.doc["id"], "session.2026-12-22-001")
        club = layout.session_context(self.p(self.club_session) / "instance.yaml")
        self.assertEqual((club.context_id, self.rel(club.context_path)), ("project.club", CLUB))
        # a main_instance that no longer resolves falls back to place
        edit_yaml(self.p(f"{self.session}/instance.yaml"), lambda d: d.update(main_instance="users/test/projects/gone"))
        self.assertEqual(layout.session_context(self.p(self.session)).context_id, "project.demo")

    def test_is_sensitive(self) -> None:
        sensitive = ["personal/profile.md", "personal/documents/insurance.md", "personal/documents",
                     f"{self.session}/compiled_context.md", f"{self.club_session}/compiled_context.md",
                     "personal/preferences/health", "personal/preferences/health/general.md"]
        plain = [f"{self.session}/trace.md", "projects/demo/pages/demo-notes.md", "projects/demo/context.md",
                 "personal/now/2026-12-22.md", "personal", "registry.yaml"]
        for rel in sensitive:
            with self.subTest(sensitive=rel):
                self.assertTrue(layout.is_sensitive(self.p(rel)))
        for rel in plain:
            with self.subTest(plain=rel):
                self.assertFalse(layout.is_sensitive(self.p(rel)))
        self.assertTrue(layout.is_sensitive(Path("personal/profile.md")))
        page = self.p("projects/demo/pages/secret.md")
        page.write_text("---\nid: page.secret\ntype: page\ntitle: Secret\nsensitivity: high\n---\n\nx\n", encoding="utf-8")
        self.assertTrue(layout.is_sensitive(page))

    def test_level_for(self) -> None:
        session = self.p(self.session)
        self.assertEqual(layout.level_for(self.root / "system" / "engines" / "cli.py"), "L5")
        self.assertEqual(layout.level_for(Path("system/agent/agency.md")), "L5")
        self.assertEqual(layout.level_for(self.p("personal/profile.md")), "L4")
        self.assertEqual(layout.level_for(Path("users/test/personal/profile.md")), "L4")
        self.assertEqual(layout.level_for(self.p("registry.yaml")), "L4")
        self.assertEqual(layout.level_for(session / "trace.md", session), "L2")
        self.assertEqual(layout.level_for(session, session), "L2")
        self.assertEqual(layout.level_for(session / "trace.md"), "L3")
        self.assertEqual(layout.level_for(self.p(f"{self.club_session}/trace.md"), session), "L3")
        self.assertEqual(layout.level_for(self.p("projects/demo/context.md"), session), "L3")

    def test_linked_items(self) -> None:
        self.assertEqual(self.ids(layout.linked_items("project.demo")), {
            "session": ["session.2026-12-22-001"],
            "task": ["task.demo.collect_feedback", "task.demo.walk_demo"],
            "page": ["page.demo-notes", "page.issue-0-thoughts"],
            "issue": ["issue.demo.notes_lose_block_ids"],
            "interface": ["interface.outline"],
            "workflow": ["workflow.demo.expand_page"],
            "rule": ["rule.demo.outline_first"],
        })
        self.assertEqual(self.ids(layout.linked_items("personal.main")), {
            "page": ["page.now-2026-12-22"],
            "workflow": ["workflow.personal.weekly_review"],
            "rule": ["rule.general.plain_words"],
            "preference": ["preference.health"],
        })
        self.assertEqual(self.ids(layout.linked_items("project.club")), {
            "session": ["session.2026-12-20-001"], "rule": ["rule.club.agenda_first"]})
        self.assertEqual(self.ids(layout.linked_items("project.demo", "rule")), {"rule": ["rule.demo.outline_first"]})
        entry = layout.linked_items("project.demo", "task")["task"][1]
        self.assertEqual(entry, {"id": "task.demo.walk_demo", "path": "projects/demo/tasks/walk-demo",
                                 "title": "Walk the demo"})

    def test_items_yaml_is_not_written_on_v0(self) -> None:
        self.assertEqual(layout.refresh_items(), [])
        self.assertEqual(layout.stale_items(), [])
        self.assertIsNone(layout.items_file("project.demo"))
        self.assertFalse(list(self.principal_root.rglob("items.yaml")))

    def test_archived_contexts_come_last(self) -> None:
        projects = self.p("projects")
        edit_yaml(projects / "instance.yaml", lambda d: d.setdefault("fields", {}).update(
            {"archive": {"id": "directory.archive.test", "type": "directory", "content_type": "project",
                         "kind": "project_archive", "storage": "archive/"}}))
        old = projects / "archive" / "old-demo"
        old.mkdir(parents=True)
        (projects / "archive" / "instance.yaml").write_text(
            "id: directory.archive.test\ntype: directory\ncontent_type: project\nkind: project_archive\n",
            encoding="utf-8")
        (old / "instance.yaml").write_text("id: project.old_demo\ntype: project\nname: Old\nstatus: archived\n",
                                           encoding="utf-8")
        self.assertEqual(layout.contexts()[-1], ("project.old_demo", old))
        self.assertEqual(layout.resolve_context("old-demo")[0], "project.old_demo")
        self.assertEqual(layout.resolve_context("project.old_demo")[0], "project.old_demo")
        self.assertEqual(env.project_archive_path(), (projects / "archive").resolve())
        self.assertEqual(env.find_project_path("old-demo"), old.resolve())
        self.assertEqual(env.find_project_path("old_demo"), old.resolve())
        self.assertIsNone(env.find_project_path("old-demo", include_archived=False))
        self.assertTrue(env.is_archived_project(old))


# ---------------------------------------------------------------- the new layout


class NewLayoutTest(_Layout):
    layout = "v1"
    session = "items/sessions/demo.2026-12-22-001"
    club_session = "items/sessions/club.2026-12-20-001"

    def test_version_and_principal(self) -> None:
        self.assertEqual(layout.version(), "v1")
        doc = layout.principal_doc()
        self.assertEqual(doc["id"], "principal.test")
        self.assertIn("system_version", doc)
        self.assertEqual(self.rel(layout.items_root()), "items")
        self.assertEqual(self.rel(layout.setup_root()), "setup")

    def test_field_path(self) -> None:
        self.assertEqual(self.rel(layout.field_path(self.principal_root, "items")), "items")
        self.assertEqual(self.rel(layout.field_path(self.p("items"), "sessions")), "items/sessions")
        self.assertEqual(self.rel(layout.field_path(self.p("projects/demo"), "items")), "projects/demo/items.yaml")
        self.assertIsNone(layout.field_path(self.p("projects/demo"), "workflows"))

    def test_stores(self) -> None:
        expected = {"registry": "setup/registry.yaml", "types": "setup/types", "activity": "items/activity",
                    "knowledge": "items/knowledge", "connectors": "setup/connectors",
                    "moved": "setup/moved.yaml", "migrations": "setup/migrations"}
        for name, rel in expected.items():
            with self.subTest(store=name):
                self.assertEqual(self.rel(layout.store_named(name)), rel)
        self.assertEqual(self.rel(layout.registry_file()), "setup/registry.yaml")
        self.assertEqual(self.rel(layout.types_root()), "setup/types")

    def test_homes(self) -> None:
        expected = {
            "session": "items/sessions", "task": "items/tasks", "page": "items/pages", "source": "items/sources",
            "issue": "items/issues", "knowledge": "items/knowledge", "act": "items/activity",
            "type_package": "setup/types", "interface": "setup/interfaces", "workflow": "setup/workflows",
            "rule": "setup/rules", "preference": "setup/preferences", "type.session": "items/sessions",
            "document": None, "project": None, "context": None,
        }
        for key, rel in expected.items():
            with self.subTest(type=key):
                self.assertEqual(self.rel(layout.store_for(key)), rel)

    def test_a_subtype_lives_in_its_nearest_ancestors_home(self) -> None:
        edit_yaml(self.p("setup/registry.yaml"), lambda d: d["types"].update(
            {"course_session": {"id": "type.course_session", "path": "types/course_session", "extends": "session"}}))
        self.assertEqual(self.rel(layout.store_for("course_session")), "items/sessions")
        self.assertEqual(self.rels(layout.collections("course_session")), ["items/sessions"])

    def test_collections(self) -> None:
        expected = {
            "session": ["items/sessions"],
            "source": ["items/sources", "projects/demo/program/readings"],
            "rule": ["setup/rules"],
            "workflow": ["setup/workflows"],
            "page": ["items/pages"],
            "interface": ["setup/interfaces"],
            "type_package": ["setup/types"],
        }
        for key, rels in expected.items():
            with self.subTest(type=key):
                self.assertEqual(self.rels(layout.collections(key)), rels)

    def test_contexts(self) -> None:
        self.assertEqual([(cid, self.rel(p)) for cid, p in layout.contexts()],
                         [("personal.main", "personal"), ("project.demo", "projects/demo"), ("project.club", CLUB)])
        self.assertEqual(layout.context_slug("project.club"), "club")
        self.assertEqual(layout.resolve_context("club")[0], "project.club")
        self.assertEqual(layout.resolve_context("users/test/projects/demo")[0], "project.demo")

    def test_owner_of(self) -> None:
        cases = {
            self.session: ("items.test", "items"),
            f"{self.session}/trace.md": ("session.demo.2026-12-22-001", self.session),
            "setup/rules/general/plain-words.yaml": ("setup.test", "setup"),
            "setup/registry.yaml": ("setup.test", "setup"),
            "personal/documents/insurance.md": ("personal.main", "personal"),
            "projects/demo/items.yaml": ("project.demo", "projects/demo"),
            "items/pages/files/2026-12/9f2c1a.png": ("items.test", "items"),
        }
        for rel, (oid, orel) in cases.items():
            with self.subTest(path=rel):
                found = layout.owner_of(self.p(rel))
                self.assertEqual((found[0], self.rel(found[1])), (oid, orel))

    def test_membership(self) -> None:
        self.assertEqual(layout.membership(load(self.p(f"{self.session}/instance.yaml"))), ["project.demo"])
        rule = self.p("setup/rules/general/plain-words.yaml")
        self.assertEqual(layout.membership(load(rule), rule), [])
        demo_rule = self.p("setup/rules/writing/outline-first.yaml")
        self.assertEqual(layout.membership(load(demo_rule), demo_rule), ["project.demo"])
        thoughts = self.p("items/pages/issue-0-thoughts.md")
        self.assertEqual(layout.membership(frontmatter(thoughts), thoughts), ["project.demo"])
        self.assertEqual(layout.membership({"in": "project.demo"}), ["project.demo"])
        self.assertEqual(layout.membership({"in": []}, self.p("items/tasks/walk-demo")), [])
        reading = self.p("projects/demo/program/readings/files/program/first-reading.md")
        self.assertEqual(layout.membership({}, reading), ["project.demo"])  # declared by a part of demo

    def test_in_scope(self) -> None:
        personal_rule = self.p("setup/rules/general/plain-words.yaml")
        demo_rule = self.p("setup/rules/writing/outline-first.yaml")
        club_rule = self.p("setup/rules/meetings/agenda-first.yaml")
        p, d, c = load(personal_rule), load(demo_rule), load(club_rule)
        cases = [
            (p, personal_rule, "project.demo", True), (p, personal_rule, "project.club", True),
            (d, demo_rule, "project.demo", True), (d, demo_rule, "project.club", False),
            (c, club_rule, "project.club", True), (c, club_rule, "project.demo", False),
            (dict(p, applies_to=["project.club"]), personal_rule, "project.demo", False),
            (dict(p, **{"in": ["personal.main"]}), personal_rule, "project.club", True),
        ]
        for data, path, context, expected in cases:
            with self.subTest(rule=data["id"], context=context):
                self.assertIs(layout.in_scope(data, context, path), expected)
        now = self.p("items/pages/now-2026-12-22.md")
        self.assertTrue(layout.in_scope(frontmatter(now), "personal.main", now))
        self.assertFalse(layout.in_scope(frontmatter(now), "project.demo", now))

    def test_session_context(self) -> None:
        found = layout.session_context(self.p(self.session))
        self.assertEqual((found.context_id, self.rel(found.context_path)), ("project.demo", "projects/demo"))
        club = layout.session_context(self.p(self.club_session))
        self.assertEqual((club.context_id, self.rel(club.context_path)), ("project.club", CLUB))
        edit_yaml(self.p(f"{self.session}/instance.yaml"), lambda d: d.update({"in": ["project.gone"]}))
        gone = layout.session_context(self.p(self.session))
        self.assertEqual((gone.context_id, gone.context_path), ("project.gone", None))
        edit_yaml(self.p(f"{self.session}/instance.yaml"), lambda d: d.pop("in"))
        self.assertEqual(layout.session_context(self.p(self.session)).context_id, "personal.main")

    def test_is_sensitive_by_declaration(self) -> None:
        sensitive = ["personal/profile.md", "personal/documents/insurance.md", "personal/documents",
                     f"{self.session}/compiled_context.md", f"{self.club_session}/compiled_context.md",
                     "setup/preferences/health/general.md"]
        plain = [f"{self.session}/trace.md", "items/pages/demo-notes.md", "projects/demo/context.md",
                 "projects/demo/items.yaml", "setup/registry.yaml"]
        for rel in sensitive:
            with self.subTest(sensitive=rel):
                self.assertTrue(layout.is_sensitive(self.p(rel)))
        for rel in plain:
            with self.subTest(plain=rel):
                self.assertFalse(layout.is_sensitive(self.p(rel)))
        # a sensitive source group carries its marking in an instance.yaml above its files (Q11)
        group = self.p("items/sources/files/personal")
        group.mkdir(parents=True)
        (group / "instance.yaml").write_text("id: directory.sources_files.personal\ntype: directory\n"
                                             "name: Personal source files\nsensitivity: high\n", encoding="utf-8")
        (group / "w2.pdf").write_bytes(b"%PDF")
        self.assertTrue(layout.is_sensitive(group / "w2.pdf"))

    def test_the_old_place_rule_is_gone_on_v1(self) -> None:
        # only declarations decide: drop the documents marking from the folder and the type, and it is plain
        edit_yaml(self.p("personal/documents/instance.yaml"), lambda d: d.pop("sensitivity"))
        edit_yaml(self.p("setup/types/personal/type.yaml"), lambda d: d["fields"]["documents"].pop("sensitivity"))
        self.assertFalse(layout.is_sensitive(self.p("personal/documents/insurance.md")))

    def test_level_for(self) -> None:
        session = self.p(self.session)
        self.assertEqual(layout.level_for(self.root / "system" / "agent" / "agency.md"), "L5")
        self.assertEqual(layout.level_for(self.p("personal/profile.md")), "L4")
        self.assertEqual(layout.level_for(self.p("setup/registry.yaml")), "L4")
        self.assertEqual(layout.level_for(self.p("registry.yaml")), "L3")
        self.assertEqual(layout.level_for(session / "output.md", session), "L2")
        self.assertEqual(layout.level_for(self.p(f"{self.club_session}/trace.md"), session), "L3")

    def test_linked_items(self) -> None:
        demo = layout.linked_items("project.demo")
        self.assertEqual(self.ids(demo), {
            "session": ["session.demo.2026-12-22-001"],
            "task": ["task.demo.collect_feedback", "task.demo.walk_demo"],
            "page": ["page.demo-notes", "page.issue-0-thoughts"],
            "issue": ["issue.demo.notes_lose_block_ids"],
            "interface": ["interface.outline"],
            "workflow": ["workflow.demo.expand_page"],
            "rule": ["rule.demo.outline_first"],
        })
        self.assertEqual(demo["session"][0], {"id": "session.demo.2026-12-22-001",
                                              "path": "items/sessions/demo.2026-12-22-001",
                                              "title": "Session 2026-12-22-001"})
        self.assertEqual(self.ids(layout.linked_items("personal.main")), {
            "page": ["page.now-2026-12-22"],
            "workflow": ["workflow.personal.weekly_review"],
            "rule": ["rule.general.plain_words"],
            "preference": ["preference.health"],
        })
        self.assertEqual(self.ids(layout.linked_items("project.club")), {
            "session": ["session.club.2026-12-20-001"], "rule": ["rule.club.agenda_first"]})
        self.assertEqual(self.ids(layout.linked_items("project.demo", "session")),
                         {"session": ["session.demo.2026-12-22-001"]})
        self.assertEqual(layout.linked_items("project.nowhere"), {})

    def test_items_yaml_matches_the_in_fields(self) -> None:
        for cid in ("personal.main", "project.demo", "project.club"):
            with self.subTest(context=cid):
                path = layout.items_file(cid)
                self.assertTrue(path.is_file())
                stored = load(path)
                fresh = layout.items_doc(cid)
                self.assertEqual({k: v for k, v in stored.items() if k != "rebuilt"},
                                 {k: v for k, v in fresh.items() if k != "rebuilt"})
                for key, entries in stored.items():
                    if isinstance(entries, list):
                        self.assertEqual(entries, sorted(entries, key=lambda e: e["id"]))
        self.assertEqual(list(load(layout.items_file("project.demo")))[:4], ["context", "rebuilt", "sessions", "tasks"])
        self.assertTrue(layout.items_file("project.demo").read_text(encoding="utf-8").startswith(layout.ITEMS_HEADER))
        self.assertEqual(layout.stale_items(), [])

    def test_refresh_items(self) -> None:
        before = {p: p.read_bytes() for p in self.principal_root.rglob("items.yaml")}
        self.assertEqual(len(before), 3)
        self.assertEqual(layout.refresh_items(), [])
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        # an `in` edited by hand makes demo's and personal's items.yaml stale until they are rebuilt
        edit_yaml(self.p("items/tasks/collect-feedback/instance.yaml"), lambda d: d.pop("in"))
        demo_file, personal_file = layout.items_file("project.demo"), layout.items_file("personal.main")
        self.assertEqual(set(layout.stale_items()), {demo_file, personal_file})
        self.assertEqual(layout.stale_items("project.club"), [])
        self.assertEqual(layout.refresh_items("project.demo"), [demo_file])
        self.assertNotIn("task.demo.collect_feedback", demo_file.read_text(encoding="utf-8"))
        self.assertEqual(layout.stale_items(), [personal_file])
        self.assertEqual(layout.refresh_items(), [personal_file])
        self.assertIn("task.demo.collect_feedback", personal_file.read_text(encoding="utf-8"))
        self.assertEqual(layout.stale_items(), [])
        self.assertEqual(layout.refresh_items("project.nowhere"), [])

    def test_a_title_with_flow_characters_stays_current(self) -> None:
        # A comma or brackets in a title must not break the flow mapping it is written in.
        edit_yaml(self.p("items/tasks/collect-feedback/instance.yaml"),
                  lambda d: d.update({"title": "Collect feedback, then decide [v2] {now}: yes"}))
        demo_file = layout.items_file("project.demo")
        self.assertEqual(layout.refresh_items("project.demo"), [demo_file])
        self.assertEqual(layout.stale_items(), [])
        self.assertEqual(layout.refresh_items(), [])
        listed = {e["id"]: e for e in yaml.safe_load(demo_file.read_text(encoding="utf-8"))["tasks"]}
        self.assertEqual(listed["task.demo.collect_feedback"]["title"], "Collect feedback, then decide [v2] {now}: yes")

    def test_a_new_item_is_listed_after_refresh(self) -> None:
        new = self.p("items/sessions/demo.2026-12-22-002")
        new.mkdir()
        (new / "instance.yaml").write_text("id: session.demo.2026-12-22-002\ntype: session\nname: Session 2\n"
                                           "in: [project.demo]\n", encoding="utf-8")
        self.assertEqual(layout.refresh_items(), [layout.items_file("project.demo")])
        sessions = load(layout.items_file("project.demo"))["sessions"]
        self.assertEqual([e["id"] for e in sessions], ["session.demo.2026-12-22-001", "session.demo.2026-12-22-002"])
        self.assertEqual(load(layout.items_file("project.demo"))["rebuilt"], "2026-12-22T18:00:00-03:00")

    def test_a_context_without_the_derived_field_gets_no_file(self) -> None:
        edit_yaml(self.p(f"{CLUB}/instance.yaml"), lambda d: d["fields"].pop("items"))
        (self.p(f"{CLUB}/items.yaml")).unlink()
        self.assertIsNone(layout.items_file("project.club"))
        self.assertEqual(layout.refresh_items("project.club"), [])
        self.assertFalse(self.p(f"{CLUB}/items.yaml").exists())


class BothLayoutsTest(unittest.TestCase):
    """The same instances on both fixtures: what is linked to each context matches, session ids aside."""

    def linked(self, lay: str) -> dict:
        use_root(self, layout=lay)
        out = {}
        for cid, _ in layout.contexts():
            out[cid] = {key: [e["id"].replace("session.demo.", "session.").replace("session.club.", "session.")
                              for e in entries] for key, entries in layout.linked_items(cid).items()}
        return out

    def test_linked_items_match(self) -> None:
        self.assertEqual(self.linked("v0"), self.linked("v1"))

    def test_the_same_ids_are_declared(self) -> None:
        def ids(lay: str) -> set[str]:
            root = use_root(self, layout=lay) / "users" / PRINCIPAL
            found = set()
            for path in root.rglob("instance.yaml"):
                value = load(path).get("id")
                if value and not str(value).startswith(("directory.", "knowledge_base.")):
                    found.add(str(value).replace("session.demo.", "session.").replace("session.club.", "session."))
            return found

        v0, v1 = ids("v0"), ids("v1")
        self.assertEqual(v1 - v0, {"items.test", "setup.test"})
        self.assertEqual(v0 - v1, set())


# ---------------------------------------------------------------- env


class EnvOnBothLayoutsTest(unittest.TestCase):
    def check(self, lay: str, registry: str, types: str) -> None:
        root = use_root(self, layout=lay)
        proot = root / "users" / PRINCIPAL
        self.assertEqual(env.registry_path(), proot / registry)
        self.assertEqual(env.registry_path(PRINCIPAL), proot / registry)
        self.assertIn("issue", env.load_registry()["types"])
        self.assertEqual(env.type_dir("page"), proot / types / "page")
        self.assertIsNone(env.type_dir("nothing"))
        self.assertEqual([p.parent.name for p in env.type_yaml_paths("context")], ["base", "document", "context"])
        self.assertEqual(env.find_project_path("demo"), (proot / "projects/demo").resolve())
        self.assertEqual(env.find_project_path("project.demo"), (proot / "projects/demo").resolve())
        self.assertEqual(env.find_project_path("users/test/projects/demo"), (proot / "projects/demo").resolve())
        self.assertEqual(env.find_project_path("club"), (proot / CLUB).resolve())
        self.assertEqual(env.find_project_path("project.club"), (proot / CLUB).resolve())
        self.assertIsNone(env.find_project_path("personal"))
        self.assertIsNone(env.find_project_path("users/test/projects"))
        self.assertIsNone(env.find_project_path("nowhere"))
        self.assertEqual(env.project_archive_path(), (proot / "projects" / "archive").resolve())

    def test_v0(self) -> None:
        self.check("v0", "registry.yaml", "types")

    def test_v1(self) -> None:
        self.check("v1", "setup/registry.yaml", "setup/types")
        self.assertIn("items", env.load_registry()["types"])


class MachineDirTest(unittest.TestCase):
    def test_keyed_by_principal_and_root(self) -> None:
        root = use_root(self)
        digest = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:8]
        state = Path(os.environ["JAH_STATE"])
        self.assertEqual(env.machine_dir(), state / f"{PRINCIPAL}-{digest}")
        self.assertEqual(env.machine_dir("other"), state / f"other-{digest}")
        self.assertFalse(env.machine_dir().exists())  # not created here

    def test_home_when_unset(self) -> None:
        root = use_root(self)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JAH_STATE", None)
            path = env.machine_dir()
        self.assertEqual(path.parent, Path.home() / ".jah")
        self.assertTrue(path.name.startswith(f"{PRINCIPAL}-"))
        other = use_root(self)
        self.assertNotEqual(root, other)
        self.assertNotEqual(env.machine_dir().name, path.name)


# ---------------------------------------------------------------- the test mechanism


class FixtureMechanismTest(unittest.TestCase):
    def test_both_fixtures_exist(self) -> None:
        for lay, path in FIXTURE_ROOTS.items():
            self.assertTrue((path / "jah.yaml").is_file(), lay)
            self.assertEqual(fixture_root(lay), path)
        with self.assertRaises(ValueError):
            fixture_root("v2")

    def test_selected_layout(self) -> None:
        with mock.patch.dict(os.environ, {"JAH_TEST_LAYOUT": "v1"}):
            self.assertEqual(selected_layout(), "v1")
            self.assertEqual(fixture_root(), FIXTURE_ROOTS["v1"])
        with mock.patch.dict(os.environ, {"JAH_TEST_LAYOUT": ""}):
            self.assertEqual(selected_layout(), "v1")
        with mock.patch.dict(os.environ, {"JAH_TEST_LAYOUT": "v3"}), self.assertRaises(ValueError):
            selected_layout()

    def test_make_root_sets_and_use_root_restores_state(self) -> None:
        saved = {k: os.environ.get(k) for k in ("JAH_ROOT", "JAH_NOW", "JAH_STATE")}

        class Inner(unittest.TestCase):
            def runTest(inner) -> None:  # noqa: N805
                root = use_root(inner, layout="v1")
                state = Path(os.environ["JAH_STATE"])
                inner.assertTrue(state.is_dir())
                inner.assertNotIn(root, state.parents)
                inner.assertEqual(layout.version(), "v1")
                type(self).seen = (root, state)

        result = unittest.TestResult()
        Inner().run(result)
        self.assertTrue(result.wasSuccessful(), result.failures + result.errors)
        root, state = type(self).seen
        self.assertFalse(root.exists())
        self.assertFalse(state.exists())
        self.assertEqual({k: os.environ.get(k) for k in saved}, saved)

    def test_remove_root_removes_its_state(self) -> None:
        saved = {k: os.environ.get(k) for k in ("JAH_ROOT", "JAH_NOW", "JAH_STATE")}
        try:
            root = make_root(layout="v0")
            state = Path(os.environ["JAH_STATE"])
            self.assertTrue(state.is_dir())
            remove_root(root)
            self.assertFalse(root.exists())
            self.assertFalse(state.exists())
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_old_layout_only(self) -> None:
        class Marked(unittest.TestCase):
            def test_x(self) -> None:
                pass

        with mock.patch.dict(os.environ, {"JAH_TEST_LAYOUT": "v1"}):
            skipped = old_layout_only(type("A", (Marked,), {}))
        with mock.patch.dict(os.environ, {"JAH_TEST_LAYOUT": "v0"}):
            kept = old_layout_only(type("B", (Marked,), {}))
        self.assertTrue(getattr(skipped, "__unittest_skip__", False))
        self.assertFalse(getattr(kept, "__unittest_skip__", False))

    def test_root_test_case_follows_the_layout(self) -> None:
        self.assertIsNone(RootTestCase.layout)
        self.assertEqual(OldLayoutTest.layout, "v0")
        self.assertEqual(NewLayoutTest.layout, "v1")


# ---------------------------------------------------------------- the ground's checks on root-v1


class NewFixtureIsValidTest(RootTestCase):
    layout = "v1"

    def test_validators_report_nothing(self) -> None:
        for command, passed in (("validate-registry", "Registry validation passed."),
                                ("validate-structure", "Structural validation passed.")):
            with self.subTest(command=command):
                result = run_cli(command)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(passed, result.stdout)

    def test_list_types(self) -> None:
        result = run_cli("list-types")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| items | base | setup/types/items |", result.stdout)

    def test_migrate_storage_refuses_a_root_on_the_new_layout(self) -> None:
        self.assertEqual(run_cli("migrate-storage").returncode, 2)
        with tempfile.TemporaryDirectory() as out:
            result = run_cli("migrate-storage", "plan", str(self.root), "--out", str(Path(out) / "plan.json"))
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("already on the new layout", result.stdout + result.stderr)
            self.assertFalse((Path(out) / "plan.json").exists())


class WalkCacheTest(RootTestCase):
    """The declared tree is reused across calls only while nothing it read has changed."""

    layout = "v1"

    def test_the_next_call_sees_a_new_folder_and_an_edited_file(self) -> None:
        self.assertNotIn("project.extra", dict(layout.contexts()))
        extra = self.principal_root / "projects" / "extra"
        extra.mkdir()
        inst = extra / "instance.yaml"
        inst.write_text("id: project.extra\ntype: project\nname: Extra\n", encoding="utf-8")
        self.assertIn("project.extra", dict(layout.contexts()))
        inst.write_text("id: project.extra2\ntype: project\nname: Extra, renamed\n", encoding="utf-8")
        ids = dict(layout.contexts())
        self.assertIn("project.extra2", ids)
        self.assertNotIn("project.extra", ids)

    def test_a_registry_change_is_seen(self) -> None:
        layout.contexts()
        registry = layout.registry_file()
        text = registry.read_text(encoding="utf-8")
        registry.write_text(text + "\n# touched\n", encoding="utf-8")
        hit = layout._walk_cache.get(os.fspath(self.principal_root))
        self.assertTrue(hit is None or not layout._still(hit[1]))


if __name__ == "__main__":
    unittest.main()
