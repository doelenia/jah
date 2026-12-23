#!/usr/bin/env python3
"""Session routes (system/interface/api.md). Stubs answering 501 until lane J11."""

from __future__ import annotations

from aiohttp import web

from daemon.auth import require

_LANE = "J11"


def _not_built(route: str):
    async def handler(request: web.Request) -> web.Response:
        return web.json_response({"error": "not built yet", "route": route, "lane": _LANE}, status=501)

    handler.__name__ = "not_built_" + route.replace(" ", "_").replace("/", "_").strip("_")
    return handler


# (method, path, needs the UI credential)
ROUTES: tuple[tuple[str, str, bool], ...] = (
    ("POST", "/api/sessions", False),
    ("GET", "/api/sessions/{id}", False),
    ("POST", "/api/sessions/{id}/messages", False),
    ("POST", "/api/sessions/{id}/stop", False),
    ("POST", "/api/sessions/{id}/approvals/{request_id}", True),
)


def setup(app: web.Application) -> None:
    for method, path, ui_only in ROUTES:
        handler = _not_built(f"{method} {path}")
        if ui_only:
            handler = require("ui")(handler)
        app.router.add_route(method, path, handler)
