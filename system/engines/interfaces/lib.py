#!/usr/bin/env python3
"""Interfaces: which one opens an instance, and which workflows are its buttons.

Resolution order (the interface type's README):

1. Collect the active interfaces whose `shows` names the instance's type or
   an ancestor: those linked to the instance's context, the personal ones,
   and those of the type packages.
2. The most specific type wins.
3. On a tie, the nearest scope (the instance's context, labelled `project`;
   then `personal`; then the `type` package), then `default: true`.
4. The rest are alternatives.

An interface with no `shows` opens as itself. An interface whose `renderer`
is a path to its own code opens in `fields` in v1, with the path in
`options.code` (dev plan Q13).

Buttons: the active workflows whose `operates_on` is the instance's type or
an ancestor, that apply where the instance is: the personal ones and those
linked to the instance's context.

Where they are found, through declarations only (`layout`): interfaces in
every declared interface collection (`layout.collections("interface")`: the
`setup/interfaces/` home on the new layout; personal's and each project's
`interfaces/` before the switch) and in the type packages the registry names
(their declared `interfaces` field); workflows in `layout.collections("workflow")`.
An item's context is its membership (`layout.membership`: its `in`, the
old layout's membership fields, or, for a declared instance, its owner's
context). Personal means no membership or `personal.main`: such an
interface or workflow applies everywhere, unless its `applies_to` names
other contexts; one linked to a context applies inside that context only,
never in a nested one (§1.1 of the storage switch).

Spec: system/agent/interface.md §8.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import layout
from addresses.index import field_specs, is_directory, read_yaml, storage_rel, type_id
from pages.lib import Page, about_map, read_frontmatter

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

def _registry(root: Path | None = None) -> dict:
    """The principal's registry, found through declarations (`layout.registry_file`); `root` is not used."""
    return read_yaml(layout.registry_file())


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


def _type_folder(entry: object) -> Path | None:
    """A registry entry's type package folder: its `path`, read from the registry file's folder."""
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
        return None
    rel = entry["path"].strip().strip("/")
    if not rel or ".." in rel.split("/"):
        return None
    return layout.registry_file().parent / rel


def _type_yaml(key: str, root: Path | None, registry: dict) -> dict:
    """A registered type's type.yaml (`root` is not used: the registry says where packages are)."""
    types = registry.get("types") if isinstance(registry.get("types"), dict) else {}
    folder = _type_folder(types.get(key))
    return read_yaml(folder / "type.yaml") if folder is not None else {}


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


def _ids(value: object) -> list[str]:
    """A membership or applies_to value as ids: a list, a map (its keys) or one string."""
    if isinstance(value, dict):
        items = list(value)
    elif isinstance(value, (list, tuple)):
        items = list(value)
    elif value is None:
        items = []
    else:
        items = [value]
    return [str(i).strip() for i in dict.fromkeys(items) if isinstance(i, (str, int, float)) and str(i).strip()]


@dataclass
class _Contexts:
    """The principal's contexts, read once per call (one walk of the declarations)."""

    by_path: dict[Path, str]
    known: set[str]
    personal: str

    @classmethod
    def read(cls) -> "_Contexts":
        found = layout.contexts()
        personal = "personal.main"
        for cid, folder in found:
            if str(read_yaml(folder / "instance.yaml").get("type") or "").removeprefix("type.") == "personal":
                personal = cid
                break
        return cls({folder: cid for cid, folder in found}, {cid for cid, _ in found}, personal)

    def path_of(self, context_id: str) -> Path | None:
        return next((folder for folder, cid in self.by_path.items() if cid == context_id), None)

    def of(self, data: dict, path: Path | None) -> list[str]:
        """An item's contexts other than personal ([] means personal): its `in`, the old fields, or its place."""
        ids = _ids(data.get("in")) if "in" in data else layout.membership(data, path)
        return [cid for cid in ids if cid != self.personal]


def _page_contexts(fields: dict, path: Path, ctx: _Contexts) -> list[str]:
    """A page's own contexts: those its `in` gives the whole page (`all`, or the list form).

    An entry that names blocks (`{project.demo: [k3f9]}`) links those blocks,
    not the page: a page whose `in` names only blocks belongs to personal. A
    page with no `in` (nor, on the old layout, `about`) belongs where it is placed.
    """
    whole = [cid for cid, value in about_map(Page("", path, fields, "")).items() if value == "all"]
    if "in" in fields or whole:
        return [cid for cid in whole if cid != ctx.personal]
    return ctx.of({}, path)


def _contexts_at(path: Path, info: dict | None, ctx: _Contexts) -> list[str]:
    root = _root()
    if path in ctx.by_path:
        cid = ctx.by_path[path]
        return [] if cid == ctx.personal else [cid]
    if info and info.get("kind") == "page":
        return _page_contexts(info["fields"] if isinstance(info.get("fields"), dict) else {}, path, ctx)
    fields = info["fields"] if info and info.get("kind") == "instance" else {}
    ids = ctx.of(fields if isinstance(fields, dict) else {}, path)
    if ids or (info and info.get("kind") == "instance" and "in" in (fields or {})):
        return ids
    # A part of an instance (a declared file, a file in its folder): the enclosing instance's contexts.
    cur = path.parent
    while cur != root and root in cur.parents:
        if cur in ctx.by_path:
            cid = ctx.by_path[cur]
            return [] if cid == ctx.personal else [cid]
        data = read_yaml(cur / "instance.yaml")
        if data:
            ids = ctx.of(data, None)  # its own membership fields only, not its place
            if ids or "in" in data:
                return ids
        cur = cur.parent
    return []


def contexts_of(target: Path | str) -> list[str]:
    """The contexts the instance at `target` belongs to, by id, personal left out ([] means personal).

    Its own membership (`in`; before the switch the old membership fields or
    its place, `layout.membership`), else, for a file that is part of an
    instance, that instance's. A context is its own context. A page's are the contexts
    its `in` gives the whole page (`_page_contexts`).
    """
    path = _abs(target)
    return _contexts_at(path, describe_instance(path), _Contexts.read())


def project_of(target: Path | str) -> Path | None:
    """The folder of the target's context, or None when it belongs to personal (or to nothing)."""
    ctx = _Contexts.read()
    path = _abs(target)
    ids = _contexts_at(path, describe_instance(path), ctx)
    for cid in ids:
        folder = ctx.path_of(cid)
        if folder is not None:
            return folder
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
    """Folders of interfaces an instance declares (a field whose content_type is interface), then single interface fields."""
    out: list[Path] = []
    singles: list[Path] = []
    for _, spec in field_specs(data):
        rel = storage_rel(spec)
        if rel is None:
            continue
        ct = str(spec.get("content_type") or "").removeprefix("type.")
        t = str(spec.get("type") or "").removeprefix("type.")
        if ct == "interface":
            out.append(owner / rel)
        elif t == "interface":
            singles.append(owner / rel)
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


def _items_of(folder: Path, chain_key: str, registry: dict) -> list[tuple[Path, dict]]:
    """The instances of a type (or a subtype) directly in a folder (or the folder itself, when it is one)."""
    if not folder.is_dir():
        return []
    own = read_yaml(folder / "instance.yaml")
    if own and not is_directory(own):
        candidates = [folder]
    else:
        candidates = sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith("."))
    out = []
    for path in candidates:
        data = read_yaml(path / "instance.yaml")
        if chain_key in type_chain(data.get("type") or chain_key, registry) and data:
            out.append((path, data))
    return out


def _scope_of(data: dict, path: Path, wanted: list[str] | None, ctx: _Contexts) -> str | None:
    """`project` when the item is linked to one of the wanted contexts, `personal` when it applies
    everywhere and its `applies_to` does not narrow it away, else None. `wanted` None: every context."""
    ids = ctx.of(data, path)
    applies = [a for a in _ids(data.get("applies_to")) if a in ctx.known]
    if wanted is None:
        return "project" if ids else "personal"
    if ids:
        return "project" if set(ids) & set(wanted) or set(applies) & set(wanted) else None
    targets = set(wanted) or {ctx.personal}
    if not applies or set(applies) & targets:
        return "personal"
    return None


def _interfaces(wanted: list[str] | None, ctx: _Contexts | None = None) -> list[dict]:
    registry = _registry()
    root = _root()
    ctx = ctx or _Contexts.read()
    out: list[dict] = []
    seen: set[Path] = set()
    for folder in layout.collections("interface"):
        for path, data in _items_of(folder, "interface", registry):
            if path in seen:
                continue
            seen.add(path)
            scope = _scope_of(data, path, wanted, ctx)
            if scope is not None:
                out.append(_interface_record(path, data, scope, registry, root))
    types = registry.get("types") if isinstance(registry.get("types"), dict) else {}
    for entry in types.values():
        tdir = _type_folder(entry)
        if tdir is None:
            continue
        for folder in _interface_dirs(tdir, read_yaml(tdir / "instance.yaml")):
            for path, data in _items_of(folder, "interface", registry):
                if path not in seen:
                    seen.add(path)
                    out.append(_interface_record(path, data, "type", registry, root))
    out.sort(key=lambda item: SCOPES.index(item["scope"]))
    return [item for item in out if item["status"] == "active" and item["id"]]


def list_interfaces(scope: Path | None = None) -> list[dict]:
    """Active interfaces visible from a scope (the path of an instance), or everywhere.

    Each is `{id, name, type, shows, renderer, options, default, status, path,
    scope}`, `scope` being `project` (linked to the instance's context; with
    no scope, to any context), `personal` or `type`; nearest scope first.
    """
    ctx = _Contexts.read()
    if scope is None:
        return _interfaces(None, ctx)
    path = _abs(scope)
    return _interfaces(_contexts_at(path, describe_instance(path), ctx), ctx)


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
    ctx = _Contexts.read()

    if "interface" in chain and info["kind"] == "instance" and not info["fields"].get("shows"):
        item = _interface_record(info["path"], info["fields"], "self", registry, root)
        renderer, options = _renderer_of(item)
        return Resolved(interface_id=str(item["id"] or ""), renderer=renderer, options=options,
                        path=info["path"], alternatives=[])

    distance = {key: n for n, key in enumerate(chain)}
    ranked = []
    for order, item in enumerate(_interfaces(_contexts_at(info["path"], info, ctx), ctx)):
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

def actions_for(target: Path) -> list[dict]:
    """The active workflows that can run on an instance, as {id, name, inputs}.

    Those whose `operates_on` is its type or an ancestor: the ones linked to
    its context first, then the personal ones (unless their `applies_to`
    narrows them away). A workflow with no `operates_on` works on its context
    as a whole, so it is offered on that context. An active workflow offers
    itself, with `self: true`: running it needs no instance. `inputs` is
    present when the workflow declares it.
    """
    info = describe_instance(target)
    if info is None:
        return []
    registry = _registry()
    chain = set(type_chain(info["type"], registry))
    ctx = _Contexts.read()
    wanted = _contexts_at(info["path"], info, ctx)
    own_id = info.get("id")
    found: list[tuple[int, dict]] = []
    seen: set[str] = set()
    for folder in layout.collections("workflow"):
        for path, wf in _items_of(folder, "workflow", registry):
            wf_id = wf.get("id")
            if not isinstance(wf_id, str) or wf_id in seen:
                continue
            if str(wf.get("status") or "active") != "active":
                continue
            action: dict[str, Any] = {"id": wf_id, "name": wf.get("name") or wf_id}
            scope: str | None
            if wf_id == own_id:
                action["self"] = True
                scope = SCOPES[0]
            elif wf.get("operates_on"):
                if type_key(wf["operates_on"], registry) not in chain:
                    continue
                scope = _scope_of(wf, path, wanted, ctx)
            else:
                targets = set(ctx.of(wf, path)) | set(_ids(wf.get("applies_to")))
                scope = "project" if own_id in ctx.known and own_id in (targets or {ctx.personal}) else None
            if scope is None:
                continue
            seen.add(wf_id)
            if "inputs" in wf:
                action["inputs"] = wf["inputs"]
            found.append((SCOPES.index(scope), action))
    found.sort(key=lambda pair: pair[0])
    return [action for _, action in found]
