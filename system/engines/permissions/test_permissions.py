"""Tests for permissions.lib on the shared fixture, in the layout `JAH_TEST_LAYOUT` selects."""

from __future__ import annotations

import unittest

from fixtures import RootTestCase, selected_layout

from permissions.lib import requires_approval

PLACES = {
    "v0": {"pages": ("personal/pages/issue-0-thoughts.md", "personal/now/2026-12-22.md",
                     "projects/demo/pages/demo-notes.md"),
           "session": "projects/demo/sessions/2026-12-22-001", "page_dir": "personal/now",
           "task": "projects/demo/tasks/walk-demo", "workflow": "projects/demo/workflows/expand-page"},
    "v1": {"pages": ("items/pages/issue-0-thoughts.md", "items/pages/now-2026-12-22.md", "items/pages/demo-notes.md"),
           "session": "items/sessions/demo.2026-12-22-001", "page_dir": "items/pages",
           "task": "items/tasks/walk-demo", "workflow": "setup/workflows/expand-page"},
}


class RequiresApprovalTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.places = PLACES[selected_layout()]

    def test_pages_require_approval(self) -> None:
        for rel in self.places["pages"]:
            with self.subTest(page=rel):
                self.assertTrue(requires_approval(self.principal_root / rel))

    def test_a_session_instances_list_counts_as_false(self) -> None:
        session = self.principal_root / self.places["session"]
        self.assertIn("requires_approval:\n  - ", (session / "instance.yaml").read_text(encoding="utf-8"))
        self.assertFalse(requires_approval(session))
        self.assertFalse(requires_approval(session / "instance.yaml"))
        self.assertFalse(requires_approval(session / "trace.md"))

    def test_jahs_documents_land_directly(self) -> None:
        for rel in ("projects/demo/context.md", self.places["task"], self.places["workflow"]):
            with self.subTest(target=rel):
                self.assertFalse(requires_approval(self.principal_root / rel))

    def test_true_on_the_instance_or_its_type(self) -> None:
        self.assertTrue(requires_approval(self.principal_root / self.places["page_dir"]))  # instance and type.directory
        task = self.principal_root / self.places["task"] / "instance.yaml"
        task.write_text(task.read_text(encoding="utf-8") + "requires_approval: true\n", encoding="utf-8")
        self.assertTrue(requires_approval(task.parent))

    def test_nothing_there(self) -> None:
        self.assertFalse(requires_approval(self.principal_root / "personal/nothing.md"))


if __name__ == "__main__":
    unittest.main()
