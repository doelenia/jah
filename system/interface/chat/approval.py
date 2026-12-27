"""What a Claude Code session started from Jah may do without asking, and how it asks for the rest.

The rule: reading inside the Jah root goes ahead, and so does writing in the session's own
folder. Everything else is the principal's to allow in the session panel: any other edit, any
command that is not plain reading, the web, and other apps' tools.

Claude Code sends every tool call here (`ASK_EVERYTHING`: an ask rule wins over the allow rules
and the permission mode in the principal's own settings, which stay as they are for Claude Code
outside Jah; their deny rules still refuse first). `goes_ahead` answers the ones the rule covers,
unless something other than that rule wanted a question too (`also_asked`).
It is a list of what is known to be harmless, so a tool or a command it does not know asks.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path
from typing import Any

# Given to each run with `--settings`, which wins over the principal's own settings files.
ASK_EVERYTHING = {
    # Jah cannot show a multiple-choice question or a plan to approve, so those tools are off:
    # Claude asks in words instead.
    "permissions": {"ask": ["*"], "deny": ["AskUserQuestion", "EnterPlanMode", "ExitPlanMode"]},
    "sandbox": {"autoAllowBashIfSandboxed": False},
    "env": {
        # Every command starts in the Jah root, so a relative path means what `reads_only` takes it to mean.
        "CLAUDE_BASH_MAINTAIN_PROJECT_WORKING_DIR": "1",
        # The work ends with the turn: after it nobody is asked.
        "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
    },
}

READ_TOOLS = {"Read": "file_path", "Glob": "path", "Grep": "path"}  # tool -> the input that says where
WRITE_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
# The session's own bookkeeping, and loading instructions. What a subagent or a skill then does asks by itself.
QUIET_TOOLS = frozenset({"ToolSearch", "Skill", "TodoWrite", "TaskCreate", "TaskGet", "TaskList", "TaskUpdate", "TaskOutput"})
SUBAGENT_TOOLS = frozenset({"Task", "Agent"})
# Jah's own server: reading, and acts limited to what an agent may do (a change goes in as a suggestion).
JAH_TOOLS = frozenset({"mcp__jah__jah_activity", "mcp__jah__jah_list_items", "mcp__jah__jah_act"})

READ_COMMANDS = frozenset({"cat", "cut", "diff", "echo", "find", "grep", "head", "ls", "pwd", "stat", "tail", "wc"})
FIND_ACTS = re.compile(r"-(exec|execdir|ok|okdir|delete|fprint|fprint0|fprintf|fls)$")
# The engines' commands that write nothing.
READ_ENGINES = frozenset({
    "check-write", "list-actions", "list-instances", "list-items", "list-types", "resolve-id", "resolve-interface",
    "resolve-knowledge", "resolve-rules", "resolve-skill", "validate-knowledge", "validate-registry", "validate-skills",
    "validate-structure",
    "check-interface",  # it may start the interface, which runs already when this is asked
})
CLI = "system/engines/cli.py"
JOINERS = frozenset({"|", "||", "&&", ";"})

DETAIL_MAX = 20_000


def also_asked(request: dict) -> bool:
    """Whether a `can_use_tool` request has another reason than `ASK_EVERYTHING` (`flagSettings`):
    an ask rule in the principal's own settings, a hook, or a doubt of Claude Code's own."""
    matched = request.get("matched_ask_rule")
    sources = {request.get("decision_reason_rule_source"), matched.get("source") if isinstance(matched, dict) else None}
    return (bool(request.get("hook_asked")) or not sources <= {None, "flagSettings"}
            or request.get("decision_reason_type") not in (None, "rule"))


def goes_ahead(tool: str, given: Any, root: str | Path, own: str | Path | None = None) -> bool:
    """Whether this tool call needs no answer from the principal. `own` is the session's folder."""
    given = given if isinstance(given, dict) else {}
    if tool in READ_TOOLS:
        where = given.get(READ_TOOLS[tool])
        return _inside(where or ".", root, root) if isinstance(where, (str, type(None))) else False
    if tool in WRITE_TOOLS:
        where = given.get(WRITE_TOOLS[tool])
        return bool(own) and isinstance(where, str) and bool(where) and _inside(where, own, root)
    if tool == "Bash":
        return reads_only(given.get("command"), root) and not given.get("dangerouslyDisableSandbox")
    if tool in SUBAGENT_TOOLS:
        return not given.get("isolation") and not given.get("mode")  # another machine or other permissions: ask
    return tool in QUIET_TOOLS or tool in JAH_TOOLS


def reads_only(command: Any, root: str | Path) -> bool:
    """Whether a shell command only reads, and only inside `root`: known commands, joined by `|`, `&&`, `||` or `;`.

    Conservative on purpose: anything it cannot be sure of (a variable, a substitution, a list
    in braces, a redirect to a file, a path that leaves the root) is not read-only.
    """
    if not isinstance(command, str) or re.search(r"[$`{}\n\r\0]", command):
        return False
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        words = _without_quiet_errors(list(lexer))
    except ValueError:
        return False
    if words[-1:] != [";"]:
        words.append(";")
    at = os.path.realpath(root)
    part: list[str] = []
    for word in words:
        if word in JOINERS:
            if not part:
                return False
            went = _reads(part, at, root)
            if went is None:
                return False
            at, part = went, []
        elif word and all(c in "();<>|&" for c in word):
            return False
        else:
            part.append(word)
    return True


def request_data(request_id: str, tool: str, given: Any, cwd: str) -> dict[str, Any]:
    """The `data` of an `approval_request` event: what Claude asks to do, in words, and all of it in `detail`."""
    given = given if isinstance(given, dict) else {}
    data: dict[str, Any] = {"request_id": request_id, "tool": tool}
    if tool == "Bash" and isinstance(given.get("command"), str):
        data |= {"kind": "command", "description": f"Run `{given['command']}`", "command": given["command"], "cwd": cwd}
        if isinstance(given.get("description"), str) and given["description"].strip():
            data["reason"] = given["description"].strip()
        return data
    path = given.get({**READ_TOOLS, **WRITE_TOOLS}.get(tool, ""))
    shown = os.path.relpath(os.path.join(cwd, path), cwd) if isinstance(path, str) and _inside(path, cwd, cwd) else path
    if tool in WRITE_TOOLS and isinstance(path, str):
        data |= {"kind": "fileChange", "description": f"{'Write' if tool == 'Write' else 'Change'} {shown}", "paths": [path]}
        detail = _change(given)
    elif tool in READ_TOOLS and isinstance(path, str):
        pattern = given.get("pattern")
        data["description"], detail = (f"Look for {pattern} in {shown}" if pattern else f"Read {shown}"), ""
    elif tool == "WebFetch":
        data["description"], detail = f"Fetch {given.get('url')}", ""
    elif tool == "WebSearch":
        data["description"], detail = f"Search the web for “{given.get('query')}”", ""
    else:
        server, _, name = tool.removeprefix("mcp__").partition("__")
        data["description"] = f"Use {name} of {server}" if tool.startswith("mcp__") and name else f"Use {tool}"
        detail = json.dumps(given, ensure_ascii=False, indent=2) if given else ""
    if detail:
        left = len(detail) - DETAIL_MAX
        data["detail"] = detail if left <= 0 else f"{detail[:DETAIL_MAX]}\n… {left:,} more characters are not shown"
    return data


# --- inside -------------------------------------------------------------------------------


def _change(given: dict) -> str:
    """What a write or an edit puts in the file: the whole text, or the lines out (`-`) and in (`+`)."""
    edits = given["edits"] if isinstance(given.get("edits"), list) else [given]
    out: list[str] = []
    for edit in edits:
        if not isinstance(edit, dict):
            continue
        for key, mark in (("old_string", "- "), ("new_string", "+ ")):
            if isinstance(edit.get(key), str):
                out += [mark + line for line in edit[key].splitlines()]
        if edit.get("replace_all"):
            out.append("(everywhere in the file)")
    text = given.get("content", given.get("new_source"))
    return "\n".join(out) if out else text if isinstance(text, str) else ""


def _inside(path: str, folder: str | Path, base: str | Path) -> bool:
    """Whether `path` (from `base`) is in `folder`, or is it, with every link followed."""
    if path.startswith("~") or "\0" in path:
        return False
    real, home = os.path.realpath(os.path.join(base, path)), os.path.realpath(folder)
    return real == home or real.startswith(home + os.sep)


def _without_quiet_errors(words: list[str]) -> list[str]:
    """Without `2>/dev/null` and `2>&1`, which write no file."""
    out: list[str] = []
    i = 0
    while i < len(words):
        if words[i : i + 3] in (["2", ">", "/dev/null"], ["2", ">&", "1"]):
            i += 3
            continue
        out.append(words[i])
        i += 1
    return out


def _reads(part: list[str], at: str, root: str | Path) -> str | None:
    """The folder after one command that only reads, or None when it may do more."""
    name, args = part[0], part[1:]
    if name == "cd":
        known = len(args) == 1 and args[0][:1] not in ("", "-", "+") and _stays(args[0], at, root)  # `cd -`: who knows where
        return os.path.realpath(os.path.join(at, args[0])) if known else None
    if name in ("python3", "python"):
        if len(args) < 2 or args[1] not in READ_ENGINES or not _same(args[0], CLI, at, root):
            return None
        args = args[2:]
    elif name not in READ_COMMANDS or (name == "find" and any(FIND_ACTS.match(a) for a in args)):
        return None
    return at if all(_stays(a, at, root) for a in args) else None


def _same(path: str, wanted: str, at: str, root: str | Path) -> bool:
    return os.path.realpath(os.path.join(at, path)) == os.path.realpath(os.path.join(root, wanted))


def _stays(word: str, at: str, root: str | Path) -> bool:
    """Whether a word of a command names nothing outside `root`: also as an option's value (`--file=/etc/x`, `-f/etc/x`)."""
    if re.search(r"(^|[/=])\.\.(/|$)", word) or word.startswith("~") or "=~" in word:
        return False
    if re.search(r"(^|[/=])\.[^/]*[*?\[]", word):  # `.*` can mean `..` too
        return False
    paths = [word, word.partition("=")[2]]
    if word.startswith("-") and "/" in word:
        paths.append(word[word.index("/"):])
    return all(_inside(p, root, at) for p in paths if p)
