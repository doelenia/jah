"""list-instances on the fixture of the selected layout: every instance.yaml, from the principal root."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fixtures import RootTestCase

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


class ListInstancesTest(RootTestCase):
    def test_paths_from_the_principal_root(self) -> None:
        skipped = []
        for name in ("node_modules", ".git", ".hidden", "__pycache__"):
            folder = self.principal_root / "projects/demo/program" / name / "pkg"
            folder.mkdir(parents=True)
            (folder / "instance.yaml").write_text("id: not.an.instance\n", encoding="utf-8")
            skipped.append(f"projects/demo/program/{name}/pkg/instance.yaml")
        result = run("list-instances")
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = result.stdout.splitlines()
        expected = sorted(
            p.relative_to(self.principal_root).as_posix()
            for p in self.principal_root.rglob("instance.yaml")
            if not any(part.startswith(".") or part in ("node_modules", "__pycache__")
                       for part in p.relative_to(self.principal_root).parts)
        )
        self.assertEqual(listed, expected)
        self.assertEqual(listed[0], "instance.yaml")
        for path in ("personal/instance.yaml", "projects/demo/instance.yaml",
                     "projects/demo/program/projects/club/instance.yaml"):
            self.assertIn(path, listed)
        for path in skipped:
            self.assertNotIn(path, listed)
        self.assertFalse(any(line.startswith("users/") for line in listed))


if __name__ == "__main__":
    import unittest

    unittest.main()
