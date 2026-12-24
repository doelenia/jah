#!/usr/bin/env python3
"""Write prose_before_switch.json: the starter types' prose as it was before the storage switch.

    python3 system/engines/storage/make_prose.py            # from the commit named below
    python3 system/engines/storage/make_prose.py --check    # exit 1 when the file is not what git gives

A maintenance script, run where the repository's history is: migrate-storage
itself never needs git. For each bootstrap type package that existed at
BEFORE, every top-level prose key whose value changed between BEFORE and the
current `system/bootstrap/types/<type>/type.yaml` is recorded with its old
value. `migrate-storage` replaces a principal's value that still equals the
old one with the current bootstrap text, and lists any other for review
(switch-plan §1.2, widened at step 1's integration).

A prose key is a top-level key whose value is text or a list of texts on both
sides, except the structural keys §1.2 changes on its own terms (STRUCTURAL).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

BEFORE = "18a14f8"  # interface/v1 before the storage switch (v0.8.13)
SYSTEM_DIR = Path(__file__).resolve().parents[2]
REPO = SYSTEM_DIR.parent
TYPES = SYSTEM_DIR / "bootstrap" / "types"
OUT = Path(__file__).resolve().parent / "prose_before_switch.json"
STRUCTURAL = frozenset({"id", "extends", "role", "role_default", "optional_fields", "requires_approval"})


def _is_prose(value: object) -> bool:
    return isinstance(value, str) or (isinstance(value, list) and all(isinstance(v, str) for v in value))


def _old(name: str, before: str) -> dict | None:
    result = subprocess.run(["git", "-C", str(REPO), "show", f"{before}:system/bootstrap/types/{name}/type.yaml"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        return None
    data = yaml.safe_load(result.stdout)
    return data if isinstance(data, dict) else None


def build(before: str = BEFORE) -> dict:
    """The table, from git: {"before": commit, "types": {type: {key: old value}}}."""
    types: dict[str, dict] = {}
    for folder in sorted(p for p in TYPES.iterdir() if (p / "type.yaml").is_file()):
        old = _old(folder.name, before)
        if old is None:
            continue  # new in the switch: the migration adds the whole package
        new = yaml.safe_load((folder / "type.yaml").read_text(encoding="utf-8")) or {}
        changed = {}
        for key in old:
            if key in STRUCTURAL or key not in new or old[key] == new[key]:
                continue
            if _is_prose(old[key]) and _is_prose(new[key]):
                changed[key] = old[key]
        if changed:
            types[folder.name] = changed
    return {"before": before, "types": types}


def render(table: dict) -> str:
    return json.dumps(table, indent=1, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="compare with the file instead of writing it")
    parser.add_argument("--before", default=BEFORE)
    args = parser.parse_args(argv)
    text = render(build(args.before))
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.is_file() else ""
        if current != text:
            print(f"{OUT.name} is not what {args.before} and the current bootstrap give; run make_prose.py", file=sys.stderr)
            return 1
        print(f"{OUT.name} is current")
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"Wrote {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
