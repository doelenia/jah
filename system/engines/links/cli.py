#!/usr/bin/env python3
"""list-items and rebuild-links: what is linked to a context.

    list-items <context> [--type <type>] [--json]
    rebuild-links [<context>]

`list-items` reads the `in` fields live (`layout.linked_items`); on the old
layout it reads membership from the old fields or by place. `rebuild-links`
rewrites each context's generated `items.yaml` (`layout.refresh_items`); a
file that already says the same is left as it is. `<context>` is a context
id, a project name or a path. Protocol: system/agent/storage_rules.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import env
import layout


def _rel(path: Path) -> str:
    try:
        return path.relative_to(env.repo_root()).as_posix()
    except ValueError:
        return path.as_posix()


def _context(ref: str) -> tuple[str, Path] | None:
    found = layout.resolve_context(ref)
    if found is None:
        print(f"Error: no context matches {ref!r} (a context id, a project name or a path).", file=sys.stderr)
    return found


def list_main() -> int:
    parser = argparse.ArgumentParser(
        prog="list-items", description="Everything linked to a context, read live from the `in` fields.")
    parser.add_argument("context", help="context id (project.demo, personal.main), project name or path")
    parser.add_argument("--type", dest="type_key", help="only this item type (and its subtypes)")
    parser.add_argument("--json", action="store_true", help="print {context, path, items} as JSON")
    args = parser.parse_args()

    found = _context(args.context)
    if found is None:
        return 1
    context_id, path = found
    linked = layout.linked_items(context_id, args.type_key)
    if args.json:
        print(json.dumps({"context": context_id, "path": _rel(path), "items": linked},
                         indent=2, ensure_ascii=False))
        return 0
    total = sum(len(entries) for entries in linked.values())
    print(f"{context_id} ({_rel(path)}): {total} linked item(s)")
    for type_key, entries in linked.items():
        print(f"\n{type_key} ({len(entries)})")
        for entry in entries:
            title = f"  {entry['title']}" if entry.get("title") else ""
            print(f"  {entry['id']}  {entry['path']}{title}")
    return 0


def rebuild_main() -> int:
    parser = argparse.ArgumentParser(
        prog="rebuild-links", description="Rewrite the generated items.yaml of one context, or of every context.")
    parser.add_argument("context", nargs="?", help="context id, project name or path (default: every context)")
    args = parser.parse_args()

    if layout.version() != "v1":
        print("Nothing to rebuild: this Jah is on the old layout (v0), which has no items.yaml.")
        return 0
    context_id = None
    if args.context:
        found = _context(args.context)
        if found is None:
            return 1
        context_id = found[0]
    written = layout.refresh_items(context_id)
    for path in written:
        print(f"rebuilt {_rel(path)}")
    print(f"{len(written)} items.yaml rewritten; the others were already current.")
    return 0


if __name__ == "__main__":
    raise SystemExit(list_main())
