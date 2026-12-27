#!/usr/bin/env python3
"""The interface about itself (system/interface/api.md): how it is, and opening it in the principal's browser.

`check-interface` (engines/interfaces/running.py) is what asks.
"""

from __future__ import annotations

import asyncio
import webbrowser

from aiohttp import web

from daemon.auth import AUTH_KEY, AuthState
from daemon.routes_sessions import manager
from daemon.routes_world import VERSION

OPEN_TTL = 60.0  # seconds the link it opens is good for


async def open_browser(auth: AuthState, port: int) -> bool:
    """Open a one-time link in the principal's own browser; False when there is none."""
    link = f"http://127.0.0.1:{port}/open?key={auth.new_open_key(ttl=OPEN_TTL)}"
    return await asyncio.to_thread(webbrowser.open, link)


async def get_interface(request: web.Request) -> web.Response:
    """GET /api/interface -> {version, busy}."""
    return web.json_response({"version": VERSION, "busy": manager(request.app).busy()})


async def open_interface(request: web.Request) -> web.Response:
    """POST /api/interface/open -> 202 {}: opens a one-time link in the principal's own browser.

    The link is not in the answer, so an agent can show the interface but cannot sign in to it.
    """
    if not await open_browser(request.app[AUTH_KEY], request.url.port or 80):
        return web.json_response({"error": "no browser could be opened here"}, status=500)
    return web.json_response({}, status=202)


ROUTES = (  # method, path, UI only
    ("GET", "/api/interface", False),
    ("POST", "/api/interface/open", False),
)


def setup(app: web.Application) -> None:
    app.router.add_get("/api/interface", get_interface)
    app.router.add_post("/api/interface/open", open_interface)
