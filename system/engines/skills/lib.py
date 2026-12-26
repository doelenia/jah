#!/usr/bin/env python3
"""Find and read skills, through declarations only (`layout`), on either layout.

A skill is a folder with Jah's `instance.yaml` (type `skill`), `SKILL.md` (the
Agent Skills body) and `check.md` (the transfer test). Skills are found in:

- every collection of `skill` (`layout.collections("skill")`): the home
  `setup/skills/` first, then any other declared collection;
- the type packages (`layout.types_root()`): the folder a package declares for
  skills, through the `type_package` schema's fields whose `content_type` is
  `skill` or the package's own `instance.yaml` fields (as compile does for a
  package's workflows).

Nothing here writes. Ids are `skill.<name>`, with `<name>` the folder name.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

import env
import layout

SKILL_FILE = "SKILL.md"
CHECK_FILE = "check.md"
RESOURCE_DIRS = ("references", "scripts", "assets")
STATUSES = ("active", "draft", "deprecated")
SKILL_TYPE = "skill"
ID_PREFIX = "skill."

# Agent Skills (https://agentskills.io/specification): the frontmatter keys and their limits.
REQUIRED_KEYS = ("name", "description")
OPTIONAL_KEYS = ("license", "compatibility", "metadata", "allowed-tools")
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
NAME_MAX = 64
DESCRIPTION_MAX = 1024
COMPATIBILITY_MAX = 500

_SafeLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


@dataclass
class Skill:
    """One skill folder: its record (`data`, from instance.yaml) and where it was found."""

    path: Path
    data: dict
    source: str  # "collection" (the home or another declared collection) or "type:<package folder>"
    frontmatter: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def id(self) -> str:
        value = self.data.get("id")
        return str(value) if value else f"{ID_PREFIX}{self.name}"

    @property
    def status(self) -> str:
        return str(self.data.get("status") or "active")

    @property
    def active(self) -> bool:
        return self.status == "active"

    @property
    def description(self) -> str:
        value = self.frontmatter.get("description")
        return " ".join(str(value).split()) if value else ""

    @property
    def way(self) -> str:
        return " ".join(str(self.data.get("way") or "").split())

    @property
    def domain(self) -> str:
        return " ".join(str(self.data.get("domain") or "").split())

    @property
    def skill_file(self) -> Path:
        return self.path / SKILL_FILE

    @property
    def check_file(self) -> Path:
        return self.path / CHECK_FILE


# ---------------------------------------------------------------- reading


def read_yaml(path: Path) -> dict:
    """A YAML mapping from a file, or {} when it is missing, unreadable or not a mapping."""
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_SafeLoader)
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def split_frontmatter(text: str) -> tuple[dict | None, str, str | None]:
    """(frontmatter, body, error) of a markdown text. frontmatter is None when there is none."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None, text, None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            raw = "".join(lines[1:index])
            body = "".join(lines[index + 1:])
            try:
                data = yaml.load(raw, Loader=_SafeLoader) if raw.strip() else {}
            except yaml.YAMLError as exc:
                return None, body, f"frontmatter is not valid YAML ({str(exc).splitlines()[0]})"
            if data is None:
                data = {}
            if not isinstance(data, dict):
                return None, body, "frontmatter is not a mapping"
            return data, body, None
    return None, text, "frontmatter has no closing ---"


def read_frontmatter(path: Path) -> dict:
    """SKILL.md's frontmatter, or {}."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    data, _, _ = split_frontmatter(text)
    return data or {}


def ids(value: object) -> list[str]:
    """A list-ish field (a list, a map's keys, or one string) as strings."""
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
        if isinstance(item, (str, int, float)) and str(item).strip() and str(item).strip() not in out:
            out.append(str(item).strip())
    return out


def rel(path: Path) -> str:
    """A path from the Jah root, as compiled context writes it."""
    root = env.repo_root()
    for candidate in (path, path.resolve() if path.exists() else path):
        try:
            return candidate.relative_to(root).as_posix()
        except ValueError:
            continue
    return Path(os.path.relpath(path, root)).as_posix()


# ---------------------------------------------------------------- types


class _Types:
    """The registry read once: type chains, for `type: skill` and its subtypes."""

    def __init__(self) -> None:
        self.registry = read_yaml(layout.registry_file())
        types = self.registry.get("types")
        self.types = types if isinstance(types, dict) else {}
        aliases = self.registry.get("aliases")
        self.aliases = aliases if isinstance(aliases, dict) else {}
        self._chains: dict[str, list[str]] = {}

    def key(self, name: object) -> str:
        text = str(name or "").strip()
        text = text.removeprefix("type.") if text != "type" else text
        if text in self.aliases:
            return str(self.aliases[text]).removeprefix("type.")
        if text in self.types:
            return text
        for key, entry in self.types.items():
            if isinstance(entry, dict) and entry.get("id") == f"type.{text}":
                return str(key)
        return text

    def chain(self, name: object) -> list[str]:
        key = self.key(name)
        if key not in self._chains:
            out: list[str] = []
            cur = key
            while cur and cur not in out:
                out.append(cur)
                entry = self.types.get(cur)
                if not isinstance(entry, dict) or not entry.get("extends"):
                    break
                cur = self.key(entry["extends"])
            self._chains[key] = out
        return self._chains[key]

    def is_skill(self, name: object) -> bool:
        return bool(name) and SKILL_TYPE in self.chain(name)


def _storages(fields: object, wanted: str, types: _Types) -> list[str]:
    """Storage folders of the fields whose content_type is `wanted` (or a subtype)."""
    out: list[str] = []
    if not isinstance(fields, dict):
        return out
    for spec in fields.values():
        if not isinstance(spec, dict) or not spec.get("content_type"):
            continue
        if wanted not in types.chain(spec["content_type"]):
            continue
        storage = str(spec.get("storage") or "").strip().strip("/")
        if storage and ".." not in storage.split("/") and storage not in out:
            out.append(storage)
    return out


def type_package_dirs(content_type: str, types: _Types | None = None) -> list[tuple[str, Path]]:
    """(package folder name, folder) of each type package's folder for `content_type` that exists:
    the storage of the `type_package` schema's fields with that content_type, and of the package's
    own `instance.yaml` fields with it."""
    types = types or _Types()
    root = layout.types_root()
    if not root.is_dir():
        return []
    schema: list[str] = []
    for path in env.type_yaml_paths("type_package"):
        for storage in _storages(read_yaml(path).get("fields"), content_type, types):
            if storage not in schema:
                schema.append(storage)
    out: list[tuple[str, Path]] = []
    try:
        packages = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return out
    for package in packages:
        own = _storages(read_yaml(package / "instance.yaml").get("fields"), content_type, types)
        for storage in schema + [s for s in own if s not in schema]:
            folder = package / storage
            if folder.is_dir():
                out.append((package.name, folder))
    return out


def type_package_skill_dirs(types: _Types | None = None) -> list[tuple[str, Path]]:
    """(package folder name, folder) of each type package's declared skills folder that exists."""
    return type_package_dirs(SKILL_TYPE, types)


# ---------------------------------------------------------------- finding


def skill_collections(types: _Types | None = None) -> list[tuple[str, Path]]:
    """(source, folder) of every place skills live: the collections of `skill`, then type packages."""
    types = types or _Types()
    out: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for folder in layout.collections(SKILL_TYPE):
        key = os.path.normpath(os.fspath(folder))
        if key not in seen:
            seen.add(key)
            out.append(("collection", folder))
    for package, folder in type_package_skill_dirs(types):
        key = os.path.normpath(os.fspath(folder))
        if key not in seen:
            seen.add(key)
            out.append((f"type:{package}", folder))
    return out


def _children(folder: Path) -> list[Path]:
    try:
        return sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")
                      and p.name not in layout.PRUNED_NAMES)
    except OSError:
        return []


def find_skills(types: _Types | None = None) -> list[Skill]:
    """Every skill folder (`<collection>/<name>/instance.yaml` with type skill), in collection order."""
    types = types or _Types()
    out: list[Skill] = []
    seen: set[str] = set()
    for source, folder in skill_collections(types):
        for child in _children(folder):
            inst = child / "instance.yaml"
            if not inst.is_file():
                continue
            data = read_yaml(inst)
            if not types.is_skill(data.get("type")):
                continue
            key = os.path.normpath(os.fspath(child))
            if key in seen:
                continue
            seen.add(key)
            out.append(Skill(child, data, source, read_frontmatter(child / SKILL_FILE)))
    return out


def loose_folders(types: _Types | None = None) -> list[Path]:
    """Folders in a skill collection with a SKILL.md and no instance.yaml (an Agent Skills folder
    not yet recorded as a Jah skill)."""
    types = types or _Types()
    out: list[Path] = []
    for _, folder in skill_collections(types):
        for child in _children(folder):
            if (child / SKILL_FILE).is_file() and not (child / "instance.yaml").is_file():
                out.append(child)
    return out


def index(skills: list[Skill]) -> dict[str, Skill]:
    """Skills by id and by bare name (the first found wins; validate-skills reports repeats)."""
    out: dict[str, Skill] = {}
    for skill in skills:
        out.setdefault(skill.id, skill)
    for skill in skills:
        out.setdefault(f"{ID_PREFIX}{skill.name}", skill)
        out.setdefault(skill.name, skill)
    return out


def lookup(ref: str, skills: list[Skill] | None = None) -> Skill | None:
    """A skill by id (`skill.<name>`), bare name, or folder path (from the Jah root, the principal root,
    or absolute)."""
    text = str(ref or "").strip().rstrip("/")
    if not text:
        return None
    skills = skills if skills is not None else find_skills()
    found = index(skills).get(text)
    if found is not None:
        return found
    given = Path(text).expanduser()
    tries = [given] if given.is_absolute() else [env.repo_root() / given, env.principal_root() / given]
    for cand in tries:
        for skill in skills:
            if os.path.normpath(os.fspath(cand)) == os.path.normpath(os.fspath(skill.path)):
                return skill
    return None


def resources(skill: Skill) -> list[Path]:
    """Files under the skill's references/, scripts/ and assets/, sorted."""
    out: list[Path] = []
    for name in RESOURCE_DIRS:
        folder = skill.path / name
        if not folder.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in layout.PRUNED_NAMES)
            for fname in sorted(filenames):
                if not fname.startswith("."):
                    out.append(Path(dirpath) / fname)
    return out
