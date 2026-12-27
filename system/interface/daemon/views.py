#!/usr/bin/env python3
"""What the world routes read: the tree, an instance view, a directory's items.

Built from declarations only (system/interface/api.md, "Reading"): the
principal's `instance.yaml` fields, each context's fields and designed parts,
the listings of declared collections, the id index (`scan_index`) for titles
and catalog entries, and `layout.linked_items` for what is linked to a
context. Never by walking every file, and never from a context's derived
`items.yaml`. Paths in answers are from the principal root.

These run on the daemon's worker thread (`World.run`).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import env
import layout
from addresses.index import (
    IndexScan,
    field_specs,
    is_derived,
    is_directory,
    is_pruned_name,
    read_yaml,
    scan_index,
    storage_rel,
    title_of,
    type_id,
)
from pages.lib import is_now, read_frontmatter

INSTANCE_FILE = "instance.yaml"


def rel(path: Path, root: Path | None = None) -> str:
    """A path from the principal root (posix)."""
    root = root or env.principal_root()
    try:
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _type_of(data: dict, default: str) -> str:
    return type_id(data.get("type")) or type_id(default) or "type.base"


def _group_title(home_doc: dict, type_key: str) -> str:
    """The home's name, for the type it is the home of. Another type kept there is named by its key: "Thinking sessions"."""
    held = home_doc.get("content_type")
    if not home_doc or held in (None, type_key):
        return _title(home_doc, type_key)
    words = re.sub(r"[-_]+", " ", type_key).strip()
    return words[:1].upper() + words[1:] + ("" if words.endswith("s") else "s")


_NUMBER_RE = re.compile(r"\d{4}-\d{2}-\d{2}-\d+$")


def _newest_first(children: list[dict]) -> list[dict]:
    """Numbered items (sessions: `<slug>.<date>-<number>`) with the last one on top; others as they are."""
    numbers = [_NUMBER_RE.search(c["address"]) for c in children]
    if not children or not all(numbers):
        return children
    pairs = sorted(zip(numbers, children), key=lambda pair: pair[0].group(), reverse=True)
    return [child for _, child in pairs]


def _title(data: dict, fallback: str) -> str:
    for value in (data.get("title"), title_of(data)):
        if isinstance(value, str) and value.strip():
            return value
        if value is not None and not isinstance(value, (dict, list)):
            return str(value)
    return fallback


class _Builder:
    """One pass over the declarations, for one tree or one directory."""

    def __init__(self, scan: IndexScan | None = None) -> None:
        self.root = env.principal_root()
        self.scan = scan if scan is not None else scan_index()
        self.by_path = {entry.path: entry for entry in self.scan.entries.values()}
        found = layout.contexts()
        self.contexts = {folder: cid for cid, folder in found}
        self.personal = found[0][0] if found else "personal.main"
        # Catalog entries (sources) by path, for the collections that have a catalog.
        self.entries = [(str(e.path), e) for e in self.scan.entries.values() if e.kind == "entry"]

    # --- membership ------------------------------------------------------

    def members(self, data: dict, path: Path, fallback: str | None = None) -> list[str]:
        """An item's contexts: its `in` (a list, or a page's map), else the old membership fields
        (`layout.membership`), else the context that declares it (`fallback`), else personal."""
        data = data if isinstance(data, dict) else {}
        if "in" in data:
            value = data.get("in")
            if isinstance(value, str):
                value = [value]
            ids = [str(k) for k in (value.keys() if isinstance(value, dict) else value or []) if k]
            return list(dict.fromkeys(ids)) or [self.personal]
        if any(key in data for key in ("main_instance", "project", "about")):
            try:
                ids = layout.membership(data, path)
            except Exception:  # noqa: BLE001
                ids = []
            if ids:
                return list(ids)
        return [fallback or self.personal]

    # --- a collection's items ----------------------------------------------

    def collection_items(self, folder: Path, data: dict) -> list[tuple[Path, dict, str]]:
        """(path, fields, type id) for each item directly in a declared collection, by name."""
        content_type = str(data.get("content_type") or "").removeprefix("type.")
        pattern = str(data.get("instances") or "")
        catalog = str(data.get("catalog") or "")
        grouped = pattern.startswith("<group>/")
        documents = content_type == "document" or pattern.startswith("<name>.<ext>")
        out: list[tuple[Path, dict, str]] = []
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return out
        for name in names:
            if is_pruned_name(name) or name in (INSTANCE_FILE, "README.md") or name == catalog:
                continue
            path = folder / name
            if path.is_dir():
                inst = read_yaml(path / INSTANCE_FILE)
                if inst:
                    out.append((path, inst, _type_of(inst, content_type or "base")))
                elif grouped:
                    try:
                        inner = sorted(os.listdir(path))
                    except OSError:
                        continue
                    for item in inner:
                        child = path / item
                        if item.endswith((".yaml", ".yml")) and not is_pruned_name(item) and child.is_file():
                            fields = read_yaml(child)
                            if fields.get("id"):
                                out.append((child, fields, _type_of(fields, content_type or "base")))
                continue
            if name.endswith(".md") and content_type == "page":
                fm = read_frontmatter(path)
                out.append((path, fm, "type.page"))
            elif documents:
                out.append((path, {}, "type.document"))
            elif name.endswith((".yaml", ".yml")):
                fields = read_yaml(path)
                if fields.get("id") and fields.get("type"):
                    out.append((path, fields, _type_of(fields, content_type or "base")))
            elif name.endswith(".md"):
                fm = read_frontmatter(path)
                if fm.get("id"):
                    out.append((path, fm, _type_of(fm, content_type or "document")))
        # Catalog entries (sources): the index has them, with their ids.
        if catalog:
            prefix = str(folder) + os.sep
            for text, entry in self.entries:
                if text.startswith(prefix):
                    out.append((entry.path, {"id": entry.id, "title": entry.title}, entry.type or "type.source"))
        return out

    def item_record(self, path: Path, fields: dict, type_: str) -> dict:
        """`{address, id?, title?, type?, path?, fields?}` for InstanceView.items."""
        entry = self.by_path.get(path)
        item_id = fields.get("id") if isinstance(fields.get("id"), str) else (entry.id if entry else None)
        record: dict[str, Any] = {"address": item_id or rel(path, self.root)}
        if item_id:
            record["id"] = item_id
        record["title"] = _title(fields, (entry.title if entry and entry.title else None) or path.name)
        record["type"] = type_
        record["path"] = rel(path, self.root)
        if fields:
            record["fields"] = fields
        return record

    # --- the tree --------------------------------------------------------

    def leaf(self, path: Path, fields: dict, type_: str, kind: str, in_: list[str]) -> dict:
        record = self.item_record(path, fields, type_)
        return {"address": record["address"], "title": record["title"], "type": type_,
                "path": record["path"], "kind": kind, "in": in_}

    def context_node(self, folder: Path, enclosing: str | None) -> dict:
        data = read_yaml(folder / INSTANCE_FILE)
        cid = self.contexts.get(folder) or data.get("id") or rel(folder, self.root)
        node: dict[str, Any] = {
            "address": cid,
            "title": _title(data, cid),
            "type": _type_of(data, "base"),
            "path": rel(folder, self.root),
            "kind": "context",
            "in": [enclosing] if enclosing else [],
        }
        children = self.field_nodes(folder, data, cid) + self.group_nodes(cid)
        if children:
            node["children"] = children
        return node

    def field_nodes(self, folder: Path, data: dict, ctx: str) -> list[dict]:
        nodes: list[dict] = []
        for name, spec in field_specs(data):
            storage = storage_rel(spec)
            if storage is None or is_derived(spec):
                continue
            path = folder / storage
            if path in self.contexts:
                nodes.append(self.context_node(path, ctx))
                continue
            if path.is_dir():
                inst = read_yaml(path / INSTANCE_FILE)
                declared = inst or spec
                if is_directory(declared):
                    nodes.append(self.collection_node(path, declared, spec, ctx))
                else:
                    entry = self.by_path.get(path)
                    node = {
                        "address": declared.get("id") or rel(path, self.root),
                        "title": _title(declared, (entry.title if entry and entry.title else None) or name),
                        "type": _type_of(declared, "base"),
                        "path": rel(path, self.root),
                        "kind": "part",
                        "in": [ctx],
                    }
                    children = self.field_nodes(path, inst, ctx) if inst else []
                    if children:
                        node["children"] = children
                    nodes.append(node)
            elif path.is_file():
                entry = self.by_path.get(path)
                nodes.append({
                    "address": spec.get("id") or rel(path, self.root),
                    "title": _title(spec, (entry.title if entry and entry.title else None) or path.name),
                    "type": _type_of(spec, "document"),
                    "path": rel(path, self.root),
                    "kind": "part",
                    "in": [ctx],
                })
        return nodes

    def collection_node(self, folder: Path, declared: dict, spec: dict, ctx: str) -> dict:
        entry = self.by_path.get(folder)
        node: dict[str, Any] = {
            "address": declared.get("id") or spec.get("id") or rel(folder, self.root),
            "title": _title(declared, (entry.title if entry and entry.title else None) or folder.name),
            "type": "type.directory",
            "path": rel(folder, self.root),
            "kind": "collection",
            "in": [ctx],
        }
        children = []
        for path, fields, type_ in self.collection_items(folder, declared):
            if path in self.contexts:
                children.append(self.context_node(path, ctx))
            else:
                children.append(self.leaf(path, fields, type_, "item", self.members(fields, path, ctx)))
        if children:
            node["children"] = children
        return node

    def group_nodes(self, ctx: str) -> list[dict]:
        nodes: list[dict] = []
        try:
            linked = layout.linked_items(ctx)
        except Exception:  # noqa: BLE001 - v0, or a context the layout cannot read
            return nodes
        for type_key, entries in linked.items():
            entries = [e for e in entries if not is_now(e.get("id"))]  # Now pages sit under the Now root only
            if not entries:
                continue
            home = layout.store_for(type_key)
            home_doc = read_yaml(home / INSTANCE_FILE) if home is not None else {}
            children = []
            for e in entries:
                path = self.root / e["path"]
                fields = read_frontmatter(path) if path.is_file() and path.suffix == ".md" else (
                    read_yaml(path / INSTANCE_FILE) if path.is_dir() else read_yaml(path))
                found = self.scan.entries.get(e["id"])
                type_ = (found.type if found and found.type else None) or type_id(type_key) or "type.base"
                children.append({
                    "address": e["id"],
                    "title": _title(fields, e.get("title") or e["id"]),
                    "type": type_,
                    "path": e["path"],
                    "kind": "item",
                    "in": self.members(fields, path),
                })
            nodes.append({
                "address": f"{ctx}/{type_key}",
                "title": _group_title(home_doc, type_key),
                "type": type_id(type_key) or "type.base",
                "path": rel(home, self.root) if home is not None else "",
                "kind": "collection",
                "in": [ctx],
                "virtual": True,
                "children": _newest_first(children),
            })
        # The principal's own writing first; sessions, the longest list, last.
        nodes.sort(key=lambda n: {"type.page": 0, "type.session": 2}.get(n["type"], 1))
        return nodes

    def now_root(self) -> dict:
        pages = sorted((e for e in self.scan.entries.values() if e.kind == "page" and is_now(e.id)),
                       key=lambda e: e.id, reverse=True)
        home = layout.store_for("page")
        if home is None and self.scan.page_dirs:
            home = self.scan.page_dirs[0]
        children = [self.leaf(e.path, read_frontmatter(e.path), "type.page", "item",
                              self.members(read_frontmatter(e.path), e.path)) for e in pages]
        node: dict[str, Any] = {
            "address": "now",
            "title": "Now",
            "type": "type.page",
            "path": rel(home, self.root) if home is not None else "",
            "kind": "collection",
            "in": [],
            "virtual": True,
        }
        if children:
            node["children"] = children
        return node

    def roots(self) -> list[dict]:
        roots = [self.now_root()]
        principal = read_yaml(self.root / INSTANCE_FILE)
        for _, spec in field_specs(principal):
            storage = storage_rel(spec)
            if storage is None or is_derived(spec):
                continue
            folder = self.root / storage
            if folder in self.contexts:
                roots.append(self.context_node(folder, None))
                continue
            declared = read_yaml(folder / INSTANCE_FILE) or spec
            if not is_directory(declared):
                continue  # items and setup: their items appear under the contexts they link to
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                continue
            for name in names:
                child = folder / name
                if child in self.contexts:
                    roots.append(self.context_node(child, None))
        return roots


def tree() -> dict:
    """`GET /api/tree`: `{now, roots}`."""
    from pages.lib import now_id

    return {"now": now_id(), "roots": _Builder().roots()}


def directory_items(folder: Path, data: dict) -> list[dict]:
    """InstanceView.items for a directory instance."""
    builder = _Builder()
    return [builder.item_record(path, fields, type_) for path, fields, type_ in builder.collection_items(folder, data)]


def item_fields(content_type: object) -> dict:
    """The content type's `type.yaml` fields (for the collection's columns)."""
    key = str(content_type or "").removeprefix("type.")
    if not key:
        return {}
    try:
        folder = env.type_dir(key)
    except Exception:  # noqa: BLE001
        folder = None
    if folder is None:
        return {}
    fields = read_yaml(Path(folder) / "type.yaml").get("fields")
    return fields if isinstance(fields, dict) else {}


def instance_view(address: str) -> dict | None:
    """`GET /api/instance`: the InstanceView of an address, or None when it resolves to nothing."""
    from addresses.grammar import parse_address
    from addresses.index import resolve_path
    from interfaces.lib import actions_for, describe_instance, resolve_interface

    parsed = parse_address(address)
    path = resolve_path(parsed)
    if path is None or not Path(path).exists():
        return None
    path = Path(path)
    info = describe_instance(path)
    if info is None:
        return None
    root = env.principal_root()
    target = Path(info["path"])
    fields = info.get("fields") if isinstance(info.get("fields"), dict) else {}
    view: dict[str, Any] = {
        "address": address,
        "id": info.get("id") if isinstance(info.get("id"), str) else None,
        "type": type_id(info.get("type")) or "type.base",
        "path": rel(target, root),
        "fields": fields,
    }
    if target.is_file() and (info.get("kind") == "page" or target.suffix.lower() in (".md", ".markdown", ".txt")):
        try:
            view["content"] = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    resolved = resolve_interface(target)
    if resolved is not None:
        iface: dict[str, Any] = {"id": resolved.interface_id, "renderer": resolved.renderer}
        if resolved.options:
            iface["options"] = resolved.options
        iface["alternatives"] = list(resolved.alternatives)
    else:
        iface = {"id": "", "renderer": "fields", "alternatives": []}
    view["interface"] = iface
    view["actions"] = actions_for(target)
    if target.is_dir():
        declared = read_yaml(target / INSTANCE_FILE) or fields
        if is_directory(declared):
            view["items"] = directory_items(target, declared)
            view["item_fields"] = item_fields(declared.get("content_type"))
    return view
