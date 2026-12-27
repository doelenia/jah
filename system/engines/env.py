#!/usr/bin/env python3
"""Shared path and registry resolution for Jah system engines."""

from __future__ import annotations

import hashlib
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

# libyaml's safe loader when PyYAML has it; the same documents, about four times faster.
_SafeLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _yaml_text(text: str) -> Any:
    return yaml.load(text, Loader=_SafeLoader)  # a safe loader: plain data only


def repo_root() -> Path:
    """Jah root (directory that contains jah.yaml).

    `JAH_ROOT`, when set, names the data root (resolved, since callers use
    `relative_to(repo_root())` on resolved paths). Code still loads from this
    checkout. Otherwise derived from this file, not cwd or /Users/….
    """
    override = os.environ.get("JAH_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def now() -> datetime:
    """The current time, aware of its offset.

    `JAH_NOW` (ISO 8601), when set, is returned instead of the clock, so tests
    and fixtures can say what "today" is. A value without an offset is read as
    local time.
    """
    raw = os.environ.get("JAH_NOW")
    if not raw:
        return datetime.now().astimezone()
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        value = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"JAH_NOW is not an ISO 8601 time: {raw!r}") from exc
    if value.tzinfo is None:
        value = value.astimezone()
    return value


def agent_dir() -> Path:
    return repo_root() / "system" / "agent"


def jah_config_path() -> Path:
    return repo_root() / "jah.yaml"


def load_jah_config() -> dict[str, Any]:
    path = jah_config_path()
    if not path.is_file():
        _fail_uninitialized()
    data = _yaml_text(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def active_principal() -> str:
    config = load_jah_config()
    principal = config.get("active_principal")
    if not principal:
        print(
            "Error: jah.yaml missing active_principal. Run: python3 system/release/scripts/init_jah.py <id>",
            file=sys.stderr,
        )
        sys.exit(1)
    return str(principal)


def principal_root(principal: str | None = None) -> Path:
    pid = principal or active_principal()
    return repo_root() / "users" / pid


def registry_path(principal: str | None = None) -> Path:
    """The principal's registry, found through declarations (`layout.registry_file`)."""
    import layout

    return layout.registry_file(principal=principal)


def load_registry(principal: str | None = None) -> dict[str, Any]:
    path = registry_path(principal)
    if not path.is_file():
        print(f"Error: registry not found: {path}", file=sys.stderr)
        sys.exit(1)
    data = _yaml_text(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def resolve_type_key(type_name: str, registry: dict[str, Any] | None = None) -> str:
    reg = registry or load_registry()
    aliases = reg.get("aliases") or {}
    if type_name in aliases:
        return str(aliases[type_name])
    types = reg.get("types") or {}
    if type_name in types:
        return type_name
    for key, entry in types.items():
        if isinstance(entry, dict) and entry.get("id") == f"type.{type_name}":
            return key
    return type_name


def type_dir(type_name: str, principal: str | None = None) -> Path | None:
    """A registered type's package folder: its registry `path`, read from the registry file's folder."""
    import layout

    reg = load_registry(principal)
    key = resolve_type_key(type_name, reg)
    types = reg.get("types") or {}
    entry = types.get(key)
    if not isinstance(entry, dict):
        return None
    rel = entry.get("path")
    if not rel:
        return None
    return layout.registry_file(principal=principal).parent / str(rel)


def extends_chain(type_name: str, principal: str | None = None) -> list[str]:
    reg = load_registry(principal)
    types = reg.get("types") or {}
    chain: list[str] = []
    key = resolve_type_key(type_name, reg)
    seen: set[str] = set()
    while key and key not in seen:
        seen.add(key)
        chain.append(key)
        entry = types.get(key)
        if not isinstance(entry, dict):
            break
        parent = entry.get("extends")
        if not parent:
            break
        key = str(parent)
    return list(reversed(chain))


def type_yaml_paths(type_name: str, principal: str | None = None) -> list[Path]:
    paths = []
    for key in extends_chain(type_name, principal):
        tdir = type_dir(key, principal)
        if tdir and (tdir / "type.yaml").is_file():
            paths.append(tdir / "type.yaml")
    return paths


def type_readme_paths(type_name: str, principal: str | None = None) -> list[Path]:
    paths = []
    for key in extends_chain(type_name, principal):
        tdir = type_dir(key, principal)
        if tdir and (tdir / "README.md").is_file():
            paths.append(tdir / "README.md")
    return paths


def all_registry_type_names(principal: str | None = None) -> list[str]:
    reg = load_registry(principal)
    return sorted((reg.get("types") or {}).keys())


def _load_instance_yaml(path: Path) -> dict[str, Any]:
    instance = path / "instance.yaml" if path.is_dir() else path
    if not instance.is_file():
        return {}
    data = _yaml_text(instance.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def is_project_instance(path: Path) -> bool:
    t = str(_load_instance_yaml(path).get("type") or "")
    return t in ("project", "type.project")


def is_project_archive_container(path: Path) -> bool:
    data = _load_instance_yaml(path)
    return str(data.get("kind") or "") == "project_archive"


def project_archive_path(principal: str | None = None) -> Path:
    """Declared archive container of the principal's projects directory (kind: project_archive).

    The projects directory is the principal's `projects` field; its archive is
    the field whose `kind` is `project_archive` (else the field `archive`),
    `archive/` when neither is declared.
    """
    import layout

    proot = principal_root(principal)
    projects = layout.field_path(proot, "projects") or proot / "projects"
    fields = _load_instance_yaml(projects).get("fields")
    fields = fields if isinstance(fields, dict) else {}
    storage = "archive/"
    chosen = None
    for spec in fields.values():
        if isinstance(spec, dict) and str(spec.get("kind") or "") == "project_archive" and spec.get("storage"):
            chosen = spec
            break
    if chosen is None and isinstance(fields.get("archive"), dict) and fields["archive"].get("storage"):
        chosen = fields["archive"]
    if chosen is not None:
        storage = str(chosen["storage"])
    return (projects / storage.rstrip("/")).resolve()


def project_name_candidates(name: str) -> list[str]:
    raw = name.strip().removeprefix("project.")
    variants = [raw, raw.replace("_", "-"), raw.replace("-", "_")]
    seen: list[str] = []
    for item in variants:
        if item and item not in seen:
            seen.append(item)
    return seen


def find_project_path(
    name_or_path: str,
    principal: str | None = None,
    *,
    include_archived: bool = True,
) -> Path | None:
    """Resolve a project folder from a path, folder name, or project id.

    Only returns folders whose instance.yaml type is project — never the
    project-archive container (type: directory, kind: project_archive).
    Names and ids resolve through the declared contexts (`layout.contexts`),
    at any depth, active before archived, accepting today's variants
    (`-`/`_`, the `project.` prefix).
    """
    import layout

    raw = name_or_path.strip().replace("\\", "/").rstrip("/")
    if not raw:
        return None

    root = repo_root()
    direct = Path(raw) if Path(raw).is_absolute() else root / raw
    if (direct / "instance.yaml").is_file():
        resolved = direct.resolve()
        if not is_project_instance(resolved):
            return None
        if not include_archived and is_archived_project(resolved):
            return None
        return resolved

    projects = [
        (cid, path) for cid, path in layout.contexts()
        if is_project_instance(path)
    ]
    active = [(cid, path) for cid, path in projects if not is_archived_project(path)]
    archived = [(cid, path) for cid, path in projects if is_archived_project(path)]
    groups = [active, archived] if include_archived else [active]
    name = Path(raw).name
    for folder in project_name_candidates(name):
        for group in groups:
            for cid, path in group:
                if path.name == folder or cid == f"project.{folder}":
                    return path.resolve()
    return None


def is_archived_project(project_path: Path) -> bool:
    if not is_project_instance(project_path):
        return False
    data = _load_instance_yaml(project_path)
    if str(data.get("status") or "").lower() == "archived":
        return True
    try:
        project_path.resolve().relative_to(project_archive_path())
    except ValueError:
        return False
    return True


def machine_dir(principal: str | None = None) -> Path:
    """This machine's state folder for this Jah and principal, outside the repo (and iCloud).

    `$JAH_STATE/<principal>-<hash>/` when `JAH_STATE` is set, else
    `~/.jah/<principal>-<hash>/`, where `<hash>` is the first 8 hex digits of
    the SHA-256 of the resolved Jah root, so a fixture copy or a clone never
    shares the real daemon's folder. The folder is not created here.
    """
    pid = principal or active_principal()
    digest = hashlib.sha256(str(repo_root().resolve()).encode("utf-8")).hexdigest()[:8]
    base = os.environ.get("JAH_STATE")
    parent = Path(base).expanduser() if base else Path.home() / ".jah"
    return parent / f"{pid}-{digest}"


def _fail_uninitialized() -> None:
    print(
        "Error: jah.yaml not found. See system/bootstrap/SETUP.md or run:\n"
        "  python3 system/release/scripts/init_jah.py <principal-id>",
        file=sys.stderr,
    )
    sys.exit(1)
