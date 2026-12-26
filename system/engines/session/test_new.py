"""new-session on the fixture of the selected layout (JAH_TEST_LAYOUT): places, ids, membership, items.yaml."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import yaml

import layout
from fixtures import RootTestCase

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def run(*args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env={**os.environ, **env}, timeout=120)


class NewSessionTest(RootTestCase):
    def v1(self) -> bool:
        return layout.version() == "v1"

    def created(self, result: subprocess.CompletedProcess) -> tuple[Path, dict]:
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = self.root / result.stdout.strip()
        data = yaml.safe_load((folder / "instance.yaml").read_text(encoding="utf-8"))
        return folder, data

    def test_demo(self) -> None:
        folder, data = self.created(run("new-session", "demo", "Try the switch"))
        if self.v1():
            self.assertEqual(folder, self.principal_root / "items/sessions/demo.2026-12-22-002")
            self.assertEqual(data["id"], "session.demo.2026-12-22-002")
            self.assertEqual(data["in"], ["project.demo"])
            self.assertNotIn("main_instance", data)
            self.assertEqual(data["created_at"], "2026-12-22T18:00:00-03:00")
        else:
            self.assertEqual(folder, self.principal_root / "projects/demo/sessions/2026-12-22-002")
            self.assertEqual(data["id"], "session.2026-12-22-002")
            self.assertEqual(data["main_instance"], "users/test/projects/demo")
            self.assertNotIn("in", data)
            self.assertEqual(data["created_at"], "2026-12-22T21:00:00+00:00")
        self.assertEqual(data["type"], "session")
        self.assertEqual(data["status"], "created")
        self.assertEqual(data["goal"], "Try the switch")
        self.assertEqual(data["name"], "Session 2026-12-22-002")
        for name in ("input.md", "compiled_context.md", "output.md", "evaluation.md", "trace.md", "patch.md"):
            self.assertTrue((folder / name).is_file(), name)
        self.assertEqual(layout.session_context(folder).context_id, "project.demo")

    def test_club(self) -> None:
        folder, data = self.created(run("new-session", "club", "Plan the meeting"))
        if self.v1():
            self.assertEqual(folder, self.principal_root / "items/sessions/club.2026-12-22-001")
            self.assertEqual(data["in"], ["project.club"])
        else:
            self.assertEqual(folder, self.principal_root / "projects/demo/program/projects/club/sessions/2026-12-22-001")
            self.assertEqual(data["main_instance"], "users/test/projects/demo/program/projects/club")
        self.assertEqual(layout.session_context(folder).context_id, "project.club")

    def test_context_named_by_id_name_or_path(self) -> None:
        refs = ("project.demo", "demo", "users/test/projects/demo", "projects/demo", str(self.principal_root / "projects/demo"))
        names = []
        for ref in refs:
            with self.subTest(context=ref):
                folder, _ = self.created(run("new-session", ref, f"Goal for {ref}"))
                self.assertEqual(layout.session_context(folder).context_id, "project.demo")
                names.append(folder.name)
        prefix = "demo." if self.v1() else ""
        self.assertEqual(names, [f"{prefix}2026-12-22-{n:03d}" for n in range(2, 7)])

    def test_numbering_is_per_slug_and_date(self) -> None:
        self.created(run("new-session", "demo", "first"))
        folder, _ = self.created(run("new-session", "club", "club first"))
        self.assertTrue(folder.name.endswith("2026-12-22-001"))
        folder, data = self.created(run("new-session", "demo", "next day", JAH_NOW="2026-12-24T09:00:00-03:00"))
        self.assertEqual(folder.name, "demo.2026-12-24-001" if self.v1() else "2026-12-24-001")
        self.assertEqual(data["name"], "Session 2026-12-24-001")

    def test_date_comes_from_jah_now(self) -> None:
        # 22:30 at -03:00 is already the 23rd in UTC: v1 uses the date of env.now(), v0 its UTC date (as before).
        folder, _ = self.created(run("new-session", "demo", "late", JAH_NOW="2026-12-22T22:30:00-03:00"))
        self.assertEqual(folder.name, "demo.2026-12-22-002" if self.v1() else "2026-12-23-001")

    def test_items_yaml_lists_the_new_session(self) -> None:
        folder, data = self.created(run("new-session", "demo", "Listed"))
        items_file = layout.items_file("project.demo")
        if not self.v1():
            self.assertIsNone(items_file)
            self.assertFalse((self.principal_root / "projects/demo/items.yaml").exists())
            return
        stored = yaml.safe_load(items_file.read_text(encoding="utf-8"))
        self.assertIn({"id": data["id"], "path": folder.relative_to(self.principal_root).as_posix(),
                       "title": data["name"]}, stored["sessions"])
        self.assertEqual(layout.stale_items(), [])

    def test_personal(self) -> None:
        result = run("new-session", "personal.main", "A personal session")
        if self.v1():
            folder, data = self.created(result)
            self.assertEqual(folder, self.principal_root / "items/sessions/personal.2026-12-22-001")
            self.assertEqual(data["in"], ["personal.main"])
            stored = yaml.safe_load((self.principal_root / "personal/items.yaml").read_text(encoding="utf-8"))
            self.assertIn(data["id"], [e["id"] for e in stored["sessions"]])
        else:
            self.assertEqual(result.returncode, 1)
            self.assertIn("needs a project", result.stderr)

    def test_unknown_context(self) -> None:
        result = run("new-session", "nowhere", "Goal")
        self.assertEqual(result.returncode, 1)
        self.assertIn("context not found: nowhere", result.stderr)

    def test_goal_and_workflow_id_are_quoted(self) -> None:
        goal = 'Say "hi": back\\slash # not a comment\nsecond line'
        folder, data = self.created(run("new-session", "demo", goal, "--workflow-id", "workflow.demo.expand_page"))
        self.assertEqual(data["goal"], goal)
        self.assertEqual(data["workflow_id"], "workflow.demo.expand_page")

    def test_archived_project(self) -> None:
        result = run("archive-project", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        archive = self.principal_root / "projects/archive"
        refused = run("new-session", "users/test/projects/archive", "Goal")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("project archive container", refused.stderr)
        refused = run("new-session", "demo", "Goal")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("project is archived", refused.stderr)
        folder, _ = self.created(run("new-session", "demo", "Follow-up", "--force"))
        self.assertEqual(layout.session_context(folder).context_path, archive / "demo")

    def test_structure_stays_valid(self) -> None:
        self.created(run("new-session", "demo", "One"))
        self.created(run("new-session", "club", "Two"))
        result = run("validate-structure")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Structural validation passed.", result.stdout)


class CreateSessionTest(RootTestCase):
    """The importable create_session (the daemon's way in), the new optional flags, set_session_field."""

    def v1(self) -> bool:
        return layout.version() == "v1"

    def test_create_session_matches_the_cli(self) -> None:
        from session.new import create_session

        folder = create_session("demo", "Same as the CLI")
        cli_folder = self.root / run("new-session", "demo", "Same as the CLI").stdout.strip()
        mine = (folder / "instance.yaml").read_text(encoding="utf-8")
        theirs = (cli_folder / "instance.yaml").read_text(encoding="utf-8")
        number = lambda f: f.name.rsplit(".", 1)[-1] if self.v1() else f.name  # noqa: E731
        self.assertEqual(mine.replace(number(folder), "X"), theirs.replace(number(cli_folder), "X"))
        self.assertTrue(folder.is_absolute())
        for name in ("input.md", "compiled_context.md", "output.md", "evaluation.md", "trace.md", "patch.md"):
            self.assertEqual((folder / name).read_text(encoding="utf-8"),
                             (cli_folder / name).read_text(encoding="utf-8"), name)

    def test_optional_fields(self) -> None:
        from session.new import create_session

        folder = create_session("project.demo", "Expand", task_id="task.demo.walk_demo",
                                target="page.demo-notes#^d1a2", host_thread="thr_1",
                                workflow_id="workflow.demo.expand_page", input_text="Expand.\nThen list steps.")
        data = yaml.safe_load((folder / "instance.yaml").read_text(encoding="utf-8"))
        self.assertEqual((data["task_id"], data["target"], data["host_thread"], data["workflow_id"]),
                         ("task.demo.walk_demo", "page.demo-notes#^d1a2", "thr_1", "workflow.demo.expand_page"))
        self.assertEqual(data["goal"], "Expand")
        self.assertEqual((folder / "input.md").read_text(encoding="utf-8"),
                         "# Session Input\n\nExpand.\nThen list steps.\n")
        self.assertEqual(layout.session_context(folder).context_id, "project.demo")
        result = run("validate-structure")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_refusals_raise_with_the_cli_message(self) -> None:
        from session import new

        with self.assertRaises(new.ContextNotFound) as caught:
            new.create_session("nowhere", "Goal")
        self.assertEqual(str(caught.exception), "context not found: nowhere")
        with self.assertRaises(new.SessionError):
            new.create_session("demo", "Goal", target="#bad")
        with self.assertRaises(new.SessionError):
            new.create_session("demo", "Goal", host_thread="two\nlines")
        if not self.v1():
            with self.assertRaises(new.NoSessionPlace):
                new.create_session("personal.main", "Goal")
        self.assertEqual(run("archive-project", "demo").returncode, 0)
        with self.assertRaises(new.ArchivedProject):
            new.create_session("demo", "Goal")
        self.assertTrue(new.create_session("demo", "Goal", force=True).is_dir())

    def test_cli_flags(self) -> None:
        folder, data = self.created(run("new-session", "demo", "Flags", "--target", "page.demo-notes#^d1a2",
                                        "--host-thread", "thr_cli", "--task-id", "task.demo.walk_demo"))
        self.assertEqual((data["target"], data["host_thread"], data["task_id"]),
                         ("page.demo-notes#^d1a2", "thr_cli", "task.demo.walk_demo"))
        refused = run("new-session", "demo", "Bad", "--target", "#bad")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("Error: target is not an address", refused.stderr)

    def test_no_flags_writes_no_new_fields(self) -> None:
        _, data = self.created(run("new-session", "demo", "Plain"))
        for key in ("target", "host_thread", "task_id", "workflow_id"):
            self.assertNotIn(key, data)

    def test_set_session_field(self) -> None:
        from session.new import create_session, set_session_field

        folder = create_session("demo", "Thread later")
        before = (folder / "instance.yaml").read_text(encoding="utf-8")
        set_session_field(folder, "host_thread", "thr_x")
        after = (folder / "instance.yaml").read_text(encoding="utf-8")
        lines_before, lines_after = before.splitlines(), after.splitlines()
        self.assertEqual(len(lines_after), len(lines_before) + 1)
        index = lines_after.index('host_thread: "thr_x"')
        self.assertTrue(lines_after[index + 1].startswith("created_at:"))
        set_session_field(folder, "host_thread", "thr_y")
        data = yaml.safe_load((folder / "instance.yaml").read_text(encoding="utf-8"))
        self.assertEqual(data["host_thread"], "thr_y")
        self.assertEqual((folder / "instance.yaml").read_text(encoding="utf-8").count("host_thread:"), 1)
        self.assertEqual(data["fields"]["trace"]["storage"], "trace.md")
        with self.assertRaises(ValueError):
            set_session_field(folder, "bad key", "x")

    def created(self, result: subprocess.CompletedProcess) -> tuple[Path, dict]:
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = self.root / result.stdout.strip()
        return folder, yaml.safe_load((folder / "instance.yaml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    import unittest

    unittest.main()
