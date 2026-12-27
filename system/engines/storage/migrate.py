#!/usr/bin/env python3
"""migrate-storage: move a Jah from the old layout (v0) to the new one (v1), and back.

    migrate-storage plan <root> [--out <plan.json>]
    migrate-storage apply <plan.json>
    migrate-storage reverse <manifest>

`<root>` is a Jah root (the folder holding `jah.yaml`); the active principal
moves. Protocol: system/agent/storage_rules.md; design: switch-plan §1.

**plan** reads the old layout through declarations (`layout.py`) and lists every
change: each declared instance of an item type in a context (in a collection
or a list), and each undeclared item collection directly in a context, moves
to its type's home; the principal's registry, types, connectors, knowledge
base and activity move into `setup/` and `items/`. Moved items get `in`
(§1.3), sessions get `<slug>.` ids, `protocol:` goes, path fields and
markdown links outside session folders follow the move, catalogs merge, and
the principal's type packages get §1.2's changes. Prose the switch changed in
a starter type (prose_before_switch.json, from make_prose.py) is replaced
when it is still the old starter text, else kept and listed. It lists every
reference to a moved path it does not rewrite, prints counts, and writes
nothing in the Jah (only the plan file named by `--out`).

**apply** refuses when anything it touches changed since `plan` or a target
exists. It renames (no copying), rewrites, writes the new declarations,
`moved.yaml` (old paths; retired directory ids; each old session id that
was unique across the Jah, mapped to its new id, while a repeated one is
listed by `plan` and not mapped) and a manifest in `setup/migrations/`, then every context's
`items.yaml` through `layout.refresh_items`. The manifest is a journal (JSON
lines) written as it goes, so a stopped apply can be reversed too.

**reverse** undoes a manifest exactly: renames back, restores rewritten files
from the reverse line edits it kept, recreates the files apply removed
(superseded container declarations and merged catalogs, kept whole in the
manifest), and removes everything apply created, `items.yaml` and the
manifest included. A Jah migrated and reversed is the old one byte for byte.

Never walks inside a folder holding `.git`, nor `node_modules`, `.venv` or `.next`.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import difflib
import hashlib
import json
import os
import posixpath
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterator

import yaml

ENGINES_DIR = Path(__file__).resolve().parents[1]
if str(ENGINES_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINES_DIR))

import env  # noqa: E402
import layout  # noqa: E402
from storage import yamltext  # noqa: E402

SYSTEM_DIR = Path(__file__).resolve().parents[2]
BOOTSTRAP = SYSTEM_DIR / "bootstrap"
PLAN_FORMAT = "migrate-storage plan 1"
MANIFEST_FORMAT = "migrate-storage manifest 1"

PRUNED = frozenset({".git", "node_modules", ".venv", ".next", "__pycache__"})
JUNK = frozenset({".DS_Store", ".gitkeep"})  # placeholders in a merged folder: removed, kept in the manifest
TEXT_SUFFIXES = frozenset({
    "", ".md", ".markdown", ".txt", ".yaml", ".yml", ".json", ".jsonl", ".toml", ".ini", ".cfg",
    ".sh", ".zsh", ".bash", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".html", ".csv", ".plist",
})
SCAN_LIMIT = 4 * 1024 * 1024

# v0 principal fields of the stores, and the setup/items field each one becomes (§1.2).
V0_STORES = (
    ("registry", "registry"), ("types", "types"), ("connectors", "connectors"),
    ("knowledge_base", "knowledge"), ("activity", "activity"),
)
MEMBERSHIP_KEYS = ("main_instance", "project", "about")
PATH_KEYS = frozenset({"canonical_path", "grounded_in", "dependencies", "storage"})
NEW_TYPES = ("items", "setup", "knowledge", "act", "issue", "skill")
CONTEXT_ITEMS_FIELD = "items:\n  storage: items.yaml\n  derived: true\n"
# The starter types' prose before the switch, for the keys whose text changed in it
# (written by make_prose.py from the bootstrap diff; read here, so no git at run time).
PROSE_FILE = Path(__file__).resolve().parent / "prose_before_switch.json"

# §1.2's changes to the starter types, applied to the principal's own packages
# (each only where the package has the field; nothing else in them changes).
TYPE_PATCHES: dict[str, dict] = {
    "principal": {"remove": ["registry", "types", "connectors", "knowledge_base", "activity"],
                  "add": ["items", "setup"], "optional_fields": "system_version"},
    "project": {"role": "context", "remove": ["rules", "sources", "workflows", "sessions", "preferences", "tasks"],
                "remove_item_collections": True, "add": ["items"]},
    "personal": {"role": "context", "remove": ["preferences", "rules", "sources"],
                 "remove_item_collections": True, "add": ["items"],
                 "set": {"documents": {"optional": "true", "sensitivity": "high"}, "profile": {"sensitivity": "high"}}},
    "session": {"swap": {"main_instance": "in"}, "set": {"compiled_context": {"sensitivity": "high"}}},
    "page": {"swap": {"about": "in"}},
    "task": {"swap": {"project": "in"}},
    "workflow": {"swap": {"project": "in"}},
    "directory": {"set": {"protocol": {"optional": "true"}},
                  "substitute": [(["content_type_layouts", "session"], "YYYY-MM-DD-NNN", "<slug>.<YYYY-MM-DD>-<NNN>")]},
}


class MigrateError(Exception):
    """plan stops, or apply / reverse refuses; the message says why."""


# ---------------------------------------------------------------- small helpers


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _frontmatter(path: Path) -> dict:
    try:
        parts = yamltext.split_frontmatter(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return {}
    if parts is None:
        return {}
    try:
        data = yaml.safe_load(parts[1])
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _norm_type(value: object) -> str:
    text = str(value or "").strip()
    return text.removeprefix("type.") if text != "type" else text


def _clean_rel(storage: object) -> str | None:
    if not isinstance(storage, str):
        return None
    rel = storage.strip().strip("/")
    if not rel or "{" in rel or rel == "instance_ref" or storage.strip().startswith("/"):
        return None
    if any(part in ("", ".", "..") for part in rel.split("/")):
        return None
    return rel


def _is_repo(folder: Path) -> bool:
    return (folder / ".git").exists()


def _ids(value: object) -> list[str]:
    if value is None:
        return []
    items = list(value.keys()) if isinstance(value, dict) else list(value) if isinstance(value, (list, tuple)) else [value]
    out: list[str] = []
    for item in items:
        if isinstance(item, (str, int, float)) and str(item).strip() and str(item).strip() not in out:
            out.append(str(item).strip())
    return out


def _flow(value: object) -> str:
    text = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, width=1_000_000).strip()
    return text[: -len("...")].strip() if text.endswith("...") else text


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)


def _keys_at(data: Any, wanted: frozenset, path: list | None = None) -> Iterator[tuple[list[str], Any]]:
    """(key path, value) of every mapping key in `wanted`, through mappings only."""
    path = path or []
    if not isinstance(data, dict):
        return
    for key, value in data.items():
        if str(key) in wanted:
            yield path + [str(key)], value
        if isinstance(value, dict):
            yield from _keys_at(value, wanted, path + [str(key)])


def _parent(rel: str) -> str:
    return posixpath.dirname(rel)


def _join(*parts: str) -> str:
    return posixpath.normpath(posixpath.join(*[p for p in parts if p])) if any(parts) else ""


def _seed_ids(text: str, principal: str) -> str:
    """`id: <x>.seed` becomes `id: <x>.<principal>` (as init_jah.py does)."""
    pattern = re.compile(r"^(?P<head>\s*id:\s*)(?P<q>[\"']?)(?P<base>[A-Za-z0-9_.-]+)\.seed(?P=q)\s*$", re.M)
    return pattern.sub(lambda m: f"{m.group('head')}{m.group('q')}{m.group('base')}.{principal}{m.group('q')}", text)


def _prose_table() -> dict[str, dict]:
    try:
        data = json.loads(PROSE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    types = data.get("types") if isinstance(data, dict) else None
    return types if isinstance(types, dict) else {}


def _system_version() -> str:
    try:
        return (SYSTEM_DIR / "release" / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


@contextlib.contextmanager
def _rooted(root: Path) -> Iterator[None]:
    saved = os.environ.get("JAH_ROOT")
    os.environ["JAH_ROOT"] = str(root)
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("JAH_ROOT", None)
        else:
            os.environ["JAH_ROOT"] = saved


# ---------------------------------------------------------------- markdown references

_LINK = re.compile(r"(\]\(\s*<?)([^)\s>]+)")
_REFDEF = re.compile(r"^(\s{0,3}\[[^\]]+\]:\s*<?)(\S+?)(?=>?\s*$)", re.M)
_CODE = re.compile(r"(`)([^`\s]+)(?=`)")
_CELL = re.compile(r"(\|[ \t]*)([^|\s]+)(?=[ \t]*\|)")


def _md_refs(text: str, code: bool) -> list[str]:
    patterns = (_LINK, _REFDEF) + ((_CODE, _CELL) if code else ())
    found: list[str] = []
    for pattern in patterns:
        for m in pattern.finditer(text):
            if m.group(2) not in found:
                found.append(m.group(2))
    return found


def _md_replace(text: str, mapping: dict[str, str], code: bool) -> str:
    if not mapping:
        return text
    patterns = (_LINK, _REFDEF) + ((_CODE, _CELL) if code else ())
    for pattern in patterns:
        text = pattern.sub(lambda m: m.group(1) + mapping.get(m.group(2), m.group(2)), text)
    return text


def _body_replace(text: str, mapping: dict[str, str]) -> str:
    """Markdown link targets in the body (after any frontmatter)."""
    parts = yamltext.split_frontmatter(text)
    if parts is None:
        return _md_replace(text, mapping, code=False)
    head, front, rest = parts
    return head + front + _md_replace(rest, mapping, code=False)


# ---------------------------------------------------------------- the plan


@dataclass
class Plan:
    """What `plan` found and `apply` will do. Paths are from the principal root."""

    root: Path
    moves: list = field(default_factory=list)  # ordered steps: {"op": "mkdir", "path"} | {"op": "move", "src", "dst"}
    principal: str = ""
    system_version: str = ""
    created: str = ""
    manifest: str = ""
    rewrites: list = field(default_factory=list)
    writes: list = field(default_factory=list)
    removes: list = field(default_factory=list)
    rmdirs: list = field(default_factory=list)
    paths: dict = field(default_factory=dict)  # moved.yaml paths
    retired_ids: dict = field(default_factory=dict)
    sessions: list = field(default_factory=list)
    session_ids: dict = field(default_factory=dict)  # moved.yaml ids: old session id unique across the Jah -> new id
    repeated_session_ids: dict = field(default_factory=dict)  # old session id held by several sessions -> their new ids
    undeclared: list = field(default_factory=list)
    sensitive_sources: list = field(default_factory=list)
    unrewritten: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    fingerprint: dict = field(default_factory=dict)
    trees: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)
    format: str = PLAN_FORMAT

    def save(self, path: Path) -> None:
        data = asdict(self)
        data["root"] = str(self.root)
        Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Plan":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("format") != PLAN_FORMAT:
            raise MigrateError(f"not a migrate-storage plan: {path}")
        data["root"] = Path(data["root"])
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class _Home:
    field: str
    container: str
    rel: str
    content_type: str | None
    seed_dir: Path
    dir_id: str | None
    catalog: str | None

    @property
    def shape(self) -> str:
        return {"session": "sessions", "page": "pages", "rule": "rules", "source": "sources"}.get(
            self.content_type or "", "default")


@dataclass
class _Ctx:
    cid: str
    path: Path
    rel: str
    slug: str
    personal: bool
    archived: bool
    data: dict
    parent: str | None = None


class _Planner:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        if not (self.root / "jah.yaml").is_file():
            raise MigrateError(f"not a Jah root (no jah.yaml): {self.root}")
        self.principal = env.active_principal()
        self.proot = env.principal_root()
        if not (self.proot / "instance.yaml").is_file():
            raise MigrateError(f"no principal instance: users/{self.principal}/instance.yaml")
        if layout.version() != "v0":
            raise MigrateError(f"users/{self.principal} is already on the new layout (it declares items)")
        self.plan = Plan(root=self.root, principal=self.principal, system_version=_system_version(),
                         created=env.now().isoformat(timespec="seconds"))
        self.registry_file = layout.registry_file()
        self.registry = _read_yaml(self.registry_file)
        self.moved_src: dict[str, str] = {}
        self.moved_dst: dict[str, str] = {}
        self.path_map: dict[str, str] = {}
        self.made: set[str] = set()
        self.reserved: set[str] = set()
        self.removed: dict[str, str] = {}
        self.rmdir_list: list[str] = []
        self.dissolved: list[str] = []
        self.edits: dict[str, dict] = {}
        self.origin: dict[str, str] = {}
        self.session_new: dict[str, list[tuple[str, str]]] = {}
        self.catalogs: dict[str, list[tuple[str, str]]] = {}
        self.store_moved: dict[str, str] = {}
        self.principal_fields: list[str] = []
        self.texts: dict[str, str] = {}
        self.prose = _prose_table()
        self.prose_replaced: list[tuple[str, str]] = []
        self.prose_kept: list[tuple[str, str]] = []
        self._load_seeds()

    # -- types and homes
    def type_key(self, name: object) -> str:
        key = _norm_type(name)
        aliases = self.registry.get("aliases") if isinstance(self.registry.get("aliases"), dict) else {}
        if key in aliases:
            return _norm_type(aliases[key])
        types = self.registry.get("types") if isinstance(self.registry.get("types"), dict) else {}
        if key in types:
            return key
        for k, entry in types.items():
            if isinstance(entry, dict) and entry.get("id") == f"type.{key}":
                return str(k)
        return key

    def ancestors(self, name: object) -> list[str]:
        types = self.registry.get("types") if isinstance(self.registry.get("types"), dict) else {}
        key = self.type_key(name) if name else ""
        chain: list[str] = []
        while key and key not in chain:
            chain.append(key)
            entry = types.get(key)
            if not isinstance(entry, dict) or not entry.get("extends"):
                break
            key = self.type_key(entry["extends"])
        return chain

    def home_of(self, name: object) -> _Home | None:
        for key in self.ancestors(name):
            if key in self.homes:
                return self.homes[key]
        return None

    def is_item_type(self, name: object) -> bool:
        return bool(name) and self.home_of(name) is not None

    def _load_seeds(self) -> None:
        pseed = _read_yaml(BOOTSTRAP / "principal.seed" / "instance.yaml").get("fields") or {}
        self.containers: dict[str, str] = {}
        self.container_seed: dict[str, dict] = {}
        for name in ("items", "setup"):
            spec = pseed.get(name)
            rel = _clean_rel(spec.get("storage")) if isinstance(spec, dict) else None
            if not rel:
                raise MigrateError(f"bootstrap principal.seed declares no {name} field")
            self.containers[name] = rel
            self.container_seed[name] = spec
        self.homes: dict[str, _Home] = {}
        self.fields_of: dict[str, _Home] = {}
        self.home_order: list[_Home] = []
        for container in ("items", "setup"):
            seed = BOOTSTRAP / f"{container}.seed"
            for fname, spec in (_read_yaml(seed / "instance.yaml").get("fields") or {}).items():
                if not isinstance(spec, dict):
                    continue
                storage = _clean_rel(spec.get("storage"))
                if not storage:
                    continue
                ddata = _read_yaml(seed / storage / "instance.yaml")
                ctype = spec.get("content_type") or ddata.get("content_type")
                dir_id = spec.get("id") or ddata.get("id")
                home = _Home(str(fname), container, f"{self.containers[container]}/{storage}",
                             _norm_type(ctype) if ctype else None, seed / storage,
                             re.sub(r"\.seed$", f".{self.principal}", str(dir_id)) if dir_id else None,
                             spec.get("catalog") or ddata.get("catalog"))
                self.fields_of[str(fname)] = home
                self.home_order.append(home)
                if ctype:
                    self.homes[_norm_type(ctype)] = home

    # -- simulated tree
    def v0_exists(self, rel: str) -> bool:
        return os.path.lexists(self.proot / rel) if rel else True

    def moved_away(self, rel: str) -> bool:
        parts = rel.split("/")
        return any("/".join(parts[:i]) in self.moved_src for i in range(1, len(parts) + 1))

    def exists(self, rel: str) -> bool:
        if rel in self.made or rel in self.reserved:
            return True
        parts = rel.split("/")
        for i in range(len(parts), 0, -1):
            head = "/".join(parts[:i])
            if head in self.moved_dst:
                # Brought here by the move into `head`; gone again if a later move or removal took it.
                cur = self.moved_dst[head]
                for part in parts[i:]:
                    cur = f"{cur}/{part}"
                    if cur in self.moved_src or cur in self.removed:
                        return False
                return self.v0_exists(cur)
        if rel in self.removed:
            return False
        return self.v0_exists(rel) and not self.moved_away(rel)

    def map_rel(self, rel: str, table: dict[str, str] | None = None) -> str:
        table = self.path_map if table is None else table
        parts = rel.split("/") if rel else []
        for i in range(len(parts), 0, -1):
            head = "/".join(parts[:i])
            if head in table:
                return "/".join([table[head]] + parts[i:])
        return rel

    def _mkdir(self, rel: str) -> None:
        if self.exists(rel):
            return
        parent = _parent(rel)
        if parent and not self.exists(parent):
            self._mkdir(parent)
        self.plan.moves.append({"op": "mkdir", "path": rel})
        self.made.add(rel)

    def _move(self, src: str, dst: str) -> None:
        if self.exists(dst):
            raise MigrateError(f"target exists: {dst}")
        if not self.exists(_parent(dst)):
            self._mkdir(_parent(dst))
        self.plan.moves.append({"op": "move", "src": src, "dst": dst})
        self.moved_src[src] = dst
        self.moved_dst[dst] = src
        self.path_map[src] = dst
        self.plan.paths[src] = dst

    def _remove(self, rel: str, why: str) -> None:
        self.removed[rel] = why

    def _free(self, parent: str, name: str, slug: str) -> str:
        first = f"{parent}/{name}"
        if not self.exists(first):
            return first
        second = f"{parent}/{slug}.{name}"
        if not self.exists(second):
            return second
        raise MigrateError(f"name collision with no free name: {first} and {second} both taken")

    def _edit(self, rel: str, kind: str, edits: list | dict) -> None:
        slot = self.edits.setdefault(rel, {"yaml": [], "front": [], "links": {}})
        if kind == "links":
            slot["links"].update(edits)
        else:
            slot[kind].extend(edits)

    def warn(self, text: str) -> None:
        if text not in self.plan.warnings:
            self.plan.warnings.append(text)

    # -- contexts
    def _contexts(self) -> list[_Ctx]:
        found: list[_Ctx] = []
        for cid, path in layout.contexts():
            data = _read_yaml(path / "instance.yaml")
            rel = path.relative_to(self.proot).as_posix()
            archived = False
            cur = path.parent
            while cur != self.proot and self.proot in cur.parents:
                if str(_read_yaml(cur / "instance.yaml").get("kind") or "") == "project_archive":
                    archived = True
                cur = cur.parent
            found.append(_Ctx(cid, path, rel, path.name, "personal" in self.ancestors(data.get("type")),
                              archived, data))
        slugs: dict[str, list[str]] = {}
        for ctx in found:
            slugs.setdefault(ctx.slug, []).append(ctx.rel)
        clashes = {s: rels for s, rels in slugs.items() if len(rels) > 1}
        if clashes:
            text = "; ".join(f"{s}: {', '.join(r)}" for s, r in sorted(clashes.items()))
            raise MigrateError(f"context folder names must be unique (they are the session slugs): {text}")
        by_rel = {c.rel: c for c in found}
        for ctx in found:
            cur = _parent(ctx.rel)
            while cur:
                if cur in by_rel:
                    ctx.parent = by_rel[cur].cid
                    break
                cur = _parent(cur)
        personal = [c for c in found if c.personal]
        others = [c for c in found if not c.personal]
        children: dict[str | None, list[_Ctx]] = {}
        for ctx in others:
            children.setdefault(ctx.parent if ctx.parent in {o.cid for o in others} else None, []).append(ctx)
        ordered: list[_Ctx] = []

        def visit(parent: str | None) -> None:
            for ctx in sorted(children.get(parent, []), key=lambda c: (c.archived, c.slug)):
                ordered.append(ctx)
                visit(ctx.cid)

        visit(None)
        self.ctx_list = personal + ordered
        self.context_ids = {c.cid for c in self.ctx_list}
        return self.ctx_list

    # -- the stores and the homes
    def _stores(self) -> None:
        migrations = self.fields_of["migrations"].rel
        for rel in (self.containers["setup"], migrations, self.containers["items"]):
            if self.v0_exists(rel):
                raise MigrateError(f"target exists: {rel}")
            self._mkdir(rel)
        pfields = (_read_yaml(self.proot / "instance.yaml").get("fields") or {})
        for v0_field, store in V0_STORES:
            spec = pfields.get(v0_field)
            if v0_field == "registry":
                path = self.registry_file
            else:
                rel = _clean_rel(spec.get("storage")) if isinstance(spec, dict) else None
                path = self.proot / rel if rel else None
            if v0_field in pfields:
                self.principal_fields.append(v0_field)
            if path is None or not path.exists():
                continue
            src = path.relative_to(self.proot).as_posix()
            home = self.fields_of[store]
            self._move(src, home.rel)
            self.store_moved[store] = src
            inst = path / "instance.yaml" if path.is_dir() else None
            if inst is not None and inst.is_file():
                old_id = _read_yaml(inst).get("id")
                seed = home.seed_dir / "instance.yaml"
                if seed.is_file():
                    self.edits.setdefault(f"{src}/instance.yaml", {"yaml": [], "front": [], "links": {}})["seed"] = \
                        seed.relative_to(BOOTSTRAP).as_posix()
                    if old_id and home.dir_id and old_id != home.dir_id:
                        self.plan.retired_ids[str(old_id)] = home.dir_id
        for home in self.home_order:
            if home.field in ("registry", "moved"):
                continue
            if not self.exists(home.rel):
                if (home.seed_dir).is_dir():
                    self._mkdir(home.rel)
            self.reserved.add(f"{home.rel}/instance.yaml")
            if home.catalog:
                self.reserved.add(f"{home.rel}/{home.catalog}")

    # -- what each context declares
    def _contexts_pass(self) -> None:
        for ctx in self.ctx_list:
            fields = ctx.data.get("fields") if isinstance(ctx.data.get("fields"), dict) else {}
            declared_roots: set[str] = set()
            self.ctx_removed = []
            for name, spec in fields.items():
                for item in spec if isinstance(spec, list) else [spec]:
                    if isinstance(item, dict):
                        rel = _clean_rel(item.get("storage"))
                        if rel:
                            declared_roots.add(rel.split("/")[0])
                if isinstance(spec, list):
                    self._list_field(ctx, str(name), spec)
                elif isinstance(spec, dict):
                    self._dict_field(ctx, str(name), spec)
            self._undeclared(ctx, declared_roots)
            edits = [{"op": "delete", "path": ["fields", n]} for n in self.ctx_removed]
            if "items" not in fields:
                if "fields" in ctx.data:
                    edits.append({"op": "append", "path": ["fields"], "text": CONTEXT_ITEMS_FIELD})
                else:
                    indented = "".join("  " + line + "\n" for line in CONTEXT_ITEMS_FIELD.splitlines())
                    edits.append({"op": "append", "path": [], "text": "fields:\n" + indented})
            elif not (isinstance(fields["items"], dict) and fields["items"].get("derived")):
                self.warn(f"{ctx.rel}/instance.yaml: a field named items already exists; no derived items field added")
            if edits:
                self._edit(f"{ctx.rel}/instance.yaml", "yaml", edits)
            if ctx.personal:
                self._personal_documents(ctx, fields)

    def _list_field(self, ctx: _Ctx, name: str, items: list) -> None:
        dicts = [i for i in items if isinstance(i, dict)]
        item_specs = [i for i in dicts if self.is_item_type(i.get("type"))]
        if not item_specs:
            return
        if len(item_specs) != len(dicts):
            self.warn(f"{ctx.rel}: list field {name} mixes item and other types; left as it is")
            return
        homes = {self.home_of(i.get("type")).field for i in item_specs}
        self.ctx_removed.append(name)
        parents = {_parent(_clean_rel(i.get("storage")) or "") for i in item_specs}
        folder = parents.pop() if len(parents) == 1 else None
        if folder and len(homes) == 1:
            ctype = self.type_key(item_specs[0].get("type"))
            fpath = ctx.path / folder
            if fpath.is_dir():
                ddata = _read_yaml(fpath / "instance.yaml")
                self._dissolve(ctx, f"{ctx.rel}/{folder}", ddata, {}, ctype)
                return
        for item in item_specs:
            rel = _clean_rel(item.get("storage"))
            if rel and (ctx.path / rel).exists():
                self._entry(self.home_of(item.get("type")), ctx, f"{ctx.rel}/{rel}", self.type_key(item.get("type")))

    def _dict_field(self, ctx: _Ctx, name: str, spec: dict) -> None:
        if spec.get("derived"):
            return
        rel = _clean_rel(spec.get("storage"))
        if not rel:
            return
        path = ctx.path / rel
        ddata = _read_yaml(path / "instance.yaml") if path.is_dir() else {}
        ctype = spec.get("content_type") or ddata.get("content_type")
        is_dir = _norm_type(spec.get("type")) == "directory" or bool(ctype)
        if is_dir and ctype and self.is_item_type(ctype):
            self.ctx_removed.append(name)
            self._dissolve(ctx, f"{ctx.rel}/{rel}", ddata, spec, self.type_key(ctype))
        elif not is_dir and self.is_item_type(spec.get("type")):
            self.ctx_removed.append(name)
            if path.exists():
                self._entry(self.home_of(spec.get("type")), ctx, f"{ctx.rel}/{rel}", self.type_key(spec.get("type")))

    def _undeclared(self, ctx: _Ctx, declared_roots: set[str]) -> None:
        try:
            names = sorted(os.listdir(ctx.path))
        except OSError:
            return
        for name in names:
            path = ctx.path / name
            if name in declared_roots or name in PRUNED or name.startswith(".") or not path.is_dir() or _is_repo(path):
                continue
            ddata = _read_yaml(path / "instance.yaml")
            ctype = ddata.get("content_type")
            if ctype and self.is_item_type(ctype):
                rel = f"{ctx.rel}/{name}"
                self.plan.undeclared.append({"path": rel, "context": ctx.cid, "content_type": self.type_key(ctype),
                                             "home": self.home_of(ctype).rel})
                self._dissolve(ctx, rel, ddata, {}, self.type_key(ctype))

    def _personal_documents(self, ctx: _Ctx, fields: dict) -> None:
        spec = fields.get("documents")
        rel = _clean_rel(spec.get("storage")) if isinstance(spec, dict) else None
        if not rel:
            return
        inst = ctx.path / rel / "instance.yaml"
        if inst.is_file():
            if not _read_yaml(inst).get("sensitivity"):
                data = _read_yaml(inst)
                anchor = "content_type" if "content_type" in data else ("type" if "type" in data else None)
                edit = ({"op": "insert_after", "path": [anchor], "text": "sensitivity: high"} if anchor
                        else {"op": "append", "path": [], "text": "sensitivity: high"})
                self._edit(f"{ctx.rel}/{rel}/instance.yaml", "yaml", [edit])
        elif not spec.get("sensitivity"):
            self._edit(f"{ctx.rel}/instance.yaml", "yaml",
                       [{"op": "set_child", "path": ["fields", "documents"], "key": "sensitivity", "value": "high"}])

    # -- moving a collection's content
    def _dissolve(self, ctx: _Ctx, folder_rel: str, ddata: dict, spec: dict, ctype: str) -> None:
        home = self.home_of(ctype)
        folder = self.proot / folder_rel
        old_id = ddata.get("id") or spec.get("id")
        if old_id and home.dir_id and old_id != home.dir_id:
            self.plan.retired_ids[str(old_id)] = home.dir_id
        if not folder.is_dir():
            return
        if _is_repo(folder):
            self.warn(f"{folder_rel} holds .git; not moved")
            return
        catalog = ddata.get("catalog") or spec.get("catalog")
        binaries = str(ddata.get("binaries") or spec.get("binaries") or "files").strip("/")
        loose = self._loose_sources(folder, binaries, catalog) if home.shape == "sources" else []
        if home.shape == "sources" and (ctx.personal or ctx.archived):
            self.plan.sensitive_sources.append({
                "path": folder_rel, "context": ctx.cid, "sensitivity": ddata.get("sensitivity") or spec.get("sensitivity"),
                "files": _count_files(folder / binaries)
                + sum(_count_files(folder / n) if (folder / n).is_dir() else 1 for n in loose)})
        for name in sorted(os.listdir(folder)):
            src = f"{folder_rel}/{name}"
            path = folder / name
            if name == "instance.yaml" and path.is_file():
                self._remove(src, "superseded")
            elif catalog and name == catalog and path.is_file() and home.catalog:
                self.catalogs.setdefault(home.field, []).append((ctx.cid, src))
                self._remove(src, "merged")
                self.path_map[src] = f"{home.rel}/{home.catalog}"
                self.plan.paths[src] = f"{home.rel}/{home.catalog}"
            elif name in JUNK and path.is_file():
                self._remove(src, "junk")
            elif path.is_dir() and name == binaries and home.shape in ("pages", "sources") and not (path / "instance.yaml").exists():
                self._binaries(home, ctx, src, ddata, spec)
            elif name in loose:
                self._merge_tree(src, f"{home.rel}/files/{ctx.slug}/{name}", ctx.slug)
            else:
                self._entry(home, ctx, src, ctype)
        if loose and (sensitivity := ddata.get("sensitivity") or spec.get("sensitivity")):
            self._sensitive_group(f"{home.rel}/files/{ctx.slug}", ctx, ddata, sensitivity)
        self.rmdir_list.append(folder_rel)
        self.dissolved.append(folder_rel)
        self.path_map.setdefault(folder_rel, home.rel)
        self.plan.paths.setdefault(folder_rel, home.rel)

    def _loose_sources(self, folder: Path, binaries: str, catalog: str | None) -> list[str]:
        """Files and folders lying beside `files/` in a sources collection, with no id of their own.

        They belong to their context like the ones in `files/`, so they go into its group
        (`files/<slug>/`) and never into the home every context shares.
        """
        kept = {"instance.yaml", "README.md", binaries, catalog, *JUNK}
        return [n for n in sorted(os.listdir(folder)) if n not in kept and not self._has_id(folder / n)]

    @staticmethod
    def _has_id(path: Path) -> bool:
        if path.is_dir():
            return (path / "instance.yaml").is_file()
        if path.suffix == ".md":
            return bool(_frontmatter(path).get("id"))
        return path.suffix in (".yaml", ".yml") and bool(_read_yaml(path).get("id"))

    def _binaries(self, home: _Home, ctx: _Ctx, src: str, ddata: dict, spec: dict) -> None:
        if home.shape == "sources":
            files = f"{home.rel}/files"
            self._mkdir(files)
            dst = f"{files}/{ctx.slug}"
            sensitivity = ddata.get("sensitivity") or spec.get("sensitivity")
            if not self.exists(dst):
                self._move(src, dst)
            else:
                self._merge_tree(src, dst, ctx.slug)
            if sensitivity:
                self._sensitive_group(dst, ctx, ddata, sensitivity)
        else:
            self._merge_tree(src, f"{home.rel}/files", ctx.slug)

    def _merge_tree(self, src: str, dst: str, slug: str) -> None:
        if not self.exists(dst):
            self._move(src, dst)
            return
        spath = self.proot / src
        if spath.is_dir() and not spath.is_symlink() and not _is_repo(spath) and spath.name not in PRUNED:
            for name in sorted(os.listdir(spath)):
                if name in JUNK and (spath / name).is_file():
                    self._remove(f"{src}/{name}", "junk")
                    continue
                child_dst = f"{dst}/{name}"
                if self.exists(child_dst) and not ((spath / name).is_dir() and self._is_dir_sim(child_dst)):
                    child_dst = self._free(dst, name, slug)
                self._merge_tree(f"{src}/{name}", child_dst, slug)
            self.rmdir_list.append(src)
            return
        self._move(src, self._free(_parent(dst), posixpath.basename(dst), slug))

    def _is_dir_sim(self, rel: str) -> bool:
        if rel in self.made:
            return True
        parts = rel.split("/")
        for i in range(len(parts), 0, -1):
            head = "/".join(parts[:i])
            if head in self.moved_dst:
                return (self.proot / "/".join([self.moved_dst[head]] + parts[i:])).is_dir()
        return (self.proot / rel).is_dir()

    def _sensitive_group(self, dst: str, ctx: _Ctx, ddata: dict, sensitivity: object) -> None:
        rel = f"{dst}/instance.yaml"
        if self.exists(rel):
            return
        text = (f"id: directory.files-{ctx.slug}.sources\n"
                f"type: directory\n"
                f"name: {_flow(str(ddata.get('name') or ctx.slug) + ' files')}\n"
                f"description: {_flow('Files of ' + ctx.cid + ' sources, moved by migrate-storage; the sensitivity of their origin directory, carried.')}\n"
                f"content_type: source\n"
                f"sensitivity: {_flow(sensitivity)}\n")
        self.plan.writes.append({"path": rel, "from": {"text": text}})
        self.reserved.add(rel)

    def _entry(self, home: _Home, ctx: _Ctx, src: str, ctype: str) -> None:
        path = self.proot / src
        name = path.name
        if home.shape == "rules" and path.is_dir() and not (path / "instance.yaml").exists() and not _is_repo(path):
            group = f"{home.rel}/{name}"
            if not self.exists(group):
                self._mkdir(group)
            for child in sorted(os.listdir(path)):
                csrc = f"{src}/{child}"
                if child in JUNK and (path / child).is_file():
                    self._remove(csrc, "junk")
                    continue
                self._move(csrc, self._free(group, child, ctx.slug))
                self._item_doc(csrc, ctx, ctype, None)
            self.rmdir_list.append(src)
            return
        session_name = None
        if home.shape == "sessions" and path.is_dir():
            new = session_name = f"{ctx.slug}.{name}"
        elif home.shape == "pages" and name.endswith(".md") and path.is_file():
            pid = str(_frontmatter(path).get("id") or "")
            new = pid[len("page."):] + ".md" if pid.startswith("page.") and len(pid) > len("page.") else name
        else:
            new = name
        dst = self._free(home.rel, new, ctx.slug)
        if session_name and dst != f"{home.rel}/{session_name}":
            raise MigrateError(f"session folder {dst} is taken")
        self._move(src, dst)
        self._item_doc(src, ctx, ctype, session_name)

    def _item_doc(self, src: str, ctx: _Ctx, ctype: str, session_name: str | None) -> None:
        path = self.proot / src
        kind = None
        doc = path
        if path.is_dir():
            doc = path / "instance.yaml"
            kind = "yaml" if doc.is_file() else None
        elif path.suffix == ".md":
            kind = "front" if _frontmatter(path).get("id") else None
        elif path.suffix in (".yaml", ".yml"):
            kind = "yaml" if _read_yaml(path).get("id") else None
        if kind is None:
            return
        rel = doc.relative_to(self.proot).as_posix()
        data = _read_yaml(doc) if kind == "yaml" else _frontmatter(doc)
        self.origin[rel] = ctx.cid
        itype = data.get("type") or ctype
        edits = self._membership(data, ctx, itype, rel)
        if session_name and isinstance(data.get("id"), str):
            new_id = f"session.{session_name}"
            if data["id"] != new_id:
                self.session_new.setdefault(data["id"], []).append((ctx.cid, new_id))
            self.plan.sessions.append({"folder": src, "old": data["id"], "new": new_id, "context": ctx.cid})
        if edits:
            self._edit(rel, kind, edits)

    def _session_ids(self) -> None:
        """Old session id -> new id for `moved.yaml`, when the old id was unique across the Jah.

        A repeated old id names several sessions, so it maps to none of them;
        `plan` lists it. An old id that is some session's new id resolves as it is.
        """
        held: dict[str, list[str]] = {}
        for s in self.plan.sessions:
            held.setdefault(s["old"], []).append(s["new"])
        new_ids = {s["new"] for s in self.plan.sessions}
        for old, news in held.items():
            if len(news) > 1:
                self.plan.repeated_session_ids[old] = sorted(news)
            elif news[0] != old and old not in new_ids:
                self.plan.session_ids[old] = news[0]

    def _membership(self, data: dict, ctx: _Ctx, itype: object, rel: str) -> list[dict]:
        if "in" in data:
            return []
        is_session = "session" in self.ancestors(itype)
        keys = [k for k in data if k in MEMBERSHIP_KEYS]
        if not keys:
            if ctx.personal and not is_session:
                return []
            anchor = "type" if "type" in data else ("id" if "id" in data else None)
            text = f"in: {_flow([ctx.cid])}"
            return [{"op": "insert_after", "path": [anchor], "text": text} if anchor
                    else {"op": "append", "path": [], "text": text}]
        if keys == ["about"]:
            unknown = [i for i in _ids(data["about"]) if i not in self.context_ids]
            if unknown:
                self.warn(f"{rel}: about names {', '.join(unknown)}, not a context; kept in in")
            return [{"op": "rename", "path": ["about"], "to": "in"}]
        ids: list[str] = []
        for key in keys:
            value = data[key]
            if key == "main_instance":
                found = layout.membership({"main_instance": value})
                if not found:
                    self.warn(f"{rel}: main_instance does not name a context; in: [{ctx.cid}] (where it was)")
                    found = [ctx.cid]
                ids += found
            elif key == "project":
                if isinstance(value, dict):
                    self.warn(f"{rel}: project is a mapping; left as it is")
                    return []
                for v in _ids(value):
                    if v in self.context_ids:
                        ids.append(v)
                    else:
                        hit = layout.resolve_context(v)
                        if hit:
                            ids.append(hit[0])
                        else:
                            self.warn(f"{rel}: project {v} is not a context; kept in in")
                            ids.append(v)
            else:
                ids += [i for i in _ids(value) if i in self.context_ids]
                self.warn(f"{rel}: about and {', '.join(k for k in keys if k != 'about')} together; in lists ids only")
        ids = list(dict.fromkeys(ids)) or [ctx.cid]
        edits = [{"op": "replace", "path": [keys[0]], "text": f"in: {_flow(ids)}"}]
        edits += [{"op": "delete", "path": [k]} for k in keys[1:]]
        return edits

    # -- type packages and the registry
    def _types(self) -> None:
        types = self.registry.get("types") if isinstance(self.registry.get("types"), dict) else {}
        reg_rel = self.registry_file.relative_to(self.proot).as_posix()
        new_reg_dir = _parent(self.map_rel(reg_rel))
        old_reg_dir = _parent(reg_rel)
        reg_edits: list[dict] = []
        for key, entry in types.items():
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                continue
            old = _join(old_reg_dir, entry["path"].strip().strip("/"))
            new_rel = posixpath.relpath(self.map_rel(old), new_reg_dir or ".")
            if new_rel != entry["path"].strip().strip("/"):
                if new_rel.startswith(".."):
                    self.warn(f"registry: {key} lives outside the registry's new folder ({new_rel}); layout reads no ..")
                reg_edits.append({"op": "set", "path": ["types", str(key), "path"], "value": _flow(new_rel)})
            tfile = self.proot / old / "type.yaml"
            if str(key) in TYPE_PATCHES and tfile.is_file():
                self._patch_type(str(key), tfile)
            if str(key) in self.prose and tfile.is_file():
                self._prose(str(key), tfile)
        seed_reg = (BOOTSTRAP / "registry.seed.yaml").read_text(encoding="utf-8")
        types_home = self.fields_of["types"].rel
        for name in NEW_TYPES:
            if name in types or any(isinstance(e, dict) and e.get("id") == f"type.{name}" for e in types.values()):
                continue
            if yamltext.has_entry(seed_reg, ["types", name]):
                reg_edits.append({"op": "append", "path": ["types"], "text": yamltext.block_text(seed_reg, ["types", name])})
            package = BOOTSTRAP / "types" / name
            target = f"{types_home}/{name}"
            if self.exists(target):
                self.warn(f"{target} exists; registered, not copied")
                continue
            for dirpath, dirnames, filenames in os.walk(package):
                dirnames[:] = sorted(d for d in dirnames if d not in PRUNED)
                for fname in sorted(filenames):
                    if fname in (".DS_Store",):
                        continue
                    src = Path(dirpath) / fname
                    rel = f"{target}/{src.relative_to(package).as_posix()}"
                    self.plan.writes.append({"path": rel, "from": {"bootstrap": src.relative_to(BOOTSTRAP).as_posix()}})
                    self.reserved.add(rel)
        if reg_edits:
            self._edit(reg_rel, "yaml", reg_edits)

    def _patch_type(self, key: str, tfile: Path) -> None:
        patch = TYPE_PATCHES[key]
        text = tfile.read_text(encoding="utf-8")
        data = _read_yaml(tfile)
        fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        boot_path = BOOTSTRAP / "types" / key / "type.yaml"
        boot = boot_path.read_text(encoding="utf-8") if boot_path.is_file() else ""
        rel = tfile.relative_to(self.proot).as_posix()
        edits: list[dict] = []
        if patch.get("role") and data.get("role") != patch["role"]:
            if "role" in data:
                edits.append({"op": "set", "path": ["role"], "value": patch["role"]})
            else:
                anchor = "extends" if "extends" in data else "id"
                edits.append({"op": "insert_after", "path": [anchor], "text": f"role: {patch['role']}"})
        remove = [f for f in patch.get("remove", []) if f in fields]
        if patch.get("remove_item_collections"):
            for name, spec in fields.items():
                if name in remove or not isinstance(spec, dict) or spec.get("derived"):
                    continue
                if self.is_item_type(spec.get("content_type")) or self.is_item_type(spec.get("type")):
                    remove.append(str(name))
        edits += [{"op": "delete", "path": ["fields", f]} for f in remove]
        for old, new in patch.get("swap", {}).items():
            if new in fields:
                if old in fields:
                    edits.append({"op": "delete", "path": ["fields", old]})
                continue
            if not yamltext.has_entry(boot, ["fields", new]):
                self.warn(f"bootstrap type {key} has no field {new}; {rel} left as it is")
                continue
            block = yamltext.block_text(boot, ["fields", new])
            if old in fields:
                edits.append({"op": "replace", "path": ["fields", old], "text": block})
            else:
                edits.append({"op": "append", "path": ["fields"], "text": block})
        for name, children in patch.get("set", {}).items():
            spec = fields.get(name)
            if not isinstance(spec, dict):
                continue
            for child, value in children.items():
                if str(spec.get(child)).lower() != value:
                    edits.append({"op": "set_child", "path": ["fields", name], "key": child, "value": value})
        for name in patch.get("add", []):
            if name in fields:
                continue
            if yamltext.has_entry(boot, ["fields", name]):
                edits.append({"op": "append", "path": ["fields"], "text": yamltext.block_text(boot, ["fields", name])})
        wanted = patch.get("optional_fields")
        if wanted:
            current = data.get("optional_fields")
            if current is None:
                anchor = "fields" if "fields" in data else None
                text = f"optional_fields:\n  - {wanted}"
                edits.append({"op": "insert_before", "path": [anchor], "text": text} if anchor
                             else {"op": "append", "path": [], "text": text})
            elif isinstance(current, list) and wanted not in current:
                edits.append({"op": "set", "path": ["optional_fields"], "value": _flow(list(current) + [wanted])})
        for path, old, new in patch.get("substitute", []):
            if yamltext.has_entry(text, path):
                if old in yamltext.block_text(text, path):
                    edits.append({"op": "substitute", "path": path, "old": old, "new": new})
            else:
                self.warn(f"{rel}: no {'.'.join(path)}; session layout pattern not changed")
        if edits:
            self._edit(rel, "yaml", edits)

    def _prose(self, key: str, tfile: Path) -> None:
        """Prose the switch changed in the starter type: still the old bootstrap text → the current
        text; anything else is the principal's own and is kept, and listed for review."""
        boot_path = BOOTSTRAP / "types" / key / "type.yaml"
        if not boot_path.is_file():
            return
        boot = boot_path.read_text(encoding="utf-8")
        current = yaml.safe_load(boot) or {}
        data = _read_yaml(tfile)
        rel = tfile.relative_to(self.proot).as_posix()
        edits: list[dict] = []
        for name, old in self.prose[key].items():
            if name not in data or name not in current or data[name] == current[name]:
                continue
            if data[name] == old:
                edits.append({"op": "replace", "path": [name], "text": yamltext.block_text(boot, [name])})
                self.prose_replaced.append((rel, name))
            else:
                self.prose_kept.append((rel, name))
        if edits:
            self._edit(rel, "yaml", edits)

    # -- the principal
    def _principal(self) -> None:
        text = (BOOTSTRAP / "principal.seed" / "instance.yaml").read_text(encoding="utf-8")
        data = _read_yaml(self.proot / "instance.yaml")
        fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        edits = [{"op": "delete", "path": ["fields", f]} for f in self.principal_fields if f in fields]
        for name in ("items", "setup"):
            if name not in fields:
                edits.append({"op": "append", "path": ["fields"],
                              "text": _seed_ids(yamltext.block_text(text, ["fields", name]), self.principal)})
        version = f'system_version: "{self.plan.system_version}"'
        if "system_version" in data:
            edits.append({"op": "set", "path": ["system_version"], "value": f'"{self.plan.system_version}"'})
        else:
            anchor = "name" if "name" in data else ("type" if "type" in data else "id")
            edits.append({"op": "insert_after", "path": [anchor], "text": version})
        self._edit("instance.yaml", "yaml", edits)

    # -- passes over every document
    def _walk(self) -> Iterator[tuple[str, str, bool]]:
        """(rel, kind, in a session folder) for each YAML instance and markdown file of the principal."""
        skip = {self.store_moved.get(s) for s in ("activity", "connectors")} - {None}
        for dirpath, dirnames, filenames in os.walk(self.proot):
            d = Path(dirpath)
            rel = d.relative_to(self.proot).as_posix() if d != self.proot else ""
            if rel in skip or (d != self.proot and _is_repo(d)):
                dirnames[:] = []
                continue
            dirnames[:] = sorted(n for n in dirnames if n not in PRUNED and not n.startswith("."))
            inst = d / "instance.yaml"
            if inst.is_file() and "session" in self.ancestors(_read_yaml(inst).get("type")):
                dirnames[:] = []
                yield _join(rel, "instance.yaml"), "yaml", True
                continue
            for name in sorted(filenames):
                frel = _join(rel, name)
                if name.startswith(".") or frel in self.removed:
                    continue
                if name == "instance.yaml":
                    yield frel, "yaml", False
                elif name.endswith((".yaml", ".yml")):
                    yield frel, "yaml", False
                elif name.endswith(".md"):
                    yield frel, "md", False

    def _doc_context(self, rel: str, data: dict) -> str | None:
        if rel in self.origin:
            return self.origin[rel]
        found = layout.membership(data, self.proot / rel)
        return found[0] if found else None

    def _passes(self) -> None:
        reg_rel = self.registry_file.relative_to(self.proot).as_posix()
        self.ambiguous: list[tuple[str, str]] = []
        for rel, kind, _ in self._walk():
            path = self.proot / rel
            if kind == "yaml":
                data = _read_yaml(path)
                if not data or (rel != "instance.yaml" and not rel.endswith("/instance.yaml") and "id" not in data):
                    continue
                if rel == reg_rel:
                    continue
                edits: list[dict] = []
                if _norm_type(data.get("type")) == "directory" and "protocol" in data:
                    edits.append({"op": "delete", "path": ["protocol"]})
                values = self._session_values(rel, data)
                if values:
                    edits.append({"op": "values", "map": values})
                edits += self._path_edits(rel, data, rel.endswith("instance.yaml"))
                if edits:
                    self._edit(rel, "yaml", edits)
            else:
                fm = _frontmatter(path)
                if fm.get("id"):
                    values = self._session_values(rel, fm)
                    if values:
                        self._edit(rel, "front", [{"op": "values", "map": values}])
                if path.name == "compiled_context.md" or layout.is_sensitive(path):
                    continue
                links = self._link_map(rel, path)
                if links:
                    self._edit(rel, "links", links)

    def _session_values(self, rel: str, data: dict) -> dict[str, str]:
        found: dict[str, str] = {}
        for value in _strings(data):
            cands = self.session_new.get(value)
            if not cands or value in found:
                continue
            if len(cands) == 1:
                found[value] = cands[0][1]
                continue
            ctx = self._doc_context(rel, data)
            hit = [new for cid, new in cands if cid == ctx]
            if len(hit) == 1:
                found[value] = hit[0]
            else:
                self.ambiguous.append((rel, value))
                self.warn(f"{rel}: {value} names a session in several contexts; not renamed")
        return found

    def _path_edits(self, rel: str, data: dict, is_instance: bool) -> list[dict]:
        edits: list[dict] = []
        old_dir = _parent(rel)
        new_dir = _parent(self.map_rel(rel))
        for keypath, value in _keys_at(data, PATH_KEYS):
            key = keypath[-1]
            if key == "storage" and not is_instance:
                continue
            strings = [value] if isinstance(value, str) else [v for v in value if isinstance(v, str)] \
                if isinstance(value, list) else []
            for s in sorted(set(strings), key=len, reverse=True):
                new = self._map_ref(s, old_dir, new_dir, principal_relative=key != "storage",
                                    require_exists=key == "storage")
                if new is not None and new != s:
                    edits.append({"op": "substitute", "path": keypath, "old": s, "new": new})
        return edits

    def _map_ref(self, text: str, old_dir: str, new_dir: str, principal_relative: bool = False,
                 require_exists: bool = True) -> str | None:
        """A reference (path, link target) rewritten through the moves, in the form it was written."""
        raw = text.strip()
        frag = ""
        for mark in ("#", "?"):
            if mark in raw:
                raw, rest = raw.split(mark, 1)
                frag = mark + rest + frag
                break
        if not raw or raw.startswith("~") or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", raw):
            return None
        users = f"users/{self.principal}/"
        absolute = self.proot.as_posix() + "/"
        trailing = "/" if raw.endswith("/") and len(raw) > 1 else ""
        if raw.startswith(users):
            style, rel = "users", posixpath.normpath(raw[len(users):])
        elif raw.startswith(absolute):
            style, rel = "abs", posixpath.normpath(raw[len(absolute):])
        elif raw.startswith("/"):
            return None
        elif principal_relative and raw.split("/")[0] and self.v0_exists(raw.split("/")[0]) and \
                raw.split("/")[0] not in (".", ".."):
            style, rel = "principal", posixpath.normpath(raw)
        else:
            style, rel = "relative", posixpath.normpath(posixpath.join(old_dir, raw))
        if rel.startswith("..") or rel in ("", "."):
            return None
        if (require_exists or style == "relative") and not self.v0_exists(rel):
            return None
        new_rel = self.map_rel(rel)
        if style == "relative":
            if new_rel == rel and new_dir == old_dir:
                return None
            out = posixpath.relpath(new_rel, new_dir or ".")
        elif new_rel == rel:
            return None
        elif style == "users":
            out = users + new_rel
        elif style == "abs":
            out = absolute + new_rel
        else:
            out = new_rel
        return out + trailing + frag

    def _link_map(self, rel: str, path: Path, code: bool = False, text: str | None = None,
                  new_dir: str | None = None) -> dict[str, str]:
        if text is None:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return {}
        parts = yamltext.split_frontmatter(text)
        body = parts[2] if parts else text
        old_dir = _parent(rel)
        new_dir = _parent(self.map_rel(rel)) if new_dir is None else new_dir
        out: dict[str, str] = {}
        for target in _md_refs(body, code):
            new = self._map_ref(target, old_dir, new_dir)
            if new is not None and new != target:
                out[target] = new
        return out

    # -- new files
    def _writes(self) -> None:
        for name in ("items", "setup"):
            seed = BOOTSTRAP / f"{name}.seed" / "instance.yaml"
            self.plan.writes.append({"path": f"{self.containers[name]}/instance.yaml",
                                     "from": {"seed": seed.relative_to(BOOTSTRAP).as_posix()}})
        for home in self.home_order:
            if home.field in ("registry", "moved"):
                continue
            store_src = self.store_moved.get(home.field)
            seed_inst = home.seed_dir / "instance.yaml"
            if store_src is None and home.seed_dir.is_dir():
                # A store the old Jah did not have starts as the seed has it (knowledge: an empty catalog
                # and topics). Any other home gets its declaration and, when nothing merged into it, the
                # seed's empty catalog: never seed content such as a starter rule.
                whole = home.field in {store for _, store in V0_STORES}
                for dirpath, dirnames, filenames in os.walk(home.seed_dir):
                    dirnames[:] = sorted(dirnames)
                    for fname in sorted(filenames):
                        src = Path(dirpath) / fname
                        inner = src.relative_to(home.seed_dir).as_posix()
                        if not whole and inner not in ("instance.yaml", home.catalog):
                            continue
                        if home.catalog and inner == home.catalog and home.field in self.catalogs:
                            continue
                        rel = f"{home.rel}/{inner}"
                        self.plan.writes.append({"path": rel, "from": {"seed": src.relative_to(BOOTSTRAP).as_posix()}})
            elif seed_inst.is_file() and not (self.proot / store_src / "instance.yaml").is_file():
                self.plan.writes.append({"path": f"{home.rel}/instance.yaml",
                                         "from": {"seed": seed_inst.relative_to(BOOTSTRAP).as_posix()}})
            sections = self.catalogs.get(home.field)
            if sections:
                parts = []
                for cid, src in sections:
                    text = (self.proot / src).read_text(encoding="utf-8")
                    mapping = self._link_map(src, self.proot / src, code=True, text=text, new_dir=home.rel)
                    parts.append({"context": cid, "file": src, "map": mapping})
                self.plan.writes.append({"path": f"{home.rel}/{home.catalog}", "from": {"catalog": parts}})
        self._session_ids()
        moved = {"paths": dict(self.plan.paths), "ids": {**self.plan.retired_ids, **self.plan.session_ids}}
        text = ("# Old path -> new path (from the principal root; a folder covers everything under it, the\n"
                "# longest match wins), and retired directory ids and old session ids (each one that was\n"
                "# unique across the Jah; a repeated one is not mapped) -> the id that replaced them.\n"
                f"# Written by migrate-storage on {self.plan.created}; resolve-id follows it for an old path.\n")
        text += yaml.safe_dump(moved, sort_keys=False, allow_unicode=True, width=1_000_000, default_flow_style=False)
        self.plan.writes.append({"path": self.fields_of["moved"].rel, "from": {"text": text}})
        for w in self.plan.writes:
            parent = _parent(w["path"])
            if parent and not self.exists(parent):
                self._mkdir(parent)

    # -- finishing
    def _finish_rewrites(self) -> None:
        for rel, slot in sorted(self.edits.items()):
            if rel in self.removed:
                continue
            path = self.proot / rel
            if not path.is_file():
                continue
            data = path.read_bytes()
            spec = {"was": rel, "path": self.map_rel(rel, self.moved_src), "before": _sha(data)}
            if slot.get("seed"):
                spec["seed"] = slot["seed"]
            if slot["yaml"]:
                spec["yaml"] = slot["yaml"]
            if slot["front"]:
                spec["front"] = slot["front"]
            if slot["links"]:
                spec["links"] = slot["links"]
            try:
                new, kept = _rewrite(data, spec, self.principal)
            except (UnicodeDecodeError, yamltext.EditError) as exc:
                self.warn(f"{rel}: not rewritten ({exc})")
                continue
            if not kept:
                self.warn(f"{rel}: its YAML could not be edited line by line; written again from the parsed data")
            if new == data:
                continue
            spec["after"] = _sha(new)
            self.texts[spec["path"]] = new.decode("utf-8", "replace")
            self.plan.rewrites.append(spec)

    def _finish(self) -> None:
        for rel, why in sorted(self.removed.items()):
            self.plan.removes.append({"path": rel, "why": why, "sha256": _sha_file(self.proot / rel)})
        seen: set[str] = set()
        for rel in sorted(self.rmdir_list, key=lambda r: (-r.count("/"), r)):
            if rel not in seen:
                seen.add(rel)
                self.plan.rmdirs.append(rel)
        for w in self.plan.writes:
            content = _write_content(self.proot, w, self.principal)
            w["sha256"] = _sha(content)
            if "catalog" in w["from"]:
                self.texts[w["path"]] = content.decode("utf-8", "replace")
            if self.exists(w["path"]) and w["path"] not in self.reserved:
                raise MigrateError(f"target exists: {w['path']}")
        self._check_emptied()
        self.plan.manifest = f"{self.fields_of['migrations'].rel}/{env.now().strftime('%Y-%m-%dT%H%M%S')}-storage-v1.jsonl"

    def _check_emptied(self) -> None:
        gone = set(self.moved_src) | set(self.removed) | set(self.plan.rmdirs)
        for rel in self.plan.rmdirs:
            path = self.proot / rel
            left = [n for n in os.listdir(path) if f"{rel}/{n}" not in gone]
            if left:
                raise MigrateError(f"{rel} would not be empty after its content moves: {', '.join(sorted(left))}")

    def _fingerprint(self) -> None:
        trees = sorted({s["src"] for s in self.plan.moves if s["op"] == "move"} | set(self.dissolved),
                       key=lambda r: (r.count("/"), r))
        fp: dict[str, str] = {}
        kept: list[str] = []
        for rel in trees:
            if any(rel == t or rel.startswith(t + "/") for t in kept):
                continue
            kept.append(rel)
            fp.update(_tree_fingerprint(self.proot, rel))
        for r in self.plan.rewrites:
            fp[r["was"]] = r["before"]
        for r in self.plan.removes:
            fp[r["path"]] = r["sha256"]
        fp["instance.yaml"] = _sha_file(self.proot / "instance.yaml")
        for s in self.plan.moves:
            target = s["dst"] if s["op"] == "move" else s["path"]
            fp.setdefault(target, "absent")
        for w in self.plan.writes:
            fp.setdefault(w["path"], "absent")
        fp.setdefault(self.plan.manifest, "absent")
        self.plan.fingerprint = fp
        self.plan.trees = kept

    def _references(self) -> None:
        users = re.compile(r"(?:(?<=/)|(?<![\w./-]))users/" + re.escape(self.principal) + r"/([^\s\"'`)\]},;|<>*]+)")
        tops = sorted({src.split("/")[0] for src in self.path_map})
        dirs = [t for t in tops if (self.proot / t).is_dir()]
        files = [t for t in tops if not (self.proot / t).is_dir()]
        alts = [re.escape(d) + r"/[^\s\"'`)\]},;|<>*]*" for d in dirs] + [re.escape(f) + r"(?![\w.-])" for f in files]
        local = re.compile(r"(?<![\w./-])(" + "|".join(alts) + ")") if alts else None
        reg_rel = self.registry_file.relative_to(self.proot).as_posix()
        found: list[dict] = []
        stores = {src: name for name, src in self.store_moved.items()}
        areas = {"activity": "activity", "connectors": "connectors", "types": "types"}

        def check(candidate: str) -> str | None:
            cand = candidate.rstrip(".,:;")
            rel = posixpath.normpath(cand) if cand else ""
            if not rel or rel.startswith(".."):
                return None
            return cand if self.map_rel(rel) != rel else None

        def scan(text: str, where: str, area: str, principal_file: bool) -> None:
            for lineno, line in enumerate(text.splitlines(), 1):
                hits: list[str] = []
                for m in users.finditer(line):
                    ref = check(m.group(1))
                    if ref:
                        hits.append(ref)
                if principal_file and local is not None:
                    for m in local.finditer(line):
                        ref = check(m.group(1))
                        if ref and ref not in hits:
                            hits.append(ref)
                for ref in hits:
                    found.append({"file": where, "line": lineno, "path": ref, "area": area})

        session_dirs: set[str] = set()
        for rel, kind, in_session in self._walk():
            if in_session:
                session_dirs.add(_parent(rel))
        for path in _text_files(self.proot):
            rel = path.relative_to(self.proot).as_posix()
            if rel in self.removed:
                continue
            new_rel = self.map_rel(rel, self.moved_src)
            text = self.texts.get(new_rel)
            if text is None:
                text = _read_text(path)
                if text is None:
                    continue
            area = "other"
            for s_rel, s_name in stores.items():
                if rel == s_rel or rel.startswith(s_rel + "/"):
                    area = areas.get(s_name, "other")
            if any(rel.startswith(d + "/") for d in session_dirs):
                area = "session history"
            scan(text, f"users/{self.principal}/{new_rel}", area, principal_file=rel != reg_rel)
        for w in self.plan.writes:
            if "catalog" in w["from"]:
                scan(self.texts.get(w["path"], ""), f"users/{self.principal}/{w['path']}", "other", True)
        for path in _text_files(self.root, skip_top={"users", "system"}):
            text = _read_text(path)
            if text is not None:
                scan(text, path.relative_to(self.root).as_posix(), "outside users/", False)
        for rel, key in self.prose_kept:
            new_rel = self.map_rel(rel, self.moved_src)
            text = self.texts.get(new_rel) or _read_text(self.proot / rel) or ""
            line = next((n for n, t in enumerate(text.splitlines(), 1) if re.match(re.escape(key) + r"\s*:", t)), 0)
            found.append({"file": f"users/{self.principal}/{new_rel}", "line": line, "path": None, "key": key,
                          "area": "type prose"})
        self.plan.unrewritten = found

    def run(self) -> Plan:
        self._contexts()
        self._stores()
        self._contexts_pass()
        self._types()
        self._principal()
        self._passes()
        self._writes()
        self._finish_rewrites()
        self._finish()
        self._references()
        self._fingerprint()
        moves = [s for s in self.plan.moves if s["op"] == "move"]
        areas: dict[str, int] = {}
        for ref in self.plan.unrewritten:
            areas[ref["area"]] = areas.get(ref["area"], 0) + 1
        self.plan.counts = {
            "contexts": len(self.ctx_list),
            "stores": len(self.store_moved),
            "moves": len(moves),
            "folders_created": sum(1 for s in self.plan.moves if s["op"] == "mkdir"),
            "sessions_renamed": sum(1 for s in self.plan.sessions if s["old"] != s["new"]),
            "rewrites": len(self.plan.rewrites),
            "writes": len(self.plan.writes),
            "removes": len(self.plan.removes),
            "rmdirs": len(self.plan.rmdirs),
            "retired_ids": len(self.plan.retired_ids),
            "session_ids_mapped": len(self.plan.session_ids),
            "session_ids_repeated": len(self.plan.repeated_session_ids),
            "sessions_with_repeated_ids": sum(len(v) for v in self.plan.repeated_session_ids.values()),
            "prose_replaced": len(self.prose_replaced),
            "prose_kept": len(self.prose_kept),
            "undeclared": len(self.plan.undeclared),
            "unrewritten": len(self.plan.unrewritten),
            "unrewritten_by_area": dict(sorted(areas.items())),
            "warnings": len(self.plan.warnings),
        }
        return self.plan


# ---------------------------------------------------------------- shared by plan, apply and reverse


def _read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > SCAN_LIMIT:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _text_files(base: Path, skip_top: set[str] | None = None) -> Iterator[Path]:
    """Text files under a folder, never inside a code repo or a pruned folder; symlinks not followed."""
    for dirpath, dirnames, filenames in os.walk(base):
        d = Path(dirpath)
        if d != base and _is_repo(d):
            dirnames[:] = []
            continue
        keep = []
        for name in sorted(dirnames):
            if name in PRUNED or (skip_top and d == base and name in skip_top):
                continue
            if (d / name).is_symlink():
                continue
            keep.append(name)
        dirnames[:] = keep
        for name in sorted(filenames):
            path = d / name
            if path.is_symlink() or Path(name).suffix.lower() not in TEXT_SUFFIXES:
                continue
            yield path


def _count_files(folder: Path) -> int:
    """Files under a folder (0 when it is missing), never inside a code repo or a pruned folder."""
    if not folder.is_dir():
        return 0
    count = 0
    for dirpath, dirnames, filenames in os.walk(folder):
        d = Path(dirpath)
        dirnames[:] = [n for n in dirnames if n not in PRUNED and not (d / n).is_symlink() and not _is_repo(d / n)]
        count += len(filenames)
    return count


def _tree_fingerprint(proot: Path, rel: str) -> dict[str, str]:
    out: dict[str, str] = {}
    start = proot / rel
    if start.is_symlink() or start.is_file():
        out[rel] = _sha_file(start) if start.is_file() else "link"
        return out
    if not start.is_dir():
        out[rel] = "absent"
        return out
    out[rel] = "dir"
    if _is_repo(start):
        out[rel] = "repo"
        return out
    for dirpath, dirnames, filenames in os.walk(start):
        d = Path(dirpath)
        keep = []
        for name in sorted(dirnames):
            child = d / name
            crel = child.relative_to(proot).as_posix()
            if name in PRUNED or child.is_symlink() or _is_repo(child):
                out[crel] = "repo" if _is_repo(child) and not child.is_symlink() else "dir"
                continue
            out[crel] = "dir"
            keep.append(name)
        dirnames[:] = keep
        for name in sorted(filenames):
            child = d / name
            crel = child.relative_to(proot).as_posix()
            out[crel] = "link" if child.is_symlink() else _sha_file(child)
    return out


def _seed_bytes(rel: str, principal: str) -> bytes:
    path = BOOTSTRAP / rel
    data = path.read_bytes()
    if path.suffix in (".yaml", ".yml"):
        data = _seed_ids(data.decode("utf-8"), principal).encode("utf-8")
    return data


def _write_content(proot: Path, w: dict, principal: str) -> bytes:
    src = w["from"]
    if "seed" in src:
        return _seed_bytes(src["seed"], principal)
    if "bootstrap" in src:
        return (BOOTSTRAP / src["bootstrap"]).read_bytes()
    if "text" in src:
        return src["text"].encode("utf-8")
    if "catalog" in src:
        sections = []
        for part in src["catalog"]:
            text = (proot / part["file"]).read_text(encoding="utf-8")
            text = _md_replace(text, part.get("map") or {}, code=True)
            if not text.endswith("\n"):
                text += "\n"
            sections.append(f"## {part['context']}\n\n{text}")
        return "\n".join(sections).encode("utf-8")
    raise MigrateError(f"unknown write source: {src}")


def _rewrite(data: bytes, spec: dict, principal: str) -> tuple[bytes, bool]:
    if spec.get("seed"):
        return _seed_bytes(spec["seed"], principal), True
    text = data.decode("utf-8")
    kept = True
    if spec.get("yaml"):
        text, kept = yamltext.apply_edits(text, spec["yaml"])
    if spec.get("front"):
        text, ok = yamltext.apply_frontmatter_edits(text, spec["front"])
        kept = kept and ok
    if spec.get("links"):
        text = _body_replace(text, spec["links"])
    return text.encode("utf-8"), kept


def _reverse_hunks(old: bytes, new: bytes) -> list:
    """Line edits that turn `new` back into `old`: [[start, end, old lines], …] on new's lines."""
    a = old.decode("utf-8").splitlines(keepends=True)
    b = new.decode("utf-8").splitlines(keepends=True)
    hunks = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag != "equal":
            hunks.append([j1, j2, a[i1:i2]])
    return hunks


def _undo_hunks(new: bytes, hunks: list) -> bytes:
    lines = new.decode("utf-8").splitlines(keepends=True)
    for j1, j2, old_lines in reversed(hunks):
        lines[j1:j2] = old_lines
    return "".join(lines).encode("utf-8")


# ---------------------------------------------------------------- public names (switch-plan §1.4)


def plan(root: Path) -> Plan:
    """Scan a Jah on the old layout and list every move and rewrite; writes nothing."""
    root = Path(root).expanduser().resolve()
    with _rooted(root):
        return _Planner(root).run()


class _Journal:
    def __init__(self, proot: Path, rel: str, header: dict) -> None:
        self.path = proot / rel
        self.fh = open(self.path, "x", encoding="utf-8")
        self.write(header)

    def write(self, record: dict) -> None:
        self.fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.fh.flush()

    def close(self) -> None:
        self.fh.flush()
        os.fsync(self.fh.fileno())
        self.fh.close()


def _check(plan: Plan, proot: Path) -> list[str]:
    problems: list[str] = []
    now: dict[str, str] = {}
    for rel in plan.trees:
        now.update(_tree_fingerprint(proot, rel))
    for rel, want in plan.fingerprint.items():
        if any(rel == t or rel.startswith(t + "/") for t in plan.trees):
            got = now.get(rel, "absent")
        elif want == "absent":
            got = "present" if os.path.lexists(proot / rel) else "absent"
        else:
            path = proot / rel
            got = _sha_file(path) if path.is_file() else ("dir" if path.is_dir() else "absent")
        if got != want:
            problems.append(f"{rel}: {'exists' if want == 'absent' else 'changed since plan' if got != 'absent' else 'missing'}")
    for rel in now:
        if rel not in plan.fingerprint:
            problems.append(f"{rel}: new since plan")
    return _fold(problems)


def _fold(problems: list[str]) -> list[str]:
    """One line per folder: a problem under a folder already listed with the same problem is left out."""
    shown: dict[str, str] = {}
    out: list[str] = []
    for line in sorted(problems, key=lambda t: (t.rsplit(": ", 1)[0].count("/"), t)):
        rel, what = line.rsplit(": ", 1)
        parts = rel.split("/")
        if any(shown.get("/".join(parts[:i])) == what for i in range(1, len(parts))):
            continue
        shown[rel] = what
        out.append(line)
    return out


def apply(plan: Plan) -> Path:
    """Carry out a plan; returns the manifest written in `setup/migrations/`."""
    root = Path(plan.root).resolve()
    with _rooted(root):
        if env.active_principal() != plan.principal:
            raise MigrateError(f"refused: the active principal is not {plan.principal}")
        proot = env.principal_root()
        if layout.version() != "v0":
            raise MigrateError(f"refused: users/{plan.principal} is already on the new layout; nothing to apply")
        problems = _check(plan, proot)
        if problems:
            shown = "\n  ".join(problems[:40]) + (f"\n  … and {len(problems) - 40} more" if len(problems) > 40 else "")
            raise MigrateError(f"refused: the Jah changed since the plan, or a target exists. Plan again.\n  {shown}")
        steps = list(plan.moves)
        manifest_dir = _parent(plan.manifest)
        early: list[dict] = []
        while steps and steps[0]["op"] == "mkdir" and not (proot / manifest_dir).is_dir():
            step = steps.pop(0)
            os.mkdir(proot / step["path"])
            early.append({"op": "mkdir", "path": step["path"]})
        if not (proot / manifest_dir).is_dir():
            raise MigrateError(f"the plan creates no {manifest_dir} before it moves anything")
        journal = _Journal(proot, plan.manifest, {
            "format": MANIFEST_FORMAT, "manifest": plan.manifest, "principal": plan.principal,
            "system_version": plan.system_version, "planned": plan.created,
            "applied": env.now().isoformat(timespec="seconds")})
        try:
            for record in early:
                journal.write(record)
            for step in steps:
                if step["op"] == "mkdir":
                    os.mkdir(proot / step["path"])
                    journal.write({"op": "mkdir", "path": step["path"]})
                else:
                    os.rename(proot / step["src"], proot / step["dst"])
                    journal.write({"op": "move", "src": step["src"], "dst": step["dst"]})
            for spec in plan.rewrites:
                path = proot / spec["path"]
                old = path.read_bytes()
                if _sha(old) != spec["before"]:
                    raise MigrateError(f"{spec['path']} changed during apply")
                new, _ = _rewrite(old, spec, plan.principal)
                if _sha(new) != spec["after"]:
                    raise MigrateError(f"{spec['path']}: the rewrite does not give what plan computed")
                st = path.stat()
                with open(path, "wb") as fh:
                    fh.write(new)
                journal.write({"op": "rewrite", "path": spec["path"], "before": spec["before"], "after": spec["after"],
                               "mtime_ns": st.st_mtime_ns, "hunks": _reverse_hunks(old, new)})
            for w in plan.writes:
                content = _write_content(proot, w, plan.principal)
                if _sha(content) != w["sha256"]:
                    raise MigrateError(f"{w['path']}: the content does not match the plan")
                with open(proot / w["path"], "xb") as fh:
                    fh.write(content)
                journal.write({"op": "write", "path": w["path"], "sha256": w["sha256"]})
            for r in plan.removes:
                path = proot / r["path"]
                data = path.read_bytes()
                st = path.stat()
                journal.write({"op": "remove", "path": r["path"], "why": r["why"], "sha256": _sha(data),
                               "mode": st.st_mode & 0o7777, "mtime_ns": st.st_mtime_ns,
                               "data": base64.b64encode(data).decode("ascii")})
                path.unlink()
            for rel in plan.rmdirs:
                path = proot / rel
                mode = path.stat().st_mode & 0o7777
                os.rmdir(path)
                journal.write({"op": "rmdir", "path": rel, "mode": mode})
            for path in layout.refresh_items():
                rel = Path(path).relative_to(proot).as_posix()
                journal.write({"op": "write", "path": rel, "sha256": _sha_file(Path(path)), "derived": True})
            journal.write({"op": "done"})
        except BaseException as exc:
            journal.write({"op": "stopped", "error": str(exc)})
            journal.close()
            raise MigrateError(f"apply stopped: {exc}. Undo what it did with: migrate-storage reverse {journal.path}") from exc
        journal.close()
        return journal.path


def _load_manifest(manifest: Path) -> tuple[Path, dict, list[dict]]:
    manifest = Path(manifest).expanduser().resolve()
    lines = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines or lines[0].get("format") != MANIFEST_FORMAT:
        raise MigrateError(f"not a migrate-storage manifest: {manifest}")
    header = lines[0]
    proot = manifest
    for _ in Path(header["manifest"]).parts:
        proot = proot.parent
    ops = [op for op in lines[1:] if op.get("op") in ("mkdir", "move", "rewrite", "write", "remove", "rmdir")]
    return proot, header, ops


def reverse(manifest: Path) -> None:
    """Undo a manifest exactly."""
    manifest = Path(manifest).expanduser().resolve()
    proot, header, ops = _load_manifest(manifest)
    created = {manifest.relative_to(proot).as_posix()}
    for op in ops:
        if op["op"] in ("mkdir", "write"):
            created.add(op["path"])
        elif op["op"] == "move":
            created.add(op["dst"])
    problems: list[str] = []
    for op in ops:
        kind = op["op"]
        if kind == "move":
            if not os.path.lexists(proot / op["dst"]):
                problems.append(f"{op['dst']}: missing")
            if os.path.lexists(proot / op["src"]):
                problems.append(f"{op['src']}: exists again")
        elif kind == "rewrite":
            path = proot / op["path"]
            if not path.is_file() or _sha_file(path) != op["after"]:
                problems.append(f"{op['path']}: changed since apply")
        elif kind == "write" and not op.get("derived"):
            path = proot / op["path"]
            if path.is_file() and _sha_file(path) != op["sha256"]:
                problems.append(f"{op['path']}: changed since apply")
        elif kind == "remove" and os.path.lexists(proot / op["path"]):
            problems.append(f"{op['path']}: exists again")
        elif kind == "mkdir":
            path = proot / op["path"]
            if path.is_dir():
                for name in os.listdir(path):
                    rel = f"{op['path']}/{name}"
                    if rel not in created and name != ".DS_Store":
                        problems.append(f"{rel}: new since apply")
    if problems:
        shown = "\n  ".join(problems[:40]) + (f"\n  … and {len(problems) - 40} more" if len(problems) > 40 else "")
        raise MigrateError(f"refused: the Jah changed since apply; nothing was undone.\n  {shown}")
    for op in reversed(ops):
        kind = op["op"]
        if kind == "mkdir":
            path = proot / op["path"]
            if manifest.parent == path and manifest.exists():
                manifest.unlink()
            junk = path / ".DS_Store"
            if junk.is_file():
                junk.unlink()
            os.rmdir(path)
        elif kind == "move":
            os.rename(proot / op["dst"], proot / op["src"])
        elif kind == "rewrite":
            path = proot / op["path"]
            old = _undo_hunks(path.read_bytes(), op["hunks"])
            if _sha(old) != op["before"]:
                raise MigrateError(f"{op['path']}: cannot restore the old content")
            with open(path, "wb") as fh:
                fh.write(old)
            os.utime(path, ns=(op["mtime_ns"], op["mtime_ns"]))
        elif kind == "write":
            path = proot / op["path"]
            if path.is_file():
                path.unlink()
        elif kind == "remove":
            path = proot / op["path"]
            data = base64.b64decode(op["data"])
            with open(path, "xb") as fh:
                fh.write(data)
            os.chmod(path, op["mode"])
            os.utime(path, ns=(op["mtime_ns"], op["mtime_ns"]))
        elif kind == "rmdir":
            path = proot / op["path"]
            os.mkdir(path)
            os.chmod(path, op["mode"])
    if manifest.exists():
        manifest.unlink()


# ---------------------------------------------------------------- the command


def _print_plan(p: Plan, out: Path | None) -> None:
    c = p.counts
    print(f"migrate-storage plan: users/{p.principal} (v0 -> v1), system_version {p.system_version}")
    print(f"  contexts: {c['contexts']}")
    print(f"  moves: {c['moves']} ({c['stores']} stores) · folders created: {c['folders_created']} · "
          f"sessions renamed: {c['sessions_renamed']}")
    print(f"  rewrites: {c['rewrites']} · new files: {c['writes']} · removed: {c['removes']} "
          f"(kept whole in the manifest) · folders removed: {c['rmdirs']} · retired ids: {c['retired_ids']}")
    print(f"  old session ids mapped to their new ids in moved.yaml: {c.get('session_ids_mapped', 0)}")
    if p.repeated_session_ids:
        print(f"  old session ids not mapped (repeated): {len(p.repeated_session_ids)} ids, held by "
              f"{c.get('sessions_with_repeated_ids', 0)} sessions")
        for old, news in p.repeated_session_ids.items():
            print(f"    {old} -> {', '.join(news)}")
    else:
        print("  old session ids not mapped (repeated): none")
    if p.undeclared:
        print(f"  undeclared item collections (moved too): {len(p.undeclared)}")
        for u in p.undeclared:
            print(f"    {u['path']} ({u['content_type']}, {u['context']}) -> {u['home']}")
    else:
        print("  undeclared item collections: none")
    if p.sensitive_sources:
        print("  source collections from personal and archived projects (mark sensitive ones on their origin "
              "directory, then plan again):")
        for s in p.sensitive_sources:
            mark = f"sensitivity: {s['sensitivity']}" if s["sensitivity"] else "not marked"
            print(f"    {s['path']} ({s['context']}): {s['files']} file(s), {mark}")
    print(f"  type package prose changed by the switch: {c.get('prose_replaced', 0)} replaced (still the old "
          f"starter text), {c.get('prose_kept', 0)} kept (the principal's own; listed for review)")
    for r in p.unrewritten:
        if r["area"] == "type prose":
            print(f"    {r['file']}:{r['line']} {r['key']}")
    areas = ", ".join(f"{k} {v}" for k, v in c["unrewritten_by_area"].items()) or "none"
    print(f"  not rewritten (moved paths named elsewhere; kept prose): {c['unrewritten']} ({areas})")
    outside = sorted({r["file"] for r in p.unrewritten if r["area"] in ("outside users/", "connectors")})
    for f in outside:
        print(f"    {f}")
    if p.warnings:
        print(f"  warnings: {len(p.warnings)}")
        for w in p.warnings:
            print(f"    {w}")
    if out is not None:
        print(f"Plan written: {out}")
    else:
        print("Nothing written (no --out).")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="migrate-storage", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_plan = sub.add_parser("plan", help="list every change; writes nothing in the Jah")
    p_plan.add_argument("root", help="the Jah root (the folder holding jah.yaml)")
    p_plan.add_argument("--out", help="where to write the plan (JSON), outside the principal's folder")
    p_apply = sub.add_parser("apply", help="carry out a plan")
    p_apply.add_argument("plan")
    p_rev = sub.add_parser("reverse", help="undo a manifest")
    p_rev.add_argument("manifest")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            result = plan(Path(args.root))
            out = None
            if args.out:
                out = Path(args.out).expanduser().resolve()
                proot = Path(result.root) / "users" / result.principal
                if out == proot or proot in out.parents:
                    raise MigrateError(f"--out must be outside users/{result.principal}/ (plan writes nothing there)")
                result.save(out)
            _print_plan(result, out)
        elif args.command == "apply":
            loaded = Plan.load(Path(args.plan))
            manifest = apply(loaded)
            c = loaded.counts
            print(f"migrate-storage apply: users/{loaded.principal} is on the new layout "
                  f"({c.get('moves', 0)} moves, {c.get('rewrites', 0)} rewrites, {c.get('writes', 0)} new files).")
            print(f"Manifest: {manifest}")
            print(f"Undo with: python3 system/engines/cli.py migrate-storage reverse {manifest}")
        else:
            reverse(Path(args.manifest))
            print(f"migrate-storage reverse: undone ({args.manifest}).")
    except MigrateError as exc:
        print(f"migrate-storage: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
