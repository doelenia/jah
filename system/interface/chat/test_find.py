"""chat/find.py: a program is found on the PATH, else where its installer or its desktop app puts it."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chat import find


class FindTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="jah find ")
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home), "PATH": str(self.home / "bin")})
        patch.start()
        self.addCleanup(patch.stop)

    def program(self, rel: str, mode: int = 0o755) -> str:
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n")
        path.chmod(mode)
        return str(path)

    def test_the_path_comes_first_then_the_newest_in_the_app(self) -> None:
        places = {"claude": ("~/none/claude", "~/App Support/claude-code/*/*/claude", "~/last/claude")}
        with mock.patch.object(find, "PLACES", places):
            self.assertIsNone(find.find_program("claude"))
            self.program("App Support/claude-code/2.1.99/aa/claude")
            newest = self.program("App Support/claude-code/2.1.358/zz/claude")
            self.program("App Support/claude-code/2.2.0/zz/claude", mode=0o644)   # still downloading
            self.program("last/claude")
            self.assertEqual(find.find_program("claude"), newest)
            on_path = self.program("bin/claude")
            self.assertEqual(find.find_program("claude"), on_path)

    def test_an_unknown_program_is_only_on_the_path(self) -> None:
        self.assertIsNone(find.find_program("no-such-program"))
        self.assertEqual(find.find_program(self.program("else/where")), str(self.home / "else/where"))


if __name__ == "__main__":
    unittest.main()
