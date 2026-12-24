"""The resolve-interface and list-actions commands on the shared fixture, in the layout `JAH_TEST_LAYOUT` selects."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from fixtures import RootTestCase, selected_layout

CLI = Path(__file__).resolve().parents[1] / "cli.py"

PLACES = {
    "v0": {"issue": "users/test/personal/pages/issue-0-thoughts.md", "notes": "projects/demo/pages/demo-notes.md"},
    "v1": {"issue": "users/test/items/pages/issue-0-thoughts.md", "notes": "items/pages/demo-notes.md"},
}


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=60)


class InterfaceCommandsTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.places = PLACES[selected_layout()]

    def test_resolve_interface(self) -> None:
        result = run("resolve-interface", self.places["issue"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "interface.writer (writer)\n"
                                        "alternatives: interface.reader (reader), interface.fields (fields)\n")
        result = run("resolve-interface", str(self.principal_root / self.places["notes"]), "--json")
        data = json.loads(result.stdout)
        self.assertEqual((data["id"], data["renderer"], data["options"]), ("interface.outline", "writer", {"mode": "outline"}))
        result = run("resolve-interface", "context.demo")
        self.assertTrue(result.stdout.startswith("interface.reader (reader)\n"))
        result = run("resolve-interface", "users/test/nothing.md")
        self.assertEqual(result.returncode, 1)

    def test_list_actions(self) -> None:
        result = run("list-actions", "page.demo-notes")
        self.assertEqual((result.returncode, result.stdout),
                         (0, "workflow.demo.expand_page  Expand page (inputs: target)\n"))
        result = run("list-actions", "page.issue-0-thoughts", "--json")
        self.assertEqual(json.loads(result.stdout), [])


class MovedTargetTest(RootTestCase):
    """On the new layout a target given by its old path is found through setup/moved.yaml."""

    layout = "v1"

    def test_an_old_path_target(self) -> None:
        result = run("resolve-interface", "projects/demo/pages/demo-notes.md")
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]),
                         (0, 'interface.outline (writer) {"mode": "outline"}'))
        result = run("list-actions", "users/test/projects/demo/pages/demo-notes.md")
        self.assertEqual(result.stdout, "workflow.demo.expand_page  Expand page (inputs: target)\n")


if __name__ == "__main__":
    unittest.main()
