#!/usr/bin/env python3
"""Interfaces: which one opens an instance, and which workflows are its buttons.

Resolution order (the interface type's README):

1. Collect the active interfaces whose `shows` names the instance's type or
   an ancestor, from the instance's project, from personal, and from the
   type packages.
2. The most specific type wins.
3. On a tie, the nearest scope (project, then personal, then type package),
   then `default: true`.
4. The rest are alternatives.

An interface with no `shows` opens as itself. An interface whose `renderer`
is a path to its own code opens in `fields` in v1, with the path in
`options.code` (dev plan Q13).

Buttons: the active workflows whose `operates_on` is the instance's type or
an ancestor, from personal and from the instance's project.

Spec: system/agent/interface.md §8.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from addresses.index import field_specs, is_directory, read_yaml, storage_rel, type_id
from pages.lib import read_frontmatter

BUILT_IN_RENDERERS = frozenset({"writer", "reader", "collection", "fields", "session"})
SCOPES = ("project", "personal", "type")


@dataclass
class Resolved:
    interface_id: str
    renderer: str
    options: dict
    path: Path
    alternatives: list[dict] = field(default_factory=list)


def _root() -> Path:
    from env import principal_root

    return principal_root()


def _abs(target: Path | str) -> Path:
    path = Path(target)
    if not path.is_absolute():
        path = _root() / path
    try:
        return path.resolve()
    except OSError:
        return path


# ---------------------------------------------------------------- types

def _registry(root: Path) -> dict:
    return read_yaml(root / "registry.yaml")


def type_key(value: object, registry: dict | None = None) -> str | None:
    """A type reference (`page`, `type.page`, an alias) as its registry key."""
    if not isinstance(value, str) or not value:
        return None
    reg = registry if registry is not None else _registry(_root())
    types = reg.get("types") if isinstance(reg.get("types"), dict) else {}
    aliases = reg.get("aliases") if isinstance(reg.get("aliases"), dict) else {}
    name = value.removeprefix("type.")
    if name in aliases:
        name = str(aliases[name]).removeprefix("type.")
    if name in types:
        return name
    for key, entry in types.items():
        if isinstance(entry, dict) and entry.get("id") == f"type.{name}":
            return str(key)
    return name


def type_chain(value: object, registry: dict | None = None) -> list[str]:
    """The type and its ancestors, nearest first: `context` → [context, document, base]."""
    reg = registry if registry is not None else _registry(_root())
    types = reg.get("types") if isinstance(reg.get("types"), dict) else {}
    key = type_key(value, reg)
    chain: list[str] = []
    while key and key not in chain:
        chain.append(key)
        entry = types.get(key)
        if not isinstance(entry, dict) or not entry.get("extends"):
            break
        key = type_key(entry.get("extends"), reg)
    return chain


def _type_yaml(key: str, root: Path, registry: dict) -> dict:
    types = registry.get("types") if isinstance(registry.get("types"), dict) else {}
    entry = types.get(key)
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
        return {}
    return read_yaml(root / entry["path"].strip().strip("/") / "type.yaml")


# ---------------------------------------------------------------- what sits at a path

def _nearest_instance(path: Path, root: Path) -> tuple[Path | None, dict]:
    cur = path if path.is_dir() else path.parent
    while True:
        inst = cur / "instance.yaml"
        if inst.is_file():
            return cur, read_yaml(inst)
        if cur == root or root not in cur.parents:
            return None, {}
        cur = cur.parent


def project_of(target: Path | str) -> Path | None:
    """The nearest project folder holding the target, or None (personal, types, the root)."""
    root = _root()
    path = _abs(target)
    cur = path if path.is_dir() else path.parent
    while cur != root and root in cur.parents:
        data = read_yaml(cur / "instance.yaml")
        if str(data.get("type") or "") in ("project", "type.project"):
            return cur
        cur = cur.parent
    return None


def describe_instance(target: Path | str) -> dict | None:
    """What sits at a path: `{id, type, path, fields, kind}` or None.

    `type` is a registry key (`page`, `context`); `fields` is a page's
    frontmatter, an instance's `instance.yaml`, or a declared field's spec;
    `kind` is `instance`, `page`, `field` or `item`.
    """
    root = _root()
    path = _abs(target)
    if not path.exists() or (path != root and root not in path.parents):
        return None
    registry = _registry(root)

    if path.is_file() and path.name == "instance.yaml":
        path = path.parent
    if path.is_dir():
        data = read_yaml(path / "instance.yaml")
        if data:
            return {"id": data.get("id"), "type": type_key(data.get("type"), registry), "path": path,
                    "fields": data, "kind": "instance"}
        anc, adata = _nearest_instance(path.parent, root)
        if anc is not None:
            sub = path.relative_to(anc).as_posix()
            for _, spec in field_specs(adata):
                if storage_rel(spec) == sub:
                    return {"id": spec.get("id"), "type": type_key(spec.get("type") or "base", registry),
                            "path": path, "fields": spec, "kind": "field"}
        return {"id": None, "type": type_key("base", registry), "path": path, "fields": {}, "kind": "item"}

    if path.suffix in (".yaml", ".yml"):
        data = read_yaml(path)
        if data.get("id") and data.get("type"):
            return {"id": data.get("id"), "type": type_key(data.get("type"), registry), "path": path,
                    "fields": data, "kind": "instance"}

    anc, adata = _nearest_instance(path, root)
    sub = path.relative_to(anc).as_posix() if anc is not None else path.name

    if path.suffix == ".md":
        fm = read_frontmatter(path)
        in_page_dir = False
        if anc is not None and "/" not in sub and is_directory(adata):
            in_page_dir = str(adata.get("content_type") or "").removeprefix("type.") == "page"
        if str(fm.get("type") or "").removeprefix("type.") == "page" or (in_page_dir and sub != "README.md"):
            return {"id": fm.get("id") if isinstance(fm.get("id"), str) else None, "type": "page", "path": path,
                    "fields": fm, "kind": "page"}

    if anc is not None:
        for _, spec in field_specs(adata):
            rel = storage_rel(spec)
            if rel == sub:
                return {"id": spec.get("id"), "type": type_key(spec.get("type") or "document", registry),
                        "path": path, "fields": spec, "kind": "field"}
            if rel and is_directory(spec) and sub.startswith(rel + "/") and "/" not in sub[len(rel) + 1:]:
                ct = spec.get("content_type")
                return {"id": None, "type": type_key(ct or "document", registry), "path": path,
                        "fields": {}, "kind": "item"}
        if "/" not in sub and is_directory(adata) and adata.get("content_type"):
            return {"id": None, "type": type_key(adata.get("content_type"), registry), "path": path,
                    "fields": {}, "kind": "item"}
        for key in type_chain(adata.get("type"), registry):
            for _, spec in field_specs(_type_yaml(key, root, registry)):
                if storage_rel(spec) == sub:
                    return {"id": None, "type": type_key(spec.get("type") or "document", registry),
                            "path": path, "fields": {}, "kind": "field"}
    return {"id": None, "type": type_key("document" if path.suffix == ".md" else "base", registry),
            "path": path, "fields": {}, "kind": "item"}


# ---------------------------------------------------------------- interfaces

def _interface_dirs(owner: Path, data: dict) -> list[Path]:
    """Folders of interfaces an instance registers (`fields.interfaces`), else its `interfaces/`."""
    out: list[Path] = []
    singles: list[Path] = []
    for name, spec in field_specs(data):
        rel = storage_rel(spec)
        if rel is None:
            continue
        ct = str(spec.get("content_type") or "").removeprefix("type.")
        t = str(spec.get("type") or "").removeprefix("type.")
        if ct == "interface" or (name == "interfaces" and t in ("directory", "")):
            out.append(owner / rel)
        elif t == "interface":
            singles.append(owner / rel)
    fallback = owner / "interfaces"
    if not out and fallback.is_dir():
        out.append(fallback)
    return out + singles


def _interface_record(path: Path, data: dict, scope: str, registry: dict, root: Path) -> dict:
    shows = data.get("shows")
    if isinstance(shows, str):
        shows = [shows]
    renderer = data.get("renderer")
    if not renderer:
        for key in type_chain(data.get("type"), registry):
            renderer = _type_yaml(key, root, registry).get("renderer")
            if renderer:
                break
    return {
        "id": data.get("id"),
        "name": data.get("name"),
        "type": type_id(data.get("type")),
        "shows": [s for s in shows if isinstance(s, str)] if isinstance(shows, list) else [],
        "renderer": renderer if isinstance(renderer, str) else None,
        "options": data.get("options") if isinstance(data.get("options"), dict) else {},
        "default": data.get("default") is True,
        "status": str(data.get("status") or "active"),
        "path": path,
        "scope": scope,
    }


def _collect(folder: Path, scope: str, registry: dict, root: Path, out: list[dict], seen: set[Path]) -> None:
    if not folder.is_dir():
        return
    candidates = [folder] if (folder / "instance.yaml").is_file() and not is_directory(read_yaml(folder / "instance.yaml")) \
        else sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith("."))
    for path in candidates:
        if path in seen:
            continue
        data = read_yaml(path / "instance.yaml")
        if "interface" not in type_chain(data.get("type"), registry):
            continue
        seen.add(path)
        out.append(_interface_record(path, data, scope, registry, root))


def _personal_dir(root: Path) -> Path:
    for name, spec in field_specs(read_yaml(root / "instance.yaml")):
        if name == "personal" and storage_rel(spec):
            return root / storage_rel(spec)  # type: ignore[operator]
    return root / "personal"


def _project_dirs(root: Path) -> list[Path]:
    out = []
    for name, spec in field_specs(read_yaml(root / "instance.yaml")):
        rel = storage_rel(spec)
        if rel and str(spec.get("content_type") or "").removeprefix("type.") == "project":
            folder = root / rel
            if folder.is_dir():
                for child in sorted(folder.iterdir()):
                    if child.is_dir() and str(read_yaml(child / "instance.yaml").get("type") or "") in ("project", "type.project"):
                        out.append(child)
    return out


def list_interfaces(scope: Path | None = None) -> list[dict]:
    """Active interfaces visible from a scope (a path inside a project), or everywhere.

    Each is `{id, name, type, shows, renderer, options, default, status, path,
    scope}`, `scope` being `project`, `personal` or `type`; nearest scope first.
    """
    root = _root()
    registry = _registry(root)
    out: list[dict] = []
    seen: set[Path] = set()
    if scope is not None:
        projects = [p for p in [project_of(scope)] if p is not None]
    else:
        projects = _project_dirs(root)
    for project in projects:
        for folder in _interface_dirs(project, read_yaml(project / "instance.yaml")):
            _collect(folder, "project", registry, root, out, seen)
    personal = _personal_dir(root)
    for folder in _interface_dirs(personal, read_yaml(personal / "instance.yaml")):
        _collect(folder, "personal", registry, root, out, seen)
    types = registry.get("types") if isinstance(registry.get("types"), dict) else {}
    for entry in types.values():
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            continue
        tdir = root / entry["path"].strip().strip("/")
        for folder in _interface_dirs(tdir, read_yaml(tdir / "instance.yaml")):
            _collect(folder, "type", registry, root, out, seen)
    return [item for item in out if item["status"] == "active" and item["id"]]


def _ref(item: dict) -> dict:
    renderer, options = _renderer_of(item)
    ref: dict[str, Any] = {"id": item["id"], "renderer": renderer}
    if item.get("name"):
        ref["name"] = item["name"]
    if options:
        ref["options"] = options
    return ref


def _renderer_of(item: dict) -> tuple[str, dict]:
    renderer = item.get("renderer") or "fields"
    options = dict(item.get("options") or {})
    if renderer not in BUILT_IN_RENDERERS:
        options["code"] = renderer
        renderer = "fields"
    return renderer, options


def resolve_interface(target: Path) -> Resolved | None:
    """The interface that opens the instance at `target`, with the others as alternatives.

    Alternatives are `{id, renderer, name?, options?}`, in the order they would win.
    """
    info = describe_instance(target)
    if info is None:
        return None
    root = _root()
    registry = _registry(root)
    chain = type_chain(info["type"], registry)

    if "interface" in chain and info["kind"] == "instance" and not info["fields"].get("shows"):
        item = _interface_record(info["path"], info["fields"], "self", registry, root)
        renderer, options = _renderer_of(item)
        return Resolved(interface_id=str(item["id"] or ""), renderer=renderer, options=options,
                        path=info["path"], alternatives=[])

    distance = {key: n for n, key in enumerate(chain)}
    ranked = []
    for order, item in enumerate(list_interfaces(scope=info["path"])):
        hits = [distance[k] for k in (type_key(s, registry) for s in item["shows"]) if k in distance]
        if not hits:
            continue
        ranked.append((min(hits), SCOPES.index(item["scope"]), 0 if item["default"] else 1, order, item))
    if not ranked:
        return None
    ranked.sort(key=lambda r: r[:4])
    winner = ranked[0][4]
    renderer, options = _renderer_of(winner)
    alternatives = []
    seen = {winner["id"]}
    for *_, item in ranked[1:]:
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        alternatives.append(_ref(item))
    return Resolved(interface_id=winner["id"], renderer=renderer, options=options, path=winner["path"],
                    alternatives=alternatives)


# ---------------------------------------------------------------- actions

def _workflows_in(owner: Path, data: dict) -> list[tuple[Path, dict]]:
    """Workflows an instance holds: declared workflow fields, and the items of its workflows/ folders."""
    out: list[tuple[Path, dict]] = []
    folders: list[Path] = []
    for name, spec in field_specs(data):
        rel = storage_rel(spec)
        if rel is None:
            continue
        t = str(spec.get("type") or "").removeprefix("type.")
        ct = str(spec.get("content_type") or "").removeprefix("type.")
        if t == "workflow":
            out.append((owner / rel, read_yaml(owner / rel / "instance.yaml")))
        elif ct == "workflow":
            folders.append(owner / rel)
    default = owner / "workflows"
    if default not in folders:
        folders.append(default)
    for folder in folders:
        if not folder.is_dir():
            continue
        for child in sorted(folder.iterdir()):
            if child.is_dir() and not child.name.startswith("."):
                wf = read_yaml(child / "instance.yaml")
                if wf:
                    out.append((child, wf))
    return out


def actions_for(target: Path) -> list[dict]:
    """Active workflows whose operates_on is the instance's type or an ancestor, as {id, name, inputs}.

    From the instance's project first, then personal. `inputs` is present when the workflow declares it.
    """
    info = describe_instance(target)
    if info is None:
        return []
    root = _root()
    registry = _registry(root)
    chain = set(type_chain(info["type"], registry))
    owners: list[Path] = []
    project = project_of(info["path"])
    if project is not None:
        owners.append(project)
    owners.append(_personal_dir(root))
    out: list[dict] = []
    seen: set[str] = set()
    for owner in owners:
        for path, wf in _workflows_in(owner, read_yaml(owner / "instance.yaml")):
            wf_id = wf.get("id")
            if not isinstance(wf_id, str) or wf_id in seen:
                continue
            if "workflow" not in type_chain(wf.get("type") or "workflow", registry):
                continue
            if str(wf.get("status") or "active") != "active":
                continue
            if type_key(wf.get("operates_on"), registry) not in chain:
                continue
            seen.add(wf_id)
            action: dict[str, Any] = {"id": wf_id, "name": wf.get("name") or wf_id}
            if "inputs" in wf:
                action["inputs"] = wf["inputs"]
            out.append(action)
    return out
