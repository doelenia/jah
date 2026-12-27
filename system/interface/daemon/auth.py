#!/usr/bin/env python3
"""The daemon's two credentials (system/interface/api.md).

- **Agent:** `Authorization: Bearer <agent_token>`, the token `serve.py` writes
  to `daemon.json` in this machine's state folder, `env.machine_dir()`
  (`activity.store.daemon_file()`), outside the repo and the principal's tree.
  Hooks and the MCP server use it. It may read, append `AGENT_OPS` through
  `/api/act`, move `seen` and attribute writes. It can never accept, reject
  or answer.
- **UI:** the cookie `jah_ui_<port>` (HttpOnly, SameSite=Strict), set only by
  `GET /open?key=<one-time key>`. The key lives in memory and is never written
  to disk. The cookie covers page loads, `<img>` and `/ws`, and lasts: the
  daemon keeps its SHA-256 (`daemon/kept.py`), so a restart does not sign the
  browser out. (The port is in the name because a browser sends every
  127.0.0.1 cookie to every port.)

Every request needs one of the two, except `GET /open`. Requests must name a
loopback host (127.0.0.1, localhost, ::1), which turns away DNS rebinding. A
UI request is refused when the browser says it came from another site
(`Sec-Fetch-Site`), and a UI request that changes something (any method but
GET, HEAD, OPTIONS) or opens a WebSocket must come from the daemon's own
origin: its `Origin` header equals `http://<Host>`, or, with no `Origin`,
`Sec-Fetch-Site` is `same-origin`. Clients that are not browsers use the
agent credential, which is not origin-checked.

The limit: this stops Jah from answering its own requests through the bridge.
It does not stop a hostile program running as the principal's user.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import json
import secrets
import time
import warnings
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Literal

from aiohttp import web

from activity.model import AGENT_OPS, LOOKING_OPS, PRINCIPAL_OPS

from daemon.kept import Kept

UI_COOKIE = "jah_ui"  # with the port: cookie_name()
COOKIE_DAYS = 400     # the longest a browser keeps one
AUTH_KEY = "auth"  # app["auth"]: the AuthState
KINDS = ("ui", "agent")
OPEN_PATH = "/open"
PUBLIC_PATHS = frozenset({OPEN_PATH})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
BROWSER_SITES_OK = frozenset({"same-origin", "none"})

# What each credential may append through POST /api/act.
ACT_OPS: dict[str, frozenset[str]] = {
    "ui": LOOKING_OPS | PRINCIPAL_OPS,
    "agent": AGENT_OPS,
}

Handler = Callable[..., Awaitable[web.StreamResponse]]

# What a browser that is not signed in sees at any address.
NOT_SIGNED_IN = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Jah</title>
<style>
:root { color-scheme: light dark }
body { max-width: 34rem; margin: 20vh auto; padding: 0 1.5rem; font: 20px/1.5 Georgia, serif }
code { display: block; margin-top: 1rem; padding: .6rem .8rem; border: 1px solid; border-radius: 4px; font: 14px/1.5 ui-monospace, monospace; overflow-wrap: anywhere }
</style>
<p>This browser is not signed in to Jah.</p>
<p>Ask Jah to open the interface, or run this in the Jah folder:</p>
<code>python3 system/engines/cli.py check-interface --open</code>
</html>
"""


@dataclass(frozen=True)
class Credentials:
    kind: Literal["ui", "agent"]


# request[CREDENTIALS_KEY]: the Credentials the middleware found (read it with get_credentials).
CREDENTIALS_KEY: "web.RequestKey[Credentials]" = web.RequestKey("credentials", Credentials)


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


class AuthState:
    """The daemon's secrets: the agent token and one-time keys, in memory only; signed-in browsers, by digest."""

    def __init__(self, agent_token: str | None = None, kept: Kept | None = None) -> None:
        self.agent_token = agent_token or secrets.token_urlsafe(32)
        self._open_keys: dict[str, float | None] = {}  # digest -> expiry (monotonic) or None
        self._kept = kept if kept is not None else Kept()

    def new_open_key(self, ttl: float | None = None) -> str:
        """A one-time key for `GET /open?key=…`. Optionally expires after `ttl` seconds."""
        key = secrets.token_urlsafe(32)
        self._open_keys[_digest(key)] = time.monotonic() + ttl if ttl else None
        return key

    def redeem_open_key(self, key: str) -> str | None:
        """Use up a one-time key: a new UI session token, or None if the key is unknown, used or expired."""
        if not key:
            return None
        digest = _digest(key)
        if digest not in self._open_keys:
            return None
        expiry = self._open_keys.pop(digest)
        if expiry is not None and time.monotonic() > expiry:
            return None
        token = secrets.token_urlsafe(32)
        self._kept.sign_in(_digest(token))
        return token

    def check_agent(self, token: str) -> bool:
        return bool(token) and hmac.compare_digest(token.encode("utf-8"), self.agent_token.encode("utf-8"))

    def check_ui(self, token: str) -> bool:
        return bool(token) and _digest(token) in self._kept.signed_in

    def anyone_signed_in(self) -> bool:
        return bool(self._kept.signed_in)


def cookie_name(request: web.Request) -> str:
    return f"{UI_COOKIE}_{request.url.port}"


def _error(exc: type[web.HTTPException], message: str, **headers: str) -> web.HTTPException:
    return exc(
        text=json.dumps({"error": message}),
        content_type="application/json",
        headers=headers or None,
    )


def _state(request: web.Request) -> AuthState:
    state = request.config_dict.get(AUTH_KEY)
    if not isinstance(state, AuthState):
        raise _error(web.HTTPInternalServerError, "auth is not set up (auth.setup)")
    return state


def _host_ok(request: web.Request) -> bool:
    try:
        host = request.url.host
    except (ValueError, TypeError):
        return False
    return (host or "").strip("[]").lower() in LOOPBACK_HOSTS


def _own_origin(request: web.Request) -> str:
    return f"{request.scheme}://{request.host}".lower()


def _is_websocket(request: web.Request) -> bool:
    return request.headers.get("Upgrade", "").lower() == "websocket"


def _ui_credentials(request: web.Request, state: AuthState) -> Credentials | None:
    token = request.cookies.get(cookie_name(request), "")
    if not state.check_ui(token):
        return None
    site = request.headers.get("Sec-Fetch-Site")
    if site is not None and site.lower() not in BROWSER_SITES_OK:
        raise _error(web.HTTPForbidden, f"refused: a {site} request with the UI credential")
    if request.method not in SAFE_METHODS or _is_websocket(request):
        origin = request.headers.get("Origin")
        if origin is not None:
            if origin.lower() != _own_origin(request):
                raise _error(web.HTTPForbidden, "refused: changes must come from the daemon's own origin")
        elif (site or "").lower() != "same-origin":
            raise _error(web.HTTPForbidden, "refused: changes must come from the daemon's own origin")
    return Credentials(kind="ui")


def credentials_for(request: web.Request) -> Credentials | None:
    """The credentials a request carries, or None. Raises 401/403 for a bad one."""
    state = _state(request)
    header = request.headers.get("Authorization")
    if header is not None:
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not state.check_agent(token.strip()):
            raise _error(web.HTTPUnauthorized, "invalid agent token", **{"WWW-Authenticate": 'Bearer realm="jah"'})
        return Credentials(kind="agent")
    return _ui_credentials(request, state)


@web.middleware
async def middleware(request: web.Request, handler: Handler) -> web.StreamResponse:
    """Refuse any request without a credential (except GET /open); set request["credentials"]."""
    if not _host_ok(request):
        raise _error(web.HTTPForbidden, "refused: the daemon answers only on 127.0.0.1 and localhost")
    if request.path in PUBLIC_PATHS:
        return await handler(request)
    creds = credentials_for(request)
    if creds is None:
        if request.method == "GET" and request.headers.get("Sec-Fetch-Dest") == "document":
            return web.Response(status=401, text=NOT_SIGNED_IN, content_type="text/html",
                                headers={"Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
        raise _error(
            web.HTTPUnauthorized,
            "no credential: open Jah with `check-interface --open`, or send the agent token",
            **{"WWW-Authenticate": 'Bearer realm="jah"'},
        )
    request[CREDENTIALS_KEY] = creds
    return await handler(request)


def get_credentials(request: web.Request) -> Credentials | None:
    """The credentials the middleware found for this request."""
    creds = request.get(CREDENTIALS_KEY)
    return creds if isinstance(creds, Credentials) else None


def require(kind: str, *more: str) -> Callable[[Handler], Handler]:
    """Decorate a handler so that only the named credential kind(s) reach it (else 403).

        @require("ui")
        async def put_page(request): ...
    """
    kinds = frozenset((kind, *more))
    unknown = kinds - set(KINDS)
    if unknown:
        raise ValueError(f"unknown credential kind(s): {', '.join(sorted(unknown))}")
    label = " or ".join(k for k in KINDS if k in kinds)

    def decorator(handler: Handler) -> Handler:
        @functools.wraps(handler)
        async def wrapper(*args: Any, **kwargs: Any) -> web.StreamResponse:
            request = args[-1]
            if isinstance(request, web.View):
                request = request.request
            creds = get_credentials(request)
            if creds is None:
                raise _error(web.HTTPUnauthorized, "no credential")
            if creds.kind not in kinds:
                raise _error(web.HTTPForbidden, f"needs the {label} credential")
            return await handler(*args, **kwargs)

        wrapper.required_kinds = kinds  # type: ignore[attr-defined]
        return wrapper

    return decorator


def may_act(credentials: Credentials | str | None, op: str) -> bool:
    """May this credential append `op` through POST /api/act?"""
    kind = credentials.kind if isinstance(credentials, Credentials) else credentials
    return kind in ACT_OPS and op in ACT_OPS[kind]


async def open_handler(request: web.Request) -> web.StreamResponse:
    """GET /open?key=…: trade a one-time key for the UI cookie, then go to /."""
    token = _state(request).redeem_open_key(request.query.get("key", ""))
    if token is None:
        raise _error(web.HTTPForbidden, "this link was already used or is not valid; `check-interface --open` opens a new one")
    response = web.Response(
        status=302,
        headers={"Location": "/", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
    response.set_cookie(cookie_name(request), token, httponly=True, samesite="Strict", path="/", max_age=COOKIE_DAYS * 86400)
    return response


def setup(app: web.Application, agent_token: str | None = None, kept: Kept | None = None) -> AuthState:
    """Put the credentials on an app: app["auth"], the middleware, and GET /open."""
    state = AuthState(agent_token, kept)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", web.NotAppKeyWarning)
        app[AUTH_KEY] = state
    if middleware not in app.middlewares:
        app.middlewares.append(middleware)
    app.router.add_get(OPEN_PATH, open_handler)
    return state
