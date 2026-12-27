#!/usr/bin/env python3
"""Create a new Jah session folder.

    new-session <context> <goal> [--workflow-id …] [--task-id …] [--target …]
                [--host-thread …] [--force]

`<context>` is a context id (`project.jah`, `personal.main`), a project name
(today's variants accepted: `-`/`_`, the `project.` prefix) or a path (from
the Jah root, the principal root, or absolute). Every place comes from
declarations (`layout.py`), never from folder names:

- **v1:** the folder goes into the session type's home
  (`layout.store_for("session")`) as `<slug>.<YYYY-MM-DD>-<NNN>/`, with id
  `session.<slug>.<YYYY-MM-DD>-<NNN>` and `in: [<context id>]`. `<slug>` is
  the context's folder name (`layout.context_slug`); numbering is per slug
  and date; the date is `env.now()`'s.
- **v0:** the folder goes into the session collection the context itself
  declares, as `<YYYY-MM-DD>-<NNN>/` with id `session.<YYYY-MM-DD>-<NNN>` and
  `main_instance` naming the context from the Jah root; the date is
  `env.now()` in UTC, as before the switch. A context that declares no
  session collection (personal, on v0) cannot hold one: name a project.

Then the context's `items.yaml` is rebuilt (`layout.refresh_items`; nothing
on v0). Prints the new folder from the Jah root.

Importable: `create_session(context, goal, ...)` does the same and returns the
folder; it raises `SessionError` (with the CLI's message) instead of printing.
`set_session_field(folder, key, value)` writes one top-level scalar of a
session's instance.yaml (the daemon keeps the host's thread id that way).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import timezone
from pathlib import Path

import yaml

import layout
from env import (
    is_archived_project,
    is_project_archive_container,
    now,
    principal_root,
    repo_root,
)

SESSION_TYPE = "session"


def next_session_id(sessions_dir: Path, date_prefix: str) -> str:
    """The next free `<date_prefix>-<NNN>` among the folders of `sessions_dir` (001 when none)."""
    pattern = re.compile(re.escape(date_prefix) + r"-(\d+)$")
    numbers = []
    if sessions_dir.is_dir():
        for child in sessions_dir.iterdir():
            match = pattern.match(child.name)
            if match and child.is_dir():
                numbers.append(int(match.group(1)))
    return f"{date_prefix}-{max(numbers, default=0) + 1:03d}"


def _same(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return a == b


def declared_session_dir(context_path: Path) -> Path | None:
    """v0: the session collection the context itself declares (`layout.collections` + `owner_of`)."""
    for folder in layout.collections(SESSION_TYPE):
        owner = layout.owner_of(folder)
        if owner is not None and _same(owner[1], context_path):
            return folder
    return None


def archive_container_named(ref: str) -> Path | None:
    """The project archive container, when `<context>` names it (it is not a context)."""
    text = ref.strip().replace("\\", "/").rstrip("/")
    if not text:
        return None
    candidates = [Path(text)] if Path(text).is_absolute() else [repo_root() / text, principal_root() / text]
    for cand in candidates:
        if (cand / "instance.yaml").is_file() and is_project_archive_container(cand):
            return cand
    return None


def rel_from_root(path: Path) -> str:
    root = repo_root()
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return Path(os.path.relpath(path, root)).as_posix()


def yaml_scalar(value: str) -> str:
    """A string as a YAML double-quoted scalar (JSON's escapes are YAML's)."""
    return json.dumps(value, ensure_ascii=False)


def session_instance(
    *,
    session_id: str,
    name: str,
    membership: str,
    goal: str,
    workflow_id: str | None,
    created_at: str,
    task_id: str | None = None,
    target: str | None = None,
    host_thread: str | None = None,
) -> str:
    optional = "".join(
        f"{key}: {yaml_scalar(value)}\n"
        for key, value in (("workflow_id", workflow_id), ("task_id", task_id), ("target", target),
                           ("host_thread", host_thread))
        if value
    )
    return f"""id: {session_id}
type: session
name: {name}
status: created
{membership}
goal: {yaml_scalar(goal)}
{optional}created_at: "{created_at}"
fields:
  input:
    type: session_artifact
    storage: input.md
  compiled_context:
    type: session_artifact
    storage: compiled_context.md
  output:
    type: session_artifact
    storage: output.md
  evaluation:
    type: session_artifact
    storage: evaluation.md
  trace:
    type: session_artifact
    storage: trace.md
  patch:
    type: session_artifact
    storage: patch.md
allowed_write:
  - this session folder
  - existing principal instances and types
requires_approval:
  - modify personal profile
  - register new types in registry
  - modify system/
  - use external services
  - publish or send anything externally
"""


def session_files(goal: str, input_text: str | None = None) -> dict[str, str]:
    body = (input_text if input_text is not None and input_text.strip() else goal).rstrip("\n")
    return {
        "input.md": f"# Session Input\n\n{body}\n",
        "compiled_context.md": "",
        "output.md": "# Output\n\n## References\n\n### Internal\n\n### External\n\n",
        "evaluation.md": (
            "# Evaluation\n\n"
            "## Success criteria\n\n"
            "| Criterion | Met? | Notes |\n"
            "|-----------|------|-------|\n\n"
            "## References consulted\n\n"
            "| Path | Role |\n"
            "|------|------|\n\n"
            "## Stable updates\n\n"
            "| Target | Action | Applied? |\n"
            "|--------|--------|----------|\n\n"
            "## Open questions\n\n"
        ),
        "trace.md": (
            "# Trace\n\n"
            "## Discovery log\n\n"
            "| Path | Why read | Used? |\n"
            "|------|----------|-------|\n\n"
            "## Steps\n\n"
            "## References\n\n"
            "### Internal\n\n"
            "### External\n\n"
        ),
        "patch.md": (
            "# Patch Proposal\n\n"
            "For profile updates, new registry types, and system change proposals only. "
            "Existing principal instances and types may be updated directly (see `system/agent/permission_model.md`).\n\n"
            "## References\n\n"
            "### Internal\n\n"
            "### External\n\n"
        ),
    }


class SessionError(ValueError):
    """`create_session` refused: the message is what `new-session` prints after "Error: "."""


class ContextNotFound(SessionError):
    """No context matches the reference."""


class ArchiveContainer(SessionError):
    """The reference names the project archive container, which is not a context."""


class ArchivedProject(SessionError):
    """The context is an archived project (pass force=True for historical follow-up)."""


class NoSessionPlace(SessionError):
    """There is nowhere to put the session: no session home (v1), or a context with no session collection (v0)."""


def _check_scalar(name: str, value: object) -> str | None:
    """None for an absent or empty value; the value itself when it is one line of text."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or "\n" in value or "\r" in value:
        raise SessionError(f"{name} must be one line of text, got {value!r}")
    return value


def create_session(
    context: str,
    goal: str,
    *,
    task_id: str | None = None,
    target: str | None = None,
    host_thread: str | None = None,
    workflow_id: str | None = None,
    force: bool = False,
    input_text: str | None = None,
) -> Path:
    """Make a session folder, as `new-session` does, and return it (absolute).

    `context` is anything the CLI's `<context>` takes. `target` must parse as
    an address (`page.demo-notes#^d1a2`). `input_text` goes into input.md
    instead of the goal (a first message longer than one line). The session
    gets `in: [<context id>]` on v1 and `main_instance` on v0, as before.
    Raises `SessionError` (a ValueError) with the CLI's message and writes
    nothing when it refuses.
    """
    if not isinstance(goal, str):
        raise SessionError(f"goal must be text, got {goal!r}")
    task_id = _check_scalar("task_id", task_id)
    workflow_id = _check_scalar("workflow_id", workflow_id)
    host_thread = _check_scalar("host_thread", host_thread)
    target = _check_scalar("target", target)
    if target is not None:
        from addresses.grammar import parse_address

        try:
            parse_address(target)
        except ValueError as exc:
            raise SessionError(f"target is not an address: {target!r} ({exc})") from exc

    container = archive_container_named(context)
    if container is not None:
        rel = rel_from_root(container)
        raise ArchiveContainer(
            f"{rel} is the project archive container "
            "(type: directory, kind: project_archive), not a project.\n"
            "Pick an archived project inside it, e.g. "
            f"{rel}/<name>, or unarchive first."
        )
    found = layout.resolve_context(context)
    if found is None:
        raise ContextNotFound(f"context not found: {context}")
    context_id, context_path = found
    if is_archived_project(context_path) and not force:
        rel = rel_from_root(context_path)
        raise ArchivedProject(
            f"project is archived: {rel}\n"
            "Unarchive first, or pass --force for historical follow-up:\n"
            f"  python3 system/engines/cli.py unarchive-project {rel}"
        )

    moment = now()
    if layout.version() == "v1":
        sessions_dir = layout.store_for(SESSION_TYPE)
        if sessions_dir is None:
            raise NoSessionPlace("no home declared for sessions (a directory field of items with content_type session)")
        slug = layout.context_slug(context_id)
        folder_name = next_session_id(sessions_dir, f"{slug}.{moment.strftime('%Y-%m-%d')}")
        name = f"Session {folder_name.removeprefix(slug + '.')}"
        membership = "in: " + yaml.safe_dump([context_id], default_flow_style=True, allow_unicode=True).strip()
        created_at = moment.isoformat()
    else:
        sessions_dir = declared_session_dir(context_path)
        if sessions_dir is None:
            raise NoSessionPlace(
                f"{context_id} declares no session collection; on this layout a session needs a project.\n"
                "Name a project: new-session <project> \"<goal>\""
            )
        utc = moment.astimezone(timezone.utc)
        folder_name = next_session_id(sessions_dir, utc.strftime("%Y-%m-%d"))
        name = f"Session {folder_name}"
        membership = f"main_instance: {rel_from_root(context_path)}"
        created_at = utc.isoformat()

    sessions_dir.mkdir(parents=True, exist_ok=True)
    session_dir = sessions_dir / folder_name
    session_dir.mkdir()
    files = {
        "instance.yaml": session_instance(
            session_id=f"session.{folder_name}",
            name=name,
            membership=membership,
            goal=goal,
            workflow_id=workflow_id,
            created_at=created_at,
            task_id=task_id,
            target=target,
            host_thread=host_thread,
        ),
        **session_files(goal, input_text),
    }
    for filename, content in files.items():
        (session_dir / filename).write_text(content, encoding="utf-8")

    layout.refresh_items(context_id)
    return session_dir


_TOP_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*):")


def set_session_field(session_dir: Path, key: str, value: str) -> None:
    """Set one top-level scalar in a session's instance.yaml, keeping every other line as it is.

    An existing `key:` line is replaced; otherwise the line goes before
    `created_at:` (or before `fields:`, or at the end). For `host_thread`,
    written once the chat host returns its thread id.
    """
    if not re.fullmatch(r"[A-Za-z_][\w-]*", key or ""):
        raise ValueError(f"not a field name: {key!r}")
    value = _check_scalar(key, value)
    if value is None:
        raise ValueError(f"{key} needs a value")
    path = Path(session_dir) / "instance.yaml"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    line = f"{key}: {yaml_scalar(value)}\n"
    top = [(i, m.group(1)) for i, text in enumerate(lines) if (m := _TOP_KEY_RE.match(text))]
    for index, name in top:
        if name == key:
            end = next((j for j, _ in top if j > index), len(lines))
            lines[index:end] = [line]
            break
    else:
        before = next((i for i, name in top if name == "created_at"), None)
        if before is None:
            before = next((i for i, name in top if name == "fields"), len(lines))
        if before == len(lines) and lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.insert(before, line)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(lines), encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a new Jah session.")
    parser.add_argument(
        "context",
        metavar="context",
        help="a context id (project.jah, personal.main), a project name (jah), or a path (users/<id>/projects/jah)",
    )
    parser.add_argument("goal", help="Session goal")
    parser.add_argument(
        "--workflow-id",
        help="Explicit workflow id to invoke, e.g. workflow.us_taxes.tax_filing",
    )
    parser.add_argument("--task-id", help="Linked task id, e.g. task.jah.my_task")
    parser.add_argument(
        "--target",
        help="Address the session works on, e.g. page.issue-0-thoughts#^k3f9",
    )
    parser.add_argument(
        "--host-thread",
        help="The chat host's thread or session id (a Codex thread, a Claude Code session)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow creating a session on an archived project",
    )
    args = parser.parse_args()

    try:
        session_dir = create_session(
            args.context,
            args.goal,
            task_id=args.task_id,
            target=args.target,
            host_thread=args.host_thread,
            workflow_id=args.workflow_id,
            force=args.force,
        )
    except SessionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(rel_from_root(session_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
