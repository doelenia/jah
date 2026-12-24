"""The resolve-id command on the shared fixture, in the layout `JAH_TEST_LAYOUT` selects."""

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
    "v0": {
        "issue": "users/test/personal/pages/issue-0-thoughts.md",
        "session": "session.2026-12-22-001",
        "trace": "users/test/projects/demo/sessions/2026-12-22-001/trace.md",
    },
    "v1": {
        "issue": "users/test/items/pages/issue-0-thoughts.md",
        "session": "session.demo.2026-12-22-001",
        "trace": "users/test/items/sessions/demo.2026-12-22-001/trace.md",
    },
}


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=60)


class ResolveIdCommandTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.places = PLACES[selected_layout()]

    def test_resolve_id(self) -> None:
        result = run("resolve-id", "page.issue-0-thoughts")
        self.assertEqual((result.returncode, result.stdout), (0, self.places["issue"] + "\n"))
        result = run("resolve-id", "context.demo", "--json")
        self.assertEqual(json.loads(result.stdout), {"id": "context.demo", "path": "users/test/projects/demo/context.md"})
        result = run("resolve-id", self.places["session"] + "#trace")
        self.assertEqual(result.stdout, self.places["trace"] + "\n")
        result = run("resolve-id", "page.nowhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not resolve", result.stderr)
        self.assertEqual(run("resolve-id").returncode, 1)

    def test_the_reading_inside_the_program_part(self) -> None:
        result = run("resolve-id", "source.demo.first_reading")
        self.assertEqual((result.returncode, result.stdout),
                         (0, "users/test/projects/demo/program/readings/files/program/first-reading.md\n"))

    def test_resolve_id_search_and_duplicates(self) -> None:
        result = run("resolve-id", "--search", "demo notes", "--json")
        self.assertEqual(json.loads(result.stdout)[0]["id"], "page.demo-notes")
        result = run("resolve-id", "--duplicates")
        self.assertEqual(result.returncode, 0)
        self.assertIn("0 ids declared more than once", result.stdout)


class MovedItemsCommandTest(RootTestCase):
    """On the new layout, old paths and retired ids resolve through setup/moved.yaml."""

    layout = "v1"

    def test_moved_items(self) -> None:
        for old, new in (("personal/pages/issue-0-thoughts.md", "users/test/items/pages/issue-0-thoughts.md"),
                         ("projects/demo/sessions/2026-12-22-001#trace",
                          "users/test/items/sessions/demo.2026-12-22-001/trace.md"),
                         ("projects/demo/program/projects/club/sessions/2026-12-20-001",
                          "users/test/items/sessions/club.2026-12-20-001"),
                         ("directory.sessions.demo", "users/test/items/sessions")):
            with self.subTest(old=old):
                result = run("resolve-id", old)
                self.assertEqual((result.returncode, result.stdout), (0, new + "\n"))


if __name__ == "__main__":
    unittest.main()
