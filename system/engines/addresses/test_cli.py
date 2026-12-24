"""The resolve-id command on the shared fixture."""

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
class ResolveIdCommandTest(RootTestCase):
    def test_resolve_id(self) -> None:
        result = run("resolve-id", "page.issue-0-thoughts")
        self.assertEqual((result.returncode, result.stdout), (0, "users/test/personal/pages/issue-0-thoughts.md\n"))
        result = run("resolve-id", "context.demo", "--json")
        self.assertEqual(json.loads(result.stdout), {"id": "context.demo", "path": "users/test/projects/demo/context.md"})
        result = run("resolve-id", "session.2026-12-22-001#trace")
        self.assertEqual(result.stdout, "users/test/projects/demo/sessions/2026-12-22-001/trace.md\n")
        result = run("resolve-id", "page.nowhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not resolve", result.stderr)
        self.assertEqual(run("resolve-id").returncode, 1)

    def test_resolve_id_search_and_duplicates(self) -> None:
        result = run("resolve-id", "--search", "demo notes", "--json")
        self.assertEqual(json.loads(result.stdout)[0]["id"], "page.demo-notes")
        result = run("resolve-id", "--duplicates")
        self.assertEqual(result.returncode, 0)
        self.assertIn("0 ids declared more than once", result.stdout)


if __name__ == "__main__":
    unittest.main()
