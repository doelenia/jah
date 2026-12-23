#!/usr/bin/env python3
"""CLI: resolve-id.

    resolve-id <id-or-address> [--json]   the path an id (or an address's target) resolves to
    resolve-id --search <query> [--limit N] [--json]
    resolve-id --duplicates [--json]      ids declared more than once (the first wins)

Paths are printed from the Jah root. Read-only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from addresses.grammar import parse_address
from addresses.index import resolve_path, scan_index, search_ids


def _shown(path: Path) -> str:
    from env import repo_root

    try:
        return path.relative_to(repo_root()).as_posix()
    except ValueError:
        return path.as_posix()


def main() -> int:
    parser = argparse.ArgumentParser(prog="resolve-id", description="Resolve a Jah id or address to its path.")
    parser.add_argument("id", nargs="?", help="an instance or page id, or an address (page.x#^k3f9)")
    parser.add_argument("--search", metavar="QUERY", help="list ids whose id or title match")
    parser.add_argument("--limit", type=int, default=20, help="most results for --search (default 20)")
    parser.add_argument("--duplicates", action="store_true", help="list ids declared more than once")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args()

    if args.duplicates:
        scan = scan_index()
        rows = [{"id": i, "kept": _shown(kept), "ignored": _shown(other)} for i, kept, other in scan.duplicates]
        if args.json:
            print(json.dumps({"duplicates": rows, "ids": len({r["id"] for r in rows})}, ensure_ascii=False, indent=2))
        else:
            for row in rows:
                print(f"{row['id']}\n  kept:    {row['kept']}\n  ignored: {row['ignored']}")
            print(f"{len({r['id'] for r in rows})} ids declared more than once ({len(rows)} extra claims).")
        return 0

    if args.search is not None:
        hits = search_ids(args.search, args.limit)
        if args.json:
            print(json.dumps(hits, ensure_ascii=False, indent=2))
        else:
            for hit in hits:
                print(f"{hit['id']}  {hit['title']}  ({hit['type']})  {hit['path']}")
        return 0 if hits else 1

    if not args.id:
        parser.print_usage(sys.stderr)
        return 1
    try:
        address = parse_address(args.id)
    except ValueError as exc:
        print(f"resolve-id: {exc}", file=sys.stderr)
        return 1
    path = resolve_path(address)
    if path is None:
        print(f"resolve-id: {args.id} does not resolve", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"id": args.id, "path": _shown(path)}, ensure_ascii=False))
    else:
        print(_shown(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
