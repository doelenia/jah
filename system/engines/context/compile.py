#!/usr/bin/env python3
"""Compile session context from Jah dependencies (goal-aware).

Every file comes through declarations (`layout.py`), on either layout: the
session's context from `layout.session_context`; workflows and preferences
from `layout.collections` filtered by `layout.in_scope` (personal ones
everywhere, a project's in its own sessions, never a parent's; a personal
workflow whose `scope` is `type` only when the session names it or targets
its type), plus the workflows of type packages; tasks and related sessions by membership
(`layout.linked_items`); profile, knowledge, connectors and the context's own
fields through the declared fields and stores. The session's context's
`items.yaml` is rebuilt first (`layout.refresh_items`). Grown Project Fields
lists what each designed part holds and shows its goal-matched files only within
line limits (`GROWN_*`); code repositories and pruned folders are counted, never
read.

Recent Activity shows the acts of the last `RECENT_DAYS` days (by `env.now()`)
on the context itself, its declared parts and what is linked to it, each act's
target mapped through the `moved` store first (`moved_id`, `moved_path`), since
acts keep the ids and paths they were written with. Related Pages shows the
pages linked to the context, whole or only the blocks their `in` lists, within
`RELATED_*` line limits. Resolved Skills and Available Skills come from the
skills engine (`skills.resolve.skill_sections`), imported lazily: when it is not
installed, both say so. `--stdout` prints the context and writes nothing (no
`items.yaml`, no `compiled_context.md`). Protocol: system/agent/context_compilation.md.
"""

from __future__ import annotations

import argparse
import importlib
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import yaml

import env
import layout
from env import (
    active_principal,
    agent_dir,
    all_registry_type_names,
    extends_chain,
    is_project_instance,
    principal_root,
    repo_root,
    type_readme_paths,
    type_yaml_paths,
)
from knowledge.lib import knowledge_base_dir, match_entries
from rules.lib import (
    agency_decision_block,
    format_rule_bundle,
    format_rule_index_table,
    load_rules,
    resolve_bundle,
)

WORKFLOW_DOCS = ("requirements.md", "workflow.md", "evaluation.md", "examples.md", "common_failures.md")
TASK_DOCS = ("description.md",)
CORE_TYPE_NAMES = {
    "base",
    "session",
    "session_artifact",
    "project",
    "directory",
    "task",
    "workflow",
    "context",
    "document",
    "rule",
    "preference",
    "source",
}
SKIP_FIELD_DIRS = {"sessions", "workflows", "tasks", "context"}
CONTENT_EXTENSIONS = {".md", ".yaml", ".yml"}
# Grown Project Fields lists what each designed part holds and shows only a bounded part of it:
# at most GROWN_FILE_LINES lines of any one file, at most GROWN_TOTAL_LINES lines of shown files in
# the whole section (shared by the parts, headings and fences included), and at most GROWN_LIST_ROWS
# rows in each part's listing and in each part's list of files not shown. Beyond them: paths and counts.
# A shown line longer than GROWN_LINE_CHARS (a minified file, say) is cut there.
GROWN_FILE_LINES = 150
GROWN_TOTAL_LINES = 1500
GROWN_LIST_ROWS = 30
GROWN_LINE_CHARS = 2000
GROWN_MIN_SHOWN = 10  # a file gets fewer lines than this left: listed, not shown
GROWN_BLOCK_OVERHEAD = 8  # most lines a shown file adds around its own (heading, fences, the cut note)
# The types switch-plan §1.2 gives a home (type names, not folders). On v1 a home decides
# (`layout.store_for`); v0 has no homes, so a context's collection of one of these types is an
# item collection there, shown in its own sections rather than as a grown field.
ITEM_TYPE_NAMES = (
    "session", "task", "page", "source", "issue", "knowledge", "act",
    "interface", "workflow", "rule", "preference",
)
# Collections listed under Directory Boundaries, in this order (each group: homes and
# personal first, then the session's own context and its designed parts).
BOUNDARY_TYPES = ("source", "rule", "preference", "document", "workflow", "session", "task")
SESSION_NUMBER = re.compile(r"(\d{4}-\d{2}-\d{2})-(\d+)$")
# Recent Activity: the acts of today and the RECENT_DAYS - 1 days before it (by `env.now()`), at most
# RECENT_MAX_ACTS of them, newest kept; the earlier ones are counted and pointed to.
RECENT_DAYS = 3
RECENT_MAX_ACTS = 60
# Declared parts are followed this deep below the context when collecting the ids acts may name.
PART_DEPTH = 6
# Related Pages shows at most RELATED_PAGE_LINES lines of one page and RELATED_TOTAL_LINES in the
# section; the pages that do not fit are listed by path with their line counts.
RELATED_PAGE_LINES = 150
RELATED_TOTAL_LINES = 600
# Matched Knowledge shows at most SUMMARY_CHARS characters of an entry's summary, cut at a sentence or
# word end. One longer by SUMMARY_SLACK or less is shown whole: the note on a cut takes as much room.
SUMMARY_CHARS = 1200
SUMMARY_SLACK = 120
SENTENCE_END = re.compile(r"[.!?][\"'”’)\]*_]*(?=\s)|[。！？][”’」』）]*|\n")
# The two sections the skills engine fills, in this order, after Available Workflows.
SKILL_SECTIONS = ("Resolved Skills", "Available Skills")
SKILLS_MISSING = "*Skills engine not installed.*\n"


def rel(path: Path) -> str:
    """A path from the Jah root (as written in compiled context)."""
    root = repo_root()
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        try:
            return path.resolve().relative_to(root).as_posix()
        except ValueError:
            return Path(os.path.relpath(path, root)).as_posix()


def rel_principal(path: Path) -> str:
    """A path from the principal root (as in `items.yaml`)."""
    proot = principal_root()
    try:
        return path.relative_to(proot).as_posix()
    except ValueError:
        return rel(path)


def _norm(path: Path) -> str:
    return os.path.normpath(os.fspath(path))


def read_text(path: Path) -> str:
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return f"*(missing: {rel(path)})*"


def load_yaml_file(path: Path) -> dict:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def load_yaml_block(path: Path) -> str:
    content = read_text(path)
    return f"### `{rel(path)}`\n\n```yaml\n{content.strip()}\n```\n"


def load_md_block(path: Path, heading: str | None = None) -> str:
    content = read_text(path)
    title = heading or rel(path)
    return f"### {title}\n\n{content.strip()}\n\n"


def goal_tokens(goal: str, input_text: str) -> set[str]:
    text = f"{goal} {input_text}".lower()
    tokens = set(re.findall(r"[a-z0-9]{4,}", text))
    return tokens


def text_matches_goal(goal: str, input_text: str, meta: dict, path: Path | None = None) -> bool:
    haystack = f"{goal} {input_text}".lower()
    needles = [
        str(meta.get("id") or "").lower(),
        str(meta.get("name") or "").lower(),
        str(meta.get("goal") or "").lower(),
        str(meta.get("description") or "").lower(),
    ]
    if path is not None:
        needles.append(path.name.lower().replace("-", " ").replace("_", " "))
    if any(n and n in haystack for n in needles):
        return True
    tokens = goal_tokens(goal, input_text)
    blob = " ".join(needles)
    return any(t in blob for t in tokens if len(t) >= 5)


def discover_leaf_instances(container_dir: Path) -> list[dict]:
    items: list[dict] = []
    if not container_dir.is_dir():
        return items
    for child in sorted(container_dir.iterdir()):
        if not child.is_dir():
            continue
        instance_path = child / "instance.yaml"
        if not instance_path.is_file():
            continue
        meta = load_yaml_file(instance_path)
        meta["_path"] = child
        meta["_container"] = container_dir
        items.append(meta)
    return items


discover_workflows = discover_leaf_instances


def public(meta: dict) -> dict:
    """An instance's fields without the `_path` / `_container` keys added here."""
    return {k: v for k, v in meta.items() if not str(k).startswith("_")}


def _ids(value: object) -> list[str]:
    if isinstance(value, dict):
        value = list(value.keys())
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v is not None]
    return [str(value)] if value else []


_chains: dict[str, list[str]] = {}


def type_chain(type_name: object) -> list[str]:
    """The type and its ancestors, as registry keys."""
    key = normalize_type_name(str(type_name or "")) or ""
    if key not in _chains:
        _chains[key] = extends_chain(key) if key else []
    return _chains[key]


def is_of_type(meta: dict, type_key: str) -> bool:
    """True when an instance is of the type or a subtype (an untyped one takes its collection's type)."""
    if not meta.get("type"):
        return True
    return type_key in type_chain(meta["type"])


# ---------------------------------------------------------------- the session and its context


def personal_context() -> tuple[str, Path] | None:
    """Personal's id and folder: the principal's declared `personal` field."""
    folder = layout.field_path(principal_root(), "personal")
    if folder is None or not folder.is_dir():
        return None
    return str(load_yaml_file(folder / "instance.yaml").get("id") or "personal.main"), folder


def session_context_of(session_path: Path) -> tuple[Path, layout.SessionContext]:
    """The session folder (resolved) and its context (`layout.session_context`)."""
    session_path = session_path.resolve()
    if not session_path.is_dir():
        raise FileNotFoundError(f"Session not found: {session_path}")
    ctx = layout.session_context(session_path)
    if ctx.context_path is None or not (ctx.context_path / "instance.yaml").is_file():
        raise FileNotFoundError(f"Context {ctx.context_id!r} of session {rel(session_path)} not found")
    return session_path, ctx


def parse_session(session_path: Path) -> tuple[Path, Path, str, dict]:
    """(session folder, its context's folder, goal, session instance), through `layout.session_context`."""
    session_path, ctx = session_context_of(session_path)
    session = dict(ctx.doc)
    return session_path, ctx.context_path, str(session.get("goal") or ""), session


def session_ref(session_path: Path, session: dict | None = None) -> str:
    """The session's id (`session.<folder>` when its instance names none)."""
    if session and session.get("id"):
        return str(session["id"])
    return f"session.{session_path.name}"


def session_arg(raw: str) -> Path:
    """The session folder named on the command line: from the Jah root, the principal root, or absolute."""
    p = Path(raw).expanduser()
    if p.is_absolute():
        return p
    for base in (repo_root(), principal_root()):
        if (base / p).is_dir():
            return base / p
    return repo_root() / p


# ---------------------------------------------------------------- items by membership


Links = dict[str, list[dict]]  # `layout.linked_items(context_id)`: item type → [{id, path, title}]


def linked_entries(context_id: str, type_key: str, linked: Links | None = None) -> list[dict]:
    """The entries linked to the context whose item type is the type or a subtype.

    `linked` is `layout.linked_items(context_id)` read once by the caller
    (each call of it reads the declarations again); None reads it here.
    """
    if linked is None:
        linked = layout.linked_items(context_id, type_key)
    return [entry for key, entries in linked.items() if type_key in type_chain(key) for entry in entries]


def linked_instances(context_id: str, type_key: str, linked: Links | None = None) -> list[dict]:
    """Folder instances of a type linked to the context (`layout.linked_items`), with `_path`."""
    proot = principal_root()
    out: list[dict] = []
    for entry in linked_entries(context_id, type_key, linked):
        folder = proot / entry["path"]
        instance = folder / "instance.yaml"
        if folder.is_dir() and instance.is_file():
            meta = load_yaml_file(instance)
            meta["_path"] = folder
            meta["_container"] = folder.parent
            out.append(meta)
    return out


def context_tasks(context_id: str, linked: Links | None = None) -> list[dict]:
    """The tasks linked to the context, by folder name."""
    return sorted(linked_instances(context_id, "task", linked), key=lambda t: (t["_path"].name, str(t["_path"])))


def session_order(meta: dict) -> tuple:
    """Newest first: the `<YYYY-MM-DD>-<NNN>` that ends a session's folder name, then the name."""
    name = meta["_path"].name
    match = SESSION_NUMBER.search(name)
    if match:
        return (match.group(1), int(match.group(2)), name)
    return ("", 0, name)


def scoped_instances(
    type_key: str,
    context_id: str,
    personal_id: str,
    links: dict[str, Links] | None = None,
) -> list[dict]:
    """Instances of a setup item type (workflow, preference) that apply in the context.

    Reads every collection of the type (`layout.collections`) and keeps what
    `layout.in_scope` accepts (switch-plan §1.1). The context's own items come
    first, then the others (personal), each in collection order.

    `in_scope` reads the declarations again on every call, so it is asked
    only about candidates, a superset of what it can accept: items linked to
    the context or to personal (`layout.linked_items`, one read each), items
    whose `applies_to` names the context, items with no id, and, on v1, items
    outside the type's home (designed parts, which `linked_items` does not read).
    `links` maps a context id to its `layout.linked_items` when the caller has read it.
    """
    proot = principal_root()
    links = links or {}
    own: set[str] = set()
    linked: set[str] = set()
    for cid in dict.fromkeys((context_id, personal_id)):
        paths = {_norm(proot / e["path"]) for e in linked_entries(cid, type_key, links.get(cid))}
        linked |= paths
        if cid == context_id:
            own |= paths
    home = layout.store_for(type_key)
    v1 = layout.version() == "v1"
    mine: list[dict] = []
    others: list[dict] = []
    seen: set[str] = set()
    for collection in layout.collections(type_key):
        outside_links = v1 and (home is None or _norm(collection) != _norm(home))
        for meta in discover_leaf_instances(collection):
            key = _norm(meta["_path"])
            if key in seen or not is_of_type(meta, type_key):
                continue
            seen.add(key)
            data = public(meta)
            candidate = (
                key in linked
                or outside_links
                or not data.get("id")
                or context_id in _ids(data.get("applies_to"))
            )
            if not candidate or not layout.in_scope(data, context_id, meta["_path"]):
                continue
            (mine if key in own else others).append(meta)
    return mine + others


# ---------------------------------------------------------------- workflows


def workflow_status(wf: dict) -> str:
    return str(wf.get("status") or "active")


def is_active(wf: dict) -> bool:
    return workflow_status(wf) == "active"


def workflow_summary(wf: dict) -> str:
    return str(wf.get("description") or wf.get("name") or wf.get("id") or wf["_path"].name)


def type_package_workflow_fields() -> list[str]:
    """Where a type package keeps its workflows: the storage of the `type_package` schema's workflow fields."""
    found: list[str] = []
    for path in type_yaml_paths("type_package"):
        fields = load_yaml_file(path).get("fields")
        for spec in (fields or {}).values() if isinstance(fields, dict) else []:
            if not isinstance(spec, dict) or not spec.get("storage"):
                continue
            if normalize_type_name(str(spec.get("content_type") or "")) == "workflow":
                storage = str(spec["storage"]).strip().strip("/")
                if storage and storage not in found:
                    found.append(storage)
    return found


def type_scoped_workflows(principal: Path | None = None) -> list[dict]:
    """The workflows inside the principal's type packages (`layout.types_root()`), deduplicated by id."""
    types_dir = layout.types_root()
    if not types_dir.is_dir():
        return []
    storages = type_package_workflow_fields()
    result = []
    seen: set[str] = set()
    for type_dir in sorted(types_dir.iterdir()):
        if not type_dir.is_dir():
            continue
        for storage in storages:
            for wf in discover_leaf_instances(type_dir / storage):
                wf_id = wf.get("id", "")
                if wf_id and wf_id in seen:
                    continue
                if wf_id:
                    seen.add(wf_id)
                result.append(wf)
    return result


def goal_matches(goal: str, input_text: str, wf: dict) -> bool:
    return text_matches_goal(goal, input_text, wf, wf["_path"])


def resolve_workflow_path(context_path: Path, rel_path: str, collections: list[Path] | None = None) -> dict | None:
    """The workflow folder a session's `workflow` field names.

    Read as a path from the Jah root, the principal root or the context, or
    inside a workflow collection (a leading collection folder name is accepted:
    `workflows/expand-page`).
    """
    text = rel_path.strip().strip('"').strip("'").strip()
    if not text:
        return None
    given = Path(text).expanduser()
    candidates: list[Path] = []
    if given.is_absolute():
        candidates.append(given)
    else:
        candidates += [repo_root() / given, principal_root() / given, context_path / given]
        for collection in collections or []:
            candidates.append(collection / given)
            prefix = collection.name + "/"
            if text.startswith(prefix):
                candidates.append(collection / text[len(prefix):])
    for candidate in candidates:
        instance = candidate / "instance.yaml"
        if instance.is_file():
            meta = load_yaml_file(instance)
            meta["_path"] = candidate
            meta["_container"] = candidate.parent
            return meta
    return None


def is_personal_type_workflow(wf: dict, personal_id: str) -> bool:
    """A personal workflow (no membership, or personal's only) whose `scope` is `type`.

    Membership does not offer it: a session gets it only by naming it
    (`workflow_id`) or when its `target_type` is the workflow's `operates_on`,
    never through the goal matcher (as before the switch, when personal
    workflows needed `scope: personal`). A project's workflows go to its own
    sessions whatever their `scope`.
    """
    if str(wf.get("scope") or "") != "type":
        return False
    membership = layout.membership(public(wf), wf.get("_path"))
    return all(cid == personal_id for cid in membership)


def resolve_workflows(
    principal: Path,
    session_path: Path,
    context_path: Path,
    goal: str,
    session: dict,
    input_text: str,
    context_id: str | None = None,
    personal_id: str | None = None,
    links: dict[str, Links] | None = None,
) -> tuple[list[dict], list[dict]]:
    if context_id is None:
        context_id = layout.session_context(session_path).context_id
    if personal_id is None:
        found = personal_context()
        personal_id = found[0] if found else "personal.main"
    workflow_id = session.get("workflow_id")
    workflow = session.get("workflow")
    target_type = session.get("target_type")

    scoped = scoped_instances("workflow", context_id, personal_id, links)
    held = [wf for wf in scoped if is_personal_type_workflow(wf, personal_id)]
    called = [
        wf for wf in held
        if (workflow_id and wf.get("id") == workflow_id)
        or (target_type and wf.get("operates_on") == target_type)
    ]
    offered = [wf for wf in scoped if not any(wf is h for h in held)]
    type_wfs = type_scoped_workflows(principal)
    all_wfs = offered + called + type_wfs
    active_wfs = [wf for wf in all_wfs if is_active(wf)]

    invoked: list[dict] = []

    if workflow_id:
        invoked = [wf for wf in all_wfs if wf.get("id") == workflow_id]
    elif workflow and str(workflow).strip().lower() != "auto":
        collections = sorted({wf["_container"] for wf in all_wfs}, key=str)
        found = resolve_workflow_path(context_path, str(workflow), collections)
        invoked = [found] if found else []
    elif target_type:
        invoked = [wf for wf in active_wfs if wf.get("operates_on") == target_type]
    else:
        matched = [wf for wf in active_wfs if goal_matches(goal, input_text, wf)]
        if len(matched) == 1:
            invoked = matched
        elif not workflow_id and not workflow:
            project_scoped = [
                wf for wf in active_wfs
                if wf.get("scope") == "project" or wf.get("scope") is None
            ]
            if len(project_scoped) == 1:
                invoked = project_scoped

    invoked_ids = {wf.get("id") for wf in invoked if wf.get("id")}
    available = [wf for wf in active_wfs if wf.get("id") not in invoked_ids]
    return invoked, available


# ---------------------------------------------------------------- tasks and sessions


def resolve_linked_task(
    context_id: str,
    session_path: Path,
    session: dict,
    tasks: list[dict] | None = None,
) -> dict | None:
    task_id = session.get("task_id")
    all_tasks = context_tasks(context_id) if tasks is None else tasks
    if task_id:
        matched = [t for t in all_tasks if t.get("id") == task_id]
        if matched:
            return matched[0]
    current_ref = session_ref(session_path, session)
    for task in all_tasks:
        if str(task.get("session") or "") == current_ref:
            return task
    return None


def resolve_related_tasks(
    context_id: str,
    goal: str,
    input_text: str,
    linked: dict | None,
    limit: int = 5,
    tasks: list[dict] | None = None,
) -> list[dict]:
    linked_id = linked.get("id") if linked else None
    all_tasks = context_tasks(context_id) if tasks is None else tasks
    matched = [
        t for t in all_tasks
        if t.get("id") != linked_id and text_matches_goal(goal, input_text, t, t["_path"])
    ]
    return matched[:limit]


def resolve_related_sessions(
    context_id: str,
    session_path: Path,
    goal: str,
    input_text: str,
    linked_task: dict | None,
    limit: int = 5,
    session: dict | None = None,
    linked: Links | None = None,
) -> list[dict]:
    """Sessions linked to the context, newest first, matched to the goal (the current one and the linked task's aside)."""
    skip_ids = {session_ref(session_path, session)}
    if linked_task and str(linked_task.get("session") or "").startswith("session."):
        skip_ids.add(str(linked_task["session"]))
    current = _norm(session_path)
    related: list[dict] = []
    for meta in sorted(linked_instances(context_id, "session", linked), key=session_order, reverse=True):
        if _norm(meta["_path"]) == current or session_ref(meta["_path"], meta) in skip_ids:
            continue
        if text_matches_goal(goal, input_text, meta, meta["_path"]):
            related.append(meta)
            if len(related) >= limit:
                break
    return related


def compile_task_body(task: dict) -> str:
    parts = [
        f"**id:** {task.get('id', '*(unknown)*')} | **status:** {task.get('status', '*(unset)*')}",
        "",
        load_yaml_block(task["_path"] / "instance.yaml"),
    ]
    for filename in TASK_DOCS:
        fpath = task["_path"] / filename
        if fpath.is_file():
            parts.append(load_md_block(fpath, f"{task.get('id', task['_path'].name)} — {filename}"))
    return "\n".join(parts)


def compile_task_section(title: str, tasks: list[dict], empty_msg: str) -> str:
    if not tasks:
        return empty_msg + "\n"
    parts = []
    for task in tasks:
        parts.append(f"### {task.get('id') or task['_path'].name}\n")
        parts.append(compile_task_body(task))
    return "\n".join(parts)


def compile_related_sessions(sessions: list[dict]) -> str:
    if not sessions:
        return "*No related sessions matched the goal.*\n"
    lines = ["| session | goal | status |", "|---------|------|--------|"]
    for s in sessions:
        lines.append(
            f"| {s['_path'].name} | {str(s.get('goal', '')).replace('|', '/')} | {s.get('status', '—')} |"
        )
    parts = ["\n".join(lines) + "\n"]
    for s in sessions[:3]:
        trace = s["_path"] / "trace.md"
        output = s["_path"] / "output.md"
        if trace.is_file():
            parts.append(load_md_block(trace, f"Prior session {s['_path'].name} — trace.md (excerpt)"))
        elif output.is_file():
            parts.append(load_md_block(output, f"Prior session {s['_path'].name} — output.md (excerpt)"))
    return "\n".join(parts)


# ---------------------------------------------------------------- the context's fields and types


def iter_project_fields(project_instance: dict) -> list[tuple[str, dict]]:
    fields = project_instance.get("fields") or {}
    items: list[tuple[str, dict]] = []
    if isinstance(fields, dict):
        for name, spec in fields.items():
            if isinstance(spec, dict):
                items.append((name, spec))
            elif isinstance(spec, list):
                for entry in spec:
                    if isinstance(entry, dict):
                        items.append((name, entry))
    return items


def normalize_type_name(ref: str) -> str | None:
    ref = str(ref).strip()
    if ref.startswith("type."):
        return ref.split(".", 1)[1]
    return ref or None


def collect_scoped_type_names(
    project_instance: dict,
    session: dict,
    invoked: list[dict],
    linked_task: dict | None,
    linked_types: list[str] | tuple[str, ...] = (),
) -> set[str]:
    """Core types, the types the context declares, the types of items linked to it, and the session's."""
    names = set(CORE_TYPE_NAMES)
    for _, spec in iter_project_fields(project_instance):
        for key in ("type", "content_type"):
            if key in spec:
                normalized = normalize_type_name(str(spec[key]))
                if normalized:
                    names.add(normalized)
    for type_key in linked_types:
        normalized = normalize_type_name(str(type_key))
        if normalized:
            names.add(normalized)
    names.add(normalize_type_name(str(session.get("type") or "session")) or "session")
    for wf in invoked:
        if wf.get("operates_on"):
            normalized = normalize_type_name(str(wf["operates_on"]))
            if normalized:
                names.add(normalized)
    if linked_task:
        names.add("task")
        names.add("document")
    return names


def compile_scoped_types(type_names: set[str]) -> str:
    registry_names = set(all_registry_type_names())
    parts = []
    for name in sorted(type_names):
        if name not in registry_names:
            continue
        for yaml_path in type_yaml_paths(name):
            parts.append(load_yaml_block(yaml_path))
        for readme_path in type_readme_paths(name):
            parts.append(load_md_block(readme_path, f"{rel(readme_path)} — Agent protocol"))
    if not parts:
        return "*No scoped types resolved.*\n"
    return "\n".join(parts)


def compile_personal_preferences(preferences: list[dict]) -> str:
    """The preferences that apply in the session's context: each collection's instance.yaml, then each preference."""
    if not preferences:
        return "*No preferences found.*\n"
    parts = []
    shown: set[str] = set()
    for pref in preferences:
        container = pref["_container"]
        if _norm(container) not in shown:
            shown.add(_norm(container))
            instance = container / "instance.yaml"
            if instance.is_file():
                parts.append(load_yaml_block(instance))
        pref_dir = pref["_path"]
        parts.append(load_yaml_block(pref_dir / "instance.yaml"))
        for md_file in sorted(pref_dir.glob("*.md")):
            parts.append(load_md_block(md_file, f"Preference: {pref_dir.name}/{md_file.name}"))
    return "\n".join(parts)


def is_item_collection(spec: dict) -> bool:
    """A field that holds items of an item type (they have their own sections), not a designed part."""
    content_type = normalize_type_name(str(spec.get("content_type") or ""))
    if not content_type:
        return False
    if layout.store_for(content_type) is not None:
        return True
    if layout.version() == "v1":
        return False
    return any(key in ITEM_TYPE_NAMES for key in type_chain(content_type))


def count_lines(path: Path) -> int:
    """Lines in a file, read in chunks (0 when it cannot be read)."""
    count, last = 0, b"\n"
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(1 << 20):
                count += chunk.count(b"\n")
                last = chunk[-1:]
    except OSError:
        return 0
    return count + (0 if last == b"\n" else 1)


def _count(n: int, singular: str, plural: str | None = None) -> str:
    return f"{n} {singular if n == 1 else (plural or singular + 's')}"


class _Entry:
    """One top-level entry of a designed part and what it holds."""

    def __init__(self, name: str, is_dir: bool) -> None:
        self.name, self.is_dir = name, is_dir
        self.content = self.lines = self.other = self.repos = self.nested = 0

    def label(self) -> str:
        return f"`{self.name}/`" if self.is_dir else f"`{self.name}`"

    def not_read(self) -> str:
        notes = []
        if self.repos:
            notes.append(_count(self.repos, "code repository", "code repositories"))
        if self.nested:
            notes.append(_count(self.nested, "nested context"))
        return ", ".join(notes) or "—"


def walk_part(part: Path, nested: set[str]) -> tuple[list[_Entry], list[tuple[Path, int]]]:
    """What a designed part holds, by top-level entry, and its content files with their line counts.

    Never entered: hidden folders and `layout.PRUNED_NAMES` (as when walking declarations), code
    repositories (a folder holding `.git`, counted), and nested contexts (contexts of their own, counted).
    """
    entries: dict[str, _Entry] = {}
    files_found: list[tuple[Path, int]] = []
    for root, dirs, files in os.walk(part):
        here = Path(root)
        top = here.relative_to(part).parts[:1]
        kept = []
        for name in sorted(dirs):
            if name.startswith(".") or name in layout.PRUNED_NAMES:
                continue
            path = here / name
            entry = entries.setdefault(top[0] if top else name, _Entry(top[0] if top else name, True))
            if _norm(path) in nested:
                entry.nested += 1
            elif (path / ".git").exists():
                entry.repos += 1
            else:
                kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            if name.startswith("."):
                continue
            path = here / name
            entry = entries.setdefault(top[0] if top else name, _Entry(top[0] if top else name, bool(top)))
            if path.suffix in CONTENT_EXTENSIONS:
                lines = count_lines(path)
                entry.content += 1
                entry.lines += lines
                files_found.append((path, lines))
            else:
                entry.other += 1
    ordered = sorted(entries.values(), key=lambda e: (not e.is_dir, e.name))
    return ordered, sorted(files_found)


def part_listing(entries: list[_Entry]) -> list[str]:
    """A part's top-level entries with counts, at most GROWN_LIST_ROWS rows."""
    total = _Entry("", True)
    for entry in entries:
        for key in ("content", "lines", "other", "repos", "nested"):
            setattr(total, key, getattr(total, key) + getattr(entry, key))
    summary = (f"Holds {_count(total.content, 'content file')} ({_count(total.lines, 'line')}) "
               f"and {_count(total.other, 'other file')}")
    summary += f"; not read: {total.not_read()}." if total.repos or total.nested else "."
    out = [summary, ""]
    if not entries:
        return out
    out += ["| entry | content files | lines | other files | not read |",
            "|-------|---------------|-------|-------------|----------|"]
    for entry in entries[:GROWN_LIST_ROWS]:
        out.append(f"| {entry.label()} | {entry.content} | {entry.lines} | {entry.other} | {entry.not_read()} |")
    rest = entries[GROWN_LIST_ROWS:]
    if rest:
        out.append("")
        out.append(
            f"*… and {_count(len(rest), 'more entry', 'more entries')}: "
            f"{_count(sum(e.content for e in rest), 'content file')}, "
            f"{_count(sum(e.lines for e in rest), 'line')}, {_count(sum(e.other for e in rest), 'other file')}.*"
        )
    out.append("")
    return out


def read_head(path: Path, limit: int) -> list[str]:
    """Up to `limit` lines of a file, each cut to GROWN_LINE_CHARS (only those are read)."""
    head: list[str] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        while len(head) < limit:
            line = handle.readline(GROWN_LINE_CHARS + 1)
            if not line:
                break
            if len(line) > GROWN_LINE_CHARS and not line.endswith("\n"):
                head.append(line[:GROWN_LINE_CHARS] + " *(line cut)*")
                while (more := handle.readline(1 << 16)) and not more.endswith("\n"):
                    pass  # the rest of a long line
            else:
                head.append(line.rstrip("\n"))
    return head


def bounded_block(path: Path, limit: int, heading: str | None = None) -> list[str]:
    """A file as `load_yaml_block` / `load_md_block` show it, cut to its first `limit` lines
    (only those lines are read, each cut to GROWN_LINE_CHARS)."""
    try:
        head = read_head(path, limit + 1)
    except OSError:
        head = [f"*(unreadable: {rel(path)})*"]
    cut = len(head) > limit
    shown = head[:limit]
    while shown and not shown[0].strip():
        shown.pop(0)
    while shown and not shown[-1].strip():
        shown.pop()
    is_yaml = path.suffix in (".yaml", ".yml")
    if is_yaml:
        block = [f"### `{rel(path)}`", "", "```yaml", *shown, "```"]
    else:
        block = [f"### {heading or rel(path)}", "", *shown]
        fence = None
        for line in shown:
            mark = line.lstrip()[:3]
            if fence is None and mark in ("```", "~~~"):
                fence = mark
            elif fence is not None and mark == fence:
                fence = None
        if fence:
            block.append(fence)  # a cut inside a fence: close it so the sections after stay outside
    if cut:
        block += ["", f"*Showing the first {limit} of {count_lines(path)} lines: read `{rel(path)}` for the rest.*"]
    return block + [""]


def compile_grown_project_fields(
    project_path: Path,
    project_instance: dict,
    goal: str,
    input_text: str,
    nested_contexts: list[Path] | None = None,
) -> str:
    """What the context's own designed parts hold, and their files that match the goal, within limits.

    Each part gets its declaration, a listing of its top-level entries with counts, then its
    `instance.yaml`, catalogs (`index.md`, `README.md`) and goal-matched files, each cut to
    GROWN_FILE_LINES lines, all of them sharing GROWN_TOTAL_LINES; what does not fit is listed by
    path with its line count. Item collections (on v0) and derived fields are left out; so is
    anything inside a nested context (it is a context of its own), and code repositories and
    pruned folders are counted, never read.
    """
    own = Path(_norm(project_path))
    nested = {_norm(p) for p in (nested_contexts or []) if own in Path(_norm(p)).parents}
    parts_to_show: list[tuple[str, str, Path]] = []
    for field_name, spec in iter_project_fields(project_instance):
        storage = str(spec.get("storage") or "").strip()
        if not storage or field_name in SKIP_FIELD_DIRS or spec.get("derived") or is_item_collection(spec):
            continue
        if storage.endswith(".md"):
            continue
        path = project_path / storage
        if path.is_dir():
            parts_to_show.append((field_name, storage, path))
    if not parts_to_show:
        return "*No additional grown project fields matched the goal.*\n"

    out = [
        f"What each designed part holds, then its files that match the goal: at most {GROWN_FILE_LINES} "
        f"lines of a file and {GROWN_TOTAL_LINES} in all. Read the rest from the paths given.",
        "",
    ]
    budget = GROWN_TOTAL_LINES
    for index, (field_name, storage, path) in enumerate(parts_to_show):
        share = budget // (len(parts_to_show) - index)
        out += [f"### Project field: `{field_name}` (`{storage}`)", ""]
        if (path / ".git").exists():
            entries, content_files = [], []
            out += ["A code repository: not read.", ""]
        else:
            entries, content_files = walk_part(path, nested)
            out += part_listing(entries)
        lines_of = dict(content_files)

        candidates: list[tuple[Path, str | None]] = []
        instance = path / "instance.yaml"
        if instance.is_file():
            candidates.append((instance, None))
        for catalog_name in ("index.md", "README.md"):
            catalog = path / catalog_name
            if catalog.is_file():
                candidates.append((catalog, f"{field_name}/{catalog_name}"))
        listed = [f for f, _ in content_files if f.name not in ("index.md", "README.md", "instance.yaml")]
        matched = [f for f in listed if text_matches_goal(goal, input_text, {"name": f.stem}, f)]
        if not matched:
            matched = listed[:5] if field_name == "design" else listed[:3]
        candidates += [(f, None) for f in matched]

        used = 0
        not_shown: list[Path] = []
        for fpath, heading in candidates:
            room = min(GROWN_FILE_LINES, share - used - GROWN_BLOCK_OVERHEAD)
            if room < GROWN_MIN_SHOWN:
                not_shown.append(fpath)
                continue
            block = bounded_block(fpath, room, heading)
            used += len(block)
            out += block
        if not_shown:
            out += ["Not shown (over the line limits): read these directly.", ""]
            for fpath in not_shown[:GROWN_LIST_ROWS]:
                count = lines_of.get(fpath)
                out.append(f"- `{rel(fpath)}` — {_count(count if count is not None else count_lines(fpath), 'line')}")
            rest = not_shown[GROWN_LIST_ROWS:]
            if rest:
                total = sum(lines_of.get(f, 0) for f in rest)
                out.append(f"- *… and {_count(len(rest), 'more file')} ({_count(total, 'line')}).*")
            out.append("")
        budget -= used
    return "\n".join(out)


def compile_linked_items(context_id: str, linked: dict[str, list[dict]]) -> str:
    """Counts by type of what is linked to the context, and where its `items.yaml` is."""
    lines = []
    if linked:
        lines += ["| type | count |", "|------|-------|"]
        for type_key in sorted(linked):
            lines.append(f"| {type_key} | {len(linked[type_key])} |")
    else:
        lines.append("*Nothing is linked to this context.*")
    lines.append("")
    target = layout.items_file(context_id)
    live = f"`python3 system/engines/cli.py list-items {context_id}`"
    if target is not None:
        lines.append(f"List: `{rel_principal(target)}` (rebuilt at session start). Live list: {live}.")
    else:
        lines.append(f"This layout keeps no `items.yaml`. Live list: {live}.")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- recent activity


class ContextScope:
    """What an act must name to be on a context: the context's id; the ids it declares (its own
    fields, its designed parts and what they hold, never inside a nested context); what is linked
    to it (ids and paths, `layout.linked_items`); and any path inside its folder that is not inside
    a nested context. Paths are from the principal root."""

    def __init__(self, context_id: str, context_path: Path, linked: Links, nested: list[Path] | None = None) -> None:
        self.context_id = context_id
        own = Path(_norm(context_path))
        self.excluded_folders = [Path(_norm(p)) for p in nested or [] if own in Path(_norm(p)).parents]
        self.ids: set[str] = {context_id}
        self.item_paths: list[str] = []
        for entries in linked.values():
            for entry in entries:
                self.ids.add(str(entry["id"]))
                self.item_paths.append(str(entry["path"]).strip("/"))
        self.excluded = [rel_principal(p).strip("/") for p in self.excluded_folders]
        prefix = rel_principal(own).strip("/")
        self.prefixes = [prefix] if prefix not in ("", ".") and not prefix.startswith("..") else []
        # On v0 the items of an item collection are linked (by place); on v1 a designed part's
        # collection holds items no home lists, so it is followed.
        self._skip_item_collections = layout.version() == "v0"
        self._collect(own, 0)

    def _is_excluded(self, folder: Path) -> bool:
        folder = Path(_norm(folder))
        return any(folder == x or x in folder.parents for x in self.excluded_folders)

    def _collect(self, folder: Path, depth: int) -> None:
        """The ids an instance declares, followed into its designed parts (item collections aside:
        their items are linked)."""
        from addresses.index import field_specs, is_directory, read_yaml, storage_rel

        data = read_yaml(folder / "instance.yaml")
        if data.get("id"):
            self.ids.add(str(data["id"]))
        if depth >= PART_DEPTH:
            return
        for _, spec in field_specs(data):
            if spec.get("id"):
                self.ids.add(str(spec["id"]))
            storage = storage_rel(spec)
            if not storage or spec.get("derived") or (self._skip_item_collections and is_item_collection(spec)):
                continue
            child = folder / storage
            if self._is_excluded(child) or (child / ".git").exists() or not (child / "instance.yaml").is_file():
                continue
            self._collect(child, depth + 1)
        if is_directory(data) and not (self._skip_item_collections and is_item_collection(data)):
            try:
                names = sorted(entry.name for entry in os.scandir(folder) if entry.is_dir())
            except OSError:
                return
            for name in names:
                child = folder / name
                if name.startswith(".") or name in layout.PRUNED_NAMES or self._is_excluded(child):
                    continue
                if (child / "instance.yaml").is_file() and not (child / ".git").exists():
                    self._collect(child, depth + 1)

    def covers(self, target: str) -> bool:
        """Does an act's target (an id or a path from the principal root, already mapped) name this context?"""
        from addresses.grammar import is_instance_id

        if target in self.ids:
            return True
        if is_instance_id(target):
            return False
        path = target.strip("/")
        if any(path == p or path.startswith(p + "/") for p in self.item_paths):
            return True
        if any(path == x or path.startswith(x + "/") for x in self.excluded):
            return False
        return any(path == p or path.startswith(p + "/") for p in self.prefixes)


def current_target(target: str, cache: dict[str, str] | None = None) -> str:
    """An act's target as it is named now: an id through `moved_id`, a path through `moved_path`
    (a path written from the Jah root, `users/<id>/…`, read from the principal root)."""
    if cache is not None and target in cache:
        return cache[target]
    from addresses.grammar import is_instance_id
    from addresses.index import moved_id, moved_path

    if is_instance_id(target):
        mapped = moved_id(target) or target
    else:
        text = target.strip().strip("/")
        owner = f"users/{principal_root().name}/"
        if text.startswith(owner):
            text = text[len(owner):]
        mapped = moved_path(text) or text
    if cache is not None:
        cache[target] = mapped
    return mapped


def act_target(act, by_id: dict) -> str | None:
    """The instance an act is on: its `at`; for `accept` and `reject`, the suggestion's `at`;
    otherwise its `session` (as the activity note groups acts)."""
    from activity.store import get_act
    from addresses.grammar import parse_address

    fields = act.fields if isinstance(act.fields, dict) else {}
    at = fields.get("at")
    if not isinstance(at, str) and act.op in ("accept", "reject"):
        ref = fields.get("ref")
        suggestion = by_id.get(ref) if isinstance(ref, str) else None
        if suggestion is None and isinstance(ref, str):
            suggestion = get_act(ref)
        at = suggestion.fields.get("at") if suggestion is not None and isinstance(suggestion.fields, dict) else None
    if not isinstance(at, str):
        session = fields.get("session")
        at = session if isinstance(session, str) and session else None
    if at is None:
        return None
    try:
        return parse_address(at).target
    except ValueError:
        return None


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def recent_acts(now: datetime | None = None, days: int = RECENT_DAYS) -> list:
    """The acts of today and the `days - 1` days before it (by `env.now()`), up to now, in record order."""
    from activity.store import read_acts

    now = now or env.now()
    acts = []
    for back in range(days - 1, -1, -1):
        acts += list(read_acts(day=now.date() - timedelta(days=back)))
    kept = []
    for act in acts:
        moment = _moment(act.t)
        if moment is not None and (moment.tzinfo is None) == (now.tzinfo is None) and moment > now:
            continue  # recorded after "now" (a fixture's JAH_NOW)
        kept.append(act)
    return kept


def compile_recent_activity(scope: ContextScope, now: datetime | None = None) -> str:
    """The acts of the last RECENT_DAYS days on the context, grouped by instance, rendered short."""
    from activity.current import load_current
    from activity.note import format_act

    now = now or env.now()
    first = (now.date() - timedelta(days=RECENT_DAYS - 1)).isoformat()
    span = f"{first} to {now.date().isoformat()}"
    acts = recent_acts(now)
    by_id = {act.id: act for act in acts}
    cache: dict[str, str] = {}
    picked: list[tuple[str, object]] = []
    for act in acts:
        target = act_target(act, by_id)
        if target is None:
            continue
        target = current_target(target, cache)
        if scope.covers(target):
            picked.append((target, act))
    if not picked:
        return f"*No acts on this context in the last {RECENT_DAYS} days ({span}).*\n"
    try:
        open_ids = set(load_current()["open_suggestions"])
    except (OSError, LookupError, ValueError, TypeError):
        open_ids = set()
    shown = picked[-RECENT_MAX_ACTS:]
    hidden = picked[: len(picked) - len(shown)]
    lines = [
        f"Acts of the last {RECENT_DAYS} days ({span}) on this context, its parts and the items linked to it, "
        "oldest first, grouped by instance (old ids and paths read as they are named now). "
        "Acts are the principal's unless marked [actor via …]. "
        "A whole day: `python3 system/engines/cli.py activity --day <YYYY-MM-DD>`.",
        "",
    ]
    if hidden:
        noun = "act" if len(hidden) == 1 else "acts"
        ids = hidden[0][1].id if len(hidden) == 1 else f"{hidden[0][1].id} to {hidden[-1][1].id}"
        lines += [f"- {len(hidden)} earlier {noun} not shown ({ids}).", ""]
    groups: dict[str, list[str]] = {}
    for target, act in shown:
        groups.setdefault(target, []).append(f"- {format_act(act, open_suggestions=open_ids)}")
    for target, group in groups.items():
        lines += [f"### {target}", "", *group, ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- related pages


def _fence(lines: list[str]) -> str:
    """A code fence longer than any backtick run that starts a line of the text it holds."""
    longest = 0
    for line in lines:
        run = len(line.lstrip()) - len(line.lstrip().lstrip("`"))
        longest = max(longest, run)
    return "`" * max(3, longest + 1)


def _cut_line(line: str) -> str:
    return line if len(line) <= GROWN_LINE_CHARS else line[:GROWN_LINE_CHARS] + " *(line cut)*"


def _trim_blank(lines: list[str]) -> list[str]:
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return lines[start:end]


def page_excerpt(page, blocks: object) -> tuple[list[str], list[str]]:
    """(the lines of a page to show, block ids its `in` lists that the page does not hold).

    `blocks` is the page's `in` entry for the context: `all` (the whole body), or a list of
    block ids (each block with the blocks nested under it, in page order).
    """
    import textwrap

    from pages.lib import find_block

    body_lines = page.body.splitlines()
    if not isinstance(blocks, list):
        return [_cut_line(line) for line in _trim_blank(body_lines)], []
    parents = {b.index: b.parent for b in page.blocks}

    def under(index: int, root: int) -> bool:
        seen = set()
        parent = parents.get(index)
        while parent is not None and parent not in seen:
            if parent == root:
                return True
            seen.add(parent)
            parent = parents.get(parent)
        return False

    out: list[str] = []
    missing: list[str] = []
    for block_id in blocks:
        block = find_block(page, block_id)
        if block is None:
            missing.append(block_id)
            continue
        end = block.end
        for other in page.blocks[block.index + 1:]:
            if not under(other.index, block.index):
                break
            end = max(end, other.end)
        excerpt = textwrap.dedent("\n".join(body_lines[block.start:end])).splitlines()
        if out:
            out.append("")
        out += [_cut_line(line) for line in _trim_blank(excerpt)]
    return out, missing


def compile_related_pages(context_id: str, linked: Links | None = None) -> str:
    """The pages linked to the context, with their text, or only the blocks their `in` lists.

    Newest first (by `created`), each cut to RELATED_PAGE_LINES lines, all of them sharing
    RELATED_TOTAL_LINES; the pages that do not fit are listed by path with their line counts.
    Linked Items gives the counts; this section gives the words.
    """
    from pages.lib import about_map, read_page

    proot = principal_root()
    pages = []
    unreadable: list[str] = []
    for entry in linked_entries(context_id, "page", linked):
        path = proot / entry["path"]
        try:
            pages.append(read_page(path))
        except (OSError, UnicodeDecodeError):
            unreadable.append(entry["path"])
    if not pages and not unreadable:
        return "*No pages are linked to this context.*\n"
    pages.sort(key=lambda p: (str(p.frontmatter.get("created") or ""), p.id), reverse=True)
    out = [
        f"Pages whose `in` names `{context_id}`, newest first: the whole page, or only the blocks its "
        f"`in` lists. At most {RELATED_PAGE_LINES} lines of a page and {RELATED_TOTAL_LINES} in all; "
        "read the rest from the paths given.",
        "",
    ]
    budget = RELATED_TOTAL_LINES
    not_shown: list[tuple[str, int]] = []
    for page in pages:
        where = about_map(page).get(context_id, "all")
        lines, missing = page_excerpt(page, where)
        path = rel_principal(page.path)
        room = min(RELATED_PAGE_LINES, budget)
        if lines and room < GROWN_MIN_SHOWN:
            not_shown.append((path, len(page.body.splitlines())))
            continue
        title = page.frontmatter.get("title")
        heading = f"### {page.id or path}" + (f" — {title}" if title else "")
        scope = "whole page" if not isinstance(where, list) else (
            "blocks " + ", ".join(f"^{b}" for b in where) if where else "no blocks listed")
        out += [heading, "", f"`{path}` · {scope}", ""]
        if missing:
            out += [f"*Not in the page: {', '.join('^' + b for b in missing)}.*", ""]
        shown = lines[:room]
        if shown:
            fence = _fence(shown)
            out += [f"{fence}markdown", *shown, fence, ""]
            budget -= len(shown)
        if len(lines) > len(shown):
            out += [f"*Showing {len(shown)} of {len(lines)} lines: read `{path}` for the rest.*", ""]
    if not_shown or unreadable:
        out += ["Not shown (over the line limits, or unreadable): read these directly.", ""]
        out += [f"- `{path}` — {_count(count, 'line')}" for path, count in not_shown]
        out += [f"- `{path}` — unreadable" for path in unreadable]
        out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------- skills (K1's engine)


def compile_skill_sections(
    session_path: Path, invoked_workflows: list[dict], goal: str, input_text: str
) -> dict[str, str]:
    """Resolved Skills and Available Skills, as section bodies without their headings.

    From `skills.resolve.skill_sections`, imported here and not at load: when the skills engine
    is not installed (no `skills` or `skills.resolve` module), both say so. Any other error,
    including a module the skills engine itself fails to import, surfaces.
    """
    try:
        resolver = importlib.import_module("skills.resolve")
    except ModuleNotFoundError as error:
        if error.name in ("skills", "skills.resolve"):
            return {title: SKILLS_MISSING for title in SKILL_SECTIONS}
        raise
    bodies = resolver.skill_sections(session_path, invoked_workflows, goal, input_text)
    out: dict[str, str] = {}
    for title in SKILL_SECTIONS:
        body = bodies.get(title) if isinstance(bodies, dict) else None
        text = str(body) if body is not None else f"*The skills engine gave no {title} section.*"
        out[title] = text if text.endswith("\n") else text + "\n"
    return out


# ---------------------------------------------------------------- workflow sections


def format_workflow_meta(wf: dict) -> str:
    parts = [
        f"**id:** {wf.get('id', '*(unknown)*')}",
        f"**scope:** {wf.get('scope', '*(unset)*')}",
    ]
    if wf.get("operates_on"):
        parts.append(f"**operates_on:** {wf['operates_on']}")
    membership = layout.membership(public(wf), wf.get("_path"))
    if not membership:  # no membership: personal (switch-plan §1.3)
        found = personal_context()
        membership = [found[0]] if found else []
    if membership:
        parts.append(f"**in:** {', '.join(membership)}")
    if wf.get("status"):
        parts.append(f"**status:** {wf['status']}")
    return " | ".join(parts)


def compile_workflow_body(wf: dict) -> str:
    parts = [format_workflow_meta(wf), ""]
    parts.append(load_yaml_block(wf["_path"] / "instance.yaml"))
    for filename in WORKFLOW_DOCS:
        fpath = wf["_path"] / filename
        if fpath.is_file():
            parts.append(load_md_block(fpath, f"{wf.get('id', wf['_path'].name)} — {filename}"))
    return "\n".join(parts)


def compile_resolved_workflows(invoked: list[dict]) -> str:
    if not invoked:
        return "*No workflow invoked. Set `workflow_id`, `workflow`, or `target_type` in session instance.yaml.*\n"
    parts = []
    for wf in invoked:
        title = wf.get("id") or wf["_path"].name
        parts.append(f"### Invoked: {title}\n")
        parts.append(compile_workflow_body(wf))
    return "\n".join(parts)


def compile_available_workflows(available: list[dict]) -> str:
    if not available:
        return "*No additional active workflows.*\n"
    lines = ["| id | scope | operates_on | summary |", "|----|-------|-------------|---------|"]
    for wf in available:
        lines.append(
            f"| {wf.get('id', '')} | {wf.get('scope', '')} | {wf.get('operates_on', '—')} | {workflow_summary(wf)} |"
        )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- rules, boundaries, knowledge, connectors


def compile_session_start_bundle(
    principal: Path,
    project_path: Path,
    goal: str,
    session: dict,
    context_id: str | None = None,
) -> str:
    all_rules = load_rules(principal, project_path)
    matched = resolve_bundle(
        all_rules,
        trigger="session_start",
        goal=goal,
        project_id=context_id or str(load_yaml_file(project_path / "instance.yaml").get("id") or ""),
        workflow_id=str(session.get("workflow_id") or ""),
    )
    return format_rule_bundle(matched)


def boundary_collections(context_id: str, personal_id: str | None) -> list[tuple[str, Path]]:
    """(content type, folder) of each collection a session in the context may write into.

    First the homes and personal's collections, then those of the context
    and its designed parts (never another context's), each group in
    BOUNDARY_TYPES order.
    """
    shared: list[tuple[str, Path]] = []
    own: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for type_key in BOUNDARY_TYPES:
        for folder in layout.collections(type_key):
            key = _norm(folder)
            if key in seen:
                continue
            seen.add(key)
            place = layout.membership({}, folder)
            if not place or place == [personal_id]:
                shared.append((type_key, folder))
            elif context_id in place:
                own.append((type_key, folder))
    return shared + own


CATALOG_SECTION = re.compile(r"^## (\S+)\s*$")


def catalog_sections(text: str, keep: set[str], known: set[str]) -> str:
    """A merged catalog cut to the sections of `keep`.

    A catalog merged from several contexts holds one section per origin
    context, headed `## <context id>` (storage_rules.md § Catalog merges).
    Sections of other contexts are left out; a catalog with no such heading
    is returned as it is.
    """
    lines = text.splitlines()
    heads = [i for i, line in enumerate(lines)
             if (m := CATALOG_SECTION.match(line)) and m.group(1) in known]
    if not heads:
        return text
    out = lines[: heads[0]]
    kept = 0
    for n, start in enumerate(heads):
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        if CATALOG_SECTION.match(lines[start]).group(1) in keep:
            out += lines[start:end]
            kept += 1
    if not kept:
        out.append("*No entries for this context.*")
    return "\n".join(out)


def _catalog_block(path: Path, heading: str, keep: set[str], known: set[str]) -> str:
    if path.suffix in (".yaml", ".yml"):
        return load_yaml_block(path)
    text = catalog_sections(read_text(path), keep, known)
    return f"### {heading}\n\n{text.strip()}\n\n"


def compile_directory_boundaries(
    principal: Path,
    project_path: Path,
    context_id: str | None = None,
    context_ids: set[str] | None = None,
) -> str:
    if context_id is None:
        context_id = str(load_yaml_file(project_path / "instance.yaml").get("id") or "")
    found = personal_context()
    personal_id = found[0] if found else None
    known = context_ids if context_ids is not None else {cid for cid, _ in layout.contexts()}
    keep = {cid for cid in (context_id, personal_id) if cid}
    parts = []
    knowledge = layout.store_named("knowledge")
    containers: list[tuple[str, Path]] = []
    if knowledge is not None:
        containers.append(("knowledge", knowledge))
    containers += boundary_collections(context_id, personal_id)
    for type_key, path in containers:
        instance = path / "instance.yaml"
        if not instance.is_file():
            continue
        heading = f"{type_key} — `{rel_principal(path)}/`"
        parts.append(f"### {heading}\n")
        parts.append(load_yaml_block(instance))
        # The knowledge store's topics and index (knowledge_base.md), then any declared catalog.
        catalogs: list[str] = ["topics.yaml", "index.yaml"] if type_key == "knowledge" else []
        declared = load_yaml_file(instance).get("catalog")
        if isinstance(declared, str) and declared.strip() and declared.strip() not in catalogs:
            catalogs.append(declared.strip())
        for name in catalogs:
            catalog = path / name
            if catalog.is_file():
                parts.append(_catalog_block(catalog, f"{heading} {name}", keep, known))
    return "\n".join(parts) if parts else "*No directory containers with instance.yaml found.*\n"


def cut_text(text: str, limit: int) -> str:
    """The start of a text, at most `limit` characters, up to a sentence end.

    Up to a word end when no sentence ends in the second half of the limit,
    and at the limit itself when no word does either.
    """
    if len(text) <= limit:
        return text
    window = text[: limit + 1]  # one more, to see that a sentence or word ends right at the limit
    ends = [m.end() for m in SENTENCE_END.finditer(window) if m.end() <= limit]
    if not ends or ends[-1] < limit // 2:
        ends = [m.start() for m in re.finditer(r"\s", window)]
    if not ends or ends[-1] < limit // 2:
        ends = [limit]
    return text[: ends[-1]].rstrip()


def compile_matched_knowledge(
    principal: Path, goal: str, input_md: str, project_name: str
) -> str:
    if match_entries is None or knowledge_base_dir is None:
        return "*Knowledge scripts not installed.*\n"
    kb = knowledge_base_dir()
    if not kb.is_dir():
        return "*No knowledge base found for this principal.*\n"
    entries = match_entries(goal, input_md, project_name=project_name, limit=8)
    if not entries:
        return "*No knowledge entries matched the session goal.*\n"
    parts = []
    for entry in entries:
        eid = entry.get("id", "?")
        topic = entry.get("topic", "?")
        summary = str(entry.get("summary") or "").strip()
        shown = summary if len(summary) <= SUMMARY_CHARS + SUMMARY_SLACK else cut_text(summary, SUMMARY_CHARS)
        audit = entry.get("audit", "unaudited")
        maturity = entry.get("maturity", "tentative")
        applies = entry.get("applies_to") or []
        parts.append(f"### `{eid}`")
        parts.append(f"- **topic:** `{topic}`")
        parts.append(f"- **audit:** {audit} | **maturity:** {maturity}")
        parts.append(f"- **summary:** {shown}")
        if shown != summary:
            parts.append(
                f"- **summary cut:** {len(shown):,} of {len(summary):,} characters shown; read the rest: "
                f"`python3 system/engines/cli.py resolve-knowledge {eid}`"
            )
        if applies:
            parts.append(f"- **applies_to:** {', '.join(str(a) for a in applies)}")
        parts.append("")
    parts.append(
        "Resolve full entry: "
        f"`python3 system/engines/cli.py resolve-knowledge <id>`"
    )
    return "\n".join(parts) + "\n"


def compile_connectors(principal: Path | None = None) -> str:
    connectors_dir = layout.store_named("connectors")
    if connectors_dir is None or not connectors_dir.is_dir():
        return "*No connectors configured for this principal.*\n"
    parts = [
        "Read connector docs before external service calls. MCP config is per-agent; these docs are canonical.",
        "",
        load_md_block(agent_dir() / "connectors.md", "Connector Protocol"),
    ]
    index = connectors_dir / "README.md"
    if index.is_file():
        parts.append(load_md_block(index, "Connectors Index"))
    else:
        parts.append(f"*Missing connectors index: `{rel(index)}`*\n")
    parts.append(compile_connector_routes(connectors_dir / "routes.yaml"))
    return "\n".join(parts)


def compile_connector_routes(routes: Path) -> str:
    """Render the route map so agents pick the right route per host before declaring a service unavailable."""
    if not routes.is_file():
        return f"*No connector route map (`{rel(routes)}`).*\n"

    data = yaml.safe_load(routes.read_text(encoding="utf-8")) or {}
    lines = [
        "### Connector Routes",
        "",
        "Before reporting a service unavailable: find its preferred route for this host and try it "
        "(use `discover` for deferred/host connectors). A host notice about one MCP server name is not the service.",
        "",
        "| Service | Route | Kind | Status | Hosts (★ preferred) | Discover / config / command |",
        "|---------|-------|------|--------|---------------------|-----------------------------|",
    ]
    for svc, entry in (data.get("services") or {}).items():
        for r in (entry or {}).get("routes") or []:
            pref = set(r.get("preferred_on") or [])
            hosts = ", ".join(("★" if h in pref else "") + h for h in (r.get("hosts") or []))
            how = r.get("discover") or r.get("config") or r.get("command") or ""
            lines.append(
                f"| {svc} | {r.get('id', '?')} | {r.get('kind', '?')} | {r.get('status', 'active')} | {hosts} | {how} |"
            )
    return "\n".join(lines) + "\n"


def compile_profile() -> str:
    """The profile: personal's declared `profile` field."""
    found = personal_context()
    profile = layout.field_path(found[1], "profile") if found else None
    if profile is None:
        return "*No profile declared for this principal.*\n"
    return load_md_block(profile, "Personal Profile")


def compile_context_doc(context_path: Path, title: str) -> str:
    """The context's `context` field (a project's context.md)."""
    doc = layout.field_path(context_path, "context")
    if doc is None:
        return "*This context declares no context document.*\n"
    return load_md_block(doc, title)


def compile_operation_preamble(project_path: Path, goal: str) -> str:
    project_name = project_path.name
    kind = "project" if is_project_instance(project_path) else "context"
    goal_line = goal.strip() if goal.strip() else "(see Session Goal below)"
    decision = agency_decision_block()
    return f"""## Agency (read first — do not skip)

{decision}

## Operation Checklist (read first — do not skip)

**First:** the interface is on (`check-interface`; `new-session` and `compile-context` run it too). If it is off, tell the principal why.

**Default model:** Orient → Plan → Act → Capture. **No implementation writes until Orient and Plan are complete.**

### 1. Orient (mandatory before writes)

- Read **Agency** and **Constitution** in this compiled context — then Agent Protocol, project instance, grown fields, matched knowledge. The Agency bullets above outrank a conflicting task file or rule.
- Run **scope expansion** for {kind} `{project_name}` (`system/agent/discovery_protocol.md` § Scope expansion).
- Resolve types for every instance you will touch (`system/agent/type_system.md`).
- For type-system work (create, register, patch, design types or typed instances): survey full registry (`list-types`); log `## Type coherence review` in `trace.md` before writes.

### 2. Plan (mandatory before implementation)

Write **Session plan** in `trace.md` before any implementation write:

| Item | Path or note |
|------|----------------|
| Goal | {goal_line} |
| Files to read | (from scope expansion — designed parts, linked items, knowledge, type packages, …) |
| Files likely to update | (stable targets this session may touch) |
| Open questions | |

The plan defines what **relevant** means. Do not limit scope to the first path named in the user message or task list.

### 3. Act

Execute against the plan. Session folder = L2 (write freely). Principal updates = L3 when plan and capture agree — log in `trace.md`.

Before principal writes or scope shifts: `resolve-rules --trigger pre_write` or `topic_shift`; attest in `trace.md` (`discovery_protocol.md` § Rule checkpoints).

### 4. Capture (session end)

Diff plan vs outcome in `evaluation.md`. Update stable targets the plan identified. Complete discovery log and reference checklist.

---

"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile session context for Jah.")
    parser.add_argument(
        "session_path",
        help="the session folder, from the Jah root or the principal root, e.g. users/<id>/items/sessions/jah.YYYY-MM-DD-001",
    )
    parser.add_argument(
        "--stdout",
        action="store_true",
        help="print the compiled context instead of writing it; writes nothing (no items.yaml, no compiled_context.md)",
    )
    args = parser.parse_args(argv)

    principal = principal_root()

    try:
        session_path, ctx = session_context_of(session_arg(args.session_path))
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    context_id, project_path = ctx.context_id, ctx.context_path
    session = dict(ctx.doc)
    goal = str(session.get("goal") or "")
    context_slug = layout.context_slug(context_id)
    found = personal_context()
    personal_id = found[0] if found else "personal.main"

    if not args.stdout:
        layout.refresh_items(context_id)

    input_md = read_text(session_path / "input.md")
    if input_md.startswith("*(missing"):
        input_md = ""

    project_instance = load_yaml_file(project_path / "instance.yaml")
    linked = layout.linked_items(context_id)
    links = {context_id: linked}
    if personal_id != context_id:
        links[personal_id] = layout.linked_items(personal_id)
    invoked, available = resolve_workflows(
        principal, session_path, project_path, goal, session, input_md,
        context_id=context_id, personal_id=personal_id, links=links,
    )
    tasks = context_tasks(context_id, linked)
    linked_task = resolve_linked_task(context_id, session_path, session, tasks)
    related_tasks = resolve_related_tasks(context_id, goal, input_md, linked_task, tasks=tasks)
    related_sessions = resolve_related_sessions(
        context_id, session_path, goal, input_md, linked_task, session=session, linked=linked
    )
    scoped_types = collect_scoped_type_names(project_instance, session, invoked, linked_task, list(linked))
    preferences = scoped_instances("preference", context_id, personal_id, links)
    contexts = layout.contexts()
    nested = [path for _, path in contexts]
    scope = ContextScope(context_id, project_path, linked, nested)
    skills = compile_skill_sections(session_path, invoked, goal, input_md)

    pid = active_principal()

    sections = [
        "# Compiled Context",
        "",
        "## Session Goal",
        "",
        goal or "*(no goal in instance.yaml)*",
        "",
        compile_operation_preamble(project_path, goal),
        "## Constitution",
        "",
        load_md_block(agent_dir() / "constitution.md", "Constitution"),
        load_md_block(agent_dir() / "agency.md", "Agency"),
        "## Agent Protocol",
        "",
        load_md_block(agent_dir() / "discovery_protocol.md", "Discovery Protocol"),
        load_md_block(agent_dir() / "knowledge_base.md", "Knowledge Base"),
        load_md_block(agent_dir() / "proactive_capture.md", "Proactive Capture"),
        load_md_block(agent_dir() / "open_structure.md", "Open Structure"),
        load_md_block(agent_dir() / "connectors.md", "Connectors"),
        "## System Principles",
        "",
        load_md_block(agent_dir() / "glossary.md", "Glossary"),
        load_md_block(agent_dir() / "protocol.md", "Protocol"),
        load_md_block(agent_dir() / "type_system.md", "Type System"),
        "## Scoped Types",
        "",
        "Types in scope for this session (not the full registry). Read each README before working with that type.",
        "",
        compile_scoped_types(scoped_types),
        "## Personal Profile",
        "",
        compile_profile(),
        "## Personal Preferences",
        "",
        compile_personal_preferences(preferences),
        "## Rule Index",
        "",
        "Metadata for all active rules. Resolve bodies on demand — see Constitution C7.",
        "",
        format_rule_index_table(load_rules(principal, project_path)),
        "## Session-start Rules",
        "",
        "Rules matching `session_start` for this goal. Resolve others on demand — see Rule Index.",
        "",
        compile_session_start_bundle(principal, project_path, goal, session, context_id),
        "## Project Context",
        "",
        compile_context_doc(project_path, context_slug),
        "## Project Instance",
        "",
        load_yaml_block(project_path / "instance.yaml"),
        "## Grown Project Fields",
        "",
        compile_grown_project_fields(project_path, project_instance, goal, input_md, nested),
        "## Linked Items",
        "",
        compile_linked_items(context_id, linked),
        "## Recent Activity",
        "",
        compile_recent_activity(scope),
        "## Linked Task",
        "",
        compile_task_section(
            "Linked Task",
            [linked_task] if linked_task else [],
            "*No task linked. Set `task_id` on the session or `session` on the task instance.*",
        ),
        "## Related Tasks",
        "",
        compile_task_section(
            "Related Tasks",
            related_tasks,
            "*No additional tasks matched the goal.*",
        ),
        "## Related Sessions",
        "",
        compile_related_sessions(related_sessions),
        "## Related Pages",
        "",
        compile_related_pages(context_id, linked),
        "## Matched Knowledge",
        "",
        compile_matched_knowledge(principal, goal, input_md, context_slug),
        "## Directory Boundaries",
        "",
        f"Active principal: `{pid}`. Read each container's `instance.yaml` before writing.",
        "",
        compile_directory_boundaries(principal, project_path, context_id, {cid for cid, _ in contexts}),
        "## Principal Connectors",
        "",
        compile_connectors(principal),
        "## Resolved Workflows",
        "",
        compile_resolved_workflows(invoked),
        "## Available Workflows",
        "",
        compile_available_workflows(available),
        "## Resolved Skills",
        "",
        skills["Resolved Skills"],
        "## Available Skills",
        "",
        skills["Available Skills"],
        "## Session Input",
        "",
        input_md.strip(),
        "",
        "## Required Output Files",
        "",
        "- `output.md` — task deliverable; include **References** (internal paths + external URLs)",
        "- `evaluation.md` — requirements, rules, **References consulted**, **Stable updates applied/offered**, **Open questions**",
        "- `trace.md` — what happened; include **Discovery log** and **References**. When a turn uses a suggestion, a warning, or a provider block, add `## Agency`",
        "- `patch.md` — profile, new registry types, and system proposals only (see Approval Boundaries)",
        "",
        "## Approval Boundaries",
        "",
        "**Session folder (L2):** write freely inside this session.",
        "",
        "**Principal (L3):** agents may update existing principal instances and type definitions without asking.",
        "Record changes in `trace.md`. Includes knowledge entries and their index.",
        "",
        "**Standing contracts (L4–L7):** profile, new registry entries, `system/`, external services, publish, send, delete, pay.",
        "A clear request that names the action is the approval. Pause only for a warning (`system/agent/agency.md`).",
        "",
        "**System (L5):** a clear request that names `system/` is the approval, and the change ships as a GitHub PR.",
    ]

    output = "\n".join(sections) + "\n"
    if args.stdout:
        sys.stdout.write(output)
        return 0
    out_path = session_path / "compiled_context.md"
    out_path.write_text(output, encoding="utf-8")
    print(rel(out_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
