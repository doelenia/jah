"""Every Python name of the interface plan (dev-plan §1.2) exists in its place, with its signature.

Stubs raise NotImplementedError until their lane lands. Once a lane replaces a
stub, the names and required arguments still hold; the "not built yet" checks
skip it without calling it (an implemented function may read or write a Jah).
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import unittest
import unittest.mock
from pathlib import Path

from addresses.grammar import Address

# module -> {name: required parameters, in order}
FUNCTIONS: dict[str, dict[str, list[str]]] = {
    "env": {"repo_root": [], "now": []},
    "addresses.grammar": {"parse_address": ["s"], "format_address": ["a"], "is_instance_id": ["target"]},
    "addresses.index": {
        "build_index": [], "resolve_id": ["id"], "resolve_path": ["address"], "search_ids": ["query"],
        "tracked_file": ["path"], "watch_roots": [],
    },
    "activity.model": {
        "act_from_json": ["line"], "act_to_json": ["act"], "make_act_id": ["day", "n"],
        "parse_act_id": ["id"], "validate_act": ["act"],
    },
    "activity.store": {"activity_dir": [], "append_act": ["fields"], "read_acts": [], "get_act": ["id"], "daemon_info": []},
    "activity.current": {"load_current": [], "save_current": ["current"], "apply_act": ["current", "act"], "rebuild_current": []},
    "activity.note": {"render_note": ["host", "cap_chars"]},
    "activity.cli": {"act_main": [], "activity_main": [], "rebuild_main": []},
    "addresses.cli": {"main": []},
    "interfaces.cli": {"resolve_main": [], "actions_main": []},
    "pages.lib": {
        "read_page": ["path"], "write_page": ["path", "frontmatter", "body"], "ensure_block_id": ["page", "index"],
        "diff_blocks": ["before", "after"], "apply_act": ["act"], "about_map": ["page"], "page_dirs": [],
    },
    "interfaces.lib": {"list_interfaces": [], "resolve_interface": ["target"], "actions_for": ["target"]},
    "permissions.lib": {"requires_approval": ["target"]},
    "daemon.app": {"create_app": []},
    "daemon.routes_world": {"setup": ["app"]},
    "daemon.routes_sessions": {"setup": ["app"]},
    "daemon.serve": {"main": []},
    "daemon.auth": {"require": ["kind"]},
    "chat": {"get_runner": ["host"]},
}

DATACLASSES: dict[str, dict[str, list[str]]] = {
    "addresses.grammar": {"Address": ["target", "block", "field", "start", "end"]},
    "activity.model": {"Act": ["id", "t", "actor", "via", "op", "fields"]},
    "pages.lib": {"Block": ["index", "kind", "text", "block_id", "depth"], "Page": ["id", "path", "frontmatter", "body", "blocks"]},
    "interfaces.lib": {"Resolved": ["interface_id", "renderer", "options", "path", "alternatives"]},
    "chat.runner": {"Event": ["kind", "thread", "data"]},
}

# Calls that must answer "not built yet" until their lane lands.
STUB_CALLS = [
    ("addresses.index", "build_index", ()),
    ("addresses.index", "resolve_id", ("page.x",)),
    ("addresses.index", "resolve_path", (Address("page.x"),)),
    ("addresses.index", "search_ids", ("x",)),
    ("addresses.index", "tracked_file", (Path("x.md"),)),
    ("addresses.index", "watch_roots", ()),
    ("activity.store", "activity_dir", ()),
    ("activity.store", "append_act", ({},)),
    ("activity.store", "read_acts", ()),
    ("activity.store", "get_act", ("2026-12-22.1",)),
    ("activity.store", "daemon_info", ()),
    ("activity.current", "load_current", ()),
    ("activity.current", "save_current", ({},)),
    ("activity.current", "apply_act", ({}, None)),
    ("activity.current", "rebuild_current", ()),
    ("activity.note", "render_note", ("claude-code", 10000)),
    ("pages.lib", "read_page", (Path("x.md"),)),
    ("pages.lib", "write_page", (Path("x.md"), {}, "")),
    ("pages.lib", "ensure_block_id", (None, 0)),
    ("pages.lib", "diff_blocks", (None, None)),
    ("pages.lib", "apply_act", (None,)),
    ("pages.lib", "about_map", (None,)),
    ("pages.lib", "page_dirs", ()),
    ("interfaces.lib", "list_interfaces", ()),
    ("interfaces.lib", "resolve_interface", (Path("x"),)),
    ("interfaces.lib", "actions_for", (Path("x"),)),
    ("permissions.lib", "requires_approval", (Path("x"),)),
]


def still_a_stub(fn) -> bool:
    """True while the function's own source is the J2 stub."""
    try:
        source = inspect.getsource(fn)
    except (OSError, TypeError):
        return False
    return "not built yet" in source or "_not_built(" in source


def required(fn) -> list[str]:
    return [
        p.name for p in inspect.signature(fn).parameters.values()
        if p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]


class NamesTest(unittest.TestCase):
    def test_functions_and_required_arguments(self) -> None:
        for module_name, names in FUNCTIONS.items():
            module = importlib.import_module(module_name)
            for name, params in names.items():
                with self.subTest(name=f"{module_name}.{name}"):
                    self.assertTrue(callable(getattr(module, name, None)))
                    self.assertEqual(required(getattr(module, name)), params)

    def test_dataclasses(self) -> None:
        for module_name, classes in DATACLASSES.items():
            module = importlib.import_module(module_name)
            for name, fields in classes.items():
                with self.subTest(name=f"{module_name}.{name}"):
                    cls = getattr(module, name)
                    self.assertTrue(dataclasses.is_dataclass(cls))
                    self.assertEqual([f.name for f in dataclasses.fields(cls)], fields)
        self.assertTrue(Address.__dataclass_params__.frozen)  # type: ignore[attr-defined]

    def test_other_names(self) -> None:
        from activity import model
        from addresses import grammar
        from chat import RUNNERS
        from chat.runner import NotSupported, Runner
        from daemon import auth
        from daemon.bus import Bus

        self.assertTrue(hasattr(grammar, "BLOCK_ID_RE"))
        for name in ("OPS", "AGENT_OPS", "PRINCIPAL_OPS"):
            self.assertTrue(hasattr(model, name), name)
        for name in ("middleware", "Credentials", "require"):
            self.assertTrue(hasattr(auth, name), name)
        for name in ("publish", "subscribe", "attach_channel", "detach_channel", "channels"):
            self.assertTrue(callable(getattr(Bus, name)), name)
        for name in ("start", "send", "steer", "stop", "answer", "events"):
            self.assertTrue(hasattr(Runner, name), name)
        self.assertTrue(hasattr(Runner, "__annotations__") and "host" in Runner.__annotations__)
        self.assertTrue(issubclass(NotSupported, Exception))
        self.assertEqual(set(RUNNERS), {"codex", "claude-code"})

    def test_stubs_are_not_built_yet(self) -> None:
        for module_name, name, args in STUB_CALLS:
            with self.subTest(name=f"{module_name}.{name}"):
                fn = getattr(importlib.import_module(module_name), name)
                if not still_a_stub(fn):
                    continue  # built by its lane
                with self.assertRaises(NotImplementedError) as ctx:
                    result = fn(*args)
                    if inspect.isgenerator(result):
                        next(result)
                self.assertIn("not built yet", str(ctx.exception))

    def test_serve_is_not_built_yet(self) -> None:
        from daemon import serve

        if not still_a_stub(serve.main):
            self.skipTest("serve.py is built (J10)")
        with unittest.mock.patch("sys.stderr"):
            self.assertEqual(serve.main(), 2)


if __name__ == "__main__":
    unittest.main()
