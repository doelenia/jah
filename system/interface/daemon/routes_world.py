#!/usr/bin/env python3
"""World routes (system/interface/api.md, "World routes"), calling the engines.

Reading: `GET /api/tree`, `/api/instance`, `/api/page`, `/api/document`,
`/api/file`, `/api/search`, `/api/current`, `/api/activity`.
Writing: `PUT /api/page`, `POST /api/pages`, `POST /api/files`,
`POST /api/act`, `POST /api/seen`, `POST /api/attribute`. And `/ws` (`ws.py`).

Every engine call runs on the daemon's worker thread (`World.run`). Every act
goes through `record_act`, then onto the bus as `act` and `current` events
(`World.record`). A write the daemon makes itself is noted to the watcher
(`World.note_written`), so it is recorded once, here.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import os
import re
import secrets
import unicodedata
from pathlib import Path
from typing import Any, Awaitable, Callable

from aiohttp import web

from daemon import ws as ws_route
from daemon.auth import get_credentials, may_act, require
from daemon.world import WORLD_KEY, World, dumps, get_world, install, to_json

log = logging.getLogger("jah.daemon")

_LANE = "J10"

# (method, path, needs the UI credential). The agent-only routes are marked in `_AGENT_ONLY`.
ROUTES: tuple[tuple[str, str, bool], ...] = (
    ("GET", "/api/tree", False),
    ("GET", "/api/instance", False),
    ("GET", "/api/page", False),
    ("GET", "/api/document", False),
    ("GET", "/api/file", False),
    ("GET", "/api/search", False),
    ("GET", "/api/current", False),
    ("GET", "/api/activity", False),
    ("PUT", "/api/page", True),
    ("POST", "/api/pages", True),
    ("POST", "/api/files", True),
    ("POST", "/api/act", False),
    ("POST", "/api/seen", False),
    ("POST", "/api/attribute", False),
    ("GET", "/ws", False),
)
_AGENT_ONLY = frozenset({("POST", "/api/seen"), ("POST", "/api/attribute")})

VERSION = (Path(__file__).resolve().parents[2] / "release" / "VERSION").read_text(encoding="utf-8").strip()  # what runs
SEARCH_LIMIT_MAX = 200
UPLOAD_MAX = 64 * 1024 * 1024  # bytes
_EXT_RE = re.compile(r"\.[a-z0-9]{1,10}")
_FILE_CSP = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox"


class ApiError(Exception):
    """An error answer: status, message and extra body fields."""

    def __init__(self, status: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.extra = extra


def _json(data: Any, status: int = 200) -> web.Response:
    return web.json_response(data, status=status, dumps=dumps)


def _error(status: int, message: str, **extra: Any) -> web.Response:
    return _json({"error": message, **extra}, status=status)


def handled(fn: Callable[[web.Request], Awaitable[web.StreamResponse]]):
    """Turn ApiError, a refused act and an engine failure into JSON error answers."""

    @functools.wraps(fn)
    async def wrapper(request: web.Request) -> web.StreamResponse:
        import env
        from activity.store import InvalidAct

        if not env.jah_config_path().is_file():
            return _error(500, f"no Jah to serve: {env.jah_config_path()} is missing (set JAH_ROOT)")
        try:
            return await fn(request)
        except web.HTTPException:
            raise
        except ApiError as exc:
            return _error(exc.status, str(exc), **exc.extra)
        except InvalidAct as exc:
            return _error(400, "the act does not follow the spec", issues=exc.issues)
        except SystemExit as exc:  # env exits when jah.yaml or the principal is missing
            return _error(500, f"no Jah to serve here (the engines exited with {exc.code})")
        except Exception as exc:  # noqa: BLE001 - an engine error becomes a 500, not a crash
            log.exception("%s %s", request.method, request.path)
            return _error(500, f"{type(exc).__name__}: {exc}")

    return wrapper


def _world(request: web.Request) -> World:
    return get_world(request.app)


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise ApiError(400, "the body must be JSON")
    except web.HTTPRequestEntityTooLarge:
        raise ApiError(413, "the body is too large")
    if not isinstance(data, dict):
        raise ApiError(400, "the body must be a JSON object")
    return data


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _param(request: web.Request, name: str) -> str:
    value = request.query.get(name)
    if value is None or not value.strip():
        raise ApiError(400, f"{name} is required")
    return value.strip()


def _device_of(view: object, world: World) -> str:
    if isinstance(view, str) and "." in view:
        return view.rsplit(".", 1)[0]
    return world.device


def _view_ok(view: object) -> bool:
    if not isinstance(view, str) or "." not in view:
        return False
    device, pane = view.rsplit(".", 1)
    return bool(device) and pane in ("main", "side") and not any(ch.isspace() for ch in device)


# --- engine work (worker thread) ---------------------------------------------


def _principal_root() -> Path:
    import env

    return env.principal_root()


def _rel(path: Path) -> str:
    from daemon.views import rel

    return rel(path)


def _page_file(page_id: object) -> Path:
    """The file of an existing page, or ApiError 404."""
    from addresses.index import resolve_id

    if not isinstance(page_id, str) or not page_id.startswith("page."):
        raise ApiError(404, f"no page with id {page_id!r}")
    path = resolve_id(page_id)
    if path is None or not Path(path).is_file() or Path(path).suffix != ".md":
        raise ApiError(404, f"no page with id {page_id}")
    return Path(path)


def _read_page(page_id: str) -> dict:
    from pages.lib import parse_frontmatter, split_frontmatter

    path = _page_file(page_id)
    data = path.read_bytes()
    text = data.decode("utf-8", errors="replace")
    return {"frontmatter": to_json(parse_frontmatter(split_frontmatter(text)[1])), "markdown": text, "hash": _sha(data)}


def _read_document(address: str) -> dict:
    from addresses.grammar import parse_address
    from addresses.index import resolve_path

    try:
        parsed = parse_address(address)
    except ValueError as exc:
        raise ApiError(400, f"not an address: {exc}")
    path = resolve_path(parsed)
    if path is None or not Path(path).is_file():
        raise ApiError(404, f"no document at {address}")
    data = Path(path).read_bytes()
    return {"address": address, "path": _rel(Path(path)), "markdown": data.decode("utf-8", errors="replace"),
            "hash": _sha(data)}


def _file_path(page_id: str, rel: str) -> Path:
    page = _page_file(page_id)
    parts = rel.replace("\\", "/").split("/")
    if rel.startswith(("/", "\\")) or os.path.isabs(rel) or ".." in parts or not parts or parts[0] != "files":
        raise ApiError(403, "only files under the page directory's files/ are served")
    base = (page.parent / "files").resolve()
    target = (page.parent / rel).resolve()
    if base not in target.parents:
        raise ApiError(403, "only files under the page directory's files/ are served")
    if not target.is_file():
        raise ApiError(404, f"no file {rel} for {page_id}")
    return target


def _write_bytes(path: Path, data: bytes) -> None:
    """Write a file atomically through a hidden temp file (the watcher ignores hidden names)."""
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _listing(path: Path, frontmatter: dict) -> tuple:
    import layout

    return frontmatter.get("id"), frontmatter.get("title"), tuple(layout.membership(frontmatter, path))


def _save_page(world: World, page_id: str, markdown: str, base_hash: str | None, view: str | None) -> dict:
    from pages.lib import diff_blocks, page_from_text

    path = _page_file(page_id)
    if page_from_text(markdown).frontmatter.get("id") != page_id:
        raise ApiError(400, f"the markdown's frontmatter id must be {page_id}")
    old_data = path.read_bytes()
    current = _sha(old_data)
    if base_hash is None or base_hash != current:
        message = "the page exists: read it and send its hash" if base_hash is None else "the page changed since you read it"
        raise ApiError(409, message, hash=current)
    old_page = page_from_text(old_data.decode("utf-8", errors="replace"), path)
    new_page = page_from_text(markdown, path)
    acts = diff_blocks(old_page, new_page)
    data = markdown.encode("utf-8")
    _write_bytes(path, data)
    world.note_written(path)
    before, after = _listing(path, old_page.frontmatter), _listing(path, new_page.frontmatter)
    if before != after:
        world.refresh_contexts(before[2], after[2])
    who: dict[str, Any] = {"actor": "principal", "via": f"writer@{_device_of(view, world)}"}
    if view:
        who["view"] = view
    for fields in acts:
        try:
            world.record({**who, **fields})
        except Exception as exc:  # noqa: BLE001 - the file is written; the act is logged
            log.warning("PUT /api/page %s: act not written: %s", page_id, exc)
    world.publish({"type": "file", "path": _rel(path)})
    return {"hash": _sha(data)}


def slugify(title: str) -> str:
    """The kebab-case slug of a title (the page type's README): lower case, words joined by `-`.

    Latin letters lose their accents; letters of other scripts stay as they are.
    """
    from addresses.grammar import is_name_char

    out = []
    for ch in unicodedata.normalize("NFKC", title).lower():
        plain = unicodedata.normalize("NFKD", ch)[0]
        out.append(plain if plain.isascii() else ch)
    text = "".join(ch if is_name_char(ch) and ch not in "._-" else "-" for ch in out)
    return re.sub(r"-+", "-", text).strip("-")[:60].strip("-")


def _create_page(world: World, title: object, in_: object, now: bool, body: object = None) -> dict:
    import env
    import layout
    from addresses.index import resolve_id
    from pages.lib import diff_blocks, is_now, now_id, page_from_text, page_path, write_page

    moment = env.now()
    if body is not None and not isinstance(body, str):
        raise ApiError(400, "body must be markdown text")
    if now and body:
        raise ApiError(400, "a Now page is made empty")
    if now:
        page_id = now_id(moment.date())
        path = page_path(page_id)
        if path is None:
            raise ApiError(500, "no page collection can hold today's Now page")
        if path.is_file():
            return {"id": page_id, "path": _rel(path), "created": False}
        frontmatter: dict[str, Any] = {"id": page_id, "type": "page", "title": moment.date().isoformat(),
                                       "created": moment.isoformat(timespec="minutes")}
    else:
        if title is not None and not isinstance(title, str):
            raise ApiError(400, "title must be text")
        if in_ is not None and (not isinstance(in_, list) or not all(isinstance(c, str) and c for c in in_)):
            raise ApiError(400, "in must be a list of context ids")
        contexts = list(dict.fromkeys(in_ or []))
        for cid in contexts:
            if layout.context_path(cid) is None:
                raise ApiError(404, f"no context {cid}")
        name = (title or "").strip() or "Untitled"
        slug = slugify(name) or "untitled"
        if is_now(f"page.{slug}"):
            slug = f"page-{slug}"
        candidate, n = slug, 2
        while True:
            page_id = f"page.{candidate}"
            path = page_path(page_id)
            if path is None:
                raise ApiError(500, "no page collection can hold a new page")
            if resolve_id(page_id) is None and not path.exists():
                break
            candidate, n = f"{slug}-{n}", n + 1
        frontmatter = {"id": page_id, "type": "page", "title": name, "created": moment.isoformat(timespec="minutes")}
        if contexts:
            frontmatter["in"] = contexts
    body = (body or "").strip("\n").rstrip()
    text = f"\n{body}\n" if body else ""
    write_page(path, frontmatter, text)  # also rebuilds the items.yaml of each context in `in`
    world.note_written(path)
    for fields in diff_blocks(None, page_from_text(path.read_text(encoding="utf-8"), path)):
        world.record({"actor": "principal", "via": f"writer@{world.device}", **fields})
    world.publish({"type": "file", "path": _rel(path)})
    return {"id": page_id, "path": _rel(path), "created": True}


def _store_upload(page_id: str, filename: str, data: bytes) -> dict:
    import env

    page = _page_file(page_id)
    ext = Path(filename or "").suffix.lower()
    if not _EXT_RE.fullmatch(ext):
        ext = ".bin"
    month = env.now().strftime("%Y-%m")
    folder = page.parent / "files" / month
    folder.mkdir(parents=True, exist_ok=True)
    while True:
        name = secrets.token_hex(3) + ext
        target = folder / name
        if not target.exists():
            break
    _write_bytes(target, data)
    return {"path": f"files/{month}/{name}"}


def _checked(world: World, fields: dict) -> None:
    """Refuse an act before anything is applied (validate_act on a stand-in id and time)."""
    import env
    from activity.model import Act, validate_act
    from activity.store import InvalidAct

    rest = {k: v for k, v in fields.items() if k not in ("actor", "via", "op")}
    act = Act(id="2000-01-01.1", t=env.now().isoformat(timespec="seconds"), actor=fields.get("actor"),
              via=fields.get("via"), op=fields.get("op"), fields=rest)
    issues = validate_act(act)
    if issues:
        raise InvalidAct(issues)


def _open_suggestion(ref: object) -> Any:
    from activity.current import load_current
    from activity.model import parse_act_id
    from activity.store import get_act

    try:
        parse_act_id(ref)  # type: ignore[arg-type]
    except ValueError:
        raise ApiError(400, "ref must be the act id of a suggest")
    act = get_act(ref)  # type: ignore[arg-type]
    if act is None:
        raise ApiError(404, f"no act {ref}")
    if act.op != "suggest" or ref not in load_current().get("open_suggestions", []):
        raise ApiError(409, f"{ref} is not an open suggestion")
    return act


def _accept(world: World, fields: dict) -> dict:
    from activity.model import act_to_dict
    from addresses.grammar import parse_address
    from addresses.index import resolve_path
    from pages.lib import apply_act

    _checked(world, fields)
    suggestion = _open_suggestion(fields.get("ref"))
    proposed = suggestion.fields.get("act")
    if not isinstance(proposed, dict):
        raise ApiError(409, "the suggestion holds no act to apply")
    try:
        target = resolve_path(parse_address(str(proposed.get("at", ""))))
    except ValueError:
        target = None
    try:
        apply_act(proposed)
    except (ValueError, LookupError) as exc:
        raise ApiError(409, f"the suggestion no longer applies: {exc}")
    if target is not None:
        world.note_written(target)
        world.publish({"type": "file", "path": _rel(Path(target))})
    return act_to_dict(world.record(fields))


def _reject(world: World, fields: dict) -> dict:
    from activity.model import act_to_dict

    _checked(world, fields)
    _open_suggestion(fields.get("ref"))
    return act_to_dict(world.record(fields))


def _record(world: World, fields: dict) -> dict:
    from activity.model import act_to_dict

    return act_to_dict(world.record(fields))


def _advance_seen(world: World, host: str, act_id: str) -> dict:
    from activity.current import advance_seen

    try:
        seen = advance_seen(host, act_id)
    except LookupError:
        raise ApiError(404, f"no act {act_id}")
    except ValueError as exc:
        raise ApiError(400, str(exc))
    world.publish_current()
    return {"seen": seen}


def _attribute(world: World, raw: str, via: str, session: str | None) -> None:
    root = _principal_root()
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = root / path
    real_root = os.path.realpath(root)
    real = os.path.realpath(os.path.normpath(path))
    if real != real_root and not real.startswith(real_root + os.sep):
        raise ApiError(400, "the path is outside the principal root")
    world.attribute(os.path.relpath(real, real_root).replace(os.sep, "/"), via, session)


def _current(world: World) -> dict:
    from activity.current import load_current

    return {**load_current(), "device": world.device, "version": VERSION}


def _activity(since: str | None) -> list[dict]:
    import env
    from activity.model import act_to_dict, parse_act_id
    from activity.store import read_acts

    if since is not None:
        try:
            parse_act_id(since)
        except ValueError:
            raise ApiError(400, "since must be an act id (<YYYY-MM-DD>.<n>)")
        acts = read_acts(since=since)
    else:
        acts = read_acts(day=env.now().date())
    return [act_to_dict(act) for act in acts]


def _search(q: str, limit: int) -> list[dict]:
    from addresses.index import search_ids

    return search_ids(q, limit)


# --- handlers ----------------------------------------------------------------


@handled
async def get_tree(request: web.Request) -> web.Response:
    world = _world(request)
    return _json(await world.run(world.tree))


@handled
async def get_instance(request: web.Request) -> web.Response:
    from addresses.grammar import parse_address
    from daemon.views import instance_view

    address = _param(request, "address")
    try:
        parse_address(address)
    except ValueError as exc:
        raise ApiError(400, f"not an address: {exc}")
    view = await _world(request).run(instance_view, address)
    if view is None:
        raise ApiError(404, f"nothing at {address}")
    return _json(view)


@handled
async def get_page(request: web.Request) -> web.Response:
    return _json(await _world(request).run(_read_page, _param(request, "id")))


@handled
async def get_document(request: web.Request) -> web.Response:
    return _json(await _world(request).run(_read_document, _param(request, "address")))


@handled
async def get_file(request: web.Request) -> web.StreamResponse:
    page_id, rel = _param(request, "page_id"), _param(request, "path")
    path = await _world(request).run(_file_path, page_id, rel)
    return web.FileResponse(path, headers={
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": _FILE_CSP,
        "Cache-Control": "private, max-age=3600",
    })


@handled
async def get_search(request: web.Request) -> web.Response:
    q = request.query.get("q", "")
    raw = request.query.get("limit")
    limit = 20
    if raw is not None:
        try:
            limit = int(raw)
        except ValueError:
            raise ApiError(400, "limit must be a number")
    limit = max(1, min(limit, SEARCH_LIMIT_MAX))
    return _json(await _world(request).run(_search, q, limit))


@handled
async def get_current(request: web.Request) -> web.Response:
    world = _world(request)
    return _json(await world.run(_current, world))


@handled
async def get_activity(request: web.Request) -> web.Response:
    since = request.query.get("since")
    since = since.strip() if since and since.strip() else None
    return _json(await _world(request).run(_activity, since))


@require("ui")
@handled
async def put_page(request: web.Request) -> web.Response:
    body = await _body(request)
    page_id, markdown = body.get("id"), body.get("markdown")
    base_hash, view = body.get("base_hash"), body.get("view")
    if not isinstance(page_id, str) or not page_id:
        raise ApiError(400, "id is required")
    if not isinstance(markdown, str):
        raise ApiError(400, "markdown must be the whole file as text")
    if base_hash is not None and not isinstance(base_hash, str):
        raise ApiError(400, "base_hash must be the hash you read, or null")
    if view is not None and not _view_ok(view):
        raise ApiError(400, "view must be '<device>.main' or '<device>.side'")
    world = _world(request)
    return _json(await world.run(_save_page, world, page_id, markdown, base_hash, view))


@require("ui")
@handled
async def post_pages(request: web.Request) -> web.Response:
    body = await _body(request)
    now = body.get("now")
    if now is not None and not isinstance(now, bool):
        raise ApiError(400, "now must be true or false")
    world = _world(request)
    return _json(await world.run(_create_page, world, body.get("title"), body.get("in"), bool(now), body.get("body")))


@require("ui")
@handled
async def post_files(request: web.Request) -> web.Response:
    if not request.content_type.startswith("multipart/"):
        raise ApiError(400, "send multipart form data: page_id and file")
    try:
        reader = await request.multipart()
    except (ValueError, AssertionError):
        raise ApiError(400, "send multipart form data: page_id and file")
    page_id: str | None = None
    filename = ""
    data: bytearray | None = None
    async for part in reader:
        if part.name == "page_id":
            page_id = (await part.text()).strip()
        elif part.name == "file":
            filename = part.filename or ""
            data = bytearray()
            while True:
                chunk = await part.read_chunk(65536)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > UPLOAD_MAX:
                    raise ApiError(413, f"the file is larger than {UPLOAD_MAX // (1024 * 1024)} MB")
    if not page_id:
        raise ApiError(400, "page_id is required")
    if data is None:
        raise ApiError(400, "file is required")
    return _json(await _world(request).run(_store_upload, page_id, filename, bytes(data)))


@handled
async def post_act(request: web.Request) -> web.Response:
    creds = get_credentials(request)
    body = await _body(request)
    fields = body.get("fields")
    if not isinstance(fields, dict):
        raise ApiError(400, "fields must be an act without id, t and actor")
    actor = "principal" if creds is not None and creds.kind == "ui" else "jah"
    if "actor" in fields and fields["actor"] != actor:
        raise ApiError(400, f"actor is set from the credential ({actor}), not by the request")
    op = fields.get("op")
    if not isinstance(op, str) or not op:
        raise ApiError(400, "op is required")
    if not may_act(creds, op):
        kind = creds.kind if creds is not None else "no"
        raise ApiError(403, f"the {kind} credential may not send {op}")
    if op == "answer":
        raise ApiError(400, "answer a running session through its approval route")
    world = _world(request)
    fields = {**fields, "actor": actor}
    if actor == "principal" and not fields.get("via"):
        fields["via"] = f"writer@{world.device}"
    if op == "accept":
        return _json(await world.run(_accept, world, fields))
    if op == "reject":
        return _json(await world.run(_reject, world, fields))
    return _json(await world.run(_record, world, fields))


@require("agent")
@handled
async def post_seen(request: web.Request) -> web.Response:
    body = await _body(request)
    host, act_id = body.get("host"), body.get("act_id")
    if not isinstance(host, str) or not host.strip():
        raise ApiError(400, "host must name the chat host (claude-code, codex)")
    if not isinstance(act_id, str):
        raise ApiError(400, "act_id is required")
    world = _world(request)
    return _json(await world.run(_advance_seen, world, host.strip(), act_id))


@require("agent")
@handled
async def post_attribute(request: web.Request) -> web.Response:
    body = await _body(request)
    path, via, session = body.get("path"), body.get("via"), body.get("session")
    if not isinstance(path, str) or not path.strip():
        raise ApiError(400, "path is required")
    if not isinstance(via, str) or not via or any(ch.isspace() for ch in via):
        raise ApiError(400, "via must name the host (claude-code, codex)")
    if session is not None and not (isinstance(session, str) and session):
        raise ApiError(400, "session must be a session id")
    world = _world(request)
    await world.run(_attribute, world, path.strip(), via, session)
    return web.Response(status=204)


HANDLERS: dict[tuple[str, str], Callable[[web.Request], Awaitable[web.StreamResponse]]] = {
    ("GET", "/api/tree"): get_tree,
    ("GET", "/api/instance"): get_instance,
    ("GET", "/api/page"): get_page,
    ("GET", "/api/document"): get_document,
    ("GET", "/api/file"): get_file,
    ("GET", "/api/search"): get_search,
    ("GET", "/api/current"): get_current,
    ("GET", "/api/activity"): get_activity,
    ("PUT", "/api/page"): put_page,
    ("POST", "/api/pages"): post_pages,
    ("POST", "/api/files"): post_files,
    ("POST", "/api/act"): post_act,
    ("POST", "/api/seen"): post_seen,
    ("POST", "/api/attribute"): post_attribute,
    ("GET", "/ws"): ws_route.handler,
}


def setup(app: web.Application) -> None:
    """Add the world routes and `/ws`; give the app a World when it has none (not started)."""
    if WORLD_KEY not in app:
        install(app, World(app["bus"]))
    for method, path, _ui_only in ROUTES:
        app.router.add_route(method, path, HANDLERS[(method, path)])
