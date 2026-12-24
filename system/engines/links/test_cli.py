"""The list-items and rebuild-links commands on both fixtures."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from fixtures import RootTestCase

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


def snapshot(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class NewLayoutCommandsTest(RootTestCase):
    layout = "v1"

    def test_list_items_demo(self) -> None:
        result = run("list-items", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("project.demo (users/test/projects/demo): 9 linked item(s)", result.stdout)
        for line in ("session.demo.2026-12-22-001  items/sessions/demo.2026-12-22-001",
                     "task.demo.walk_demo  items/tasks/walk-demo",
                     "rule.demo.outline_first  setup/rules/writing/outline-first.yaml",
                     "workflow.demo.expand_page  setup/workflows/expand-page",
                     "issue.demo.notes_lose_block_ids  items/issues/notes-lose-block-ids"):
            self.assertIn(line, result.stdout)
        self.assertNotIn("rule.club", result.stdout)

    def test_list_items_lists_what_items_yaml_lists(self) -> None:
        for ref, rel in (("demo", "projects/demo"), ("personal.main", "personal"),
                         ("project.club", "projects/demo/program/projects/club")):
            with self.subTest(context=ref):
                result = run("list-items", ref, "--json")
                self.assertEqual(result.returncode, 0, result.stderr)
                listed = sorted(e["id"] for entries in json.loads(result.stdout)["items"].values() for e in entries)
                stored = yaml.safe_load((self.principal_root / rel / "items.yaml").read_text(encoding="utf-8"))
                in_file = sorted(e["id"] for v in stored.values() if isinstance(v, list) for e in v)
                self.assertEqual(listed, in_file)

    def test_list_items_by_type_path_and_unknown(self) -> None:
        result = run("list-items", "users/test/projects/demo", "--type", "rule", "--json")
        data = json.loads(result.stdout)
        self.assertEqual(data["context"], "project.demo")
        self.assertEqual(data["path"], "users/test/projects/demo")
        self.assertEqual(data["items"], {"rule": [{"id": "rule.demo.outline_first",
                                                   "path": "setup/rules/writing/outline-first.yaml",
                                                   "title": "Outline First"}]})
        result = run("list-items", "nowhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no context matches", result.stderr)

    def test_rebuild_links_leaves_every_items_yaml_unchanged(self) -> None:
        before = snapshot(self.root / "users")
        result = run("rebuild-links")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 items.yaml rewritten", result.stdout)
        self.assertEqual(snapshot(self.root / "users"), before)

    def test_rebuild_links_after_an_in_changes(self) -> None:
        task = self.principal_root / "items/tasks/walk-demo/instance.yaml"
        task.write_text(task.read_text(encoding="utf-8").replace("in: [project.demo]", "in: [project.club]"),
                        encoding="utf-8")
        club = "projects/demo/program/projects/club/items.yaml"
        result = run("rebuild-links", "club")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"rebuilt users/test/{club}", result.stdout)
        self.assertIn("task.demo.walk_demo", (self.principal_root / club).read_text(encoding="utf-8"))
        self.assertIn("task.demo.walk_demo", (self.principal_root / "projects/demo/items.yaml").read_text(encoding="utf-8"))
        result = run("rebuild-links")
        self.assertIn("rebuilt users/test/projects/demo/items.yaml", result.stdout)
        self.assertIn("1 items.yaml rewritten", result.stdout)
        self.assertNotIn("task.demo.walk_demo",
                         (self.principal_root / "projects/demo/items.yaml").read_text(encoding="utf-8"))
        self.assertEqual(run("rebuild-links", "nowhere").returncode, 1)


class OldLayoutCommandsTest(RootTestCase):
    layout = "v0"

    def test_list_items_reads_the_old_fields_and_places(self) -> None:
        result = run("list-items", "demo", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        items = json.loads(result.stdout)["items"]
        self.assertEqual([e["id"] for e in items["session"]], ["session.2026-12-22-001"])
        self.assertEqual([e["id"] for e in items["rule"]], ["rule.demo.outline_first"])

    def test_rebuild_links_does_nothing(self) -> None:
        before = snapshot(self.root / "users")
        result = run("rebuild-links")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("old layout (v0)", result.stdout)
        self.assertEqual(snapshot(self.root / "users"), before)
