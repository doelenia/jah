#!/usr/bin/env python3
"""The shared test fixtures: a small Jah with principal `test`, in either layout, copied per test.

    from fixtures import make_root, use_root, RootTestCase, old_layout_only

`make_root(layout=None)` copies `system/tests/fixtures/root-<layout>/` to a new
temporary folder, links its `system` to this checkout's `system/`, sets
`JAH_ROOT`, `JAH_NOW` (`FIXTURE_NOW`) and `JAH_STATE` (a temporary folder for
machine state), and returns the resolved path. `layout` is `v0` (the layout
before the storage switch) or `v1` (switch-plan §1.2); None reads
`JAH_TEST_LAYOUT` (default `v1` since step 1's integration). A test that needs
more data adds it to its own copy. Tests reach the fixtures only through
`make_root` (or `use_root` / `RootTestCase`), never by folder path.
`run.py` puts this folder on `sys.path`.

`@old_layout_only` marks a test (or a class) that still assumes the old
layout: it is skipped when `JAH_TEST_LAYOUT=v1`. Since step 1's integration no
test carries it; it stays for a test that must assume the old layout.

Both fixtures hold the same instances (see their files for the details):
- types base, directory, document, context, page, interface, session (with
  `target` and `host_thread`), session_artifact, project, personal, principal,
  type_package, workflow, task, profile, preference, issue, and the five
  starter interfaces (fields, reader for document and page, writer,
  collection, session); `root-v1` adds items, setup, knowledge and act;
- personal: profile.md, documents/insurance.md (sensitive), the sensitive
  preference.health (`sensitivity: high`), Now 2026-12-22,
  issue-0-thoughts (the page README's sample, about project.demo [k3f9]), the
  rule rule.general.plain_words and the workflow workflow.personal.weekly_review;
- projects/demo: context.demo, the page demo-notes (project.demo: all),
  interfaces/outline (writer, mode outline), two tasks, the active workflow
  workflow.demo.expand_page (operates_on type.page; declared as a list), the
  rule rule.demo.outline_first (no `project` field), the issue
  issue.demo.notes_lose_block_ids, session 2026-12-22-001, and the designed
  part program/ (type base) declaring readings/ (one source) and projects/;
- projects/demo/program/projects/club: the nested project club, with
  session 2026-12-20-001 and the rule rule.club.agenda_first;
- a knowledge base with one entry and its topics; connectors/routes.yaml;
- activity 2026-12-20.jsonl … 2026-12-22.jsonl and the matching current.yaml.

In `root-v0` they sit where the old layout puts them; in `root-v1` items and
setup sit in `items/` and `setup/`, name their contexts with `in`, and each
context carries the `items.yaml` that `layout.refresh_items` writes.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import unittest
from pathlib import Path

SYSTEM_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = SYSTEM_DIR / "tests" / "fixtures"
LAYOUTS = ("v0", "v1")
DEFAULT_LAYOUT = "v1"  # the new layout, from step 1's integration; v0 still runs with JAH_TEST_LAYOUT=v0
FIXTURE_ROOTS = {layout: FIXTURES_DIR / f"root-{layout}" for layout in LAYOUTS}
FIXTURE_ROOT = FIXTURE_ROOTS["v0"]  # the fixture before the switch (kept for older callers)
FIXTURE_NOW = "2026-12-22T18:00:00-03:00"
PRINCIPAL = "test"
ENV_KEYS = ("JAH_ROOT", "JAH_NOW", "JAH_STATE")

_made: list[Path] = []
_state: dict[Path, Path] = {}


def selected_layout() -> str:
    """The layout tests run on: `JAH_TEST_LAYOUT` (`v0` or `v1`), `DEFAULT_LAYOUT` when unset."""
    value = (os.environ.get("JAH_TEST_LAYOUT") or DEFAULT_LAYOUT).strip()
    if value not in LAYOUTS:
        raise ValueError(f"JAH_TEST_LAYOUT must be one of {', '.join(LAYOUTS)}, not {value!r}")
    return value



def fixture_root(layout: str | None = None) -> Path:
    """The fixture folder of a layout (None: `selected_layout()`). For make_root; tests use make_root."""
    chosen = layout or selected_layout()
    if chosen not in FIXTURE_ROOTS:
        raise ValueError(f"layout must be one of {', '.join(LAYOUTS)}, not {chosen!r}")
    return FIXTURE_ROOTS[chosen]


def make_root(now: str = FIXTURE_NOW, layout: str | None = None) -> Path:
    """A fresh copy of a fixture; sets JAH_ROOT, JAH_NOW and JAH_STATE and returns the root (resolved)."""
    source = fixture_root(layout)
    root = Path(tempfile.mkdtemp(prefix="jah-root-")).resolve()
    shutil.copytree(
        source,
        root,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"),
    )
    (root / "system").symlink_to(SYSTEM_DIR, target_is_directory=True)
    state = Path(tempfile.mkdtemp(prefix="jah-state-")).resolve()
    os.environ["JAH_ROOT"] = str(root)
    os.environ["JAH_NOW"] = now
    os.environ["JAH_STATE"] = str(state)
    _made.append(root)
    _state[root] = state
    return root


def remove_root(root: Path) -> None:
    """Delete a copy made by make_root and its JAH_STATE folder (its `system` link is removed, never followed)."""
    root = Path(root)
    if root in _made:
        _made.remove(root)
    link = root / "system"
    if link.is_symlink():
        link.unlink()
    shutil.rmtree(root, ignore_errors=True)
    state = _state.pop(root, None)
    if state is not None:
        shutil.rmtree(state, ignore_errors=True)


@atexit.register
def _cleanup() -> None:
    for root in list(_made):
        remove_root(root)


def use_root(test: unittest.TestCase, now: str = FIXTURE_NOW, layout: str | None = None) -> Path:
    """make_root() for one test: JAH_ROOT, JAH_NOW and JAH_STATE are restored and the copy removed afterwards."""
    saved = {key: os.environ.get(key) for key in ENV_KEYS}

    def restore() -> None:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    test.addCleanup(restore)
    root = make_root(now, layout)
    test.addCleanup(remove_root, root)
    return root


def old_layout_only(obj):
    """Skip a test, or every test of a class, when `JAH_TEST_LAYOUT=v1` (it still assumes the old layout)."""
    return unittest.skipIf(selected_layout() == "v1", "old layout only: switched in step 1 (switch-plan §0.2)")(obj)


class RootTestCase(unittest.TestCase):
    """A TestCase with its own fixture copy: `self.root` and `self.principal_root`.

    `layout` picks the fixture (`v0` or `v1`); None follows `JAH_TEST_LAYOUT`.
    """

    layout: str | None = None

    def setUp(self) -> None:
        super().setUp()
        self.root = use_root(self, layout=self.layout)
        self.principal_root = self.root / "users" / PRINCIPAL
