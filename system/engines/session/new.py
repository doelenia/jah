#!/usr/bin/env python3
"""Create a new Jah session folder.

    new-session <context> <goal> [--workflow-id …] [--force]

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
) -> str:
    workflow_id_line = f"workflow_id: {yaml_scalar(workflow_id)}\n" if workflow_id else ""
    return f"""id: {session_id}
type: session
name: {name}
status: created
{membership}
goal: {yaml_scalar(goal)}
{workflow_id_line}created_at: "{created_at}"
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


def session_files(goal: str) -> dict[str, str]:
    return {
        "input.md": f"# Session Input\n\n{goal}\n",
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
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow creating a session on an archived project",
    )
    args = parser.parse_args()

    container = archive_container_named(args.context)
    if container is not None:
        rel = rel_from_root(container)
        print(
            f"Error: {rel} is the project archive container "
            "(type: directory, kind: project_archive), not a project.\n"
            "Pick an archived project inside it, e.g. "
            f"{rel}/<name>, or unarchive first.",
            file=sys.stderr,
        )
        return 1
    found = layout.resolve_context(args.context)
    if found is None:
        print(f"Error: context not found: {args.context}", file=sys.stderr)
        return 1
    context_id, context_path = found
    if is_archived_project(context_path) and not args.force:
        rel = rel_from_root(context_path)
        print(
            f"Error: project is archived: {rel}\n"
            "Unarchive first, or pass --force for historical follow-up:\n"
            f"  python3 system/engines/cli.py unarchive-project {rel}",
            file=sys.stderr,
        )
        return 1

    moment = now()
    if layout.version() == "v1":
        sessions_dir = layout.store_for(SESSION_TYPE)
        if sessions_dir is None:
            print("Error: no home declared for sessions (a directory field of items with content_type session)",
                  file=sys.stderr)
            return 1
        slug = layout.context_slug(context_id)
        folder_name = next_session_id(sessions_dir, f"{slug}.{moment.strftime('%Y-%m-%d')}")
        name = f"Session {folder_name.removeprefix(slug + '.')}"
        membership = "in: " + yaml.safe_dump([context_id], default_flow_style=True, allow_unicode=True).strip()
        created_at = moment.isoformat()
    else:
        sessions_dir = declared_session_dir(context_path)
        if sessions_dir is None:
            print(
                f"Error: {context_id} declares no session collection; on this layout a session needs a project.\n"
                "Name a project: new-session <project> \"<goal>\"",
                file=sys.stderr,
            )
            return 1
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
            goal=args.goal,
            workflow_id=args.workflow_id,
            created_at=created_at,
        ),
        **session_files(args.goal),
    }
    for filename, content in files.items():
        (session_dir / filename).write_text(content, encoding="utf-8")

    layout.refresh_items(context_id)
    print(rel_from_root(session_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
