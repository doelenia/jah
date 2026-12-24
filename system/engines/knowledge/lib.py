"""Shared knowledge loading and matching for Jah engines.

The knowledge store is found through declarations (`layout.store_named("knowledge")`:
the `knowledge` field of the `items` instance on the new layout, the principal's
`knowledge_base` field on the old one). Paths written in entries (`canonical_path`, `grounded_in`) are read from
the Jah root when they start with `users/` or `system/`, else from the principal
root, and an old path is followed through `moved.yaml` (`resolve_path`). Source
catalogs come from `layout.collections("source")`.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

import layout
from env import extends_chain, principal_root, repo_root

# What `knowledge_base_dir` answers when the principal declares no knowledge store (never exists).
UNDECLARED_STORE = "(no knowledge store declared)"
DEFAULT_CATALOG = "index.yaml"
TOPICS_FILE = "topics.yaml"
DEFAULT_ENTRIES = "entries"
DEFAULT_SOURCE_CATALOG = "index.md"
SOURCE_TYPE = "source"


def knowledge_base_dir(principal: str | None = None) -> Path:
    """The principal's knowledge store (a folder that does not exist when none is declared)."""
    store = layout.store_named("knowledge", principal=principal)
    return store if store is not None else principal_root(principal) / UNDECLARED_STORE


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _store_doc(principal: str | None = None) -> dict[str, Any]:
    return _load_yaml(knowledge_base_dir(principal) / "instance.yaml")


def index_path(principal: str | None = None) -> Path:
    """The store's catalog: its declared `catalog`, else index.yaml."""
    name = _store_doc(principal).get("catalog")
    return knowledge_base_dir(principal) / (str(name) if isinstance(name, str) and name.strip() else DEFAULT_CATALOG)


def entries_dir(principal: str | None = None) -> Path:
    """Where entry files sit: the first folder of the store's declared `instances` pattern, else entries/."""
    pattern = _store_doc(principal).get("instances")
    first = str(pattern).strip("/").split("/", 1)[0] if isinstance(pattern, str) and "/" in pattern else ""
    name = first if first and "<" not in first and first not in (".", "..") else DEFAULT_ENTRIES
    return knowledge_base_dir(principal) / name


def load_topics(principal: str | None = None) -> dict[str, Any]:
    return _load_yaml(knowledge_base_dir(principal) / TOPICS_FILE)


def load_index(principal: str | None = None) -> dict[str, Any]:
    return _load_yaml(index_path(principal))


def _moved_paths(principal: str | None = None) -> dict[str, str]:
    store = layout.store_named("moved", principal=principal)
    data = _load_yaml(store) if store is not None else {}
    paths = data.get("paths")
    if not isinstance(paths, dict):
        return {}
    return {str(k).strip().strip("/"): str(v).strip().strip("/") for k, v in paths.items()
            if isinstance(k, str) and isinstance(v, str) and k.strip().strip("/") and v.strip().strip("/")}


def follow_moved(path: Path, principal: str | None = None) -> Path | None:
    """Where an old path under the principal root lives now, through `moved.yaml` `paths:`.

    Both sides are from the principal root; an entry for a folder covers
    everything under it, and the longest match wins. None when nothing
    matches (or the principal declares no `moved` store).
    """
    root = principal_root(principal)
    moved = _moved_paths(principal)
    if not moved:
        return None
    current = Path(os.path.abspath(path))
    changed = False
    for _ in range(8):
        try:
            rel = current.relative_to(root).as_posix()
        except ValueError:
            break
        hits = [k for k in moved if rel == k or rel.startswith(k + "/")]
        if not hits:
            break
        key = max(hits, key=len)
        new_rel = moved[key] + rel[len(key):]
        if new_rel == rel:
            break
        current = root / new_rel
        changed = True
        if current.exists():
            break
    return current if changed else None


def resolve_path(ref: str | Path, principal: str | None = None) -> Path:
    """A path written in a principal file, resolved.

    Absolute as it is; relative from the Jah root when it starts with
    `users/` or `system/`, else from the principal root. When that does not
    exist, it is followed through `moved.yaml`; the answer may still not exist.
    """
    text = str(ref).strip()
    p = Path(text).expanduser()
    if p.is_absolute():
        candidate = p
    elif text.split("/", 1)[0] in ("users", "system"):
        candidate = repo_root() / p
    else:
        candidate = principal_root(principal) / p
    candidate = Path(os.path.abspath(candidate))
    if candidate.exists():
        return candidate
    moved = follow_moved(candidate, principal)
    return moved if moved is not None else candidate


def is_path_ref(value: object) -> bool:
    """A `grounded_in` string that names a file (not a URL and not an id)."""
    return isinstance(value, str) and "/" in value and "://" not in value


def topic_ids_from_tree(topics_data: dict[str, Any]) -> set[str]:
    result: set[str] = set()
    topics = topics_data.get("topics") or {}
    for domain, domain_meta in topics.items():
        if not isinstance(domain_meta, dict):
            continue
        children = domain_meta.get("children") or {}
        for field in children:
            result.add(f"{domain}.{field}")
    aliases = topics_data.get("aliases") or {}
    for alias, canonical in aliases.items():
        if isinstance(canonical, str):
            result.add(canonical)
            result.add(alias)
    return result


def resolve_topic_id(topic: str, topics_data: dict[str, Any] | None = None) -> str:
    data = topics_data or load_topics()
    aliases = data.get("aliases") or {}
    if topic in aliases:
        return str(aliases[topic])
    return topic


def entry_path_from_index(index_data: dict[str, Any], entry_id: str) -> Path | None:
    entries = index_data.get("entries") or {}
    row = entries.get(entry_id)
    if not isinstance(row, dict):
        return None
    rel = row.get("path")
    if not rel:
        return None
    return knowledge_base_dir() / str(rel)


def load_entry_by_id(entry_id: str, principal: str | None = None) -> dict[str, Any] | None:
    index_data = load_index(principal)
    path = entry_path_from_index(index_data, entry_id)
    if path is None:
        return None
    if not path.is_file():
        return None
    data = _load_yaml(path)
    data["_path"] = path
    return data


def iter_entries(principal: str | None = None) -> list[dict[str, Any]]:
    index_data = load_index(principal)
    entries_map = index_data.get("entries") or {}
    result: list[dict[str, Any]] = []
    for entry_id, row in entries_map.items():
        if not isinstance(row, dict):
            continue
        rel = row.get("path")
        if not rel:
            continue
        path = knowledge_base_dir(principal) / str(rel)
        if not path.is_file():
            result.append({"id": entry_id, "_path": path, "_missing": True})
            continue
        data = _load_yaml(path)
        data.setdefault("id", entry_id)
        data["_path"] = path
        result.append(data)
    return result


def goal_tokens(goal: str, input_text: str) -> set[str]:
    text = f"{goal} {input_text}".lower()
    return set(re.findall(r"[a-z0-9]{4,}", text))


def entry_matches_goal(
    entry: dict[str, Any],
    goal: str,
    input_text: str,
    project_name: str | None = None,
) -> bool:
    haystack = f"{goal} {input_text}".lower()
    needles = [
        str(entry.get("id") or "").lower(),
        str(entry.get("summary") or "").lower(),
        str(entry.get("topic") or "").lower().replace("_", " ").replace(".", " "),
    ]
    applies = entry.get("applies_to") or []
    if isinstance(applies, list):
        needles.extend(str(a).lower() for a in applies)
    if project_name:
        needles.append(project_name.lower())
    if any(n and n in haystack for n in needles if len(n) >= 4):
        return True
    tokens = goal_tokens(goal, input_text)
    blob = " ".join(needles)
    return any(t in blob for t in tokens if len(t) >= 5)


def match_entries(
    goal: str,
    input_text: str,
    project_name: str | None = None,
    principal: str | None = None,
    *,
    authoritative_only: bool = False,
    limit: int = 10,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for entry in iter_entries(principal):
        if entry.get("_missing"):
            continue
        audit = str(entry.get("audit") or "unaudited")
        if authoritative_only and audit not in ("reviewed", "endorsed"):
            continue
        applies = entry.get("applies_to") or []
        project_hit = project_name and any(
            project_name.lower() in str(a).lower() for a in applies
        )
        if entry_matches_goal(entry, goal, input_text, project_name) or project_hit:
            matched.append(entry)
    matched.sort(
        key=lambda e: (
            0 if str(e.get("audit")) in ("reviewed", "endorsed") else 1,
            0 if str(e.get("maturity")) == "stable" else 1,
            str(e.get("id") or ""),
        )
    )
    return matched[:limit]


def find_by_topic(topic: str, principal: str | None = None) -> list[dict[str, Any]]:
    canonical = resolve_topic_id(topic, load_topics(principal))
    prefix = f"{canonical}."
    return [
        e
        for e in iter_entries(principal)
        if not e.get("_missing")
        and (
            str(e.get("topic") or "") == canonical
            or str(e.get("topic") or "").startswith(prefix)
        )
    ]


def find_by_applies_to(ref: str, principal: str | None = None) -> list[dict[str, Any]]:
    ref_lower = ref.lower()
    result = []
    for entry in iter_entries(principal):
        if entry.get("_missing"):
            continue
        applies = entry.get("applies_to") or []
        if not isinstance(applies, list):
            continue
        if any(ref_lower in str(a).lower() for a in applies):
            result.append(entry)
    return result


def find_by_source_id(source_id: str, principal: str | None = None) -> list[dict[str, Any]]:
    sid = source_id.lower()
    result = []
    for entry in iter_entries(principal):
        if entry.get("_missing"):
            continue
        grounded = entry.get("grounded_in") or []
        if not isinstance(grounded, list):
            continue
        for g in grounded:
            if isinstance(g, dict) and str(g.get("source_id") or "").lower() == sid:
                result.append(entry)
                break
    return result


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _collection_doc(folder: Path) -> dict[str, Any]:
    return _load_yaml(folder / "instance.yaml")


def _is_source_collection(data: dict[str, Any]) -> bool:
    content_type = str(data.get("content_type") or "").strip().removeprefix("type.")
    return bool(content_type) and SOURCE_TYPE in extends_chain(content_type)


def source_catalogs(scope: str, principal: str | None = None) -> list[tuple[Path, str | None]]:
    """The source catalogs of a context: (catalog file, section) pairs, in declaration order.

    `scope` is a context id, `personal`, a context path or a project name.
    Catalogs come from `layout.collections("source")`, keeping collections
    whose declared content type is `source` (or a subtype) and whose catalog
    file exists. A collection belongs to the context by place (its owners);
    the source home (new layout) holds one section per origin context, headed
    `## <context id>`, so for it the section is the context's id.
    """
    found = layout.resolve_context(str(scope or "").strip())
    if found is None:
        return []
    context_id = found[0]
    home = layout.store_for(SOURCE_TYPE)
    out: list[tuple[Path, str | None]] = []
    for folder in layout.collections(SOURCE_TYPE):
        data = _collection_doc(folder)
        if not _is_source_collection(data):
            continue
        name = data.get("catalog")
        catalog = folder / (str(name) if isinstance(name, str) and name.strip() else DEFAULT_SOURCE_CATALOG)
        if not catalog.is_file():
            continue
        if home is not None and folder == home:
            out.append((catalog, context_id))
        elif context_id in layout.membership({}, folder):
            out.append((catalog, None))
    return out


def source_catalog_path(scope: str, principal: str | None = None) -> Path | None:
    """The first source catalog of a context (see `source_catalogs`), or None."""
    catalogs = source_catalogs(scope, principal)
    return catalogs[0][0] if catalogs else None


def catalog_section(text: str, context_id: str, context_ids: set[str]) -> str:
    """The part of a merged catalog under `## <context_id>`, up to the next context's heading ("" when absent)."""
    lines: list[str] = []
    inside = False
    for line in text.splitlines():
        heading = line[3:].strip() if line.startswith("## ") else None
        if heading is not None and heading in context_ids:
            inside = heading == context_id
            continue
        if inside:
            lines.append(line)
    return "\n".join(lines)


def _mentions(text: str, source_id: str) -> bool:
    return f"id: {source_id}" in text or f"id:{source_id}" in text or f"**id:** {source_id}" in text


def source_id_in_catalog(catalog_path: Path, source_id: str, section: str | None = None) -> bool:
    """Is the source id listed in the catalog (in one context's section of a merged catalog)?"""
    if not catalog_path.is_file():
        return False
    text = catalog_path.read_text(encoding="utf-8")
    if section is not None:
        text = catalog_section(text, section, {cid for cid, _ in layout.contexts()} | {section})
    return _mentions(text, source_id)
