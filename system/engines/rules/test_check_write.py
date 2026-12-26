"""check-write's advisory for a target where `requires_approval` is true (dev-plan §4, J13;
system/agent/interface.md § Suggestion by permission), on the selected fixture."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import yaml

import layout
from fixtures import RootTestCase
from rules.check_write import approval_advisory, target_requires_approval

CLI = Path(__file__).resolve().parents[1] / "cli.py"
SUGGESTION = "lands as a suggestion unless the principal asked for this change"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


class CheckWriteApprovalTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.session = layout.linked_items("project.demo", "session")["session"][0]["path"]

    def linked_path(self, type_key: str, item_id: str) -> str:
        (entry,) = [e for e in layout.linked_items("project.demo", type_key)[type_key] if e["id"] == item_id]
        return entry["path"]

    def check(self, target: str, *flags: str) -> subprocess.CompletedProcess:
        return run("check-write", self.session, "--target", target, *flags)

    def test_a_page_lands_as_a_suggestion(self) -> None:
        page = self.linked_path("page", "page.demo-notes")
        for target in (page, f"users/test/{page}", str(self.principal_root / page)):
            with self.subTest(target=target):
                result = self.check(target)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("requires_approval: yes", result.stdout.splitlines())
                self.assertIn(SUGGESTION, result.stderr)
        strict = self.check(page, "--strict")
        self.assertEqual(strict.returncode, 1)
        self.assertIn(SUGGESTION, strict.stderr)

    def test_jahs_own_documents_do_not(self) -> None:
        context = layout.field_path(layout.context_path("project.demo"), "context")
        result = self.check(str(context), "--strict")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("requires_approval: no", result.stdout.splitlines())
        self.assertNotIn(SUGGESTION, result.stderr)

    def test_on_the_instance_itself(self) -> None:
        task = self.linked_path("task", "task.demo.walk_demo")
        self.assertFalse(target_requires_approval(task))
        instance = self.principal_root / task / "instance.yaml"
        data = yaml.safe_load(instance.read_text(encoding="utf-8"))
        data["requires_approval"] = True
        instance.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        self.assertTrue(target_requires_approval(task))
        self.assertIn(SUGGESTION, self.check(task).stderr)

    def test_a_list_of_actions_and_a_new_file_do_not(self) -> None:
        self.assertFalse(target_requires_approval(self.session))  # a session lists actions
        self.assertFalse(target_requires_approval(f"{self.session}/no-such-file.md"))

    def test_advisory_text(self) -> None:
        self.assertIsNone(approval_advisory("x.md", False))
        self.assertIn(SUGGESTION, approval_advisory("x.md", True))
