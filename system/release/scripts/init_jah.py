#!/usr/bin/env python3
"""Initialize a new Jah principal from system/bootstrap/."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import yaml


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def rewrite_yaml_ids(path: Path, principal_id: str) -> None:
    if not path.is_file():
        return
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return
    file_id = str(data.get("id") or "")
    if file_id.endswith(".seed"):
        data["id"] = file_id.replace(".seed", f".{principal_id}")
    path.write_text(yaml.dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def seed_tree(src: Path, dst: Path) -> None:
    """Copy src into dst, adding only files that are missing. Never deletes or overwrites.

    Seeded folders such as personal/now/ and personal/pages/ hold the principal's
    own writing once used, so a re-run (even with --force) must not remove it.
    """
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.rglob("*"):
        target = dst / item.relative_to(src)
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap a Jah principal.")
    parser.add_argument("principal_id", help="e.g. katakuchi")
    parser.add_argument("--force", action="store_true", help="Overwrite existing principal")
    args = parser.parse_args()

    root = repo_root()
    principal_id = args.principal_id.strip()
    principal_dir = root / "users" / principal_id
    registry_path = principal_dir / "registry.yaml"

    if registry_path.is_file() and not args.force:
        print(f"Error: principal already exists: {principal_dir}", file=sys.stderr)
        return 1

    bootstrap = root / "system" / "bootstrap"
    if not bootstrap.is_dir():
        print("Error: system/bootstrap/ not found", file=sys.stderr)
        return 1

    principal_dir.mkdir(parents=True, exist_ok=True)

    types_src = bootstrap / "types"
    types_dst = principal_dir / "types"
    if types_dst.exists():
        shutil.rmtree(types_dst)
    shutil.copytree(types_src, types_dst)

    seed_registry = bootstrap / "registry.seed.yaml"
    reg_data = yaml.safe_load(seed_registry.read_text(encoding="utf-8"))
    reg_data["id"] = f"registry.{principal_id}"
    registry_path.write_text(yaml.dump(reg_data, sort_keys=False, allow_unicode=True), encoding="utf-8")

    seed_instance = bootstrap / "principal.seed" / "instance.yaml"
    instance_data = yaml.safe_load(seed_instance.read_text(encoding="utf-8"))
    instance_data["id"] = f"principal.{principal_id}"
    instance_data["name"] = principal_id
    (principal_dir / "instance.yaml").write_text(
        yaml.dump(instance_data, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )

    # Folders seeded beside the principal instance (e.g. activity/README.md).
    principal_seed = bootstrap / "principal.seed"
    for item in principal_seed.iterdir():
        if item.name == "instance.yaml":
            continue
        dst = principal_dir / item.name
        if item.is_dir():
            seed_tree(item, dst)
        elif item.is_file() and not dst.is_file():
            shutil.copy2(item, dst)

    personal_dir = principal_dir / "personal"
    personal_dir.mkdir(exist_ok=True)
    personal_seed = bootstrap / "personal.seed"
    personal_instance = personal_dir / "instance.yaml"
    if not personal_instance.is_file():
        seed_personal_instance = personal_seed / "instance.yaml"
        if seed_personal_instance.is_file():
            shutil.copy2(seed_personal_instance, personal_instance)
        else:
            personal_instance.write_text(
                f"id: personal.main\ntype: personal\nname: Personal\n",
                encoding="utf-8",
            )

    if personal_seed.is_dir():
        for item in personal_seed.iterdir():
            if item.name == "instance.yaml":
                continue
            dst = personal_dir / item.name
            if item.is_dir():
                seed_tree(item, dst)
            elif item.is_file() and not dst.is_file():
                shutil.copy2(item, dst)

    (principal_dir / "projects").mkdir(exist_ok=True)

    kb_src = bootstrap / "knowledge-base"
    kb_dst = principal_dir / "knowledge-base"
    if kb_src.is_dir():
        copy_tree(kb_src, kb_dst)
        rewrite_yaml_ids(kb_dst / "topics.yaml", principal_id)
        rewrite_yaml_ids(kb_dst / "index.yaml", principal_id)
        rewrite_yaml_ids(kb_dst / "instance.yaml", principal_id)

    jah_yaml = root / "jah.yaml"
    jah_yaml.write_text(f"active_principal: {principal_id}\n", encoding="utf-8")

    print(f"Initialized principal: users/{principal_id}/")
    print(f"Wrote jah.yaml with active_principal: {principal_id}")
    print("Next: create a project and run:")
    print("  python3 system/engines/cli.py validate-knowledge")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
