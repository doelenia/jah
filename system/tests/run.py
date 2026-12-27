#!/usr/bin/env python3
"""Run every test_*.py under system/engines and system/interface (and system/tests).

    system/interface/.venv/bin/python system/tests/run.py            # everything
    system/interface/.venv/bin/python system/tests/run.py -v daemon  # one package, verbose
    system/interface/.venv/bin/python system/tests/run.py -k grammar # by test name

Tests sit beside their modules; tests of the shared ground (env, the CLI's
entries, the fixture, every planned name) sit here in system/tests.
`system/engines`, `system/interface` and `system/tests` (for `fixtures`) go on
`sys.path`; a test module is imported by its dotted path from its root
(`activity.test_model`, `daemon.test_bus`, `test_names`).
Make the environment once (system/interface/requirements.txt):

    python3 -m venv system/interface/.venv
    system/interface/.venv/bin/pip install -r system/interface/requirements.txt
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import sys
import traceback
import unittest
from pathlib import Path

SYSTEM_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = SYSTEM_DIR / "tests"
ROOTS = (SYSTEM_DIR / "engines", SYSTEM_DIR / "interface", TESTS_DIR)
VENV = SYSTEM_DIR / "interface" / ".venv"
REQUIRED = ("yaml", "aiohttp", "watchdog", "mcp")
SKIP_DIRS = frozenset({"__pycache__", "node_modules", "dist", "build"})


def check_environment() -> bool:
    missing = [name for name in REQUIRED if importlib.util.find_spec(name) is None]
    if missing:
        print(
            f"Missing packages: {', '.join(missing)}. Run the tests with the interface environment:\n"
            f"  python3 -m venv system/interface/.venv\n"
            f"  system/interface/.venv/bin/pip install -r system/interface/requirements.txt\n"
            f"  system/interface/.venv/bin/python system/tests/run.py",
            file=sys.stderr,
        )
        return False
    if Path(sys.prefix).resolve() != VENV.resolve():
        print(f"Note: not running under {VENV.relative_to(SYSTEM_DIR.parent)}; tests expect its Python.", file=sys.stderr)
    return True


def test_files() -> list[tuple[Path, Path]]:
    """(root, file) for every test_*.py, skipping hidden folders and build output."""
    found: list[tuple[Path, Path]] = []
    for root in ROOTS:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS)
            if Path(dirpath) == TESTS_DIR:
                dirnames[:] = []  # system/tests/fixtures/ is data
            for name in sorted(filenames):
                if name.startswith("test_") and name.endswith(".py"):
                    found.append((root, Path(dirpath) / name))
    return found


def module_name(root: Path, path: Path) -> str:
    return ".".join(path.relative_to(root).with_suffix("").parts)


def selected(root: Path, path: Path, targets: list[str]) -> bool:
    if not targets:
        return True
    dotted = module_name(root, path)
    for target in targets:
        candidate = Path(target).resolve()
        if candidate.exists():
            if path == candidate or candidate in path.parents:
                return True
        elif dotted == target or dotted.startswith(target + "."):
            return True
    return False


def failed_import(name: str) -> unittest.TestCase:
    """A test that fails with the traceback of a module that would not import."""
    detail = traceback.format_exc()

    class FailedImport(unittest.TestCase):
        def runTest(self) -> None:
            self.fail(f"cannot import {name}:\n{detail}")

    FailedImport.__qualname__ = FailedImport.__name__ = f"FailedImport[{name}]"
    return FailedImport()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Jah's Python tests.")
    parser.add_argument("targets", nargs="*", help="paths or dotted module prefixes (default: all)")
    parser.add_argument("-v", "--verbose", action="store_const", const=2, default=1, dest="verbosity")
    parser.add_argument("-q", "--quiet", action="store_const", const=0, dest="verbosity")
    parser.add_argument("-k", action="append", dest="patterns", help="only tests whose name contains this")
    parser.add_argument("-x", "--failfast", action="store_true")
    args = parser.parse_args(argv)

    if not check_environment():
        return 2
    os.environ["JAH_INTERFACE"] = "off"  # no test starts a real interface unless it means to
    os.environ["BROWSER"] = "true %s"     # and none opens the principal's browser
    for path in reversed(ROOTS):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))

    loader = unittest.TestLoader()
    if args.patterns:
        loader.testNamePatterns = [p if "*" in p else f"*{p}*" for p in args.patterns]
    suite = unittest.TestSuite()
    count = 0
    for root, path in test_files():
        if not selected(root, path, args.targets):
            continue
        count += 1
        name = module_name(root, path)
        try:
            module = importlib.import_module(name)
        except Exception:  # an import error is a failing test, not a crash
            suite.addTest(failed_import(name))
            continue
        suite.addTests(loader.loadTestsFromModule(module))
    if count == 0:
        print("No test modules matched.", file=sys.stderr)
        return 1

    result = unittest.TextTestRunner(verbosity=args.verbosity, failfast=args.failfast).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
