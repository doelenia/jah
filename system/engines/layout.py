#!/usr/bin/env python3
"""Where things live, found through declarations only.

Every engine finds a principal's files through this module. It reads only
declarations: the principal's `instance.yaml` `fields`, then the `items` and
`setup` instances, then each directory's `content_type`, list-form
declarations included. Folder names live in declarations and in the seeds
that write them, never in engine code. Protocol: system/agent/storage_rules.md.

Two layouts are read:

- **v1** (the principal declares `items`): `personal/`, `projects/`, `items/`,
  `setup/`. Something declared by an instance lives inside it; every other
  item lives in its type's home (a directory field of `items` or `setup`) and
  names its contexts with `in`. Each context lists what is linked to it in a
  generated `items.yaml`.
- **v0** (the layout before the switch): item collections live inside
  `personal` and each project; `registry.yaml`, `types/`, `knowledge-base/`,
  `connectors/` and `activity/` are fields of the principal. Membership is
  `main_instance`, `project` or `about`, or implied by place.

Paths: functions take absolute paths; a relative path is read from the Jah
root when it starts with `users/` or `system/`, else from the principal root.
Paths returned are absolute (not resolved through symlinks), except the
`path` of a linked item, which is from the principal root.

Every function reads the files again on each call (YAML is cached by mtime);
nothing here is stored as truth. `env` imports this module inside its
functions only, so the two never import each other at load.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import yaml

import env

# Folder names never entered while walking declarations (as in the id index).
PRUNED_NAMES = frozenset({"node_modules", ".next", ".venv", ".git", "__pycache__"})
DIRECTORY_TYPES = frozenset({"directory", "type.directory"})

# v1: which container holds each named store.
_V1_STORES = {
    "registry": "setup",
    "types": "setup",
    "connectors": "setup",
    "moved": "setup",
    "migrations": "setup",
    "activity": "items",
    "knowledge": "items",
}
# v0: the principal field that holds each named store (moved and migrations do not exist).
_V0_FIELDS = {
    "registry": "registry",
    "types": "types",
    "activity": "activity",
    "knowledge": "knowledge_base",
    "connectors": "connectors",
}

# v0 has no homes, so the types §1.2 gives a home are named here (type names, not folders).
_V0_ITEM_TYPES = (
    "session", "task", "page", "source", "issue", "knowledge", "act",
    "type_package", "interface", "workflow", "rule", "preference",
)
_V0_SETUP_TYPES = ("type_package", "interface", "workflow", "rule", "preference")
# Context types on v0, where project and personal still say `role: container`.
_CONTEXT_BASES = ("project", "personal")

ITEMS_HEADER = "# Generated from the `in` fields. Jah rebuilds it; never edit by hand.\n"
ITEMS_FIELD = "items"


@dataclass
class SessionContext:
    """The session's instance.yaml (`doc`) and the context it belongs to."""

    doc: dict
    context_id: str
    context_path: Path | None


# ---------------------------------------------------------------- reading

# libyaml's safe loader when PyYAML has it (about four times faster); same documents.
_SafeLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _yaml(text: str) -> Any:
    return yaml.load(text, Loader=_SafeLoader)  # a safe loader: plain data only


_yaml_cache: dict[str, tuple[int, int, Any]] = {}
_walk_cache: "dict[str, tuple[_Walk, dict[str, Any]]]" = {}

# What the file system said, per path, while a walk runs: (mode, mtime_ns, size)
# or None when missing. A cached walk is reused only while every path still says
# the same (see `_Layout.walk`).
_CHANGED = ("changed",)
_recording: "dict[str, Any] | None" = None


def _sig(key: str) -> Any:
    try:
        st = os.stat(key)
    except OSError:
        return None
    return (st.st_mode, st.st_mtime_ns, st.st_size)


def _note(key: str, sig: Any) -> Any:
    if _recording is not None and _recording.setdefault(key, sig) != sig:
        _recording[key] = _CHANGED
    return sig


def _probe(path: Path) -> Any:
    key = os.fspath(path)
    return _note(key, _sig(key))


def _is_file(path: Path) -> bool:
    sig = _probe(path)
    return sig is not None and stat.S_ISREG(sig[0])


def _is_dir(path: Path) -> bool:
    sig = _probe(path)
    return sig is not None and stat.S_ISDIR(sig[0])


def _still(probes: dict) -> bool:
    return all(_sig(key) == sig for key, sig in probes.items())


def _load(path: Path) -> Any:
    key = os.fspath(path)
    try:
        st = os.stat(key)
    except OSError:
        _note(key, None)
        return None
    _note(key, (st.st_mode, st.st_mtime_ns, st.st_size))
    hit = _yaml_cache.get(key)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    try:
        with open(key, encoding="utf-8") as fh:
            data = _yaml(fh.read())
    except Exception:  # unreadable or invalid YAML declares nothing
        data = None
    if len(_yaml_cache) > 20000:
        _yaml_cache.clear()
    _yaml_cache[key] = (st.st_mtime_ns, st.st_size, data)
    return data


def _read(path: Path) -> dict:
    """A YAML mapping from a file, or {} (cached; never mutate the result)."""
    data = _load(path)
    return data if isinstance(data, dict) else {}


def _doc(folder: Path) -> dict:
    return _read(folder / "instance.yaml")


def _frontmatter(path: Path) -> dict:
    """The YAML frontmatter of a markdown file, or {}."""
    try:
        with open(path, encoding="utf-8") as fh:
            first = fh.readline()
            if first.strip() != "---":
                return {}
            lines = []
            for line in fh:
                if line.strip() == "---":
                    break
                lines.append(line)
            else:
                return {}
    except (OSError, UnicodeDecodeError):
        return {}
    try:
        data = _yaml("".join(lines))
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _pruned(name: str) -> bool:
    return name.startswith(".") or name in PRUNED_NAMES


def _clean_rel(storage: object) -> str | None:
    """A field's storage as a clean relative path, or None (templates, instance_ref, escapes, pruned)."""
    if not isinstance(storage, str):
        return None
    text = storage.strip()
    rel = text.strip("/")
    if not rel or "{" in rel or rel == "instance_ref" or text.startswith("/"):
        return None
    parts = rel.split("/")
    if any(part in ("", ".", "..") or _pruned(part) for part in parts):
        return None
    return rel


def _fields(data: dict) -> dict:
    fields = data.get("fields")
    return fields if isinstance(fields, dict) else {}


def _is_directory(data: dict) -> bool:
    return str(data.get("type") or "") in DIRECTORY_TYPES


def _sets_sensitivity(data: object) -> bool:
    return isinstance(data, dict) and data.get("sensitivity") not in (None, False, "")


def _list_folder(items: list) -> str | None:
    """The one folder that holds a list's items (`workflows` for `workflows/expand-page/`), or None."""
    parents = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        rel = _clean_rel(item.get("storage"))
        if rel is None:
            continue
        parents.add(Path(rel).parent.as_posix())
    if len(parents) != 1:
        return None
    parent = parents.pop()
    return None if parent in ("", ".") else parent


def _ids(value: object) -> list[str]:
    """A membership value as ids: a list, a map (its keys) or one string."""
    if value is None:
        return []
    if isinstance(value, dict):
        items = list(value.keys())
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        items = [value]
    out: list[str] = []
    for item in items:
        if isinstance(item, (str, int, float)) and str(item).strip():
            text = str(item).strip()
            if text not in out:
                out.append(text)
    return out


def _abs(path: Path | str, principal: str | None = None) -> Path:
    p = Path(path).expanduser()
    if p.is_absolute():
        return Path(os.path.abspath(p))
    text = p.as_posix()
    if text.split("/", 1)[0] in ("users", "system"):
        return Path(os.path.abspath(env.repo_root() / p))
    return Path(os.path.abspath(env.principal_root(principal) / p))


def _within(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def _same(a: Path | None, b: Path | None) -> bool:
    if a is None or b is None:
        return False
    if a == b:
        return True
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False


def _instance_folder(owner: Path | str, principal: str | None = None) -> Path:
    p = _abs(owner, principal)
    return p.parent if p.name == "instance.yaml" else p


def _field_path_in(folder: Path, spec: object) -> Path | None:
    if isinstance(spec, dict):
        rel = _clean_rel(spec.get("storage"))
        return folder / rel if rel else None
    if isinstance(spec, list):
        parent = _list_folder(spec)
        return folder / parent if parent else None
    return None


def _norm_type(value: object) -> str:
    text = str(value or "").strip()
    return text.removeprefix("type.") if text != "type" else text


# ---------------------------------------------------------------- the model (one per call)


class _Layout:
    """What one public call needs: the principal's declarations, read once."""

    def __init__(self, principal: str | None = None) -> None:
        self.principal = principal
        self.root = env.principal_root(principal)
        self._registry: dict | None = None
        self._walk: _Walk | None = None
        self._contexts: list[tuple[str, Path]] | None = None
        self._ancestors: dict[str, list[str]] = {}
        self._type_yaml: dict[str, dict] = {}

    # -- the principal and its stores
    def doc(self) -> dict:
        return _doc(self.root)

    def version(self) -> str:
        return "v1" if ITEMS_FIELD in _fields(self.doc()) else "v0"

    def field(self, owner: Path, name: str) -> Path | None:
        return _field_path_in(owner, _fields(_doc(owner)).get(name))

    def items_root(self) -> Path | None:
        return self.field(self.root, "items")

    def setup_root(self) -> Path | None:
        return self.field(self.root, "setup")

    def store(self, name: str) -> Path | None:
        if name not in _V1_STORES:
            raise ValueError(f"unknown store {name!r}; known: {', '.join(sorted(_V1_STORES))}")
        if self.version() == "v1":
            container = self.field(self.root, _V1_STORES[name])
            return self.field(container, name) if container else None
        field = _V0_FIELDS.get(name)
        return self.field(self.root, field) if field else None

    def registry_file(self) -> Path:
        return self.store("registry") or self.root / "registry.yaml"

    def types_root(self) -> Path:
        return self.store("types") or self.root / "types"

    # -- types
    def registry(self) -> dict:
        if self._registry is None:
            self._registry = _read(self.registry_file())
        return self._registry

    def type_key(self, name: object) -> str:
        key = _norm_type(name)
        reg = self.registry()
        aliases = reg.get("aliases") if isinstance(reg.get("aliases"), dict) else {}
        if key in aliases:
            return _norm_type(aliases[key])
        types = reg.get("types") if isinstance(reg.get("types"), dict) else {}
        if key in types:
            return key
        for k, entry in types.items():
            if isinstance(entry, dict) and entry.get("id") == f"type.{key}":
                return str(k)
        return key

    def ancestors(self, name: object) -> list[str]:
        """The type and its ancestors, nearest first."""
        memo = _norm_type(name)
        if memo not in self._ancestors:
            self._ancestors[memo] = self._find_ancestors(name)
        return list(self._ancestors[memo])

    def _find_ancestors(self, name: object) -> list[str]:
        types = self.registry().get("types")
        types = types if isinstance(types, dict) else {}
        key = self.type_key(name)
        chain: list[str] = []
        while key and key not in chain:
            chain.append(key)
            entry = types.get(key)
            if not isinstance(entry, dict) or not entry.get("extends"):
                break
            key = self.type_key(entry["extends"])
        return chain

    def type_yaml(self, key: str) -> dict:
        if key not in self._type_yaml:
            self._type_yaml[key] = self._find_type_yaml(key)
        return self._type_yaml[key]

    def _find_type_yaml(self, key: str) -> dict:
        types = self.registry().get("types")
        entry = types.get(key) if isinstance(types, dict) else None
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            return {}
        rel = entry["path"].strip().strip("/")
        if not rel or ".." in rel.split("/"):
            return {}
        return _read(self.registry_file().parent / rel / "type.yaml")

    def is_context_type(self, name: object) -> bool:
        if not name:
            return False
        for key in self.ancestors(name):
            if key in _CONTEXT_BASES or self.type_yaml(key).get("role") == "context":
                return True
        return False

    def is_personal_type(self, name: object) -> bool:
        return bool(name) and "personal" in self.ancestors(name)

    # -- homes
    def homes(self) -> list[tuple[str, Path, str]]:
        """(field name, folder, content type) of each home, items first, then setup (v1 only)."""
        out: list[tuple[str, Path, str]] = []
        if self.version() != "v1":
            return out
        for container in (self.items_root(), self.setup_root()):
            if container is None:
                continue
            for name, spec in _fields(_doc(container)).items():
                if not isinstance(spec, dict):
                    continue
                rel = _clean_rel(spec.get("storage"))
                if rel is None or "/" in rel:
                    continue
                path = container / rel
                content_type = spec.get("content_type") or _doc(path).get("content_type")
                if content_type:
                    out.append((str(name), path, self.type_key(content_type)))
        return out

    def store_for(self, type_key: str) -> Path | None:
        homes = self.homes()
        for key in self.ancestors(type_key):
            for _, path, content_type in homes:
                if content_type == key:
                    return path
        return None

    def is_setup_type(self, name: object) -> bool:
        if not name:
            return False
        if self.version() == "v1":
            home = self.store_for(str(name))
            setup = self.setup_root()
            return home is not None and setup is not None and home.parent == setup
        return any(key in _V0_SETUP_TYPES for key in self.ancestors(name))

    # -- the declared tree
    def walk(self) -> "_Walk":
        """The declared tree, read once per call; reused across calls while every
        file and folder it read is unchanged (mode, mtime and size)."""
        if self._walk is None:
            global _recording
            key = os.fspath(self.root)
            hit = _walk_cache.get(key)
            if hit is not None and _still(hit[1]):
                self._walk = hit[0]
                return self._walk
            outer, _recording = _recording, {}
            try:
                _probe(self.registry_file())
                walk = _Walk(self).run()
            finally:
                probes, _recording = _recording, outer
            if _CHANGED not in probes.values():
                if len(_walk_cache) > 8:
                    _walk_cache.clear()
                _walk_cache[key] = (walk, probes)
            self._walk = walk
        return self._walk

    def contexts(self) -> list[tuple[str, Path]]:
        if self._contexts is None:
            found: list[tuple[str, Path, bool]] = []
            for folder, data, spec_id in self.walk().instances:
                if not self.is_context_type(data.get("type")):
                    continue
                cid = str(data.get("id") or spec_id or f"{_norm_type(data.get('type'))}.{folder.name}")
                found.append((cid, folder, self.is_personal_type(data.get("type"))))
            personal = [(c, p) for c, p, is_personal in found if is_personal]
            others = [(c, p) for c, p, is_personal in found if not is_personal]
            self._contexts = personal + others
        return self._contexts

    def context_ids(self) -> set[str]:
        return {cid for cid, _ in self.contexts()}

    def personal(self) -> tuple[str, Path] | None:
        for cid, path in self.contexts():
            if self.is_personal_type(_doc(path).get("type")):
                return cid, path
        return None

    def personal_id(self) -> str:
        found = self.personal()
        return found[0] if found else "personal.main"

    def context_path(self, context_id: str) -> Path | None:
        for cid, path in self.contexts():
            if cid == context_id:
                return path
        return None

    def context_at(self, folder: Path) -> str | None:
        for cid, path in self.contexts():
            if _same(path, folder):
                return cid
        return None

    def resolve_context(self, ref: str) -> tuple[str, Path] | None:
        text = str(ref or "").strip().replace("\\", "/").rstrip("/")
        if not text:
            return None
        contexts = self.contexts()
        for cid, path in contexts:
            if cid == text:
                return cid, path
        candidates = [Path(text)] if Path(text).is_absolute() else [
            env.repo_root() / text, self.root / text, Path.cwd() / text]
        for cand in candidates:
            if cand.is_dir():
                for cid, path in contexts:
                    if _same(path, cand):
                        return cid, path
        name = Path(text).name
        for variant in env.project_name_candidates(name):
            for cid, path in contexts:
                if path.name == variant or cid.split(".", 1)[-1] == variant:
                    return cid, path
        return None

    # -- owners and membership
    def owner_of(self, path: Path) -> tuple[str, Path] | None:
        root = self.root
        cur = path
        if cur == root or root not in cur.parents:
            return None
        while cur != root:
            folder = cur.parent
            while not (folder / "instance.yaml").is_file():
                if folder == root:
                    break
                folder = folder.parent
            data = _doc(folder)
            rel = cur.relative_to(folder).as_posix()
            if _is_directory(data) and folder != root:
                cur = folder  # an item of a directory belongs to whoever declares the directory
                continue
            if _declares(data, rel):
                return str(data.get("id") or folder.relative_to(root).as_posix() or "."), folder
            return None
        return None

    def place(self, path: Path) -> list[tuple[str, Path]]:
        """The nearest context that declares the path, through its owners (membership implied by place)."""
        cur = path
        for _ in range(64):
            found = self.owner_of(cur)
            if found is None:
                return []
            oid, folder = found
            if self.is_context_type(_doc(folder).get("type")):
                return [(oid, folder)]
            if folder == self.root:
                return []
            cur = folder
        return []

    def ref_folder(self, value: object) -> Path | None:
        """A `main_instance` path (from the Jah root, the principal root, or absolute) as a folder."""
        if not isinstance(value, str) or not value.strip():
            return None
        text = value.strip().rstrip("/")
        p = Path(text).expanduser()
        tries: list[Path] = []
        if p.is_absolute():
            tries.append(p)
            marker = f"/users/{self.root.name}/"
            if marker in text + "/":
                tail = (text + "/").split(marker, 1)[1].strip("/")
                tries.append(self.root / tail if tail else self.root)
        else:
            tries += [env.repo_root() / p, self.root / p]
        for cand in tries:
            if (cand / "instance.yaml").is_file():
                return Path(os.path.abspath(cand))
        return None

    def membership(self, data: dict, path: Path | None = None) -> list[tuple[str, Path | None]]:
        if not isinstance(data, dict):
            data = {}
        if "in" in data:
            return [(cid, None) for cid in _ids(data.get("in"))]
        out: list[tuple[str, Path | None]] = []

        def add(cid: str, folder: Path | None) -> None:
            if cid and cid not in [c for c, _ in out]:
                out.append((cid, folder))

        folder = self.ref_folder(data.get("main_instance"))
        if folder is not None and self.is_context_type(_doc(folder).get("type")):
            add(str(_doc(folder).get("id") or self.context_at(folder) or ""), folder)
        for value in _ids(data.get("project")):
            if value in self.context_ids():
                add(value, self.context_path(value))
            else:
                found = self.resolve_context(value)
                if found:
                    add(found[0], found[1])
                else:
                    add(value, None)
        about = data.get("about")
        if about:
            known = self.context_ids()
            for value in _ids(about):
                if value in known:
                    add(value, self.context_path(value))
        if out:
            return out
        if path is not None:
            return self.place(path)
        return []

    # -- linked items
    def link_collections(self) -> list[tuple[str, Path, dict, str]]:
        """(group key, folder, directory data, content type) scanned for linked items.

        v1: every home except the types home; the key is the home's field name.
        v0: every declared collection of an item type; the key is the content type.
        """
        out: list[tuple[str, Path, dict, str]] = []
        seen: set[Path] = set()
        if self.version() == "v1":
            for name, path, content_type in self.homes():
                if "type_package" in self.ancestors(content_type) or path in seen:
                    continue
                seen.add(path)
                out.append((name, path, _doc(path), content_type))
            return out
        for coll in self.walk().collections:
            chain = self.ancestors(coll.content_type)
            if coll.path in seen or "type_package" in chain:
                continue
            if not any(key in _V0_ITEM_TYPES for key in chain):
                continue
            seen.add(coll.path)
            out.append((coll.content_type, coll.path, coll.data, coll.content_type))
        return out

    def linked(self, context_id: str, type_key: str | None = None) -> list[tuple[str, str, dict]]:
        """(group key, item type, {id, path, title}) for each item linked to the context."""
        personal_id = self.personal_id()
        want = self.type_key(type_key) if type_key else None
        out: list[tuple[str, str, dict]] = []
        seen: set[Path] = set()
        for group, folder, ddata, content_type in self.link_collections():
            for item_path, item in _items_in(folder, ddata):
                if item_path in seen:
                    continue
                seen.add(item_path)
                item_type = self.type_key(item.get("type") or content_type)
                if want and want not in self.ancestors(item_type):
                    continue
                ids = [cid for cid, _ in self.membership(item, item_path)]
                if context_id in ids or (context_id == personal_id and not ids):
                    entry = {"id": str(item.get("id")), "path": item_path.relative_to(self.root).as_posix()}
                    title = item.get("title") or item.get("name")
                    if isinstance(title, (str, int, float)) and str(title).strip():
                        entry["title"] = str(title)
                    out.append((group, item_type, entry))
        return out

    def items_file(self, context_path: Path) -> Path | None:
        spec = _fields(_doc(context_path)).get(ITEMS_FIELD)
        if not isinstance(spec, dict) or not spec.get("derived"):
            return None
        rel = _clean_rel(spec.get("storage"))
        return context_path / rel if rel else None

    def items_doc(self, context_id: str) -> dict:
        groups: dict[str, list[dict]] = {}
        for group, _, entry in self.linked(context_id):
            groups.setdefault(group, []).append(entry)
        doc: dict[str, Any] = {"context": context_id, "rebuilt": env.now().isoformat(timespec="seconds")}
        for group, _, _, _ in self.link_collections():
            if group in groups and group not in doc:
                doc[group] = sorted(groups[group], key=lambda e: e["id"])
        return doc


@dataclass
class _Collection:
    path: Path
    content_type: str
    owner: Path
    field: str
    data: dict
    is_list: bool


class _Walk:
    """Every instance and collection reached from the principal through declarations."""

    def __init__(self, layout: _Layout) -> None:
        self.layout = layout
        self.instances: list[tuple[Path, dict, str | None]] = []
        self.collections: list[_Collection] = []
        self._seen: set[Path] = set()
        self._deferred: list[tuple[Path, dict, str | None]] = []
        self._leaves = {p for p in (layout.store("types"), layout.store("activity")) if p is not None}

    def run(self) -> "_Walk":
        root = self.layout.root
        self._visit(root, _doc(root), None)
        while self._deferred:
            folder, data, spec_id = self._deferred.pop(0)
            self._visit(folder, data, spec_id, defer=False)
        return self

    def _visit(self, folder: Path, data: dict, spec_id: str | None, defer: bool = True) -> None:
        if folder in self._seen:
            return
        if defer and str(data.get("kind") or "") == "project_archive":
            self._deferred.append((folder, data, spec_id))
            return
        self._seen.add(folder)
        self.instances.append((folder, data, spec_id))
        for name, spec in _fields(data).items():
            if isinstance(spec, list):
                self._list(folder, str(name), spec)
            elif isinstance(spec, dict):
                self._field(folder, str(name), spec)
        if _is_directory(data):
            self._items(folder, data)

    def _list(self, folder: Path, name: str, items: list) -> None:
        parent = _list_folder(items)
        types = []
        for item in items:
            if isinstance(item, dict) and item.get("type"):
                key = self.layout.type_key(item["type"])
                if key not in types:
                    types.append(key)
        if parent:
            pdir = folder / parent
            for key in types:
                self.collections.append(_Collection(pdir, key, folder, name, _doc(pdir), True))
        for item in items:
            if not isinstance(item, dict):
                continue
            rel = _clean_rel(item.get("storage"))
            if rel and _is_file(folder / rel / "instance.yaml"):
                self._visit(folder / rel, _doc(folder / rel), item.get("id"))

    def _field(self, folder: Path, name: str, spec: dict) -> None:
        rel = _clean_rel(spec.get("storage"))
        if rel is None:
            return
        path = folder / rel
        is_folder = _is_dir(path)
        ddata = _doc(path) if is_folder else {}  # a file or a missing path declares nothing
        content_type = spec.get("content_type") or ddata.get("content_type")
        is_dir = str(spec.get("type") or "") in DIRECTORY_TYPES or bool(content_type) or _is_directory(ddata)
        if is_dir and content_type:
            self.collections.append(
                _Collection(path, self.layout.type_key(content_type), folder, name, ddata or spec, False))
        if path in self._leaves or not is_folder:
            return
        if ddata:
            self._visit(path, ddata, spec.get("id"))
        elif is_dir:
            if str(spec.get("kind") or "") == "project_archive":
                self._deferred.append((path, dict(spec, fields={}), spec.get("id")))
                return
            self._items(path, spec)

    def _items(self, folder: Path, data: dict) -> None:
        if folder in self._leaves or _probe(folder / ".git") is not None:
            return
        if _probe(folder) is None:  # the folder's mtime changes when an entry comes or goes
            return
        try:
            with os.scandir(folder) as found:
                names = sorted(entry.name for entry in found if entry.is_dir())
        except OSError:
            return
        for name in names:  # only folders can hold an instance.yaml
            if _pruned(name):
                continue
            child = folder / name
            inst = child / "instance.yaml"
            if _is_file(inst):
                self._visit(child, _read(inst), None)


def _declares(data: dict, rel: str) -> bool:
    """Does an instance declare this path (relative to its folder) through one of its fields?"""
    for spec in _fields(data).values():
        if isinstance(spec, list):
            parent = _list_folder(spec)
            if parent and (rel == parent or rel.startswith(parent + "/")):
                return True
            specs = spec
        else:
            specs = [spec]
        for item in specs:
            if not isinstance(item, dict):
                continue
            storage = _clean_rel(item.get("storage"))
            if storage and (rel == storage or rel.startswith(storage + "/")):
                return True
    return False


def _covering_fields(data: dict, rel: str) -> list[tuple[str, dict]]:
    out = []
    for name, spec in _fields(data).items():
        for item in spec if isinstance(spec, list) else [spec]:
            if not isinstance(item, dict):
                continue
            storage = _clean_rel(item.get("storage"))
            if storage and (rel == storage or rel.startswith(storage + "/")):
                out.append((str(name), item))
    return out


def _items_in(folder: Path, ddata: dict) -> Iterator[tuple[Path, dict]]:
    """The item instances directly in a collection: folders with an instance.yaml,
    `<group>/<name>.yaml` and `<name>.yaml` files, and markdown files with an id in their frontmatter."""
    catalog = str(ddata.get("catalog") or "")
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return
    for name in names:
        if _pruned(name) or name in ("instance.yaml", "README.md") or name == catalog:
            continue
        child = folder / name
        if child.is_dir():
            inst = child / "instance.yaml"
            if inst.is_file():
                data = _read(inst)
                if data.get("id"):
                    yield child, data
                continue
            try:
                inner = sorted(os.listdir(child))
            except OSError:
                continue
            for item in inner:
                if item.endswith((".yaml", ".yml")) and not _pruned(item) and (child / item).is_file():
                    data = _read(child / item)
                    if data.get("id") and data.get("type"):
                        yield child / item, data
        elif name.endswith(".md"):
            fm = _frontmatter(child)
            if fm.get("id"):
                yield child, fm
        elif name.endswith((".yaml", ".yml")):
            data = _read(child)
            if data.get("id") and data.get("type"):
                yield child, data


def _render_items(doc: dict) -> str:
    def scalar(value: object) -> str:
        text = yaml.safe_dump(value, allow_unicode=True, width=1_000_000, default_flow_style=True)
        text = text.strip()
        return text[: -len("...")].strip() if text.endswith("...") else text

    lines = [ITEMS_HEADER.rstrip("\n")]
    for key, value in doc.items():
        if isinstance(value, list):
            lines.append(f"{key}:")
            for entry in value:
                # Dumped as one flow mapping, so a value is quoted for the flow context it
                # sits in (a title with ", " or brackets stays one string).
                flow = yaml.safe_dump(dict(entry), allow_unicode=True, width=1_000_000,
                                      default_flow_style=True, sort_keys=False).strip()
                lines.append(f"  - {flow}")
        else:
            lines.append(f"{key}: {scalar(value)}")
    return "\n".join(lines) + "\n"


def _without_rebuilt(data: object) -> object:
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if k != "rebuilt"}
    return data


def _read_fresh(path: Path) -> object:
    try:
        return _yaml(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None


# ---------------------------------------------------------------- public names (switch-plan §1.4)


def version(*, principal: str | None = None) -> str:
    """`v1` when the principal declares `items`, else `v0`."""
    return _Layout(principal).version()


def principal_doc(*, principal: str | None = None) -> dict:
    """The principal's instance.yaml as a mapping (a copy; {} when missing)."""
    return dict(_Layout(principal).doc())


def field_path(owner: Path, name: str) -> Path | None:
    """Where an instance's field lives: `owner` is the instance's folder (or its instance.yaml).

    The declared path, whether or not it exists yet. A list-form field gives
    the one folder that holds its items (`workflows/` for
    `[workflows/expand-page/]`), or None when they sit in different folders.
    None when the field is not declared or has no plain storage.
    """
    folder = _instance_folder(owner)
    return _field_path_in(folder, _fields(_doc(folder)).get(name))


def store_named(name: str, *, principal: str | None = None) -> Path | None:
    """One of the principal's stores: registry, types, activity, knowledge, connectors, moved, migrations.

    v1: the field of `setup` or `items` with that name. v0: the principal
    field `registry`, `types`, `activity`, `knowledge_base` or `connectors`;
    None when it is not declared (and always for moved and migrations).
    """
    return _Layout(principal).store(name)


def items_root(*, principal: str | None = None) -> Path | None:
    """The `items` instance's folder (v1), else None."""
    return _Layout(principal).items_root()


def setup_root(*, principal: str | None = None) -> Path | None:
    """The `setup` instance's folder (v1), else None."""
    return _Layout(principal).setup_root()


def registry_file(*, principal: str | None = None) -> Path:
    """The registry. Its type entries' paths are relative to this file's folder.

    v1: `setup`'s `registry` field. v0: the principal's `registry` field, or
    `registry.yaml` in the principal root when a v0 principal does not declare it.
    """
    return _Layout(principal).registry_file()


def types_root(*, principal: str | None = None) -> Path:
    """The folder of the principal's type packages (the `types` store; v0 default `types/`)."""
    return _Layout(principal).types_root()


def store_for(type_key: str) -> Path | None:
    """The type's home: the directory field of `items` or `setup` whose content_type is the type
    or its nearest ancestor (v1). None on v0, and for a type with no home (documents)."""
    return _Layout().store_for(type_key)


def collections(type_key: str) -> list[Path]:
    """Every folder where instances of the type may be: its home first, then every declared
    collection anywhere whose content_type is the type or an ancestor, list-form declarations
    included (the folder holding the list's items). Type packages are not included; callers add them."""
    lay = _Layout()
    wanted = set(lay.ancestors(type_key))
    out: list[Path] = []
    home = lay.store_for(type_key)
    if home is not None:
        out.append(home)
    for coll in lay.walk().collections:
        if coll.content_type in wanted and coll.path not in out:
            out.append(coll.path)
    return out


def contexts() -> list[tuple[str, Path]]:
    """Every context (id, folder) at any depth, archived included; personal first.

    A context is an instance whose type (or an ancestor) has `role: context`,
    or is `project` or `personal` (v0, where they still say `role: container`).
    Archived ones come last, as in the id index.
    """
    return list(_Layout().contexts())


def context_path(context_id: str) -> Path | None:
    """The folder of a context id (the first, if a v0 Jah declares the id twice)."""
    return _Layout().context_path(context_id)


def context_slug(context_id: str) -> str:
    """The context's folder name (`demo`, `club`, `personal`): the slug of session ids."""
    path = _Layout().context_path(context_id)
    if path is not None:
        return path.name
    return str(context_id).split(".", 1)[-1]


def resolve_context(ref: str) -> tuple[str, Path] | None:
    """A context from a context id, a path (Jah root, principal root, working folder or absolute)
    or a folder name, accepting today's variants (`-`/`_`, the `project.` prefix)."""
    return _Layout().resolve_context(ref)


def owner_of(path: Path) -> tuple[str, Path] | None:
    """The instance that declares a path: (its id, its folder), or None when nothing does.

    An item of a directory belongs to the instance that declares the
    directory (a session in `projects/demo/sessions/` to project.demo; one in
    `items/sessions/` to the items instance). The principal root has no owner.
    """
    return _Layout().owner_of(_abs(path))


def membership(data: dict, path: Path | None = None) -> list[str]:
    """The contexts an item belongs to, by id.

    `in` when present (a list, or a page's map of id → all / block ids).
    Otherwise the old fields: `main_instance` (a path from the Jah root, the
    principal root, or absolute), `project`, and the context ids named in
    `about`. Otherwise, when `path` is given, the nearest context that
    declares it (implied by place). [] means no context: personal.
    """
    lay = _Layout()
    return [cid for cid, _ in lay.membership(data, _abs(path) if path is not None else None)]


def in_scope(data: dict, context_id: str, path: Path | None = None) -> bool:
    """Does this item apply in the context (§1.1)?

    True when its membership names the context, or its `applies_to` does.
    For setup item types (rule, workflow, preference, interface, type
    package), also when its membership is empty or personal and its
    `applies_to` names no context. An item with no membership is in scope of
    personal. Never through a parent context.
    """
    lay = _Layout()
    data = data if isinstance(data, dict) else {}
    ids = [cid for cid, _ in lay.membership(data, _abs(path) if path is not None else None)]
    if context_id in ids:
        return True
    applies = _ids(data.get("applies_to"))
    if context_id in applies:
        return True
    personal_id = lay.personal_id()
    personal_like = not ids or all(cid == personal_id for cid in ids)
    if not ids and context_id == personal_id:
        return True
    if personal_like and lay.is_setup_type(data.get("type")):
        known = lay.context_ids()
        return not any(a in known for a in applies)
    return False


def session_context(session_path: Path) -> SessionContext:
    """The session's instance.yaml and its context: the first membership that resolves,
    else the context by place, else personal."""
    lay = _Layout()
    folder = _instance_folder(session_path)
    doc = dict(_doc(folder))
    pairs = lay.membership(doc, folder)
    for cid, cpath in pairs:
        cpath = cpath or lay.context_path(cid)
        if cpath is not None:
            return SessionContext(doc, cid, cpath)
    place = lay.place(folder)
    if place:
        return SessionContext(doc, place[0][0], place[0][1])
    if pairs:
        return SessionContext(doc, pairs[0][0], None)
    found = lay.personal()
    return SessionContext(doc, found[0] if found else "personal.main", found[1] if found else None)


def is_sensitive(path: Path) -> bool:
    """True when acts about this path may not carry content.

    Sensitive: `sensitivity` set on the instance itself (an instance.yaml, a
    page's frontmatter, a YAML file instance); on a field declaration that
    covers it, in an instance.yaml above it or in that instance's type.yaml
    (and its ancestors'); or on any instance.yaml above it, up to the
    principal root. On v0 also personal's declared `documents` and `profile`
    fields, and every session's `compiled_context` field.
    """
    lay = _Layout()
    p = _abs(path)
    root = lay.root
    inside = _within(p, root)
    if p.is_dir():
        if _sets_sensitivity(_doc(p)):
            return True
    elif p.suffix.lower() == ".md" and p.is_file():
        if _sets_sensitivity(_frontmatter(p)):
            return True
    elif p.suffix.lower() in (".yaml", ".yml") and p.is_file() and p.name != "instance.yaml":
        data = _read(p)
        if data.get("id") and _sets_sensitivity(data):
            return True

    if inside:
        folder = p.parent if p != root else root
        while True:
            data = _doc(folder)
            if data:
                rel = p.relative_to(folder).as_posix()
                chain = lay.ancestors(data.get("type")) if data.get("type") else []
                type_fields = [_fields(lay.type_yaml(key)) for key in chain]
                for name, spec in _covering_fields(data, rel):
                    if _sets_sensitivity(spec) or any(_sets_sensitivity(tf.get(name)) for tf in type_fields):
                        return True
                for tf in type_fields:
                    for tspec in tf.values():
                        if not isinstance(tspec, dict) or not _sets_sensitivity(tspec):
                            continue
                        storage = _clean_rel(tspec.get("storage"))
                        if storage and (rel == storage or rel.startswith(storage + "/")):
                            return True
            if folder == root:
                break
            folder = folder.parent

    folder = p if p.is_dir() else p.parent
    while True:
        if inside and folder == root:
            break
        if folder != p and _sets_sensitivity(_doc(folder)):
            return True
        if (inside and not _within(folder.parent, root)) or folder.parent == folder:
            break
        folder = folder.parent

    if lay.version() == "v0" and inside:
        found = lay.personal()
        if found is not None:
            for name in ("documents", "profile"):
                fp = lay.field(found[1], name)
                if fp is not None and _within(p, fp):
                    return True
        folder = p.parent
        while folder != root and _within(folder, root):
            data = _doc(folder)
            if data:
                chain = lay.ancestors(data.get("type")) if data.get("type") else []
                if "session" in chain:
                    cc = lay.field(folder, "compiled_context")
                    for key in chain if cc is None else []:
                        tspec = _fields(lay.type_yaml(key)).get("compiled_context")
                        rel = _clean_rel(tspec.get("storage")) if isinstance(tspec, dict) else None
                        if rel:
                            cc = folder / rel
                            break
                    if cc is not None and p == cc:
                        return True
                break
            folder = folder.parent
    return False


def level_for(path: Path, session_path: Path | None = None) -> str:
    """The write level of a path: L5 under `system/`; L4 for personal's profile field and the
    registry file; L2 inside `session_path`; L3 elsewhere."""
    lay = _Layout()
    p = _abs(path)
    system = env.repo_root() / "system"
    for candidate in (p,) + ((p.resolve(),) if p.exists() else ()):
        if _within(candidate, system) or (system.exists() and _within(candidate, system.resolve())):
            return "L5"
    found = lay.personal()
    profile = lay.field(found[1], "profile") if found else None
    if _same(p, profile) or _same(p, lay.registry_file()):
        return "L4"
    if session_path is not None:
        sp = _abs(session_path)
        if _within(p, sp) or (p.exists() and sp.exists() and _within(p.resolve(), sp.resolve())):
            return "L2"
    return "L3"


def linked_items(context_id: str, type_key: str | None = None) -> dict[str, list[dict]]:
    """What is linked to a context, live from the `in` fields: item type → [{id, path, title}].

    Paths are from the principal root; `title` when the item has one; entries
    sorted by id. For personal: items with no membership or with personal's
    id. v1 reads the homes (type packages aside: the registry finds those);
    v0 reads every declared collection of an item type, with membership from
    the old fields or by place. `type_key` keeps that type and its subtypes.
    """
    lay = _Layout()
    out: dict[str, list[dict]] = {}
    for _, item_type, entry in lay.linked(context_id, type_key):
        out.setdefault(item_type, []).append(entry)
    return {key: sorted(entries, key=lambda e: e["id"]) for key, entries in out.items()}


def items_file(context_id: str) -> Path | None:
    """The context's declared derived `items` field (`items.yaml`), or None."""
    lay = _Layout()
    path = lay.context_path(context_id)
    return lay.items_file(path) if path is not None else None


def items_doc(context_id: str) -> dict:
    """What `refresh_items` would write for a context, as a mapping (`rebuilt` is now)."""
    return _Layout().items_doc(context_id)


def stale_items(context_id: str | None = None) -> list[Path]:
    """Declared `items.yaml` files that are missing or differ (apart from `rebuilt`) from
    what `refresh_items` would write. v1 only; [] on v0."""
    lay = _Layout()
    if lay.version() != "v1":
        return []
    out = []
    for cid, path in lay.contexts():
        if context_id is not None and cid != context_id:
            continue
        target = lay.items_file(path)
        if target is None:
            continue
        current = _read_fresh(target) if target.is_file() else None
        if _without_rebuilt(current) != _without_rebuilt(lay.items_doc(cid)):
            out.append(target)
    return out


def refresh_items(context_id: str | None = None, principal: str | None = None) -> list[Path]:
    """Write `items.yaml` for one context, or every context, on v1; nothing on v0.

    Only contexts that declare the derived `items` field get one. A file that
    already says the same (apart from `rebuilt`) is left as it is. Returns the
    files written. `principal` defaults to the active one.
    """
    lay = _Layout(principal)
    if lay.version() != "v1":
        return []
    written: list[Path] = []
    for cid, path in lay.contexts():
        if context_id is not None and cid != context_id:
            continue
        target = lay.items_file(path)
        if target is None:
            continue
        doc = lay.items_doc(cid)
        if target.is_file() and _without_rebuilt(_read_fresh(target)) == _without_rebuilt(doc):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_render_items(doc), encoding="utf-8")
        written.append(target)
    return written
