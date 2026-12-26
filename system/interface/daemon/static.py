#!/usr/bin/env python3
"""The web app: `system/interface/web/dist/`, served at `/` to the UI credential.

`dist/index.html` loads `/assets/*` by absolute path, so `dist/` is served at
the root. The auth middleware already refuses a request without a credential;
the web app is for the UI cookie (`GET /open` first). These routes are added
last, after the world and session routes, so `/{path}` never hides an API route.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from aiohttp import web

from daemon.auth import require

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
DIST_KEY = "dist"  # app["dist"]: the folder served


def _not_found(message: str) -> web.Response:
    return web.json_response({"error": message}, status=404)


def _dist(request: web.Request) -> Path:
    return request.app.get(DIST_KEY) or DIST


def _serve(path: Path, *, index: bool) -> web.StreamResponse:
    headers = {"X-Content-Type-Options": "nosniff"}
    if index:
        headers["Cache-Control"] = "no-store"
        headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    elif "/assets/" in path.as_posix():
        headers["Cache-Control"] = "private, max-age=31536000, immutable"
    content_type, _ = mimetypes.guess_type(path.name)
    if content_type:
        headers["Content-Type"] = content_type
    return web.FileResponse(path, headers=headers)


@require("ui")
async def index(request: web.Request) -> web.StreamResponse:
    page = _dist(request) / "index.html"
    if not page.is_file():
        return web.json_response(
            {"error": "the web app is not built: cd system/interface/web && npm ci && npm run build"}, status=503)
    return _serve(page, index=True)


@require("ui")
async def asset(request: web.Request) -> web.StreamResponse:
    tail = request.match_info.get("path", "")
    if tail == "api" or tail.startswith(("api/", "ws")):
        return _not_found(f"no route {request.path}")
    base = _dist(request).resolve()
    target = (base / tail).resolve()
    if base not in target.parents or not target.is_file():
        return _not_found(f"no file {request.path}")
    return _serve(target, index=target.name == "index.html")


def setup(app: web.Application, dist: Path | None = None) -> None:
    """Serve `dist` (default `system/interface/web/dist`) at `/`. Call after every other route."""
    import warnings

    if dist is not None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", web.NotAppKeyWarning)
            app[DIST_KEY] = Path(dist)
    app.router.add_get("/", index)
    app.router.add_get("/{path:.+}", asset)
