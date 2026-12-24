"""The resolve-interface and list-actions commands on the shared fixture."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from fixtures import RootTestCase, old_layout_only

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=60)


@old_layout_only
class InterfaceCommandsTest(RootTestCase):
    def test_resolve_interface(self) -> None:
        result = run("resolve-interface", "users/test/personal/pages/issue-0-thoughts.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "interface.writer (writer)\n"
                                        "alternatives: interface.reader (reader), interface.fields (fields)\n")
        result = run("resolve-interface", str(self.principal_root / "projects/demo/pages/demo-notes.md"), "--json")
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



if __name__ == "__main__":
    unittest.main()
