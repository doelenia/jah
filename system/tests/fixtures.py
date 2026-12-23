#!/usr/bin/env python3
"""The shared test fixture: a small Jah with principal `test`, copied per test.

    from fixtures import make_root, use_root, RootTestCase

`make_root()` copies `system/tests/fixtures/root/` to a new temporary folder,
links its `system` to this checkout's `system/`, sets `JAH_ROOT` and `JAH_NOW`
(`FIXTURE_NOW`), and returns the resolved path. A test that needs more data
adds it to its own copy. `run.py` puts this folder on `sys.path`.

The fixture holds (see its files for the details):
- types base, directory, document, context, page, interface, session (with
  `target` and `host_thread`), session_artifact, project, personal, principal,
  type_package, workflow, task, profile, preference, and the five starter
  interfaces (fields, reader for document and page, writer, collection, session);
- personal: profile.md, documents/insurance.md, the sensitive
  preference.health (`sensitivity: high`), Now 2026-12-22, and
  pages/issue-0-thoughts.md (the page README's sample, about project.demo [k3f9]);
- projects/demo: context.demo, pages/demo-notes.md (about project.demo: all),
  interfaces/outline (writer, mode outline), two tasks, the active workflow
  workflow.demo.expand_page (operates_on type.page), session 2026-12-22-001;
- activity/2026-12-20.jsonl … 2026-12-22.jsonl and the matching current.yaml.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import unittest
from pathlib import Path

SYSTEM_DIR = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = SYSTEM_DIR / "tests" / "fixtures" / "root"
FIXTURE_NOW = "2026-12-22T18:00:00-03:00"
PRINCIPAL = "test"
ENV_KEYS = ("JAH_ROOT", "JAH_NOW")

_made: list[Path] = []


def make_root(now: str = FIXTURE_NOW) -> Path:
    """A fresh copy of the fixture; sets JAH_ROOT and JAH_NOW and returns the root (resolved)."""
    root = Path(tempfile.mkdtemp(prefix="jah-root-")).resolve()
    shutil.copytree(
        FIXTURE_ROOT,
        root,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"),
    )
    (root / "system").symlink_to(SYSTEM_DIR, target_is_directory=True)
    os.environ["JAH_ROOT"] = str(root)
    os.environ["JAH_NOW"] = now
    _made.append(root)
    return root


def remove_root(root: Path) -> None:
    """Delete a copy made by make_root (its `system` link is removed, never followed)."""
    root = Path(root)
    if root in _made:
        _made.remove(root)
    link = root / "system"
    if link.is_symlink():
        link.unlink()
    shutil.rmtree(root, ignore_errors=True)


@atexit.register
def _cleanup() -> None:
    for root in list(_made):
        remove_root(root)


def use_root(test: unittest.TestCase, now: str = FIXTURE_NOW) -> Path:
    """make_root() for one test: JAH_ROOT and JAH_NOW are restored and the copy removed afterwards."""
    saved = {key: os.environ.get(key) for key in ENV_KEYS}

    def restore() -> None:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    test.addCleanup(restore)
    root = make_root(now)
    test.addCleanup(remove_root, root)
    return root


class RootTestCase(unittest.TestCase):
    """A TestCase with its own fixture copy: `self.root` and `self.principal_root`."""

    def setUp(self) -> None:
        super().setUp()
        self.root = use_root(self)
        self.principal_root = self.root / "users" / PRINCIPAL
