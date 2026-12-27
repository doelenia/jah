#!/usr/bin/env python3
"""Id index: instance ids and page ids to paths, from declared structure only.

The index follows the principal's `instance.yaml` down (through `personal`,
`projects`, `items` and `setup` on the new layout): every field with a
`storage` (recording its `id` when it has one), every folder that holds an
`instance.yaml`, the items of directory instances (one level: `<name>/` with
an `instance.yaml`, `<group>/<name>.yaml`, pages), the entries of source
catalogs (`catalog_entries`), the registry's types and their type packages,
and the frontmatter of pages in `page_dirs()`. The registry, the type
packages and the activity store are found through `layout` (declarations
only, on either layout). It never walks every file: a principal's tree can
hold millions of files under code folders, and it only lists a folder that
structure declares. Hidden folders, `node_modules`, `.next`, `.venv`, `.git`
and the activity store are never entered. Derived fields (`derived: true`,
such as a context's `items.yaml`) are not instances: the index skips them.

Order, so that "the first wins" is well defined: the registry's types, then
the principal's fields in the order written, depth first; a directory's
fields before its items, items by name, then its catalog's entries; pages
when their directory is reached; archived projects (`kind: project_archive`)
last. When two instances claim one id, the first is kept and the other is
reported in `scan_index().duplicates`.

Moved things: `resolve_id` follows a retired id, and `resolve_path` an old
path, through the principal's `moved` store (`setup/moved.yaml` on the new
layout; `moved_id`, `moved_path`).

The index is rebuilt from files, never stored as truth. Spec:
system/agent/interface.md §2.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import layout
from addresses.grammar import Address, is_instance_id, parse_address
from pages.lib import load_yaml, read_frontmatter

# Folder names never entered; hidden names (`.git`, `.next`, `.venv`, …) are pruned too.
PRUNED_NAMES = frozenset({"node_modules", ".next", ".venv", ".git"})

_DIRECTORY_TYPES = frozenset({"directory", "type.directory"})


def is_pruned_name(name: str) -> bool:
    """True for a folder or file name the index, the watcher and tracked_file never enter."""
    return name.startswith(".") or name in PRUNED_NAMES


# ---------------------------------------------------------------- YAML, cached by mtime

_yaml_cache: dict[str, tuple[int, int, dict]] = {}
_YAML_CACHE_MAX = 50000


def read_yaml(path: Path) -> dict:
    """A YAML mapping from a file, or {} (cached by mtime and size; do not mutate the result)."""
    key = os.fspath(path)
    try:
        st = os.stat(key)
    except OSError:
        return {}
    hit = _yaml_cache.get(key)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    try:
        with open(key, encoding="utf-8") as fh:
            data = load_yaml(fh.read())
    except Exception:  # unreadable or invalid YAML: no declarations
        data = None
    data = data if isinstance(data, dict) else {}
    if len(_yaml_cache) >= _YAML_CACHE_MAX:
        _yaml_cache.clear()
    _yaml_cache[key] = (st.st_mtime_ns, st.st_size, data)
    return data


def _principal_root(principal: str | None = None) -> Path:
    from env import principal_root

    return principal_root(principal)


def type_id(value: object) -> str | None:
    """`page` or `type.page` → `type.page` (a type itself is of type `type`)."""
    if not isinstance(value, str) or not value:
        return None
    if value == "type":
        return value
    return value if value.startswith("type.") else f"type.{value}"


def is_directory(data: dict) -> bool:
    return str(data.get("type") or "") in _DIRECTORY_TYPES


def is_derived(spec: object) -> bool:
    """True for a derived field (`derived: true`, such as `items.yaml`): rebuilt by Jah, never an instance."""
    return isinstance(spec, dict) and spec.get("derived") is True


# ---------------------------------------------------------------- types, through layout

def _types(principal: str | None = None) -> tuple[dict, Path]:
    """The registry's `types` mapping and the folder its entry paths are read from (the registry file's)."""
    reg_file = layout.registry_file(principal=principal)
    types = read_yaml(reg_file).get("types")
    return (types if isinstance(types, dict) else {}), reg_file.parent


def _type_folder(entry: object, base: Path) -> Path | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
        return None
    rel = entry["path"].strip().strip("/")
    if not rel or ".." in rel.split("/"):
        return None
    return base / rel


def _chain(types: dict, value: object) -> list[str]:
    """A type and its ancestors, nearest first, as registry keys (`source` when unregistered)."""
    key = str(value or "").strip().removeprefix("type.")
    chain: list[str] = []
    while key and key not in chain:
        chain.append(key)
        entry = types.get(key)
        if not isinstance(entry, dict) or not entry.get("extends"):
            break
        key = str(entry["extends"]).removeprefix("type.")
    return chain


# ---------------------------------------------------------------- source catalogs

_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(.*?)[ \t#]*$")
_BULLET_RE = re.compile(r"^[ \t]*[-*+][ \t]+\*\*([A-Za-z_][A-Za-z0-9_ ]*):\*\*[ \t]*(.*?)[ \t]*$")
_NAME_KEYS = ("name", "title")
_PATH_KEYS = ("path_or_url", "path", "url")


def _unquote(value: str) -> str:
    text = value.strip()
    for left, right in (("`", "`"), ('"', '"'), ("'", "'"), ("<", ">")):
        if len(text) >= 2 and text.startswith(left) and text.endswith(right):
            return text[1:-1].strip()
    return text


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def catalog_entries(path: Path) -> list[dict]:
    """The entries of a catalog file, as `{id, name?, path_or_url?}`, in file order.

    Two forms are read: bullet entries (`- **id:** source.x`, with
    `- **path_or_url:**` and `- **name:**` or `- **title:**` below it, named
    after the heading above when they have no name), and table rows under a
    header with an `id` column (`name` or `title`; `path_or_url`, `path` or
    `url`). Values may be in backticks. An id that is not an instance id is
    skipped.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    entries: list[dict] = []
    heading: str | None = None
    current: dict | None = None
    columns: list[str] | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|"):
            cells = _cells(stripped)
            if columns is None:
                lowered = [c.lower() for c in cells]
                columns = lowered if "id" in lowered else None
                continue
            if all(set(c) <= set("-: ") for c in cells):
                continue
            row = dict(zip(columns, (_unquote(c) for c in cells)))
            entry: dict = {"id": row.get("id", "")}
            name = next((row[k] for k in _NAME_KEYS if row.get(k)), None)
            where = next((row[k] for k in _PATH_KEYS if row.get(k)), None)
            if name:
                entry["name"] = name
            if where:
                entry["path_or_url"] = where
            if is_instance_id(entry["id"]):
                entries.append(entry)
            current = None
            continue
        columns = None
        match = _HEADING_RE.match(stripped)
        if match:
            heading, current = match.group(1).strip() or None, None
            continue
        match = _BULLET_RE.match(line)
        if not match:
            continue
        key, value = match.group(1).strip().lower(), _unquote(match.group(2))
        if key == "id":
            current = {"id": value}
            if heading:
                current["name"] = heading
            if is_instance_id(value):
                entries.append(current)
        elif current is not None and value:
            if key in _NAME_KEYS:
                current["name"] = value
            elif key in _PATH_KEYS and "path_or_url" not in current:
                current["path_or_url"] = value
    return entries


def _entry_path(folder: Path, catalog: Path, where: object) -> Path:
    """Where a catalog entry lives: its local file (relative to the catalog's folder) when it exists, else the catalog."""
    if isinstance(where, str):
        text = where.strip()
        if text and "://" not in text and not text.startswith(("/", "~")) and "{" not in text:
            parts = text.split("/")
            if not any(part in ("", ".", "..") or is_pruned_name(part) for part in parts):
                candidate = folder / text
                if candidate.exists():
                    return candidate
    return catalog


# ---------------------------------------------------------------- moved things

def _moved(principal: str | None = None) -> dict:
    path = layout.store_named("moved", principal=principal)
    return read_yaml(path) if path is not None else {}


def moved_path(rel: str, principal: str | None = None) -> str | None:
    """Where an old path (from the principal root) moved to, through the `moved` store's `paths`, or None.

    A moved folder covers everything under it; the longest match wins, and a
    path that moved again is followed. A path written from the Jah root
    (`users/<id>/…`, the form much session history uses) is read from the
    principal root. None on the old layout (no `moved` store) and for a path
    that never moved.
    """
    paths = _moved(principal).get("paths")
    if not isinstance(paths, dict):
        return None
    text = str(rel or "").strip().replace("\\", "/").strip("/")
    owner = f"users/{_principal_root(principal).name}/"
    if text.startswith(owner):
        text = text[len(owner):]
    found = None
    seen: set[str] = set()
    while text and text not in seen and len(seen) < 32:
        seen.add(text)
        best = None
        for old, new in paths.items():
            if not isinstance(old, str) or not isinstance(new, str):
                continue
            key = old.strip().strip("/")
            if key and (text == key or text.startswith(key + "/")) and (best is None or len(key) > len(best[0])):
                best = (key, new.strip().strip("/"))
        if best is None:
            break
        text = best[1] + text[len(best[0]):]
        found = text
    return found


def moved_id(id_: str, principal: str | None = None) -> str | None:
    """The id a retired id was replaced by, through the `moved` store's `ids` (followed), or None."""
    ids = _moved(principal).get("ids")
    if not isinstance(ids, dict) or not isinstance(id_, str):
        return None
    current, found, seen = id_, None, set()
    while current in ids and current not in seen and len(seen) < 32:
        seen.add(current)
        new = ids[current]
        if not isinstance(new, str) or not new:
            break
        current = found = new
    return found


def retired_ids(id_: str, principal: str | None = None) -> list[str]:
    """The ids `id_` replaced, through the `moved` store's `ids`: what older acts may call it."""
    ids = _moved(principal).get("ids")
    if not isinstance(ids, dict):
        return []
    return [old for old in ids if isinstance(old, str) and old != id_ and moved_id(old, principal) == id_]


_NUMBERED_RE = re.compile(r"Session \d{4}-\d{2}-\d{2}")


def title_of(data: dict) -> str | None:
    """What an instance is called: its `name` or `title`. A session named only by its number
    ("Session 2026-12-22-001") is called by its goal, which says what it was about."""
    name = data.get("name") or data.get("title")
    goal = data.get("goal")
    if isinstance(goal, str) and goal.strip() and (not name or _NUMBERED_RE.match(str(name))):
        return " ".join(goal.split())
    return name


def field_specs(data: dict) -> list[tuple[str, dict]]:
    """(field name, spec) for each declared field of an instance; list-valued fields give one per item."""
    fields = data.get("fields")
    out: list[tuple[str, dict]] = []
    if not isinstance(fields, dict):
        return out
    for name, spec in fields.items():
        for item in spec if isinstance(spec, list) else [spec]:
            if isinstance(item, dict):
                out.append((str(name), item))
    return out


def storage_rel(spec: dict) -> str | None:
    """A field's storage as a clean relative path, or None (instance_ref, templates, escapes, pruned)."""
    storage = spec.get("storage")
    if not isinstance(storage, str):
        return None
    rel = storage.strip().strip("/")
    if not rel or "{" in rel or rel == "instance_ref" or storage.strip().startswith("/"):
        return None
    parts = rel.split("/")
    if any(part in ("", ".", "..") or is_pruned_name(part) for part in parts):
        return None
    return rel


# ---------------------------------------------------------------- the walk

@dataclass
class IndexEntry:
    id: str
    path: Path
    type: str | None
    title: str | None
    kind: str  # instance, field, page, type, entry (a catalog entry)


@dataclass
class IndexScan:
    root: Path
    entries: dict[str, IndexEntry] = field(default_factory=dict)
    duplicates: list[tuple[str, Path, Path]] = field(default_factory=list)  # (id, kept, ignored)
    folders: list[Path] = field(default_factory=list)
    page_dirs: list[Path] = field(default_factory=list)


class _Found(Exception):
    def __init__(self, path: Path) -> None:
        self.path = path


class _Walker:
    def __init__(self, principal: str | None, want: str | None = None) -> None:
        self.principal = principal
        self.root = _principal_root(principal)
        self.want = want
        self.scan = IndexScan(root=self.root)
        self._folders: dict[Path, None] = {}
        self._seen: set[Path] = set()
        self._deferred: list[tuple[Path, Path, dict]] = []
        self.activity = layout.store_named("activity", principal=principal)
        self.types: dict = {}

    def run(self) -> IndexScan:
        self._folder(self.root)
        self._registry()
        self._instance(self.root, self.root / "instance.yaml")
        while self._deferred:
            folder, yaml_path, data = self._deferred.pop(0)
            self._instance(folder, yaml_path, data, defer=False)
        self.scan.folders = list(self._folders)
        return self.scan

    # -- recording
    def _add(self, id_: object, path: Path, type_: object, title: object, kind: str) -> None:
        if not isinstance(id_, str) or not id_:
            return
        entries = self.scan.entries
        kept = entries.get(id_)
        if kept is None:
            entries[id_] = IndexEntry(id_, path, type_id(type_), title if isinstance(title, str) else None, kind)
            if id_ == self.want:
                raise _Found(path)
        elif kept.path != path:
            self.scan.duplicates.append((id_, kept.path, path))

    def _folder(self, path: Path) -> None:
        self._folders.setdefault(path, None)

    # -- structure
    def _registry(self) -> None:
        types, base = _types(self.principal)
        self.types = types
        if not types:
            return
        types_dir = layout.types_root(principal=self.principal)
        if types_dir.is_dir():
            self._folder(types_dir)
        for key, entry in types.items():
            tdir = _type_folder(entry, base)
            if tdir is None or not tdir.is_dir():
                continue
            self._folder(tdir)
            self._add(entry.get("id") or f"type.{key}", tdir, "type", str(key), "type")
            inst = tdir / "instance.yaml"
            if inst.is_file():
                self._instance(tdir, inst)

    def _instance(self, folder: Path, yaml_path: Path, data: dict | None = None, defer: bool = True) -> None:
        if yaml_path in self._seen:
            return
        if data is None:
            data = read_yaml(yaml_path)
        if defer and str(data.get("kind") or "") == "project_archive":
            self._deferred.append((folder, yaml_path, data))
            return
        self._seen.add(yaml_path)
        is_file_instance = yaml_path.name != "instance.yaml"
        self._add(data.get("id"), yaml_path if is_file_instance else folder, data.get("type"),
                  title_of(data), "instance")
        if is_file_instance:
            return
        self._folder(folder)
        self._fields(folder, data)
        if is_directory(data):
            self._items(folder, data)

    def _fields(self, folder: Path, data: dict) -> None:
        owner = data.get("name") or data.get("id") or folder.name
        for name, spec in field_specs(data):
            rel = storage_rel(spec)
            if rel is None or is_derived(spec):
                continue
            path = folder / rel
            title = spec.get("name") or f"{owner} — {name}"
            if self.activity is not None and path == self.activity:
                self._add(spec.get("id"), path, spec.get("type"), title, "field")  # named, never entered
                continue
            if path.is_dir():
                inst = path / "instance.yaml"
                if inst.is_file():
                    self._instance(path, inst)
                    self._add(spec.get("id"), path, spec.get("type"), title, "field")
                    continue
                self._add(spec.get("id"), path, spec.get("type"), title, "field")
                if is_directory(spec):
                    if str(spec.get("kind") or "") == "project_archive":
                        self._deferred.append((path, inst, spec))
                        continue
                    self._folder(path)
                    self._items(path, spec)
            elif path.is_file():
                self._add(spec.get("id"), path, spec.get("type"), title, "field")

    def _items(self, folder: Path, data: dict) -> None:
        content_type = str(data.get("content_type") or "")
        pattern = str(data.get("instances") or "")
        is_pages = content_type in ("page", "type.page")
        grouped = pattern.startswith("<group>/") and pattern.endswith((".yaml", ".yml"))
        if is_pages and folder not in self.scan.page_dirs:
            self.scan.page_dirs.append(folder)
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError:
            return
        for entry in entries:
            name = entry.name
            if is_pruned_name(name):
                continue
            path = folder / name
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            if is_dir:
                inst = path / "instance.yaml"
                if inst.is_file():
                    self._instance(path, inst)
                elif grouped:
                    self._folder(path)
                    try:
                        files = sorted(os.scandir(path), key=lambda e: e.name)
                    except OSError:
                        continue
                    for item in files:
                        if item.name.endswith((".yaml", ".yml")) and not is_pruned_name(item.name) and item.is_file():
                            self._instance(path, path / item.name)
            elif is_pages and name.endswith(".md") and name != "README.md":
                fm = read_frontmatter(path)
                self._add(fm.get("id"), path, fm.get("type") or "page", fm.get("title"), "page")
            elif pattern.endswith(".yaml") and "/" not in pattern and name.endswith((".yaml", ".yml")) \
                    and name != "instance.yaml":
                self._instance(folder, path)
        catalog = data.get("catalog")
        if isinstance(catalog, str) and "source" in _chain(self.types, content_type):
            rel = storage_rel({"storage": catalog})
            if rel is not None and (folder / rel).is_file():
                self._catalog(folder, folder / rel)

    def _catalog(self, folder: Path, catalog: Path) -> None:
        for entry in catalog_entries(catalog):
            self._add(entry["id"], _entry_path(folder, catalog, entry.get("path_or_url")), "source",
                      entry.get("name"), "entry")


def scan_index(principal: str | None = None) -> IndexScan:
    """The whole index: entries (with type and title), duplicates, declared folders, page directories."""
    return _Walker(principal).run()


def build_index(principal: str | None = None) -> dict[str, Path]:
    """Every id the principal declares, mapped to its path. Duplicates are reported; the first wins."""
    return {key: entry.path for key, entry in scan_index(principal).entries.items()}


def _find(id_: str) -> Path | None:
    try:
        _Walker(None, want=id_).run()
    except _Found as found:
        return found.path
    return None


def resolve_id(id: str) -> Path | None:
    """The path of an instance, page or catalog entry id, or None. Stops walking at the first match.

    A retired id (a directory replaced when collections merged) resolves to
    the id that replaced it, through the `moved` store.
    """
    if not isinstance(id, str) or not id:
        return None
    path = _find(id)
    if path is None:
        replacement = moved_id(id)
        if replacement:
            path = _find(replacement)
    return path


def resolve_path(address: Address) -> Path | None:
    """The file or folder an address points at (an id through the index, or a path from the principal root).

    A field anchor on an instance with that field declared resolves to the
    field's storage (`session.2026-12-22-001#trace` → its trace.md). A path
    that no longer exists resolves through the `moved` store (`moved_path`).
    """
    if isinstance(address, str):
        address = parse_address(address)
    target = address.target
    if is_instance_id(target):
        path = resolve_id(target)
    else:
        path = _principal_root() / target
        if not path.exists():
            moved = moved_path(target)
            path = _principal_root() / moved if moved else None
            if path is None or not path.exists():
                return None
    if path is None:
        return None
    if address.field and path.is_dir():
        for name, spec in field_specs(read_yaml(path / "instance.yaml")):
            rel = storage_rel(spec)
            if name == address.field and rel and (path / rel).exists():
                return path / rel
    return path


def search_ids(query: str, limit: int = 20) -> list[dict]:
    """Ids matching a query, as {id, title, type, path}: exact id, then id or title prefix, then words anywhere.

    `path` is from the principal root.
    """
    words = [w for w in str(query or "").lower().split() if w]
    if not words or limit <= 0:
        return []
    q = " ".join(words)
    scan = scan_index()
    scored = []
    for entry in scan.entries.values():
        id_l = entry.id.lower()
        title_l = (entry.title or "").lower()
        hay = f"{id_l} {title_l}"
        if not all(w in hay for w in words):
            continue
        if id_l == q:
            score = 0
        elif id_l.startswith(q) or id_l.split(".", 1)[-1].startswith(q):
            score = 1
        elif title_l.startswith(q):
            score = 2
        elif q in id_l:
            score = 3
        elif q in title_l:
            score = 4
        else:
            score = 5
        scored.append((score, len(entry.id), entry.id, entry))
    scored.sort(key=lambda item: item[:3])
    out = []
    for _, _, _, entry in scored[:limit]:
        out.append({
            "id": entry.id,
            "title": entry.title or entry.id,
            "type": entry.type,
            "path": _rel(scan.root, entry.path),
        })
    return out


def _rel(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def watch_roots(principal: str | None = None) -> list[Path]:
    """Folders the daemon watches, pruning hidden folders, node_modules, .next, .venv, .git and the activity store.

    These are the declared folders: the principal root, each folder with an
    instance.yaml reached from it, each directory instance (and declared
    directory field), each type package, each page directory. Watch each one
    without recursion: everything `tracked_file` records sits directly in one
    of them. A folder that appears in one of them (a new session, a new
    project) is new structure: call watch_roots again then.
    """
    return scan_index(principal).folders


# ---------------------------------------------------------------- tracked files

def _nearest_instance(root: Path, folder: Path) -> tuple[Path | None, dict]:
    cur = folder
    while True:
        inst = cur / "instance.yaml"
        if inst.is_file():
            return cur, read_yaml(inst)
        if cur == root or root not in cur.parents:
            return None, {}
        cur = cur.parent


def _type_dirs(principal: str | None = None) -> set[Path]:
    """The types store and every registered type package folder (declared through the registry)."""
    types, base = _types(principal)
    out = {layout.types_root(principal=principal)}
    for entry in types.values():
        tdir = _type_folder(entry, base)
        if tdir is not None:
            out.add(tdir)
    return out


def _declares_dir(root: Path, anc: Path, data: dict, sub: str) -> bool:
    """Does the instance at `anc` declare the folder `sub` (a path below it)?"""
    if is_directory(data) and "/" not in sub:
        return True
    for _, spec in field_specs(data):
        rel = storage_rel(spec)
        if rel is None or is_derived(spec):
            continue
        if rel == sub:
            return True
        if is_directory(spec) and sub.startswith(rel + "/") and "/" not in sub[len(rel) + 1:]:
            return True
    return False


def declared_folder(folder: Path, principal: str | None = None) -> bool:
    """Is this folder reached from the principal's instance.yaml through declared structure?

    Some instance above it must declare it (a field's storage, possibly
    several folders deep, or an item of a directory instance), and that
    instance must itself be declared, up to the principal root.
    """
    root = _principal_root(principal)
    type_dirs = _type_dirs(principal)
    memo: dict[Path, bool] = {}

    def declared(cur: Path) -> bool:
        if cur == root or cur in type_dirs:
            return True
        if cur in memo:
            return memo[cur]
        memo[cur] = False
        anc = cur.parent
        while True:
            inst = anc / "instance.yaml"
            if inst.is_file() and _declares_dir(root, anc, read_yaml(inst), cur.relative_to(anc).as_posix()) \
                    and declared(anc):
                memo[cur] = True
                return True
            if anc == root:
                return False
            anc = anc.parent

    cur = Path(folder)
    if cur != root and root not in cur.parents:
        return False
    return declared(cur)


def _type_storages(type_name: object) -> set[str]:
    """Fixed storage file names the instance's type (and its ancestors) declare, derived fields aside."""
    if not isinstance(type_name, str) or not type_name:
        return set()
    types, base = _types()
    out: set[str] = set()
    for key in _chain(types, type_name):
        tdir = _type_folder(types.get(key), base)
        if tdir is None:
            continue
        for _, spec in field_specs(read_yaml(tdir / "type.yaml")):
            rel = storage_rel(spec)
            if rel and "{" not in str(spec.get("storage")) and not is_derived(spec):
                out.add(rel)
    return out


def _address(id_: object, rel: str) -> str:
    return id_ if isinstance(id_, str) and id_ and is_instance_id(id_) else rel


def tracked_file(path: Path) -> str | None:
    """The address to record for a changed file, or None to ignore it.

    Recorded: pages (their id), instance.yaml files (the instance's id), and
    declared files: a field's storage (its id, else its path), a catalog or
    content_path, a file in a document directory, a `<group>/<name>.yaml`
    instance. Everything else is ignored, derived files (`items.yaml`)
    included, as is anything under a hidden folder, node_modules, .next,
    .venv, .git or the activity store. Paths that are not absolute are read
    from the principal root.
    """
    root = _principal_root()
    p = Path(path)
    if not p.is_absolute():
        p = root / p
    p = Path(os.path.abspath(p))
    try:
        rel_path = p.relative_to(root)
    except ValueError:
        try:
            rel_path = p.resolve().relative_to(root)
            p = root / rel_path
        except (ValueError, OSError):
            return None
    parts = rel_path.parts
    if not parts or any(is_pruned_name(part) for part in parts):
        return None
    activity = layout.store_named("activity")
    if activity is not None and (p == activity or activity in p.parents):
        return None
    rel = rel_path.as_posix()
    name = p.name

    if name == "instance.yaml":
        if not declared_folder(p.parent):
            return None
        return _address(read_yaml(p).get("id"), rel)

    anc, data = _nearest_instance(root, p.parent)
    if anc is None or not declared_folder(anc):
        return None
    sub = p.relative_to(anc).as_posix()

    containers: list[tuple[str, dict]] = []
    if is_directory(data):
        containers.append(("", data))
    for _, spec in field_specs(data):
        rel_s = storage_rel(spec)
        if rel_s is None:
            continue
        if is_derived(spec):
            if rel_s == sub:
                return None
            continue
        if rel_s == sub:
            return _address(spec.get("id"), rel)
        if spec.get("catalog") == sub.removeprefix(rel_s + "/") and sub.startswith(rel_s + "/"):
            return rel
        if is_directory(spec):
            containers.append((rel_s, spec))
    if sub in (data.get("content_path"), data.get("catalog")):
        return rel

    for prefix, spec in containers:
        inner = sub[len(prefix) + 1:] if prefix else sub
        if prefix and not sub.startswith(prefix + "/"):
            continue
        content_type = str(spec.get("content_type") or "").removeprefix("type.")
        pattern = str(spec.get("instances") or "")
        if "/" not in inner:
            if inner == "README.md":
                continue
            if content_type == "page" and inner.endswith(".md"):
                fm = read_frontmatter(p) if p.is_file() else {}
                return _address(fm.get("id"), rel)
            if content_type == "document" or pattern.startswith("<name>.<ext>"):
                return rel
            if pattern.endswith(".yaml") and "/" not in pattern and inner.endswith((".yaml", ".yml")):
                return _address(read_yaml(p).get("id"), rel)
        elif inner.count("/") == 1 and pattern.startswith("<group>/") and inner.endswith((".yaml", ".yml")):
            return _address(read_yaml(p).get("id"), rel)

    if sub in _type_storages(data.get("type")):
        return rel
    return None


# ---------------------------------------------------------------- command-line targets

def path_for(arg: str) -> Path | None:
    """A CLI argument as a path: an id or address, or a path (absolute, from the working folder,
    from the Jah root, or from the principal root; an old path through the `moved` store)."""
    text = str(arg or "").strip()
    if not text:
        return None
    try:
        address = parse_address(text)
    except ValueError:
        address = None
    if address is not None and is_instance_id(address.target):
        return resolve_path(address)
    candidate = Path(text).expanduser()
    if candidate.is_absolute():
        return candidate if candidate.exists() else None
    from env import repo_root

    root = _principal_root()
    for base in (Path.cwd(), repo_root(), root):
        path = base / text
        if path.exists():
            return path.resolve()
    rel = text.replace("\\", "/").strip("/")
    prefix = root.relative_to(repo_root()).as_posix() + "/" if root.is_relative_to(repo_root()) else None
    if prefix and rel.startswith(prefix):
        rel = rel[len(prefix):]
    moved = moved_path(rel)
    if moved and (root / moved).exists():
        return (root / moved).resolve()
    return None

