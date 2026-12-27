#!/usr/bin/env python3
"""The daemon's aiohttp application."""

from __future__ import annotations

import warnings
from pathlib import Path

from aiohttp import web

from daemon import auth, routes_interface, routes_sessions, routes_world, static
from daemon.bus import Bus
from daemon.kept import Kept
from daemon.world import World, install

CLIENT_MAX_SIZE = 32 * 1024 * 1024  # a JSON body (a whole page) may be this large; uploads stream


async def _close_bus(app: web.Application) -> None:
    app["bus"].close()


def create_app(
    *,
    agent_token: str | None = None,
    bus: Bus | None = None,
    live: bool = False,
    device: str | None = None,
    debounce: float | None = None,
    observer: str | None = None,
    poll_interval: float | None = None,
    dist: Path | None = None,
    kept: Kept | None = None,
) -> web.Application:
    """The app: the auth middleware, app["bus"], app["auth"], app["world"], GET /open, the world and
    session routes, then the web app (`web/dist`) at `/`.

    `agent_token` is the token `serve.py` writes to daemon.json, in the machine folder
    `env.machine_dir()` (a new one when omitted; read it back from `app["auth"].agent_token`).

    Optional, for `serve.py` and tests:
    - `live`: start the world with the app (rebuild current.yaml, refresh every items.yaml,
      watch the declared files) and stop it at cleanup. Off, the routes still work, but no
      file is watched.
    - `device`: the machine's short name (`writer@<device>`); default from the host name.
    - `debounce`, `observer`, `poll_interval`: the watcher's wait after a change (2 s), its
      watchdog observer (`auto`, `fsevents`, `kqueue`, `polling`) and the polling interval.
    - `kept`: what outlives the process, such as the signed-in browsers (default: nothing does).
    - `dist`: the web app folder to serve (default `system/interface/web/dist`).
    """
    app = web.Application(middlewares=[auth.middleware], client_max_size=CLIENT_MAX_SIZE)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", web.NotAppKeyWarning)
        app["bus"] = bus if bus is not None else Bus()
    auth.setup(app, agent_token=agent_token, kept=kept)
    world = World(app["bus"], device=device, debounce=debounce, observer=observer, poll_interval=poll_interval)
    install(app, world, live=live)
    routes_world.setup(app)
    routes_sessions.setup(app)
    routes_interface.setup(app)
    static.setup(app, dist)
    app.on_shutdown.append(_close_bus)
    return app
