#!/usr/bin/env python3
"""World routes (system/interface/api.md). Stubs answering 501 until lane J10."""

from __future__ import annotations

from aiohttp import web

from daemon.auth import require

_LANE = "J10"


def _not_built(route: str):
    async def handler(request: web.Request) -> web.Response:
        return web.json_response({"error": "not built yet", "route": route, "lane": _LANE}, status=501)

    handler.__name__ = "not_built_" + route.replace(" ", "_").replace("/", "_").strip("_")
    return handler


# (method, path, needs the UI credential)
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
    ("POST", "/api/files", False),
    ("POST", "/api/act", False),
    ("POST", "/api/seen", False),
    ("POST", "/api/attribute", False),
    ("GET", "/ws", False),
)


def setup(app: web.Application) -> None:
    for method, path, ui_only in ROUTES:
        handler = _not_built(f"{method} {path}")
        if ui_only:
            handler = require("ui")(handler)
        app.router.add_route(method, path, handler)
