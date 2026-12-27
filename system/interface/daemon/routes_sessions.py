#!/usr/bin/env python3
"""Session routes (system/interface/api.md, "Session routes"): start, message, stop, approvals, state; and
the chat hosts with their sign-in ("Chat hosts").

The work is in `daemon.sessions.SessionManager`, kept as `app[SESSIONS_KEY]`.
All but `GET` need the UI credential. Errors answer `{"error": ...}` with the
status api.md names (400, 404, 409, 502), plus `session_id` when a session
folder was already made.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from aiohttp import web

from daemon.auth import require
from daemon.sessions import SessionManager, SessionRefused

SESSIONS_KEY: "web.AppKey[SessionManager]" = web.AppKey("sessions", SessionManager)

# (method, path, needs the UI credential)
ROUTES: tuple[tuple[str, str, bool], ...] = (
    ("POST", "/api/sessions", True),
    ("GET", "/api/sessions/{id}", False),
    ("POST", "/api/sessions/{id}/messages", True),
    ("POST", "/api/sessions/{id}/stop", True),
    ("POST", "/api/sessions/{id}/approvals/{request_id}", True),
    ("GET", "/api/hosts", False),
    ("POST", "/api/hosts/{host}/sign-in", True),
)


def _error(status: int, message: str, **extra: Any) -> web.Response:
    return web.json_response({"error": message, **extra}, status=status)


def _refused(exc: SessionRefused) -> web.Response:
    return _error(exc.status, exc.message, **exc.extra)


async def _body(request: web.Request, *, empty_ok: bool = False) -> dict:
    """The request's JSON object; {} for an empty body when `empty_ok`."""
    raw = await request.read()
    if not raw.strip():
        if empty_ok:
            return {}
        raise SessionRefusedBody("the body must be a JSON object")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise SessionRefusedBody(f"the body is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SessionRefusedBody("the body must be a JSON object")
    return data


class SessionRefusedBody(SessionRefused):
    status = 400


def manager(app: web.Application) -> SessionManager:
    """The app's SessionManager (made by `setup`)."""
    return app[SESSIONS_KEY]


async def start_session(request: web.Request) -> web.Response:
    """POST /api/sessions {host, context?, project?, workflow_id?, target?, prompt} -> {session_id, thread}."""
    try:
        body = await _body(request)
        session = await manager(request.app).start(
            host=body.get("host"),
            prompt=body.get("prompt"),
            context=body.get("context"),
            project=body.get("project"),
            workflow_id=body.get("workflow_id"),
            target=body.get("target"),
        )
    except SessionRefused as exc:
        return _refused(exc)
    return web.json_response({"session_id": session.session_id, "thread": session.thread or ""})


async def get_session(request: web.Request) -> web.Response:
    """GET /api/sessions/{id} -> the session's state."""
    try:
        state = await manager(request.app).state(request.match_info["id"])
    except SessionRefused as exc:
        return _refused(exc)
    return web.json_response(state)


async def post_message(request: web.Request) -> web.Response:
    """POST /api/sessions/{id}/messages {text, attach?} -> 202 {}."""
    try:
        body = await _body(request)
        await manager(request.app).message(request.match_info["id"], body.get("text"), body.get("attach"))
    except SessionRefused as exc:
        return _refused(exc)
    return web.json_response({}, status=202)


async def stop_session(request: web.Request) -> web.Response:
    """POST /api/sessions/{id}/stop -> 202 {}."""
    try:
        await _body(request, empty_ok=True)
        await manager(request.app).stop(request.match_info["id"])
    except SessionRefused as exc:
        return _refused(exc)
    return web.json_response({}, status=202)


async def answer_approval(request: web.Request) -> web.Response:
    """POST /api/sessions/{id}/approvals/{request_id} {allow} -> 200 {}. UI only."""
    try:
        body = await _body(request)
        await manager(request.app).answer(request.match_info["id"], request.match_info["request_id"],
                                          body.get("allow"))
    except SessionRefused as exc:
        return _refused(exc)
    return web.json_response({})


async def get_hosts(request: web.Request) -> web.Response:
    """GET /api/hosts -> each chat host: installed, signed in, its sign-in page open."""
    accounts = await manager(request.app).accounts.all()
    return web.json_response({"hosts": [asdict(account) for account in accounts]})


async def sign_in(request: web.Request) -> web.Response:
    """POST /api/hosts/{host}/sign-in -> 202 {}: the host's own sign-in page opens. UI only."""
    try:
        await manager(request.app).sign_in(request.match_info["host"])
    except SessionRefused as exc:
        return _refused(exc)
    return web.json_response({}, status=202)


HANDLERS = {
    ("POST", "/api/sessions"): start_session,
    ("GET", "/api/sessions/{id}"): get_session,
    ("POST", "/api/sessions/{id}/messages"): post_message,
    ("POST", "/api/sessions/{id}/stop"): stop_session,
    ("POST", "/api/sessions/{id}/approvals/{request_id}"): answer_approval,
    ("GET", "/api/hosts"): get_hosts,
    ("POST", "/api/hosts/{host}/sign-in"): sign_in,
}


def setup(app: web.Application, *, sessions: SessionManager | None = None) -> None:
    """Add the session routes; `app[SESSIONS_KEY]` is `sessions` or a new SessionManager on `app["bus"]` and `app["world"]`."""
    app[SESSIONS_KEY] = sessions if sessions is not None else SessionManager(app["bus"], world=app.get("world"))
    app.on_shutdown.append(_close)
    for method, path, ui_only in ROUTES:
        handler = HANDLERS[(method, path)]
        if ui_only:
            handler = require("ui")(handler)
        app.router.add_route(method, path, handler)


async def _close(app: web.Application) -> None:
    await app[SESSIONS_KEY].close()
