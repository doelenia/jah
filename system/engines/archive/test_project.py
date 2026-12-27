"""archive-project and unarchive-project on the fixture of the selected layout (switch-plan Q7)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import yaml

import layout
from archive.project import rewrite_main_instance_text
from fixtures import RootTestCase

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


class ArchiveTest(RootTestCase):
    def sessions_inside(self, project: Path) -> dict[str, dict]:
        """The sessions inside a project folder (v0 only: v1 sessions live in their home)."""
        return {p.parent.relative_to(project).as_posix(): load(p) for p in sorted(project.rglob("sessions/*/instance.yaml"))}

    def test_archive_and_unarchive(self) -> None:
        projects = self.principal_root / "projects"
        active, archived = projects / "demo", projects / "archive" / "demo"
        result = run("archive-project", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "users/test/projects/archive/demo")
        self.assertFalse(active.exists())
        meta = load(archived / "instance.yaml")
        self.assertEqual(meta["status"], "archived")
        self.assertEqual(meta["archived_at"], "2026-12-22T21:00:00+00:00")
        self.assertEqual(meta["archived_from"], "users/test/projects/demo")
        self.assertEqual(meta["id"], "project.demo")

        declared = load(projects / "instance.yaml")["fields"]["archive"]
        self.assertEqual(declared["kind"], "project_archive")
        container = load(projects / "archive" / "instance.yaml")
        self.assertEqual(container["kind"], "project_archive")
        self.assertEqual(layout.context_path("project.demo"), archived)
        self.assertEqual(layout.context_path("project.club"), archived / "program/projects/club")

        if layout.version() == "v1":
            self.assertNotIn("protocol", container)
            self.assertEqual(self.sessions_inside(archived), {})
            session = load(self.principal_root / "items/sessions/demo.2026-12-22-001/instance.yaml")
            self.assertEqual(session["in"], ["project.demo"])
            self.assertTrue((archived / "items.yaml").is_file())
            self.assertEqual(layout.stale_items(), [])
            self.assertIn("session.demo.2026-12-22-001",
                          [e["id"] for e in load(archived / "items.yaml")["sessions"]])
        else:
            self.assertEqual(container["protocol"], "users/test/types/project/README.md")
            self.assertIn("Updated main_instance on 2 session(s).", result.stderr)
            self.assertEqual(
                {k: v["main_instance"] for k, v in self.sessions_inside(archived).items()},
                {"program/projects/club/sessions/2026-12-20-001": "users/test/projects/archive/demo/program/projects/club",
                 "sessions/2026-12-22-001": "users/test/projects/archive/demo"},
            )

        session = layout.linked_items("project.demo", "session")["session"][0]["path"]
        compiled = run("compile-context", f"users/test/{session}")
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        checked = run("validate-structure")
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

        result = run("unarchive-project", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "users/test/projects/demo")
        self.assertFalse(archived.exists())
        meta = load(active / "instance.yaml")
        self.assertEqual(meta["status"], "active")
        self.assertNotIn("archived_at", meta)
        self.assertNotIn("archived_from", meta)
        self.assertEqual(layout.context_path("project.demo"), active)
        if layout.version() == "v0":
            self.assertEqual(
                {k: v["main_instance"] for k, v in self.sessions_inside(active).items()},
                {"program/projects/club/sessions/2026-12-20-001": "users/test/projects/demo/program/projects/club",
                 "sessions/2026-12-22-001": "users/test/projects/demo"},
            )
        else:
            self.assertEqual(layout.stale_items(), [])
        checked = run("validate-structure")
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

    def test_refusals(self) -> None:
        nested = run("archive-project", "club")
        self.assertEqual(nested.returncode, 1)
        self.assertIn("Can only archive a top-level project", nested.stderr)
        self.assertEqual(run("archive-project", "demo").returncode, 0)
        again = run("archive-project", "demo")
        self.assertEqual(again.returncode, 1)
        self.assertIn("Already archived", again.stderr)
        container = run("archive-project", "users/test/projects/archive")
        self.assertEqual(container.returncode, 1)
        nested_in_archive = run("unarchive-project", "club")  # inside archive/demo/program/: moves with demo
        self.assertEqual(nested_in_archive.returncode, 1)
        self.assertIn("Can only unarchive a project directly in the project archive", nested_in_archive.stderr)
        self.assertEqual(run("unarchive-project", "demo").returncode, 0)
        not_archived = run("unarchive-project", "club")
        self.assertEqual(not_archived.returncode, 1)
        self.assertIn("Can only unarchive from the project archive", not_archived.stderr)


class RewriteMainInstanceTest(RootTestCase):
    def test_only_main_instance_lines_and_whole_steps(self) -> None:
        old, new = "users/test/projects/demo", "users/test/projects/archive/demo"
        text = (
            "main_instance: users/test/projects/demo\n"
            'goal: "users/test/projects/demo"\n'
        )
        self.assertEqual(rewrite_main_instance_text(text, old, new),
                         "main_instance: users/test/projects/archive/demo\n" 'goal: "users/test/projects/demo"\n')
        for value, expected in (
            ("users/test/projects/demo/program/projects/club", "users/test/projects/archive/demo/program/projects/club"),
            ("/Users/x/My Jah/users/test/projects/demo", "/Users/x/My Jah/users/test/projects/archive/demo"),
            ('"users/test/projects/demo"', '"users/test/projects/archive/demo"'),
            ("users/test/projects/demo-other", "users/test/projects/demo-other"),
        ):
            with self.subTest(value=value):
                self.assertEqual(rewrite_main_instance_text(f"main_instance: {value}\n", old, new),
                                 f"main_instance: {expected}\n")


if __name__ == "__main__":
    import unittest

    unittest.main()
