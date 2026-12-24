"""Load and resolve Jah principal rules.

Rules are found through declarations (`layout.collections("rule")`: the rule
home on the new layout, every declared rule collection on the old one), and
which apply in a context follows switch-plan §1.1 through `layout.in_scope`:
personal rules (no membership, or `personal.main`) apply everywhere unless
their `applies_to` names a context; a project's rules apply to its own
sessions; nested contexts do not inherit their parent's.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

import layout
from env import agent_dir, principal_root, repo_root

DEFAULT_PRIORITY = 100
DEFAULT_TRIGGERS = ["session_start"]
VALID_TRIGGERS = frozenset({"session_start", "pre_write", "topic_shift", "pre_approval"})
RULE_TYPE = "rule"
# Never walked into while looking for rule files (as in the id index).
_PRUNED = frozenset({"node_modules", ".next", ".venv", ".git", "__pycache__"})


def load_yaml_file(path: Path) -> dict:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _iter_rule_files(rules_root: Path) -> list[Path]:
    if not rules_root.is_dir():
        return []
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(rules_root):
        if Path(dirpath) != rules_root and ".git" in dirnames + filenames:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in _PRUNED]
        for name in filenames:
            if name.endswith((".yaml", ".yml")) and name != "instance.yaml":
                found.append(Path(dirpath) / name)
    return sorted(found)


def _ids(value: object) -> list[str]:
    """A membership or applies_to value as strings: a list, a map (its keys) or one value."""
    if value is None:
        return []
    items = list(value.keys()) if isinstance(value, dict) else list(value) if isinstance(value, (list, tuple)) else [value]
    return [str(item).strip() for item in items if isinstance(item, (str, int, float)) and str(item).strip()]


def context_of(project_path: Path) -> tuple[str, Path | None]:
    """The declared id of the context at a folder, and the folder (`project.demo`, …).

    Falls back to the folder's own `id`, then to `project.<folder name>` (the
    old derivation), when no context is declared there.
    """
    path = Path(os.path.abspath(project_path))
    for cid, cpath in layout.contexts():
        if cpath == path or (cpath.exists() and path.exists() and cpath.resolve() == path.resolve()):
            return cid, cpath
    own = load_yaml_file(path / "instance.yaml").get("id")
    if isinstance(own, str) and own.strip():
        return own.strip(), path
    return f"project.{path.name.replace('-', '_')}", path


def is_rule(data: dict) -> bool:
    """A rule document (`type: rule` or `type.rule`)."""
    return str(data.get("type") or "").strip().removeprefix("type.") == RULE_TYPE


def iter_rule_documents() -> list[dict]:
    """Every rule document of the active principal, each with `_path`, from every declared rule collection."""
    rules: list[dict] = []
    seen: set[Path] = set()
    for collection in layout.collections(RULE_TYPE):
        for rule_file in _iter_rule_files(collection):
            if rule_file in seen:
                continue
            seen.add(rule_file)
            data = load_yaml_file(rule_file)
            if not is_rule(data):
                continue
            data["_path"] = rule_file
            rules.append(data)
    return sorted(rules, key=lambda r: str(r["_path"]))


def rules_in_scope(rules: list[dict], context_id: str) -> list[dict]:
    """The rules that apply in a context (§1.1), decided by `layout.in_scope`.

    `in_scope` walks the declared tree on every call, so rules that give it
    the same inputs (membership, the `applies_to` entries that name contexts,
    type) share one call.
    """
    known = {cid for cid, _ in layout.contexts()} | {context_id}
    verdicts: dict[tuple, bool] = {}
    kept: list[dict] = []
    for rule in rules:
        path = rule.get("_path")
        data = {k: v for k, v in rule.items() if not str(k).startswith("_")}
        member = layout.membership(data, path)
        applies = tuple(a for a in _ids(data.get("applies_to")) if a in known)
        key = (tuple(member), applies, str(data.get("type") or ""))
        if key not in verdicts:
            verdicts[key] = layout.in_scope({"in": list(member), "applies_to": list(applies), "type": key[2]},
                                            context_id)
        if verdicts[key]:
            kept.append(rule)
    return kept


def load_rules(principal: Path, project_path: Path, *, context_id: str | None = None) -> list[dict]:
    """The rule dicts (each with `_path`) that apply in the context at `project_path`.

    Rules come from every declared rule collection of the active principal
    (`principal`, its root, is kept for callers); which apply follows §1.1
    (`rules_in_scope`). `context_id` names the context when the caller has
    it (a session's `layout.session_context`); otherwise it is the declared
    id of the context at `project_path`.
    """
    cid = context_id or context_of(project_path)[0]
    return rules_in_scope(iter_rule_documents(), cid)


@dataclass
class SessionRef:
    """A session folder and what `layout.session_context` says of it."""

    path: Path
    doc: dict
    context_id: str
    context_path: Path | None

    @property
    def goal(self) -> str:
        return str(self.doc.get("goal") or "")

    @property
    def workflow_id(self) -> str:
        return str(self.doc.get("workflow_id") or "")


def resolve_session(ref: str | Path) -> SessionRef:
    """A session from a path: absolute, from the Jah root, or from the principal root.

    Raises FileNotFoundError when no folder with an instance.yaml is there.
    """
    p = Path(ref).expanduser()
    tries = [p] if p.is_absolute() else [repo_root() / p, principal_root() / p]
    for cand in tries:
        if (cand / "instance.yaml").is_file():
            folder = Path(os.path.abspath(cand))
            found = layout.session_context(folder)
            return SessionRef(folder, found.doc, found.context_id, found.context_path)
    raise FileNotFoundError(f"Session not found: {tries[0]}")


def activation_triggers(rule: dict) -> list[str]:
    raw = rule.get("activation_trigger")
    if not raw:
        return list(DEFAULT_TRIGGERS)
    if isinstance(raw, str):
        raw = [raw]
    return [str(t) for t in raw if str(t) in VALID_TRIGGERS] or list(DEFAULT_TRIGGERS)


def rule_priority(rule: dict) -> int:
    value = rule.get("priority")
    if value is None:
        return DEFAULT_PRIORITY
    try:
        return int(value)
    except (TypeError, ValueError):
        return DEFAULT_PRIORITY


def project_id_from_path(project_path: Path) -> str:
    """The declared id of the context at `project_path` (see `context_of`)."""
    return context_of(project_path)[0]


def match_applies_to(
    rule: dict,
    *,
    goal: str = "",
    project_id: str = "",
    workflow_id: str = "",
    target: str = "",
) -> bool:
    """Return True if rule applies to current context. Empty applies_to matches all."""
    applies_to = rule.get("applies_to") or []
    if not applies_to:
        return True

    haystack = " ".join(
        [
            goal.lower(),
            project_id.lower(),
            workflow_id.lower(),
            target.lower().replace("/", " ").replace("-", " "),
        ]
    )
    candidates = {project_id, workflow_id, "session", target}
    for item in applies_to:
        item_str = str(item)
        if item_str in candidates:
            return True
        if item_str.lower() in haystack:
            return True
        # path fragment match (e.g. connectors ref in target path)
        if target and item_str.replace(".", "/") in target.replace("-", "_"):
            return True
    return False


def rule_index_entry(rule: dict) -> dict:
    """Metadata only — no rule body."""
    return {
        "id": rule.get("id", ""),
        "name": rule.get("name", ""),
        "priority": rule_priority(rule),
        "applies_to": rule.get("applies_to") or [],
        "activation_trigger": activation_triggers(rule),
        "status": rule.get("status", "active"),
        "scope": rule.get("scope", ""),
    }


def active_rules(rules: list[dict]) -> list[dict]:
    return [r for r in rules if str(r.get("status", "active")) == "active"]


def filter_by_trigger(rules: list[dict], trigger: str) -> list[dict]:
    return [r for r in rules if trigger in activation_triggers(r)]


def resolve_bundle(
    rules: list[dict],
    *,
    trigger: str,
    goal: str = "",
    project_id: str = "",
    workflow_id: str = "",
    target: str = "",
) -> list[dict]:
    """Return ordered active rules matching trigger and applies_to."""
    matched = []
    for rule in active_rules(rules):
        if trigger not in activation_triggers(rule):
            continue
        if not match_applies_to(
            rule,
            goal=goal,
            project_id=project_id,
            workflow_id=workflow_id,
            target=target,
        ):
            continue
        matched.append(rule)
    matched.sort(key=rule_priority)
    return matched


def format_rule_index_table(rules: list[dict]) -> str:
    entries = [rule_index_entry(r) for r in active_rules(rules)]
    entries.sort(key=lambda e: (e["priority"], e["id"]))
    if not entries:
        return "*No active rules found.*\n"

    lines = [
        "| id | priority | applies_to | activation_trigger |",
        "|----|----------|------------|-------------------|",
    ]
    for entry in entries:
        applies = ", ".join(str(a) for a in entry["applies_to"]) or "—"
        triggers = ", ".join(entry["activation_trigger"])
        lines.append(
            f"| {entry['id']} | {entry['priority']} | {applies} | {triggers} |"
        )
    lines.append("")
    lines.append(
        "Resolve rule bodies: "
        "`python3 system/engines/cli.py resolve-rules <session-path> --trigger <trigger>`"
    )
    return "\n".join(lines) + "\n"


def agency_decision_block() -> str:
    """Verbatim bullets from system/agent/agency.md under ## Decision."""
    path = agent_dir() / "agency.md"
    text = path.read_text(encoding="utf-8")
    marker = "## Decision\n"
    if marker not in text:
        raise RuntimeError(f"{path} is missing a ## Decision section")
    body = text.split(marker, 1)[1]
    lines: list[str] = []
    for line in body.splitlines():
        if line.startswith("## "):
            break
        lines.append(line)
    block = "\n".join(lines).strip()
    if not block:
        raise RuntimeError(f"{path} ## Decision section is empty")
    return block


def format_rule_bundle(rules: list[dict]) -> str:
    if not rules:
        return "*No rules matched this trigger and context.*\n"
    parts = []
    for rule in rules:
        rid = rule.get("id", "?")
        parts.append(f"### `{rid}` (priority {rule_priority(rule)})\n")
        parts.append(f"**{rule.get('name', rid)}**\n")
        parts.append(str(rule.get("rule", "")).strip())
        parts.append("")
    return "\n".join(parts) + "\n"
