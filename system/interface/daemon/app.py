#!/usr/bin/env python3
"""The daemon's aiohttp application."""

from __future__ import annotations

import warnings

from aiohttp import web

from daemon import auth, routes_sessions, routes_world
from daemon.bus import Bus


async def _close_bus(app: web.Application) -> None:
    app["bus"].close()


def create_app(*, agent_token: str | None = None, bus: Bus | None = None) -> web.Application:
    """The app: the auth middleware, app["bus"], app["auth"], GET /open, the world and session routes.

    `agent_token` is the token `serve.py` writes to daemon.json, in the machine folder
    `env.machine_dir()` (a new one when omitted; read it back from `app["auth"].agent_token`).
    """
    app = web.Application(middlewares=[auth.middleware])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", web.NotAppKeyWarning)
        app["bus"] = bus if bus is not None else Bus()
    auth.setup(app, agent_token=agent_token)
    routes_world.setup(app)
    routes_sessions.setup(app)
    app.on_shutdown.append(_close_bus)
    return app
