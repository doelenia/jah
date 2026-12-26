#!/usr/bin/env python3
"""Validate skills (`validate-skills`). Warn-only, read-only.

For every skill Jah finds (`skills.lib.find_skills`, through `layout`):

- **Agent Skills validity** (https://agentskills.io/specification): `SKILL.md`
  exists with frontmatter; `name` is the folder name, 1-64 lowercase letters,
  digits and single hyphens; `description` is 1-1024 characters; no keys
  beyond the standard's (`name`, `description`, `license`, `compatibility`,
  `metadata`, `allowed-tools`); `metadata` maps strings to strings;
  `compatibility` is at most 500 characters.
- **Jah's record:** `instance.yaml` has `id: skill.<folder>`, a known
  `status`, a `domain` and a `way`; `check.md` exists.
- **Portability** (the skill type's README): outside `instance.yaml`, no path
  under `users/`, no context id, no `jah:` link, no path of this Jah, and no
  line of the principal's profile or preferences.
- **Unique names** across every place skills live (export links them by name).
- **References:** every `skills` id in a workflow or a session resolves, and
  every `offers` id names a workflow.

A folder in a skill collection with a `SKILL.md` and no `instance.yaml` is
reported too: an Agent Skills folder not yet recorded as a Jah skill.

    python3 system/engines/cli.py validate-skills
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import env
import layout
from skills import lib

TEXT_SUFFIXES = frozenset({
    "", ".md", ".markdown", ".txt", ".yaml", ".yml", ".json", ".toml", ".csv", ".html",
    ".sh", ".zsh", ".bash", ".py", ".js", ".mjs", ".cjs", ".ts",
})
SCAN_LIMIT = 2 * 1024 * 1024
USERS_PATH = re.compile(r"(?:^|[^A-Za-z0-9_.-])(users/[A-Za-z0-9_.-]+)")
JAH_LINK = re.compile(r"\bjah:[A-Za-z]")
PRIVATE_LINE_MIN = 40  # a profile or preference line this long, found verbatim in a skill, is private text


def _folders_with_instance(folder: Path) -> list[Path]:
    try:
        return sorted(p for p in folder.iterdir()
                      if p.is_dir() and not p.name.startswith(".") and (p / "instance.yaml").is_file())
    except OSError:
        return []


def _instances_of(type_key: str, types: "lib._Types") -> list[tuple[Path, dict]]:
    """(folder, instance.yaml) of each folder instance of a type: its collections, then type packages."""
    out: list[tuple[Path, dict]] = []
    seen: set[str] = set()
    folders = list(layout.collections(type_key)) + [f for _, f in lib.type_package_dirs(type_key, types)]
    for folder in folders:
        for child in _folders_with_instance(folder):
            key = os.path.normpath(os.fspath(child))
            if key in seen:
                continue
            seen.add(key)
            data = lib.read_yaml(child / "instance.yaml")
            if type_key in types.chain(data.get("type")):
                out.append((child, data))
    return out


def _text_files(skill: lib.Skill) -> list[Path]:
    """The skill's portable text: SKILL.md, check.md, and the text files of its resource folders."""
    out = [p for p in (skill.skill_file, skill.check_file) if p.is_file()]
    for path in lib.resources(skill):
        try:
            if path.suffix.lower() in TEXT_SUFFIXES and path.stat().st_size <= SCAN_LIMIT:
                out.append(path)
        except OSError:
            continue
    return out


def _private_lines() -> list[str]:
    """Distinctive lines of the principal's profile and preferences (each at least PRIVATE_LINE_MIN long)."""
    files: list[Path] = []
    personal = layout.field_path(env.principal_root(), "personal")
    if personal is not None:
        profile = layout.field_path(personal, "profile")
        if profile is not None and profile.is_file():
            files.append(profile)
    for folder in layout.collections("preference"):
        for child in _folders_with_instance(folder):
            try:
                files += sorted(p for p in child.iterdir() if p.suffix == ".md" and p.name != "README.md")
            except OSError:
                continue
    out: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        _, body, _ = lib.split_frontmatter(text)
        for raw in body.splitlines():
            line = raw.strip().lstrip("-*>").strip()
            if line.startswith(("#", "|", "```")) or len(line) < PRIVATE_LINE_MIN:
                continue
            if line not in out:
                out.append(line)
    return out


class Validator:
    def __init__(self) -> None:
        self.types = lib._Types()
        self.skills = lib.find_skills(self.types)
        self.issues: list[str] = []
        self.contexts = [cid for cid, _ in layout.contexts()]
        self.context_res = [
            (cid, re.compile(r"(?<![A-Za-z0-9_.-])" + re.escape(cid) + r"(?![A-Za-z0-9_-])")) for cid in self.contexts
        ]
        root = env.repo_root()
        raw_root = os.environ.get("JAH_ROOT")
        self.root_strings = sorted({str(root)} | ({str(Path(raw_root).expanduser())} if raw_root else set()),
                                   key=len, reverse=True)
        self._private: list[str] | None = None

    def warn(self, path: Path, message: str) -> None:
        self.issues.append(f"WARN: {lib.rel(path)}: {message}")

    @property
    def private(self) -> list[str]:
        if self._private is None:
            self._private = _private_lines()
        return self._private

    # -- one skill
    def check_record(self, skill: lib.Skill) -> None:
        inst = skill.path / "instance.yaml"
        data = skill.data
        want = f"{lib.ID_PREFIX}{skill.name}"
        if str(data.get("id") or "") != want:
            self.warn(inst, f"id is {data.get('id')!r}; a skill's id is {want!r} (skill. and its folder name)")
        if skill.status not in lib.STATUSES:
            self.warn(inst, f"status {skill.status!r} is not one of {', '.join(lib.STATUSES)}")
        for key in ("domain", "way"):
            if not str(data.get(key) or "").strip():
                self.warn(inst, f"no {key}")
        if not skill.check_file.is_file():
            self.warn(skill.path, "no check.md (the transfer test)")

    def check_format(self, skill: lib.Skill) -> None:
        path = skill.skill_file
        if not path.is_file():
            self.warn(skill.path, "no SKILL.md")
            return
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            self.warn(path, f"unreadable ({exc})")
            return
        front, body, error = lib.split_frontmatter(text)
        if error:
            self.warn(path, error)
            return
        if front is None:
            self.warn(path, "no frontmatter (name and description are required)")
            return
        for key in lib.REQUIRED_KEYS:
            if not str(front.get(key) or "").strip():
                self.warn(path, f"frontmatter has no {key}")
        for key in front:
            if key not in lib.REQUIRED_KEYS + lib.OPTIONAL_KEYS:
                self.warn(path, f"frontmatter key {key!r} is not in the Agent Skills standard")
        name = front.get("name")
        if name not in (None, ""):
            name = str(name)
            if name != skill.name:
                self.warn(path, f"name {name!r} differs from its folder {skill.name!r}")
            if len(name) > lib.NAME_MAX:
                self.warn(path, f"name is {len(name)} characters (at most {lib.NAME_MAX})")
            if not lib.NAME_RE.match(name):
                self.warn(path, f"name {name!r} must be lowercase letters, digits and single hyphens, "
                                "not starting or ending with a hyphen")
        description = front.get("description")
        if description not in (None, "") and len(str(description)) > lib.DESCRIPTION_MAX:
            self.warn(path, f"description is {len(str(description))} characters (at most {lib.DESCRIPTION_MAX})")
        meta = front.get("metadata")
        if meta is not None and (not isinstance(meta, dict)
                                 or not all(isinstance(k, str) and isinstance(v, str) for k, v in meta.items())):
            self.warn(path, "metadata must map strings to strings")
        compat = front.get("compatibility")
        if compat is not None and len(str(compat)) > lib.COMPATIBILITY_MAX:
            self.warn(path, f"compatibility is {len(str(compat))} characters (at most {lib.COMPATIBILITY_MAX})")
        if not body.strip():
            self.warn(path, "no body after the frontmatter")
        if not lib.NAME_RE.match(skill.name) or len(skill.name) > lib.NAME_MAX:
            self.warn(skill.path, f"folder name {skill.name!r} is not a valid Agent Skills name")

    def check_portable(self, skill: lib.Skill) -> None:
        for path in _text_files(skill):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            found = USERS_PATH.search(text)
            if found:
                self.warn(path, f"names a path under users/ ({found.group(1)}…): keep the principal's files out "
                                "of a skill (only instance.yaml is private)")
            for cid, pattern in self.context_res:
                if pattern.search(text):
                    self.warn(path, f"names the context {cid}: scope goes in instance.yaml (`in`), not in the skill")
            if JAH_LINK.search(text):
                self.warn(path, "has a jah: link, which points at the principal's data")
            for root in self.root_strings:
                if root in text:
                    self.warn(path, "names this Jah's own folder")
                    break
            for line in self.private:
                if line in text:
                    self.warn(path, f"repeats the principal's profile or preferences: {line[:60]!r}")
                    break

    # -- across skills
    def check_unique(self) -> None:
        by_name: dict[str, list[lib.Skill]] = {}
        by_id: dict[str, list[lib.Skill]] = {}
        for skill in self.skills:
            by_name.setdefault(skill.name, []).append(skill)
            by_id.setdefault(skill.id, []).append(skill)
        for name, found in sorted(by_name.items()):
            if len(found) > 1:
                places = ", ".join(lib.rel(s.path) for s in found)
                self.issues.append(f"WARN: skill name {name!r} is not unique: {places}")
        for sid, found in sorted(by_id.items()):
            if len(found) > 1 and len({s.name for s in found}) > 1:
                places = ", ".join(lib.rel(s.path) for s in found)
                self.issues.append(f"WARN: skill id {sid!r} is not unique: {places}")

    def check_references(self) -> None:
        known = lib.index(self.skills)
        workflows = _instances_of("workflow", self.types)
        workflow_ids = {str(d.get("id")) for _, d in workflows if d.get("id")}
        for folder, data in workflows + _instances_of("session", self.types):
            kind = "workflow" if "workflow" in self.types.chain(data.get("type")) else "session"
            for ref in lib.ids(data.get("skills")):
                if ref not in known:
                    self.warn(folder / "instance.yaml", f"{kind} names an unknown skill {ref!r} in `skills`")
        for skill in self.skills:
            for ref in lib.ids(skill.data.get("offers")):
                if ref not in workflow_ids:
                    self.warn(skill.path / "instance.yaml", f"offers an unknown workflow {ref!r}")

    def check_loose(self) -> None:
        for folder in lib.loose_folders(self.types):
            self.warn(folder, "has a SKILL.md but no instance.yaml: not recorded as a Jah skill yet")
        found = {os.path.normpath(os.fspath(s.path)) for s in self.skills}
        for _, collection in lib.skill_collections(self.types):
            for child in _folders_with_instance(collection):
                if os.path.normpath(os.fspath(child)) in found:
                    continue
                inst = child / "instance.yaml"
                data = lib.read_yaml(inst)
                if not data:
                    self.warn(inst, "is not a YAML mapping, so this folder is not read as a skill")
                elif not (child / lib.SKILL_FILE).is_file():
                    continue  # another type's instance; validate-structure judges its placement
                else:
                    self.warn(inst, f"has type {data.get('type')!r}, not skill, beside a SKILL.md")

    def run(self) -> list[str]:
        for skill in self.skills:
            self.check_record(skill)
            self.check_format(skill)
            self.check_portable(skill)
        self.check_unique()
        self.check_references()
        self.check_loose()
        return self.issues


def validate() -> tuple[list[lib.Skill], list[str]]:
    """(skills found, issues): the check `validate-skills` prints."""
    validator = Validator()
    return validator.skills, validator.run()


def main() -> int:
    argparse.ArgumentParser(description="Validate skills: Agent Skills format, portability, unique names, "
                                        "and the skills ids of workflows and sessions.").parse_args()
    skills, issues = validate()
    for msg in issues:
        print(msg)
    active = sum(1 for s in skills if s.active)
    summary = f"{len(skills)} skill(s), {active} active."
    if issues:
        print(f"\n{len(issues)} issue(s) found. {summary}")
        return 1
    print(f"Skill validation passed. {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
