"""validate-structure on both fixtures: today's checks on both, the placement rule on the new layout
(switch-plan §1.1, S5's brief, §3 step 1)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from fixtures import RootTestCase

from env import active_principal, load_registry
from structure.validate import is_container_type

CLI = Path(__file__).resolve().parents[1] / "cli.py"
PASSED = "Structural validation passed."


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


class StructureTestCase(RootTestCase):
    def p(self, rel: str) -> Path:
        return self.principal_root / rel

    def edit_yaml(self, rel: str, change) -> None:
        path = self.p(rel)
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")

    def write_yaml(self, rel: str, data: dict) -> None:
        path = self.p(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")

    def issues(self) -> list[str]:
        result = run("validate-structure")
        lines = [line for line in result.stdout.splitlines() if line.startswith("WARN:")]
        self.assertEqual(result.returncode, 1 if lines else 0, result.stdout + result.stderr)
        return lines

    def assertIssue(self, fragment: str, issues: list[str] | None = None) -> None:
        found = issues if issues is not None else self.issues()
        self.assertTrue(any(fragment in line for line in found), f"{fragment!r} not in:\n" + "\n".join(found))

    def register_context_type(self, name: str) -> None:
        """A custom type with `role: context` in the copy's registry (path from the registry's folder)."""
        registry = Path(self.registry_file)
        data = yaml.safe_load(registry.read_text(encoding="utf-8"))
        data["types"][name] = {"id": f"type.{name}", "path": f"{self.types_rel}/{name}", "extends": "base"}
        registry.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        tdir = registry.parent / self.types_rel / name
        tdir.mkdir(parents=True)
        (tdir / "type.yaml").write_text(f"id: type.{name}\nextends: type.base\nrole: context\nfields: {{}}\n",
                                        encoding="utf-8")


class StructureOldLayoutTest(StructureTestCase):
    layout = "v0"

    @property
    def registry_file(self) -> Path:
        return self.p("registry.yaml")

    types_rel = "types"

    def test_fixture_is_clean(self) -> None:
        result = run("validate-structure")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(PASSED, result.stdout)

    def test_todays_checks_still_run(self) -> None:
        (self.p("projects/demo/stray.md")).write_text("x\n", encoding="utf-8")
        self.edit_yaml("projects/demo/instance.yaml", lambda d: d["fields"].pop("context"))
        issues = self.issues()
        self.assertIssue("projects/demo/instance.yaml orphan at root: 'stray.md' not declared in fields", issues)
        self.assertIssue("projects/demo/instance.yaml missing required baseline field 'context'", issues)

    def test_placement_rule_is_not_checked(self) -> None:
        # The old layout keeps item collections in contexts and sessions without `in`.
        self.assertEqual(self.issues(), [])

    def test_role_context_is_a_container(self) -> None:
        self.register_context_type("venue")
        self.assertTrue(is_container_type("venue", active_principal(), load_registry()))
        self.write_yaml("projects/demo/program/hall/instance.yaml",
                        {"id": "venue.hall", "type": "venue", "name": "Hall", "fields": {}})
        (self.p("projects/demo/program/hall/notes.md")).write_text("x\n", encoding="utf-8")
        self.assertIssue("projects/demo/program/hall/instance.yaml orphan at root: 'notes.md' not declared in fields")


class StructureNewLayoutTest(StructureTestCase):
    layout = "v1"
    types_rel = "types"

    @property
    def registry_file(self) -> Path:
        return self.p("setup/registry.yaml")

    def test_fixture_is_clean(self) -> None:
        result = run("validate-structure")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(PASSED, result.stdout)

    def test_role_context_is_a_container(self) -> None:
        registry = load_registry()
        self.assertTrue(is_container_type("project", active_principal(), registry))
        self.register_context_type("venue")
        self.assertTrue(is_container_type("venue", active_principal(), load_registry()))

    # -- every items.yaml is current (§3 step 1)
    def test_hand_edited_in_reports_items_yaml_until_rebuild_links(self) -> None:
        task = self.p("items/tasks/walk-demo/instance.yaml")
        task.write_text(task.read_text(encoding="utf-8").replace("in: [project.demo]", "in: [personal.main]"),
                        encoding="utf-8")
        issues = self.issues()
        self.assertIssue("projects/demo/items.yaml is out of date (run rebuild-links)", issues)
        self.assertIssue("personal/items.yaml is out of date (run rebuild-links)", issues)
        self.assertFalse(any("club/items.yaml" in line for line in issues))
        result = run("rebuild-links")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.issues(), [])

    def test_missing_items_yaml_is_reported_once(self) -> None:
        self.p("projects/demo/items.yaml").unlink()
        self.assertEqual(self.issues(), ["WARN: projects/demo/items.yaml is out of date (run rebuild-links)"])

    # -- a context declares no instance of an item type
    def test_context_declaring_a_collection_of_an_item_type(self) -> None:
        self.edit_yaml("projects/demo/instance.yaml", lambda d: d["fields"].update(
            {"sessions": {"id": "directory.sessions.demo", "type": "directory", "content_type": "session",
                          "storage": "sessions/"}}))
        self.write_yaml("projects/demo/sessions/instance.yaml", {
            "id": "directory.sessions.demo", "type": "directory", "name": "Sessions", "content_type": "session"})
        self.assertIssue("projects/demo/instance.yaml context project.demo declares 'sessions', "
                         "a collection of item type 'session' (items live in their home: items/sessions/)")

    def test_context_declaring_a_list_of_an_item_type(self) -> None:
        self.edit_yaml("projects/demo/program/projects/club/instance.yaml", lambda d: d["fields"].update(
            {"workflows": [{"id": "workflow.club.minutes", "type": "workflow", "storage": "workflows/minutes/"}]}))
        self.write_yaml("projects/demo/program/projects/club/workflows/minutes/instance.yaml",
                        {"id": "workflow.club.minutes", "type": "workflow", "name": "Minutes"})
        issues = self.issues()
        self.assertIssue("context project.club declares 'workflows', a list of item type 'workflow' "
                         "(items live in their home: setup/workflows/)", issues)

    def test_context_declaring_a_single_item(self) -> None:
        self.edit_yaml("projects/demo/instance.yaml", lambda d: d["fields"].update(
            {"notes": {"id": "page.demo-own-notes", "type": "page", "storage": "notes.md"}}))
        self.p("projects/demo/notes.md").write_text("---\nid: page.demo-own-notes\ntype: page\n---\n", encoding="utf-8")
        self.assertIssue("context project.demo declares 'notes', an instance of item type 'page'")

    def test_designed_parts_may_declare_item_collections(self) -> None:
        # program/ (a designed part, not a context) declares readings/ (sources): allowed and clean.
        self.assertEqual(self.issues(), [])

    # -- each item type has at most one home
    def test_two_homes_for_one_type(self) -> None:
        self.edit_yaml("items/instance.yaml", lambda d: d["fields"].update(
            {"notes": {"id": "directory.notes.items", "type": "directory", "content_type": "page",
                       "storage": "notes/"}}))
        self.write_yaml("items/notes/instance.yaml", {
            "id": "directory.notes.items", "type": "directory", "name": "Notes", "content_type": "page"})
        self.assertIssue("item type 'page' has 2 homes: items/pages/, items/notes/")

    # -- everything not declared by an owner sits in its type's home
    def test_item_outside_its_home(self) -> None:
        shutil.copytree(self.p("items/tasks/walk-demo"), self.p("setup/rules/walk-demo"))
        self.assertIssue("setup/rules/walk-demo (task) sits in setup.test, not in its type's home items/tasks/")

    def test_undeclared_item(self) -> None:
        shutil.copytree(self.p("items/issues/notes-lose-block-ids"), self.p("projects/demo/program/stray-issue"))
        self.edit_yaml("projects/demo/program/stray-issue/instance.yaml", lambda d: d.update(id="issue.demo.stray"))
        self.assertIssue("projects/demo/program/stray-issue (issue) is not declared by an owner and is not in "
                         "its type's home items/issues/")

    def test_undeclared_page_file(self) -> None:
        self.p("projects/demo/program/loose.md").write_text("---\nid: page.loose\ntype: page\n---\n", encoding="utf-8")
        self.assertIssue("projects/demo/program/loose.md (page) is not declared by an owner")

    def test_items_declared_by_a_designed_part_stay_inside_it(self) -> None:
        self.edit_yaml("projects/demo/program/instance.yaml", lambda d: d["fields"].update(
            {"notes": {"id": "directory.notes.program", "type": "directory", "content_type": "page",
                       "storage": "notes/"}}))
        self.write_yaml("projects/demo/program/notes/instance.yaml", {
            "id": "directory.notes.program", "type": "directory", "name": "Notes", "content_type": "page"})
        self.p("projects/demo/program/notes/week-1.md").write_text(
            "---\nid: page.program-week-1\ntype: page\ntitle: Week 1\ncreated: 2026-12-22T10:00-03:00\n---\n",
            encoding="utf-8")
        self.assertEqual(self.issues(), [])

    def test_a_sessions_history_and_a_type_packages_parts_are_not_checked(self) -> None:
        # A rule copy kept in a session's folder is history; a template in a type package is the package's.
        rule = self.p("setup/rules/general/plain-words.yaml")
        before = self.p("items/sessions/demo.2026-12-22-001/rules-before")
        before.mkdir()
        shutil.copy(rule, before / rule.name)
        shutil.copy(rule, self.p("setup/types/page/interfaces/writer") / "rule.template.yaml")
        self.assertEqual(self.issues(), [])
        # The same copy anywhere else is still reported.
        shutil.copy(rule, self.p("projects/demo/program") / rule.name)
        self.assertIssue(f"projects/demo/program/{rule.name} (rule) is not declared by an owner")

    # -- a session has exactly one context; every `in` names a declared context
    def test_session_without_in(self) -> None:
        self.edit_yaml("items/sessions/club.2026-12-20-001/instance.yaml", lambda d: d.pop("in"))
        issues = self.issues()
        self.assertIssue("items/sessions/club.2026-12-20-001 session names no context in `in` (exactly one)", issues)

    def test_session_with_two_contexts(self) -> None:
        self.edit_yaml("items/sessions/demo.2026-12-22-001/instance.yaml",
                       lambda d: d.update({"in": ["project.demo", "project.club"]}))
        self.assertIssue("items/sessions/demo.2026-12-22-001 session names 2 contexts in `in` (exactly one)")

    def test_in_naming_an_unknown_context(self) -> None:
        self.edit_yaml("items/tasks/collect-feedback/instance.yaml", lambda d: d.update({"in": ["project.nowhere"]}))
        self.assertIssue("items/tasks/collect-feedback `in` names 'project.nowhere', which is not a declared context")

    def test_page_map_in_naming_an_unknown_context(self) -> None:
        page = self.p("items/pages/demo-notes.md")
        text = page.read_text(encoding="utf-8")
        self.assertIn("project.demo: all", text)
        page.write_text(text.replace("project.demo: all", "project.gone: all"), encoding="utf-8")
        self.assertIssue("items/pages/demo-notes.md `in` names 'project.gone', which is not a declared context")

    # -- context folder names are unique
    def test_duplicate_context_folder_names(self) -> None:
        self.write_yaml("projects/demo/program/projects/demo/instance.yaml", {
            "id": "project.demo_two", "type": "project", "name": "Demo two",
            "fields": {"context": {"id": "context.demo_two", "type": "context", "storage": "context.md"}}})
        self.p("projects/demo/program/projects/demo/context.md").write_text("# Demo two\n", encoding="utf-8")
        self.assertIssue("context folder name 'demo' is not unique: project.demo (projects/demo), "
                         "project.demo_two (projects/demo/program/projects/demo)")


class PageFoldersTest(StructureTestCase):
    """Directories whose content_type is page, on the selected layout (dev-plan §4, J13)."""

    def setUp(self) -> None:
        super().setUp()
        import layout

        (entry,) = [e for e in layout.linked_items("project.demo", "page")["page"] if e["id"] == "page.demo-notes"]
        self.folder = self.p(entry["path"]).parent
        self.where = self.folder.relative_to(self.principal_root).as_posix()

    def page(self, name: str, text: str) -> None:
        (self.folder / name).write_text(text, encoding="utf-8")

    def test_fixture_page_folders_are_clean(self) -> None:
        self.assertEqual(self.issues(), [])

    def test_only_pages_files_instance_and_readme_at_the_root(self) -> None:
        (self.folder / "files" / "2026-12").mkdir(parents=True, exist_ok=True)
        (self.folder / "files" / "2026-12" / "ok.png").write_bytes(b"png")
        (self.folder / "README.md").write_text("# Pages\n\nNo frontmatter needed here.\n", encoding="utf-8")
        (self.folder / ".DS_Store").write_bytes(b"x")
        self.assertEqual(self.issues(), [])
        (self.folder / "stray.png").write_bytes(b"png")
        (self.folder / "notes.txt").write_text("x\n", encoding="utf-8")
        (self.folder / "drafts").mkdir()
        issues = self.issues()
        self.assertIssue(f"{self.where}/ page folder holds image 'stray.png' outside files/", issues)
        self.assertIssue(f"{self.where}/ page folder holds 'notes.txt' (only *.md pages, files/, "
                         "instance.yaml and README.md belong at its root)", issues)
        self.assertIssue(f"{self.where}/ page folder holds 'drafts/'", issues)
        self.assertEqual(len([i for i in issues if "page folder holds" in i]), 3)

    def test_page_frontmatter(self) -> None:
        self.page("bare.md", "Just words.\n")
        self.page("broken.md", "---\nid: [page.broken\n---\n")
        self.page("thin.md", "---\nid: page.thin\ntype: page\n---\n")
        self.page("odd.md", "---\nid: odd.thing\ntype: document\ntitle: Odd\ncreated: yesterday\n---\n")
        issues = self.issues()
        self.assertIssue(f"{self.where}/bare.md page has no frontmatter (it needs id, type, title, created)", issues)
        self.assertIssue(f"{self.where}/broken.md page has frontmatter that is not valid YAML", issues)
        self.assertIssue(f"{self.where}/thin.md page frontmatter misses 'title', 'created'", issues)
        self.assertIssue(f"{self.where}/odd.md page frontmatter type is 'document', not page", issues)
        self.assertIssue(f"{self.where}/odd.md page frontmatter created 'yesterday' is not an ISO 8601 time", issues)
        self.assertIssue(f"{self.where}/odd.md page id 'odd.thing' does not start with 'page.'", issues)

    def test_page_ids_are_unique(self) -> None:
        text = (self.folder / "demo-notes.md").read_text(encoding="utf-8")
        self.page("zz-copy.md", text)
        self.assertIssue(f"{self.where}/zz-copy.md page id 'page.demo-notes' is already used by "
                         f"{self.where}/demo-notes.md")

    def test_page_ids_are_unique_across_page_folders(self) -> None:
        import layout

        others = [f for f in layout.collections("page") if f != self.folder and f.name != "readings"]
        page_folders = [f for f in others if (f / "instance.yaml").is_file()
                        and "content_type: page" in (f / "instance.yaml").read_text(encoding="utf-8")]
        if not page_folders:  # v1 has one page folder, the home: a designed part declares another
            self.edit_yaml("projects/demo/program/instance.yaml", lambda d: d["fields"].update(
                {"notes": {"id": "directory.notes.program", "type": "directory", "content_type": "page",
                           "storage": "notes/"}}))
            self.write_yaml("projects/demo/program/notes/instance.yaml", {
                "id": "directory.notes.program", "type": "directory", "name": "Notes", "content_type": "page"})
            page_folders = [self.p("projects/demo/program/notes")]
        other = page_folders[0]
        (other / "again.md").write_text((self.folder / "demo-notes.md").read_text(encoding="utf-8"), encoding="utf-8")
        issues = [i for i in self.issues() if "already used" in i]
        self.assertEqual(len(issues), 1, issues)
        self.assertIn("page id 'page.demo-notes' is already used by", issues[0])
