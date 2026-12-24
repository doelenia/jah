#!/usr/bin/env python3
"""Initialize a new Jah principal from system/bootstrap/.

Writes `users/<id>/` in the layout of `system/agent/storage_rules.md`:

    instance.yaml   type principal, system_version, fields personal, projects, items, setup
    personal/       the personal context: instance.yaml, profile.md, documents/, items.yaml
    projects/       the projects directory (empty)
    items/          one home per item type (sessions, tasks, pages, sources, issues, knowledge, activity)
    setup/          registry.yaml, types/, interfaces/, workflows/, rules/, preferences/,
                    connectors/, moved.yaml, migrations/

Where each folder goes is read from the seeds' declarations: `<field>.seed/` is copied
to the `storage` its field declares in `principal.seed/instance.yaml`, and the setup
seed's `registry` and `types` fields say where `registry.seed.yaml` and `types/` go.

Safety:
- refuses when `users/<id>/instance.yaml` exists: it never touches a principal;
- writes only files that are missing, with exclusive create: it never overwrites or
  deletes anything, so a run cut short can be run again;
- writes the principal's `instance.yaml` last, so it exists only when the rest does;
- writes `jah.yaml` only when there is none.

`JAH_ROOT`, when set, names the Jah root to write into (as for the engines). The seeds
and `system_version` always come from the `system/` this script belongs to. `JAH_NOW`,
when set, is the time written into the generated `items.yaml`.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml

PRINCIPAL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
SEED_ID = re.compile(r"^(?P<head>\s*id:\s*)(?P<q>[\"']?)(?P<base>[A-Za-z0-9_.-]+)\.seed(?P=q)\s*$", re.M)
SKIP_NAMES = {".DS_Store", "__pycache__"}
KEEP_FILE = ".gitkeep"


def system_dir() -> Path:
    return Path(__file__).resolve().parents[2]


def jah_root() -> Path:
    override = os.environ.get("JAH_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    return system_dir().parent


def now_text() -> str:
    raw = os.environ.get("JAH_NOW")
    if raw:
        text = raw.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        value = datetime.fromisoformat(text)
        if value.tzinfo is None:
            value = value.astimezone()
    else:
        value = datetime.now().astimezone()
    return value.isoformat(timespec="seconds")


def load_yaml(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def field_storage(fields: dict, name: str) -> str:
    spec = fields.get(name)
    storage = spec.get("storage") if isinstance(spec, dict) else None
    if not storage:
        raise SystemExit(f"Error: seed declares no storage for field '{name}'")
    return str(storage)


def rewrite_seed_ids(text: str, principal_id: str) -> str:
    """`id: <x>.seed` becomes `id: <x>.<principal>`; every other line is kept as written."""
    return SEED_ID.sub(lambda m: f"{m.group('head')}{m.group('base')}.{principal_id}", text)


class Plan:
    """Files and folders to write, collected before anything touches the disk."""

    def __init__(self) -> None:
        self.files: dict[Path, bytes] = {}
        self.dirs: list[Path] = []

    def add_file(self, target: Path, data: bytes) -> None:
        if target in self.files:
            raise SystemExit(f"Error: two seeds write the same file: {target}")
        self.files[target] = data

    def add_dir(self, target: Path) -> None:
        if target not in self.dirs:
            self.dirs.append(target)

    def add_tree(self, src: Path, dst: Path, principal_id: str) -> None:
        """Every file of `src` under `dst`; `.gitkeep` marks a folder and is not copied."""
        for item in sorted(src.rglob("*")):
            rel = item.relative_to(src)
            if any(part in SKIP_NAMES for part in rel.parts):
                continue
            target = dst / rel
            if item.is_dir():
                self.add_dir(target)
            elif item.name == KEEP_FILE:
                self.add_dir(target.parent)
            elif item.is_file():
                data = item.read_bytes()
                if item.suffix in (".yaml", ".yml"):
                    data = rewrite_seed_ids(data.decode("utf-8"), principal_id).encode("utf-8")
                self.add_file(target, data)


def principal_instance_text(seed: Path, principal_id: str, version: str) -> str:
    text = rewrite_seed_ids(seed.read_text(encoding="utf-8"), principal_id)
    text, names = re.subn(r"^name:.*$", f"name: {principal_id}", text, count=1, flags=re.M)
    text, versions = re.subn(r"^system_version:.*$", f'system_version: "{version}"', text, count=1, flags=re.M)
    if names != 1 or versions != 1:
        raise SystemExit("Error: principal.seed/instance.yaml needs a top-level name and system_version")
    return text


def items_list_text(context_id: str) -> str:
    """The generated list of what is linked to a context. A new principal has no items yet."""
    return (
        "# Generated from the `in` fields. Jah rebuilds it; never edit by hand.\n"
        f"context: {context_id}\n"
        f'rebuilt: "{now_text()}"\n'
    )


def build_plan(bootstrap: Path, principal_dir: Path, principal_id: str) -> tuple[Plan, Path, str]:
    plan = Plan()
    principal_seed = bootstrap / "principal.seed" / "instance.yaml"
    fields = load_yaml(principal_seed).get("fields") or {}
    if not isinstance(fields, dict) or not fields:
        raise SystemExit("Error: principal.seed/instance.yaml declares no fields")

    # Each declared field of the principal is seeded from <field>.seed/, if there is one.
    targets: dict[str, Path] = {}
    for name in fields:
        target = principal_dir / field_storage(fields, name).rstrip("/")
        targets[name] = target
        seed_dir = bootstrap / f"{name}.seed"
        if seed_dir.is_dir():
            plan.add_tree(seed_dir, target, principal_id)
        else:
            plan.add_dir(target)

    # The setup seed says where the registry and the type packages go.
    setup_dir = targets.get("setup")
    if setup_dir is None:
        raise SystemExit("Error: principal.seed declares no setup field")
    setup_fields = load_yaml(bootstrap / "setup.seed" / "instance.yaml").get("fields") or {}
    registry = (bootstrap / "registry.seed.yaml").read_text(encoding="utf-8")
    plan.add_file(
        setup_dir / field_storage(setup_fields, "registry"),
        rewrite_seed_ids(registry, principal_id).encode("utf-8"),
    )
    plan.add_tree(bootstrap / "types", setup_dir / field_storage(setup_fields, "types").rstrip("/"), principal_id)

    # Every folder field the seeds declare exists, empty if need be.
    for instance in [t for t in plan.files if t.name == "instance.yaml"]:
        data = yaml.safe_load(plan.files[instance].decode("utf-8")) or {}
        if str(data.get("type") or "") not in ("items", "setup", "personal", "project"):
            continue
        for spec in (data.get("fields") or {}).values():
            storage = spec.get("storage") if isinstance(spec, dict) else None
            if storage and str(storage).endswith("/"):
                plan.add_dir(instance.parent / str(storage).rstrip("/"))

    # Each context's generated items.yaml (its derived field). Here: personal.
    personal_dir = targets.get("personal")
    if personal_dir is not None:
        personal_file = personal_dir / "instance.yaml"
        personal = yaml.safe_load(plan.files[personal_file].decode("utf-8")) or {}
        for spec in (personal.get("fields") or {}).values():
            if isinstance(spec, dict) and spec.get("derived") and spec.get("storage"):
                plan.add_file(personal_dir / str(spec["storage"]), items_list_text(str(personal["id"])).encode("utf-8"))

    version_file = system_dir() / "release" / "VERSION"
    version = version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else "0.0.0"
    return plan, principal_seed, version


def write_plan(plan: Plan, principal_dir: Path) -> tuple[list[Path], list[Path]]:
    written: list[Path] = []
    kept: list[Path] = []
    for target in plan.dirs:
        target.mkdir(parents=True, exist_ok=True)
    for target, data in plan.files.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(target, "xb") as handle:
                handle.write(data)
        except FileExistsError:
            kept.append(target.relative_to(principal_dir))
            continue
        written.append(target.relative_to(principal_dir))
    return written, kept


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Bootstrap a new Jah principal. Refuses if the principal exists; never overwrites or deletes."
    )
    parser.add_argument("principal_id", help="e.g. katakuchi (letters, digits, - and _)")
    args = parser.parse_args()

    principal_id = args.principal_id.strip()
    if not PRINCIPAL_ID.match(principal_id):
        print(f"Error: principal id must be letters, digits, '-' or '_': {principal_id!r}", file=sys.stderr)
        return 2

    bootstrap = system_dir() / "bootstrap"
    if not bootstrap.is_dir():
        print(f"Error: bootstrap kit not found: {bootstrap}", file=sys.stderr)
        return 1

    root = jah_root()
    principal_dir = root / "users" / principal_id
    principal_file = principal_dir / "instance.yaml"
    if principal_file.exists() or principal_file.is_symlink():
        print(
            f"Error: principal already exists: {principal_file}\n"
            "init_jah.py never changes an existing principal. Nothing was written.",
            file=sys.stderr,
        )
        return 1

    plan, principal_seed, version = build_plan(bootstrap, principal_dir, principal_id)
    written, kept = write_plan(plan, principal_dir)

    # Last: the principal instance, the mark that the tree is complete.
    principal_dir.mkdir(parents=True, exist_ok=True)
    with open(principal_file, "x", encoding="utf-8") as handle:
        handle.write(principal_instance_text(principal_seed, principal_id, version))
    written.append(principal_file.relative_to(principal_dir))

    # Now that the tree is complete, the generated items lists say what the seeds link
    # to each context (personal's lists the seeded rule).
    sys.path.insert(0, str(system_dir() / "engines"))
    import layout  # noqa: E402  (system/engines is not on the path until here)

    layout.refresh_items(principal=principal_id)

    print(f"Initialized principal: users/{principal_id}/ (system_version {version}, {len(written)} files)")
    if kept:
        print(f"  {len(kept)} file(s) were already there and were left as they are, e.g. {kept[0]}")

    jah_yaml = root / "jah.yaml"
    if not jah_yaml.exists():
        with open(jah_yaml, "x", encoding="utf-8") as handle:
            handle.write(f"active_principal: {principal_id}\n")
        print(f"Wrote jah.yaml with active_principal: {principal_id}")
    else:
        active = (yaml.safe_load(jah_yaml.read_text(encoding="utf-8")) or {}).get("active_principal")
        if active != principal_id:
            print(f"jah.yaml names {active!r}; set active_principal: {principal_id} there to work as this principal.")

    print("Next:")
    print("  python3 system/engines/cli.py validate-registry")
    print("  python3 system/engines/cli.py validate-structure")
    print('  python3 system/engines/cli.py new-session personal.main "First session"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
