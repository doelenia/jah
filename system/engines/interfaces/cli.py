#!/usr/bin/env python3
"""CLI: resolve-interface, list-actions.

    resolve-interface <path-or-id> [--json]   the interface that opens an instance, and its alternatives
    list-actions <path-or-id> [--json]        the workflows that are an instance's buttons

A target is an id or address, or a path: absolute, from the working folder,
from the Jah root or from the principal root. Read-only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from addresses.index import path_for
from interfaces.lib import actions_for, resolve_interface


def _shown(path: Path) -> str:
    from env import repo_root

    try:
        return path.relative_to(repo_root()).as_posix()
    except ValueError:
        return path.as_posix()


def _target(prog: str, description: str) -> tuple[argparse.Namespace, Path | None]:
    parser = argparse.ArgumentParser(prog=prog, description=description)
    parser.add_argument("target", help="a path, an instance or page id, or an address")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args()
    path = path_for(args.target)
    if path is None:
        print(f"{prog}: {args.target} is not a path or id in this Jah", file=sys.stderr)
    return args, path


def resolve_main() -> int:
    """`resolve-interface <path>`: the interface that opens an instance, and its alternatives."""
    args, path = _target("resolve-interface", "Which interface opens an instance.")
    if path is None:
        return 1
    resolved = resolve_interface(path)
    if resolved is None:
        print(f"resolve-interface: no interface shows {_shown(path)}", file=sys.stderr)
        return 1
    if args.json:
        out = {"target": _shown(path), "id": resolved.interface_id, "renderer": resolved.renderer,
               "path": _shown(resolved.path), "alternatives": resolved.alternatives}
        if resolved.options:
            out["options"] = resolved.options
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    options = f" {json.dumps(resolved.options, ensure_ascii=False)}" if resolved.options else ""
    print(f"{resolved.interface_id} ({resolved.renderer}){options}")
    if resolved.alternatives:
        alts = ", ".join(f"{a['id']} ({a['renderer']})" for a in resolved.alternatives)
        print(f"alternatives: {alts}")
    return 0


def actions_main() -> int:
    """`list-actions <path>`: the workflows that are an instance's buttons."""
    args, path = _target("list-actions", "The workflows that are an instance's buttons.")
    if path is None:
        return 1
    actions = actions_for(path)
    if args.json:
        print(json.dumps(actions, ensure_ascii=False, indent=2))
        return 0
    if not actions:
        print(f"no workflows operate on {_shown(path)}")
        return 0
    for action in actions:
        inputs = f" (inputs: {', '.join(map(str, action['inputs']))})" if isinstance(action.get("inputs"), list) else ""
        print(f"{action['id']}  {action['name']}{inputs}")
    return 0


if __name__ == "__main__":
    raise SystemExit(resolve_main())
