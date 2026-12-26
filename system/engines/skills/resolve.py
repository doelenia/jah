#!/usr/bin/env python3
"""Resolve skills for a session, and print one skill (`resolve-skill`).

`skill_sections` gives the bodies of the two compiled-context sections that
follow Available Workflows (J13 writes the `##` headings):

- **Resolved Skills:** the full `SKILL.md` of each skill named in the session's
  `skills` field or in an invoked workflow's `skills` field. Naming a skill is
  explicit, so scope does not filter it; only active skills load.
- **Available Skills:** name, way and description of the other active skills
  that are in scope for the session's context (`layout.in_scope`) and are
  relevant to it, at most `AVAILABLE_LIMIT`. Relevant: the goal or the input
  matches the skill, or its `applies_to` names an invoked workflow, the
  session's `target_type` or an invoked workflow's `operates_on`.

This module never imports `context.compile` at load: compile imports it lazily,
and a cycle would read there as "not installed".

    python3 system/engines/cli.py resolve-skill <id> [--all] [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import layout
from skills import lib

RESOLVED = "Resolved Skills"
AVAILABLE = "Available Skills"
AVAILABLE_LIMIT = 8
NONE_NAMED = "*No skill named. List skill ids in the session's or the invoked workflow's `skills` field.*\n"
NONE_AVAILABLE = "*No other active skills in scope matched the session goal.*\n"


# ---------------------------------------------------------------- matching


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{4,}", text.lower()))


def matches_goal(skill: lib.Skill, goal: str, input_text: str) -> bool:
    """compile's goal matcher, applied to a skill's id, name, domain, way and description.

    True when one of them appears in the goal or input, or when a word of five
    or more letters from the goal or input appears in one of them.
    """
    haystack = f"{goal} {input_text}".lower()
    needles = [
        skill.id.lower(),
        skill.name.lower(),
        skill.name.replace("-", " ").lower(),
        str(skill.data.get("name") or "").lower(),
        skill.domain.lower(),
        skill.way.lower(),
        skill.description.lower(),
    ]
    if any(n and n in haystack for n in needles):
        return True
    blob = " ".join(needles)
    return any(t in blob for t in _tokens(f"{goal} {input_text}") if len(t) >= 5)


def _named(doc: dict, invoked_workflows: list[dict]) -> list[tuple[str, str]]:
    """(skill ref, who names it), the session first, then each invoked workflow, without repeats."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for ref in lib.ids(doc.get("skills")):
        if ref not in seen:
            seen.add(ref)
            out.append((ref, "the session"))
    for wf in invoked_workflows or []:
        if not isinstance(wf, dict):
            continue
        who = str(wf.get("id") or (wf["_path"].name if isinstance(wf.get("_path"), Path) else "a workflow"))
        for ref in lib.ids(wf.get("skills")):
            if ref not in seen:
                seen.add(ref)
                out.append((ref, who))
    return out


def _cell(text: str) -> str:
    return " ".join(str(text or "").split()).replace("|", "/") or "—"


# ---------------------------------------------------------------- rendering


def render_skill(skill: lib.Skill, named_by: str | None = None) -> str:
    """A skill in full: a meta line, then its SKILL.md as it is, then its check and resources."""
    meta = [f"**path:** `{lib.rel(skill.path)}`"]
    if skill.way:
        meta.append(f"**way:** {skill.way}")
    if skill.domain:
        meta.append(f"**domain:** {skill.domain}")
    if named_by:
        meta.append(f"**named by:** {named_by}")
    parts = [f"### {skill.id}", "", " | ".join(meta), ""]
    try:
        body = skill.skill_file.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        body = f"*(missing: {lib.rel(skill.skill_file)})*"
    parts += [body, ""]
    extra = []
    if skill.check_file.is_file():
        extra.append(f"- check: `{lib.rel(skill.check_file)}` (test the work against it before finishing)")
    files = lib.resources(skill)
    if files:
        extra.append("- references, read only when needed: " + ", ".join(f"`{lib.rel(p)}`" for p in files))
    if extra:
        parts += extra + [""]
    return "\n".join(parts) + "\n"


def compile_resolved(named: list[tuple[str, str]], skills: list[lib.Skill]) -> tuple[str, list[lib.Skill]]:
    if not named:
        return NONE_NAMED, []
    found: list[lib.Skill] = []
    parts: list[str] = []
    notes: list[str] = []
    for ref, who in named:
        skill = lib.lookup(ref, skills)
        if skill is None:
            notes.append(f"- `{ref}` (named by {who}) does not resolve to a skill.")
            continue
        if any(s is skill for s in found):
            continue
        if not skill.active:
            notes.append(f"- `{skill.id}` (named by {who}) is {skill.status}: only active skills load.")
            continue
        found.append(skill)
        parts.append(render_skill(skill, who))
    if notes:
        parts.append("\n".join(notes) + "\n")
    return "\n".join(parts).rstrip("\n") + "\n", found


def compile_available(skills: list[lib.Skill]) -> str:
    if not skills:
        return NONE_AVAILABLE
    lines = [
        "Load one when the work calls for it: `python3 system/engines/cli.py resolve-skill <id>`.",
        "",
        "| id | way | description |",
        "|----|-----|-------------|",
    ]
    for skill in skills:
        lines.append(f"| {skill.id} | {_cell(skill.way)} | {_cell(skill.description)} |")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the contract with compile (J13)


def available_skills(
    context_id: str,
    doc: dict,
    invoked_workflows: list[dict],
    goal: str,
    input_text: str,
    skills: list[lib.Skill],
    exclude: list[lib.Skill] | None = None,
    limit: int = AVAILABLE_LIMIT,
) -> list[lib.Skill]:
    """Active skills in scope for the context and relevant to the session, the context's own first."""
    hints = {str(doc.get("target_type") or "")}
    for wf in invoked_workflows or []:
        if isinstance(wf, dict):
            hints.add(str(wf.get("id") or ""))
            hints.add(str(wf.get("operates_on") or ""))
    hints.discard("")
    skip = {id(s) for s in exclude or []}
    pointed: list[lib.Skill] = []
    own: list[lib.Skill] = []
    others: list[lib.Skill] = []
    for skill in skills:
        if id(skill) in skip or not skill.active:
            continue
        hit = bool(hints & set(lib.ids(skill.data.get("applies_to"))))
        if not hit and not matches_goal(skill, goal, input_text):
            continue
        if not layout.in_scope(dict(skill.data), context_id, skill.path):
            continue
        if hit:
            pointed.append(skill)
        elif context_id in layout.membership(dict(skill.data), skill.path):
            own.append(skill)
        else:
            others.append(skill)
    return (pointed + own + others)[:limit]


def skill_sections(session_path: Path, invoked_workflows: list[dict], goal: str, input_text: str) -> dict[str, str]:
    """The bodies of Resolved Skills and Available Skills for a session (no `##` headings).

    `invoked_workflows` is the list of workflow dicts compile builds, each with `_path`.
    """
    ctx = layout.session_context(Path(session_path))
    doc = ctx.doc if isinstance(ctx.doc, dict) else {}
    skills = lib.find_skills()
    resolved_text, resolved = compile_resolved(_named(doc, invoked_workflows), skills)
    available = available_skills(ctx.context_id, doc, invoked_workflows, goal, input_text, skills, exclude=resolved)
    return {RESOLVED: resolved_text, AVAILABLE: compile_available(available)}


# ---------------------------------------------------------------- resolve-skill


def describe(skill: lib.Skill) -> dict:
    return {
        "id": skill.id,
        "name": skill.name,
        "status": skill.status,
        "way": skill.way,
        "domain": skill.domain,
        "description": skill.description,
        "path": lib.rel(skill.path),
        "skill": lib.rel(skill.skill_file),
        "check": lib.rel(skill.check_file) if skill.check_file.is_file() else None,
        "references": [lib.rel(p) for p in lib.resources(skill)],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Print a skill's SKILL.md and list its check and references.",
    )
    parser.add_argument("skill", help="skill id (skill.<name>), its name, or its folder")
    parser.add_argument("--all", action="store_true", help="also print a draft or deprecated skill")
    parser.add_argument("--json", action="store_true", help="print the skill's record as JSON, with the SKILL.md text")
    args = parser.parse_args()

    skill = lib.lookup(args.skill)
    if skill is None:
        print(f"Error: no skill {args.skill!r}. `validate-skills` lists the skills Jah finds.", file=sys.stderr)
        return 1
    if not skill.active and not args.all:
        print(f"Error: {skill.id} is {skill.status}: only active skills resolve (--all prints it anyway).",
              file=sys.stderr)
        return 1
    if args.json:
        record = describe(skill)
        try:
            record["text"] = skill.skill_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            record["text"] = None
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0
    print(render_skill(skill), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
