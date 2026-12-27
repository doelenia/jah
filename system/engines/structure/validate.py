#!/usr/bin/env python3
"""Validate structural parity — baseline fields, grown fields, disk layout — and, on the new
layout, the placement rule (switch-plan §1.1, `system/agent/storage_rules.md`).

On every layout: each container or context instance has its type's required baseline fields,
grown fields of known types, declared storage on disk (directory fields with an instance.yaml
whose content_type matches), and nothing undeclared at its root. Each directory whose
`content_type` is page holds only `*.md` pages, `files/`, `instance.yaml` and `README.md` at
its root (images only under `files/`); every page but `README.md` has frontmatter with `id`,
`type: page`, `title` and `created`; and page ids are unique across those directories.

On the new layout (`layout.version() == "v1"`) also:
- no context declares an instance of an item type (a collection, a list, or a single field);
- each item type has at most one home;
- every item not declared by an owner sits in its type's home (what a session's
  folder or a type package holds is theirs and not checked);
- a session names exactly one context in `in`;
- every `in` names a declared context;
- context folder names (the session slugs) are unique;
- every context's derived `items.yaml` is current (`rebuild-links` rewrites it).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml

import layout
from env import (
    active_principal,
    extends_chain,
    load_registry,
    principal_root,
    resolve_type_key,
    type_dir,
)

CONTAINER_TYPES = frozenset({"project", "personal", "principal", "type_package"})
CONTAINER_ROLES = frozenset({"container", "context"})
DIRECTORY_TYPES = frozenset({"directory", "type.directory"})
# Never walked into while looking for item instances (as in the id index).
PRUNED_NAMES = frozenset({"node_modules", ".next", ".venv", ".git", "__pycache__"})


def load_yaml(path: Path) -> dict:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def merged_baseline_fields(type_name: str, principal: str, registry: dict) -> dict:
    """Merge container baseline fields from type extends chain."""
    key = resolve_type_key(type_name, registry)
    merged: dict = {}
    for chain_key in extends_chain(key, principal):
        tdir = type_dir(chain_key, principal)
        if not tdir:
            continue
        data = load_yaml(tdir / "type.yaml")
        baseline = data.get("fields")
        if isinstance(baseline, dict):
            merged.update(baseline)
    return merged


def is_container_type(type_name: str, principal: str, registry: dict) -> bool:
    if type_name in CONTAINER_TYPES:
        return True
    key = resolve_type_key(type_name, registry)
    tdir = type_dir(key, principal)
    if not tdir:
        return False
    data = load_yaml(tdir / "type.yaml")
    return data.get("role") in CONTAINER_ROLES


def instance_field_keys(fields: object) -> set[str]:
    if not isinstance(fields, dict):
        return set()
    return set(fields.keys())


def field_storage(field: object) -> str | None:
    if isinstance(field, dict):
        storage = field.get("storage")
        return str(storage) if storage else None
    if isinstance(field, list) and field:
        first = field[0]
        if isinstance(first, dict):
            storage = first.get("storage")
            return str(storage) if storage else None
    return None


def field_type_name(field: object) -> str | None:
    if isinstance(field, dict):
        t = field.get("type")
        return str(t) if t else None
    if isinstance(field, list) and field:
        first = field[0]
        if isinstance(first, dict):
            t = first.get("type")
            return str(t) if t else None
    return None


def field_content_type(field: object) -> str | None:
    if isinstance(field, dict):
        ct = field.get("content_type")
        return str(ct) if ct else None
    return None


def top_level_name(storage: str) -> str:
    return storage.rstrip("/").split("/")[0]


def declared_roots(instance_fields: dict) -> set[str]:
    roots: set[str] = set()
    for _name, spec in instance_fields.items():
        storage = field_storage(spec)
        if storage:
            roots.add(top_level_name(storage))
    return roots


def resolve_field_type(type_name: str, registry: dict) -> bool:
    if type_name in ("scalar", "document"):
        return True
    key = resolve_type_key(type_name.replace("type.", ""), registry)
    types = registry.get("types") or {}
    return key in types


def validate_container_instance(
    instance_path: Path,
    root: Path,
    principal: str,
    registry: dict,
    issues: list[str],
) -> None:
    meta = load_yaml(instance_path)
    type_name = meta.get("type")
    if not type_name or not is_container_type(str(type_name), principal, registry):
        return

    rel = instance_path.relative_to(root)
    instance_fields = meta.get("fields") or {}
    if not isinstance(instance_fields, dict):
        issues.append(f"WARN: {rel} fields block is not a mapping")
        return

    baseline = merged_baseline_fields(str(type_name), principal, registry)
    present = instance_field_keys(instance_fields)

    for bname, bspec in baseline.items():
        if not isinstance(bspec, dict):
            continue
        if bspec.get("optional"):
            continue
        if bname not in present:
            issues.append(f"WARN: {rel} missing required baseline field '{bname}'")

    for fname, fspec in instance_fields.items():
        if fname in baseline:
            continue
        tname = field_type_name(fspec)
        if tname and not resolve_field_type(tname, registry):
            issues.append(f"WARN: {rel} grown field '{fname}' has unknown type '{tname}'")

    container_dir = instance_path.parent
    for fname, fspec in instance_fields.items():
        storage = field_storage(fspec)
        if not storage:
            continue
        target = container_dir / storage
        if not target.exists():
            if isinstance(fspec, dict) and fspec.get("derived"):
                continue  # a derived file (items.yaml): the currency check below reports it
            issues.append(f"WARN: {rel} field '{fname}' storage missing: {storage}")

        ftype = field_type_name(fspec)
        ct = field_content_type(fspec)
        if ftype in ("directory", "type.directory") or ct:
            if storage.endswith("/"):
                dir_instance = container_dir / storage / "instance.yaml"
                if not dir_instance.is_file():
                    issues.append(
                        f"WARN: {rel} directory field '{fname}' missing instance.yaml at {storage}"
                    )
                else:
                    dir_meta = load_yaml(dir_instance)
                    declared_ct = ct or field_content_type(
                        baseline.get(fname) if isinstance(baseline.get(fname), dict) else {}
                    )
                    actual_ct = dir_meta.get("content_type")
                    if declared_ct and actual_ct and str(declared_ct) != str(actual_ct):
                        issues.append(
                            f"WARN: {rel} field '{fname}' content_type mismatch: "
                            f"parent={declared_ct} dir={actual_ct}"
                        )

    declared = declared_roots(instance_fields)
    if container_dir.is_dir():
        for entry in container_dir.iterdir():
            if entry.name.startswith("."):
                continue
            if entry.name == "instance.yaml":
                continue
            if entry.name not in declared:
                if type_name == "project" and entry.name in declared:
                    continue
                issues.append(
                    f"WARN: {rel} orphan at root: '{entry.name}' not declared in fields"
                )


# ---------------------------------------------------------------- the placement rule (v1)


def _ids(value: object) -> list[str]:
    if value is None:
        return []
    items = list(value.keys()) if isinstance(value, dict) else list(value) if isinstance(value, (list, tuple)) else [value]
    return [str(i).strip() for i in items if isinstance(i, (str, int, float)) and str(i).strip()]


def _frontmatter(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            if fh.readline().strip() != "---":
                return {}
            lines = []
            for line in fh:
                if line.strip() == "---":
                    break
                lines.append(line)
            else:
                return {}
        data = yaml.safe_load("".join(lines))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _read_mapping(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _within(path: Path, folder: Path | None) -> bool:
    return folder is not None and (path == folder or folder in path.parents)


class Placement:
    """The v1 checks of the placement rule, over one principal."""

    def __init__(self, root: Path, principal: str, registry: dict) -> None:
        self.root = root
        self.principal = principal
        self.registry = registry
        self.issues: list[str] = []
        self._homes: dict[str, Path | None] = {}
        self.containers = [p for p in (layout.items_root(principal=principal), layout.setup_root(principal=principal)) if p]
        self.contexts = layout.contexts()
        self.context_ids = {cid for cid, _ in self.contexts}

    def rel(self, path: Path) -> str:
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:
            return str(path)

    def key(self, type_name: object) -> str:
        return resolve_type_key(str(type_name or "").strip().removeprefix("type."), self.registry)

    def home(self, type_name: object) -> Path | None:
        """The type's home (None: not an item type)."""
        key = self.key(type_name)
        if key not in self._homes:
            self._homes[key] = layout.store_for(key) if key else None
        return self._homes[key]

    def is_session(self, type_name: object) -> bool:
        return "session" in extends_chain(self.key(type_name), self.principal)

    # -- each item type has at most one home
    def check_homes(self) -> None:
        seen: dict[str, list[str]] = {}
        for container in self.containers:
            for fname, spec in (load_yaml(container / "instance.yaml").get("fields") or {}).items():
                if not isinstance(spec, dict) or not isinstance(spec.get("storage"), str):
                    continue
                rel = spec["storage"].strip().strip("/")
                if not rel or "/" in rel:
                    continue
                content_type = spec.get("content_type") or load_yaml(container / rel / "instance.yaml").get("content_type")
                if content_type:
                    seen.setdefault(self.key(content_type), []).append(f"{self.rel(container / rel)}/")
        for key, places in seen.items():
            if len(places) > 1:
                self.issues.append(f"WARN: item type '{key}' has {len(places)} homes: {', '.join(places)}")

    # -- a context declares no instance of an item type
    def check_contexts(self) -> None:
        for cid, cpath in self.contexts:
            rel = self.rel(cpath / "instance.yaml")
            for fname, spec in (load_yaml(cpath / "instance.yaml").get("fields") or {}).items():
                if isinstance(spec, list):
                    kinds = sorted({self.key(i.get("type")) for i in spec
                                    if isinstance(i, dict) and i.get("type") and self.home(i.get("type"))})
                    for kind in kinds:
                        self.issues.append(
                            f"WARN: {rel} context {cid} declares '{fname}', a list of item type '{kind}' "
                            f"(items live in their home: {self.rel(self.home(kind))}/)")
                    continue
                if not isinstance(spec, dict) or spec.get("derived"):
                    continue
                storage = spec.get("storage")
                content_type = spec.get("content_type")
                if not content_type and isinstance(storage, str):
                    folder = cpath / storage.strip().strip("/")
                    ddata = load_yaml(folder / "instance.yaml")
                    if str(ddata.get("type") or "") in DIRECTORY_TYPES:
                        content_type = ddata.get("content_type")
                ftype = str(spec.get("type") or "")
                if content_type and self.home(content_type):
                    self.issues.append(
                        f"WARN: {rel} context {cid} declares '{fname}', a collection of item type "
                        f"'{self.key(content_type)}' (items live in their home: {self.rel(self.home(content_type))}/)")
                elif ftype and ftype not in DIRECTORY_TYPES and self.home(ftype):
                    self.issues.append(
                        f"WARN: {rel} context {cid} declares '{fname}', an instance of item type "
                        f"'{self.key(ftype)}' (items live in their home: {self.rel(self.home(ftype))}/)")

    # -- context folder names are unique
    def check_slugs(self) -> None:
        by_name: dict[str, list[str]] = {}
        for cid, cpath in self.contexts:
            by_name.setdefault(cpath.name, []).append(f"{cid} ({self.rel(cpath)})")
        for name, found in sorted(by_name.items()):
            if len(found) > 1:
                self.issues.append(f"WARN: context folder name '{name}' is not unique: {', '.join(found)}")

    # -- every items.yaml is current
    def check_items_files(self) -> None:
        for path in layout.stale_items():
            self.issues.append(f"WARN: {self.rel(path)} is out of date (run rebuild-links)")

    # -- items: placement, sessions, `in`
    def instances(self):
        """(path, data) of every typed instance under the principal: folders with an instance.yaml,
        YAML files with `id` and `type`, markdown files with `id` and `type` in their frontmatter."""
        for dirpath, dirnames, filenames in os.walk(self.root):
            folder = Path(dirpath)
            if folder != self.root and ".git" in dirnames + filenames:
                dirnames[:] = []
                continue
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in PRUNED_NAMES)
            for name in sorted(filenames):
                path = folder / name
                if name == "instance.yaml":
                    if folder != self.root:
                        data = _read_mapping(path)
                        if data.get("type"):
                            yield folder, data
                elif name.endswith((".yaml", ".yml")):
                    data = _read_mapping(path)
                    if data.get("id") and data.get("type"):
                        yield path, data
                elif name.endswith(".md"):
                    data = _frontmatter(path)
                    if data.get("id") and data.get("type"):
                        yield path, data

    def check_items(self) -> None:
        # What a session's folder holds is its history (never rewritten, Q6), and what a type
        # package holds is its own (templates, starter interfaces): placement is not checked there.
        held = [p for p in (layout.store_named("types", principal=self.principal),) if p is not None]
        for path, data in self.instances():
            if any(path != h and _within(path, h) for h in held):
                continue
            rel = self.rel(path)
            type_name = data.get("type")
            if self.is_session(type_name) and path.is_dir():
                held.append(path)
            if "in" in data:
                for cid in _ids(data.get("in")):
                    if cid not in self.context_ids:
                        self.issues.append(f"WARN: {rel} `in` names '{cid}', which is not a declared context")
            if self.is_session(type_name):
                named = _ids(data.get("in"))
                if "in" not in data or not named:
                    self.issues.append(f"WARN: {rel} session names no context in `in` (exactly one)")
                elif len(named) > 1:
                    self.issues.append(f"WARN: {rel} session names {len(named)} contexts in `in` (exactly one)")
            home = self.home(type_name)
            if home is None:
                continue
            owner = layout.owner_of(path)
            if owner is None:
                self.issues.append(
                    f"WARN: {rel} ({self.key(type_name)}) is not declared by an owner and is not in its "
                    f"type's home {self.rel(home)}/")
            elif any(owner[1] == c for c in self.containers) and not _within(path, home):
                self.issues.append(
                    f"WARN: {rel} ({self.key(type_name)}) sits in {owner[0]}, not in its type's home {self.rel(home)}/")

    def run(self) -> list[str]:
        self.check_homes()
        self.check_contexts()
        self.check_slugs()
        self.check_items()
        self.check_items_files()
        return self.issues


def validate_placement(root: Path, principal: str, registry: dict) -> list[str]:
    """The placement rule's issues on the new layout ([] on the old one)."""
    if layout.version(principal=principal) != "v1":
        return []
    return Placement(root, principal, registry).run()


# ---------------------------------------------------------------- page folders (both layouts)

PAGE_FOLDER_ENTRIES = ("files", "instance.yaml", "README.md")  # beside the pages (`*.md`)
PAGE_FIELDS = ("id", "type", "title", "created")
IMAGE_SUFFIXES = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".heif", ".svg", ".bmp", ".tif", ".tiff", ".avif",
})
_FAST_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _is_page_type(type_name: object, principal: str, registry: dict) -> bool:
    key = resolve_type_key(str(type_name or "").strip().removeprefix("type."), registry)
    return bool(key) and "page" in extends_chain(key, principal)


def page_folders(instance_paths: list[Path], principal: str, registry: dict) -> list[Path]:
    """The directories whose `content_type` is page (or a subtype), from their instance.yaml files."""
    found: list[Path] = []
    for path in instance_paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "content_type" not in text:
            continue
        try:
            data = yaml.load(text, Loader=_FAST_LOADER)  # a safe loader: plain data only
        except yaml.YAMLError:
            continue
        if not isinstance(data, dict) or str(data.get("type") or "") not in DIRECTORY_TYPES:
            continue
        if data.get("content_type") and _is_page_type(data["content_type"], principal, registry):
            found.append(path.parent)
    return found


def _page_frontmatter(path: Path) -> dict | None | str:
    """A page file's frontmatter: a mapping, None when it has none, or an error message."""
    from pages.lib import load_yaml, split_frontmatter

    try:
        with open(path, "rb") as fh:
            head = fh.read(65536)
    except OSError as error:
        return f"cannot be read ({error.strerror or error})"
    _, yaml_text, _ = split_frontmatter(head.decode("utf-8", errors="replace"))
    if yaml_text is None:
        return None
    try:
        data = load_yaml(yaml_text)
    except yaml.YAMLError:
        return "has frontmatter that is not valid YAML"
    return data if isinstance(data, dict) else "has frontmatter that is not a mapping"


def _is_iso_time(value: object) -> bool:
    from datetime import date, datetime

    if isinstance(value, (date, datetime)):
        return True
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    text = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def validate_page_folders(root: Path, folders: list[Path], principal: str, registry: dict) -> list[str]:
    """Page folders hold pages: only `*.md`, `files/`, `instance.yaml` and `README.md` at the root
    (images only under `files/`); every page but `README.md` has frontmatter with `id`, `type: page`,
    `title` and `created`; page ids are unique across every page folder."""
    issues: list[str] = []
    first_seen: dict[str, str] = {}

    def rel(path: Path) -> str:
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            return str(path)

    for folder in folders:
        try:
            entries = sorted(folder.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        where = rel(folder)
        for entry in entries:
            name = entry.name
            if name.startswith("."):
                continue
            if name in PAGE_FOLDER_ENTRIES:
                if name == "files" and not entry.is_dir():
                    issues.append(f"WARN: {where}/ page folder has a file 'files' where its files/ folder goes")
                continue
            if entry.is_dir():
                issues.append(f"WARN: {where}/ page folder holds '{name}/' (only *.md pages, files/, "
                              "instance.yaml and README.md belong at its root)")
                continue
            if entry.suffix.lower() in IMAGE_SUFFIXES:
                issues.append(f"WARN: {where}/ page folder holds image '{name}' outside files/")
                continue
            if entry.suffix != ".md":
                issues.append(f"WARN: {where}/ page folder holds '{name}' (only *.md pages, files/, "
                              "instance.yaml and README.md belong at its root)")
                continue
            page = f"{where}/{name}"
            front = _page_frontmatter(entry)
            if front is None:
                issues.append(f"WARN: {page} page has no frontmatter (it needs {', '.join(PAGE_FIELDS)})")
                continue
            if isinstance(front, str):
                issues.append(f"WARN: {page} page {front}")
                continue
            missing = [key for key in PAGE_FIELDS if front.get(key) in (None, "")]
            if missing:
                issues.append(f"WARN: {page} page frontmatter misses {', '.join(repr(k) for k in missing)}")
            if front.get("type") not in (None, "") and not _is_page_type(front.get("type"), principal, registry):
                issues.append(f"WARN: {page} page frontmatter type is '{front.get('type')}', not page")
            if front.get("created") not in (None, "") and not _is_iso_time(front.get("created")):
                issues.append(f"WARN: {page} page frontmatter created '{front.get('created')}' is not an ISO 8601 time")
            page_id = front.get("id")
            if page_id in (None, ""):
                continue
            if not isinstance(page_id, str) or not page_id.startswith("page."):
                issues.append(f"WARN: {page} page id '{page_id}' does not start with 'page.'")
                continue
            if page_id in first_seen:
                issues.append(f"WARN: {page} page id '{page_id}' is already used by {first_seen[page_id]}")
            else:
                first_seen[page_id] = page
    return issues


def main() -> int:
    principal = active_principal()
    root = principal_root(principal)
    registry = load_registry(principal)
    issues: list[str] = []

    instance_paths = sorted(root.rglob("instance.yaml"))
    for instance_path in instance_paths:
        validate_container_instance(instance_path, root, principal, registry, issues)
    issues.extend(validate_placement(root, principal, registry))
    issues.extend(validate_page_folders(root, page_folders(instance_paths, principal, registry), principal, registry))

    for msg in issues:
        print(msg)

    if issues:
        print(f"\n{len(issues)} issue(s) found.")
        return 1
    print("Structural validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
