"""env.repo_root / env.now, the CLI's new entries, and the shared fixture under the existing engines."""

from __future__ import annotations

import importlib
import inspect
import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import env
from fixtures import PRINCIPAL, RootTestCase, make_root, remove_root, old_layout_only

ENGINES = Path(__file__).resolve().parents[1] / "engines"
CLI = ENGINES / "cli.py"
NEW_COMMANDS = ("act", "activity", "rebuild-current", "resolve-id", "resolve-interface", "list-actions")


def command_is_stub(name: str) -> bool:
    """True while the command's handler is still the J2 stub (its lane has not landed)."""
    import cli

    module_name, attr = cli.COMMANDS[name]
    source = inspect.getsource(getattr(importlib.import_module(module_name), attr))
    return "_not_built(" in source or "not built yet" in source


def run_cli(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=dict(os.environ),
        timeout=120,
    )


class RepoRootTest(unittest.TestCase):
    def test_default_is_this_checkout(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JAH_ROOT", None)
            self.assertEqual(env.repo_root(), ENGINES.parents[1])

    def test_empty_means_unset(self) -> None:
        with mock.patch.dict(os.environ, {"JAH_ROOT": ""}):
            self.assertEqual(env.repo_root(), ENGINES.parents[1])

    @old_layout_only
    def test_jah_root_is_resolved(self) -> None:
        root = make_root()
        try:
            link = root.parent / (root.name + "-link")
            link.symlink_to(root, target_is_directory=True)
            try:
                with mock.patch.dict(os.environ, {"JAH_ROOT": str(link)}):
                    self.assertEqual(env.repo_root(), root)
                    self.assertEqual(env.principal_root(), root / "users" / PRINCIPAL)
                    self.assertEqual(env.agent_dir(), root / "system" / "agent")
                    self.assertTrue(env.agent_dir().joinpath("constitution.md").is_file())
            finally:
                link.unlink()
        finally:
            remove_root(root)


class NowTest(unittest.TestCase):
    def test_jah_now(self) -> None:
        with mock.patch.dict(os.environ, {"JAH_NOW": "2026-12-22T18:00:00-03:00"}):
            value = env.now()
        self.assertEqual(value, datetime(2026, 12, 22, 18, 0, tzinfo=timezone(timedelta(hours=-3))))
        self.assertEqual(value.utcoffset(), timedelta(hours=-3))

    def test_z_suffix(self) -> None:
        with mock.patch.dict(os.environ, {"JAH_NOW": "2026-12-22T21:00:00Z"}):
            self.assertEqual(env.now(), datetime(2026, 12, 22, 21, 0, tzinfo=timezone.utc))

    def test_naive_value_is_local_time(self) -> None:
        with mock.patch.dict(os.environ, {"JAH_NOW": "2026-12-22T18:00:00"}):
            value = env.now()
        self.assertIsNotNone(value.tzinfo)
        self.assertEqual(value.replace(tzinfo=None), datetime(2026, 12, 22, 18, 0))

    def test_clock_when_unset(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JAH_NOW", None)
            before = datetime.now(timezone.utc)
            value = env.now()
            after = datetime.now(timezone.utc)
        self.assertIsNotNone(value.tzinfo)
        self.assertTrue(before <= value <= after)

    def test_bad_value(self) -> None:
        with mock.patch.dict(os.environ, {"JAH_NOW": "yesterday"}), self.assertRaises(ValueError):
            env.now()


@old_layout_only
class FixtureRootTest(RootTestCase):
    def test_make_root(self) -> None:
        self.assertEqual(os.environ["JAH_ROOT"], str(self.root))
        self.assertEqual(os.environ["JAH_NOW"], "2026-12-22T18:00:00-03:00")
        self.assertEqual(self.root, self.root.resolve())
        self.assertTrue((self.root / "system").is_symlink())
        self.assertEqual((self.root / "system").resolve(), ENGINES.parent)
        self.assertEqual(env.active_principal(), PRINCIPAL)
        self.assertTrue((self.principal_root / "activity" / "current.yaml").is_file())

    def test_remove_root_keeps_system(self) -> None:
        root = make_root()
        remove_root(root)
        self.assertFalse(root.exists())
        self.assertTrue((ENGINES / "cli.py").is_file())


@old_layout_only
class CliTest(RootTestCase):
    def test_usage_lists_the_new_commands(self) -> None:
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        for name in NEW_COMMANDS:
            self.assertIn(name, result.stdout)

    def test_new_commands_are_not_built_yet(self) -> None:
        for name in NEW_COMMANDS:
            with self.subTest(command=name):
                if not command_is_stub(name):
                    continue  # built by its lane; its own tests cover it
                result = run_cli(name, stdin="{}")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("not built yet", result.stderr)

    def test_list_types_on_the_fixture(self) -> None:
        result = run_cli("list-types")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Registry types — test", result.stdout)
        for key in ("interface", "page", "session", "type_package", "directory", "workflow", "task"):
            self.assertIn(f"| {key} |", result.stdout)

    def test_fixture_is_valid(self) -> None:
        for command, passed in (("validate-registry", "Registry validation passed."),
                                ("validate-structure", "Structural validation passed.")):
            with self.subTest(command=command):
                result = run_cli(command)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(passed, result.stdout)

    def test_existing_engines_run_on_the_fixture(self) -> None:
        session = "users/test/projects/demo/sessions/2026-12-22-001"
        result = run_cli("compile-context", session)
        self.assertEqual(result.returncode, 0, result.stderr)
        compiled = (self.root / session / "compiled_context.md").read_text(encoding="utf-8")
        self.assertIn("Expand the demo outline into steps", compiled)
        self.assertIn("workflow.demo.expand_page", compiled)
        result = run_cli("new-session", "users/test/projects/demo", "A test session")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / result.stdout.strip() / "instance.yaml").is_file())
        result = run_cli("resolve-rules", session, "--trigger", "pre_write", "--target", "users/test/projects/demo/context.md")
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
