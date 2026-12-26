#!/usr/bin/env python3
"""Link every active skill where agent hosts look for skills (`export-skills`).

For each active skill, `<Jah root>/.claude/skills/<name>` (Claude Code) and
`<Jah root>/.agents/skills/<name>` (Codex) become symlinks to the skill's
folder, written relative to the link so they survive a move of the Jah root.
Both hosts read a symlinked skill folder.

- A draft or deprecated skill is not exported.
- An entry that is not a symlink (a real folder, such as a hand-made host
  skill) is skipped and reported, never overwritten.
- A symlink that already points at the skill is left as it is. One that points
  elsewhere under `users/` (an earlier export) is pointed at the skill again;
  one that points outside `users/` is not Jah's, and is skipped and reported.
- A symlink into `users/` whose name is no longer an active skill (retired,
  renamed, now draft) is removed. Only links are removed, never a folder or a
  file, and never the skill itself.
- A host folder that is itself a symlink, or a file, is skipped and reported.

`JAH_ROOT`, when set, names the Jah root (as for every engine).

    python3 system/engines/cli.py export-skills [--dry-run] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import env
from skills import lib

HOST_DIRS = (".claude/skills", ".agents/skills")  # Claude Code, Codex


@dataclass
class Action:
    action: str  # linked, unchanged, updated, removed, skipped
    entry: str  # from the Jah root
    target: str | None = None  # the link's text
    reason: str | None = None


def _within(path: str, folder: str) -> bool:
    path, folder = os.path.normpath(path), os.path.normpath(folder)
    return path == folder or path.startswith(folder + os.sep)


def _link_points(entry: Path) -> str:
    """Where a symlink points, as an absolute normalized path (not resolved)."""
    raw = os.readlink(entry)
    return os.path.normpath(raw if os.path.isabs(raw) else os.path.join(os.fspath(entry.parent), raw))


def _same(a: str, b: Path) -> bool:
    if os.path.normpath(a) == os.path.normpath(os.fspath(b)):
        return True
    try:
        return Path(a).resolve() == b.resolve()
    except OSError:
        return False


def _ours(points: str, users: Path) -> bool:
    """A link Jah made: it points under `users/` (by its text, or once resolved)."""
    if _within(points, os.fspath(users)):
        return True
    try:
        return _within(os.fspath(Path(points).resolve()), os.fspath(users.resolve()))
    except OSError:
        return False


def plan(root: Path | None = None) -> list[Action]:
    """What export would do, writing nothing."""
    return _run(root, write=False)


def export(root: Path | None = None) -> list[Action]:
    """Make the links; returns what was done."""
    return _run(root, write=True)


def _run(root: Path | None, write: bool) -> list[Action]:
    root = Path(root) if root is not None else env.repo_root()
    users = root / "users"
    skills = lib.find_skills()
    chosen: dict[str, lib.Skill] = {}
    actions: list[Action] = []
    for skill in skills:
        if not skill.active:
            continue
        if skill.name in chosen:
            actions.append(Action("skipped", skill.name, None,
                                  f"name already taken by {lib.rel(chosen[skill.name].path)}; "
                                  f"{lib.rel(skill.path)} is not exported"))
            continue
        chosen[skill.name] = skill

    for host in HOST_DIRS:
        folder = root / host
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            actions.append(Action("skipped", host, None, "not a plain folder (a symlink or a file); nothing linked"))
            continue
        for name, skill in chosen.items():
            entry = folder / name
            shown = f"{host}/{name}"
            text = os.path.relpath(skill.path, folder)
            if entry.is_symlink():
                points = _link_points(entry)
                if _same(points, skill.path):
                    actions.append(Action("unchanged", shown, os.readlink(entry)))
                    continue
                if not _ours(points, users):
                    actions.append(Action("skipped", shown, os.readlink(entry),
                                          "a symlink to somewhere outside users/, not Jah's; left as it is"))
                    continue
                if write:
                    entry.unlink()
                    os.symlink(text, entry, target_is_directory=True)
                actions.append(Action("updated", shown, text))
                continue
            if entry.exists():
                kind = "a folder" if entry.is_dir() else "a file"
                actions.append(Action("skipped", shown, None, f"{kind}, not a symlink; left as it is"))
                continue
            if write:
                folder.mkdir(parents=True, exist_ok=True)
                os.symlink(text, entry, target_is_directory=True)
            actions.append(Action("linked", shown, text))
        if not folder.is_dir():
            continue
        for entry in sorted(folder.iterdir()):
            if entry.name in chosen or not entry.is_symlink():
                continue
            points = _link_points(entry)
            if not _ours(points, users):
                continue
            if write:
                entry.unlink()
            actions.append(Action("removed", f"{host}/{entry.name}", os.readlink(entry) if not write else None,
                                  "no active skill has this name"))
    return actions


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Link every active skill into .claude/skills/ and .agents/skills/ at the Jah root, as symlinks.",
    )
    parser.add_argument("--dry-run", action="store_true", help="say what would change; write nothing")
    parser.add_argument("--json", action="store_true", help="print the actions as JSON")
    args = parser.parse_args()

    root = env.repo_root()
    actions = plan(root) if args.dry_run else export(root)
    if args.json:
        print(json.dumps([asdict(a) for a in actions], ensure_ascii=False, indent=2))
        return 0
    verb = "Would export" if args.dry_run else "Exported"
    exported = sorted({a.entry.rsplit("/", 1)[-1] for a in actions if a.action in ("linked", "unchanged", "updated")})
    print(f"{verb} {len(exported)} active skill(s) into {', '.join(HOST_DIRS)} at {root}")
    for a in actions:
        line = f"  {a.action:<9} {a.entry}"
        if a.target:
            line += f" -> {a.target}"
        if a.reason:
            line += f"  ({a.reason})"
        print(line)
    skipped = [a for a in actions if a.action == "skipped"]
    if skipped:
        print(f"{len(skipped)} entr{'y' if len(skipped) == 1 else 'ies'} skipped; nothing was overwritten.",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
