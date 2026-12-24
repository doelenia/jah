"""Tests for permissions.lib on the shared fixture."""

from __future__ import annotations

import unittest

from fixtures import RootTestCase, old_layout_only

from permissions.lib import requires_approval


@old_layout_only
class RequiresApprovalTest(RootTestCase):
    def test_pages_require_approval(self) -> None:
        for rel in ("personal/pages/issue-0-thoughts.md", "personal/now/2026-12-22.md",
                    "projects/demo/pages/demo-notes.md"):
            with self.subTest(page=rel):
                self.assertTrue(requires_approval(self.principal_root / rel))

    def test_a_session_instances_list_counts_as_false(self) -> None:
        session = self.principal_root / "projects/demo/sessions/2026-12-22-001"
        self.assertIsInstance((session / "instance.yaml").read_text(encoding="utf-8").count("requires_approval:"), int)
        self.assertFalse(requires_approval(session))
        self.assertFalse(requires_approval(session / "instance.yaml"))
        self.assertFalse(requires_approval(session / "trace.md"))

    def test_jahs_documents_land_directly(self) -> None:
        for rel in ("projects/demo/context.md", "projects/demo/tasks/walk-demo", "projects/demo/workflows/expand-page"):
            with self.subTest(target=rel):
                self.assertFalse(requires_approval(self.principal_root / rel))

    def test_true_on_the_instance_or_its_type(self) -> None:
        self.assertTrue(requires_approval(self.principal_root / "personal/now"))  # instance and type.directory
        task = self.principal_root / "projects/demo/tasks/walk-demo/instance.yaml"
        task.write_text(task.read_text(encoding="utf-8") + "requires_approval: true\n", encoding="utf-8")
        self.assertTrue(requires_approval(task.parent))

    def test_nothing_there(self) -> None:
        self.assertFalse(requires_approval(self.principal_root / "personal/nothing.md"))


if __name__ == "__main__":
    unittest.main()
