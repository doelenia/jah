#!/usr/bin/env python3
"""The activity store: append and read acts in `users/<id>/activity/`.

The record is one file per day, `YYYY-MM-DD.jsonl`, one act per line, filed by
the principal's local date of `t`. `append_act` is the only way a line is
added: it takes the day file's lock, sets `id` (`<date>.<n>`) and `t`,
validates, and strips content for sensitive targets. Past lines are never
rewritten. Spec: system/agent/interface.md (§1 the store, §3 the record).

While the daemon runs it is the only writer; others send their acts through
its API (`daemon_info()` tells which case holds, `daemon_request()` makes the
call). With the daemon off, the day file's lock serializes direct writers.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

import yaml

import env
from activity.model import (
    CHANGE_OPS,
    PRINCIPAL_OPS,
    Act,
    act_from_json,
    act_to_json,
    make_act_id,
    parse_act_id,
    validate_act,
)
from addresses import index as _index
from addresses.grammar import is_instance_id, parse_address

DAY_FILE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})\.jsonl")
DAEMON_FILE = "daemon.json"

# Content a sensitive target's act never carries (interface.md §3, content in acts).
STRIPPED_FIELDS = ("before", "after", "diff")

# A non-page file's change carries a unified diff up to this size; above it, a summary only.
MAX_DIFF_BYTES = 20 * 1024

# Sensitive by place, from the principal root.
SENSITIVE_FILES = (("personal", "profile.md"),)
SENSITIVE_FOLDERS = (("personal", "documents"),)

_TAIL_BYTES = 64 * 1024


class InvalidAct(ValueError):
    """An act append_act refuses; `issues` lists what is wrong (empty list never raised)."""

    def __init__(self, issues: list[str]):
        self.issues = list(issues)
        super().__init__("; ".join(self.issues))


class DaemonError(RuntimeError):
    """The daemon answered with an error (`status` set) or could not be reached (`status` None).

    `refused` is true when nothing listens on its port (the connection was
    refused): `daemon.json` outlived its daemon, and its pid now names
    another process. A timeout is not a refusal.
    """

    def __init__(self, message: str, status: int | None = None, body: Any = None, refused: bool = False):
        self.status = status
        self.body = body
        self.refused = refused
        super().__init__(message)


# --- where things are ---------------------------------------------------------


def activity_dir(principal: str | None = None) -> Path:
    """`users/<id>/activity/` of the principal (the active one by default).

    The folder is the principal's declared `activity` storage field
    (`activity: {storage: activity/}`), `activity/` when it is not declared.
    """
    proot = env.principal_root(principal)
    storage = "activity/"
    fields = _read_yaml(proot / "instance.yaml").get("fields")
    spec = fields.get("activity") if isinstance(fields, dict) else None
    if isinstance(spec, dict) and isinstance(spec.get("storage"), str) and spec["storage"].strip("/"):
        storage = spec["storage"]
    return proot / storage.strip("/")


def day_file(day: date, principal: str | None = None) -> Path:
    """The record file of one day."""
    return activity_dir(principal) / f"{_as_date(day).isoformat()}.jsonl"


def day_files(principal: str | None = None) -> list[tuple[date, Path]]:
    """Every record file, oldest first."""
    directory = activity_dir(principal)
    if not directory.is_dir():
        return []
    found: list[tuple[date, Path]] = []
    for path in directory.iterdir():
        match = DAY_FILE_RE.fullmatch(path.name)
        if not match or not path.is_file():
            continue
        try:
            found.append((date.fromisoformat(match.group(1)), path))
        except ValueError:
            continue
    found.sort()
    return found


# --- appending ----------------------------------------------------------------


def append_act(fields: dict, *, principal: str | None = None) -> Act:
    """Append one act (fields without `id` and `t`) and return it as written.

    `fields` holds `actor`, `via`, `op` and the op's own fields. The act gets
    the next id of today's file (by `env.now()`) and `t` = now, under the day
    file's lock. Content is stripped when the target is sensitive
    (`is_sensitive`), and a diff over 20 KB becomes a summary. Raises
    `InvalidAct` (a ValueError, with `.issues`) and writes nothing when the
    act does not follow the spec.
    """
    if not isinstance(fields, dict):
        raise InvalidAct([f"fields must be a mapping, got {type(fields).__name__}"])
    preset = [key for key in ("id", "t") if key in fields]
    if preset:
        raise InvalidAct([f"{key} is set by append_act, not by the caller" for key in preset])

    data = strip_content(fields, principal=principal)
    data = _cap_diff(data)
    actor, via, op = data.pop("actor", None), data.pop("via", None), data.pop("op", None)

    directory = activity_dir(principal)
    directory.mkdir(parents=True, exist_ok=True)
    while True:
        day = env.now().date()
        path = directory / f"{day.isoformat()}.jsonl"
        with _locked_file(path) as fd:
            moment = env.now()
            if moment.date() != day:
                continue  # midnight passed while waiting for the lock
            n = _last_number(fd) + 1
            act = Act(
                id=make_act_id(day, n),
                t=moment.isoformat(timespec="seconds"),
                actor=actor,
                via=via,
                op=op,
                fields=data,
            )
            issues = validate_act(act) + _actor_issues(act)
            if issues:
                raise InvalidAct(issues)
            _write_line(fd, act_to_json(act))
            return act


def strip_content(fields: dict, *, principal: str | None = None) -> dict:
    """The fields with `before`, `after` and `diff` removed when the act is about a sensitive target.

    Content belongs to the target in change ops (`create`, `rename`, `move`,
    `delete`, `insert`, `edit`) and in the act a `suggest` proposes; those are
    stripped. A `message`'s text and an `answer`'s verdict are not the target's
    content and stay. Returns a new mapping; the input is not changed.
    """
    out = dict(fields)
    op = out.get("op")
    at = out.get("at")
    if op in CHANGE_OPS and isinstance(at, str) and is_sensitive(at, principal=principal):
        for key in STRIPPED_FIELDS:
            out.pop(key, None)
    proposed = out.get("act")
    if op == "suggest" and isinstance(proposed, dict):
        target = proposed.get("at", at)
        if isinstance(target, str) and is_sensitive(target, principal=principal):
            out["act"] = {key: value for key, value in proposed.items() if key not in STRIPPED_FIELDS}
    return out


def is_sensitive(address: str, *, principal: str | None = None) -> bool:
    """True when acts about this address may not carry content.

    Sensitive: `personal/profile.md`, anything under `personal/documents/`, a
    page whose frontmatter sets `sensitivity`, and anything inside a folder
    whose `instance.yaml` sets `sensitivity` (the folder itself or one above
    it, up to the principal root). An id target is resolved with
    `addresses.index.resolve_id`; an id it does not know (or the index not
    built yet) is decided as not sensitive, and an index that fails is decided
    as sensitive.
    """
    try:
        target = parse_address(address).target
    except ValueError:
        return False
    if is_instance_id(target):
        try:
            path = _index.resolve_id(target)
        except NotImplementedError:
            return False
        except Exception:  # noqa: BLE001 - an index that fails must not leak content
            return True
        if path is None:
            return False
        return path_is_sensitive(Path(path), principal=principal)
    return path_is_sensitive(Path(target), principal=principal)


def path_is_sensitive(path: Path, *, principal: str | None = None) -> bool:
    """The path rules of `is_sensitive`, for a path (absolute, or from the principal root)."""
    proot = env.principal_root(principal).resolve()
    full = path if path.is_absolute() else proot / path
    full = full.resolve()
    try:
        rel: Path | None = full.relative_to(proot)
    except ValueError:
        rel = None
    if rel is not None:
        parts = rel.parts
        if parts in SENSITIVE_FILES:
            return True
        if any(parts[: len(place)] == place for place in SENSITIVE_FOLDERS):
            return True
    if full.suffix.lower() == ".md" and full.is_file() and _sets_sensitivity(_frontmatter(full)):
        return True
    folder = full if full.is_dir() else full.parent
    while True:
        if rel is not None and folder == proot:
            return False
        if _sets_sensitivity(_read_yaml(folder / "instance.yaml")):
            return True
        if rel is None or folder.parent == folder:
            return False
        folder = folder.parent


# --- reading ------------------------------------------------------------------


def read_acts(
    since: str | None = None,
    day: date | None = None,
    *,
    principal: str | None = None,
) -> Iterator[Act]:
    """Acts in record order: after act id `since` (not included), or of one `day`, or all.

    With both, the acts of that day after `since`. Only day files from
    `since`'s date on are opened. Lines that do not parse, and a last line
    still without its newline, are skipped. Raises ValueError at once when
    `since` is not an act id.
    """
    after = parse_act_id(since) if since is not None else None
    only = _as_date(day) if day is not None else None
    files = day_files(principal)
    return _iter_acts(files, after, only)


def get_act(id: str, *, principal: str | None = None) -> Act | None:
    """One act by id, or None (also for a string that is not an act id)."""
    try:
        day, _ = parse_act_id(id)
    except ValueError:
        return None
    path = day_file(day, principal)
    if not path.is_file():
        return None
    for act in _read_file(path):
        if act.id == id:
            return act
    return None


# --- the daemon ---------------------------------------------------------------


def daemon_info(*, principal: str | None = None) -> dict | None:
    """`daemon.json` ({port, pid, agent_token, started}) when its pid is alive, else None."""
    path = activity_dir(principal) / DAEMON_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    pid = data.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    if not _pid_alive(pid):
        return None
    return data


def daemon_request(
    method: str,
    path: str,
    body: Any = None,
    *,
    info: dict | None = None,
    timeout: float = 5.0,
    principal: str | None = None,
) -> Any:
    """Call the running daemon with the agent credential and return its JSON answer (None when empty).

    `info` is `daemon_info()` (read when not given). Raises `DaemonError`:
    with `.status` when the daemon answered an error, with `.status` None
    when it is off or could not be reached.
    """
    info = info if info is not None else daemon_info(principal=principal)
    if not info:
        raise DaemonError("the daemon is not running")
    port, token = info.get("port"), info.get("agent_token")
    if isinstance(port, bool) or not isinstance(port, int) or not isinstance(token, str):
        raise DaemonError("daemon.json lacks port or agent_token")
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        method=method.upper(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        payload = _json_or_text(exc.read())
        message = payload.get("error") if isinstance(payload, dict) else None
        raise DaemonError(str(message or f"HTTP {exc.code}"), status=exc.code, body=payload) from exc
    except (urllib.error.URLError, OSError) as exc:
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        refused = isinstance(reason, ConnectionRefusedError)
        raise DaemonError(f"the daemon could not be reached: {exc}", refused=refused) from exc
    return _json_or_text(raw) if raw else None


# --- inside -------------------------------------------------------------------


def _as_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError(f"day must be a date, got {type(value).__name__}")


def _read_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _frontmatter(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as fh:
            head = fh.read(16 * 1024)
    except (OSError, UnicodeDecodeError):
        return {}
    if not head.startswith("---"):
        return {}
    lines = head.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            try:
                data = yaml.safe_load("\n".join(lines[1:i]))
            except yaml.YAMLError:
                return {}
            return data if isinstance(data, dict) else {}
    return {}


def _sets_sensitivity(data: dict) -> bool:
    value = data.get("sensitivity")
    return value not in (None, False, "")


def _actor_issues(act: Act) -> list[str]:
    if act.actor == "jah" and act.op in PRINCIPAL_OPS:
        return [f"an agent can never make {act.op}: only the principal's click answers"]
    return []


def _cap_diff(fields: dict) -> dict:
    diff = fields.get("diff")
    if not isinstance(diff, str) or len(diff.encode("utf-8")) <= MAX_DIFF_BYTES:
        return fields
    out = dict(fields)
    out.pop("diff")
    out.setdefault("summary", diff_summary(diff))
    return out


def diff_summary(diff: str) -> str:
    """`+12 −3 lines` for a unified diff (headers not counted)."""
    added = removed = 0
    for line in diff.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return f"+{added} \u2212{removed} lines"


@contextmanager
def _locked_file(path: Path) -> Iterator[int]:
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _line_number(raw: bytes) -> int:
    raw = raw.strip()
    if not raw:
        return 0
    try:
        data = json.loads(raw)
        _, n = parse_act_id(data.get("id")) if isinstance(data, dict) else (None, 0)
    except (ValueError, UnicodeDecodeError):
        return 0
    return n


def _last_number(fd: int) -> int:
    """The `n` of the file's last whole act (0 for an empty file)."""
    size = os.fstat(fd).st_size
    if size == 0:
        return 0
    start = max(0, size - _TAIL_BYTES)
    chunk = os.pread(fd, size - start, start)
    lines = chunk.split(b"\n")
    if start > 0:
        lines = lines[1:]  # the first piece may be the end of a longer line
    if not chunk.endswith(b"\n"):
        lines = lines[:-1]  # a broken last line, never finished
    for raw in reversed(lines):
        n = _line_number(raw)
        if n:
            return n
    if start == 0:
        return 0
    # No whole act in the tail: read everything and take the largest number.
    whole = os.pread(fd, size, 0)
    return max((_line_number(raw) for raw in whole.split(b"\n")), default=0)


def _write_line(fd: int, line: str) -> None:
    size = os.fstat(fd).st_size
    data = line.encode("utf-8") + b"\n"
    if size and os.pread(fd, 1, size - 1) != b"\n":
        data = b"\n" + data  # end a broken line left by a crash; it is never rewritten
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]
    os.fsync(fd)


def _read_file(path: Path) -> Iterator[Act]:
    try:
        fh = path.open("r", encoding="utf-8", errors="replace", newline="\n")
    except OSError:
        return
    with fh:
        for line in fh:
            if not line.endswith("\n"):
                continue  # still being written, or broken
            if not line.strip():
                continue
            try:
                yield act_from_json(line)
            except ValueError:
                continue


def _iter_acts(
    files: list[tuple[date, Path]],
    after: tuple[date, int] | None,
    only: date | None,
) -> Iterator[Act]:
    for file_day, path in files:
        if only is not None and file_day != only:
            continue
        if after is not None and file_day < after[0]:
            continue
        for act in _read_file(path):
            if after is not None:
                try:
                    key = parse_act_id(act.id)
                except ValueError:
                    continue
                if key <= after:
                    continue
            yield act


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _json_or_text(raw: bytes) -> Any:
    try:
        return json.loads(raw)
    except ValueError:
        return raw.decode("utf-8", errors="replace")

