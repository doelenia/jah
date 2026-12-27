#!/usr/bin/env python3
"""A fake daemon for the hook and MCP tests: the agent's side of system/interface/api.md, nothing more.

    daemon = FakeDaemon()                     # listens on 127.0.0.1, in its own thread
    daemon.write_daemon_json()                # daemon.json in env.machine_dir() ($JAH_STATE in tests)
    daemon.deliver("session.demo.2026-12-22-001", "Look at this block")
    daemon.requests                           # [{"method", "path", "auth", "body"}, …]
    daemon.close()

It follows api.md for what the hooks and the MCP server use, and is built
from that file alone (not from the daemon's code, which other lanes write):

- every request must name a loopback `Host` (403), and carry the agent's
  `Authorization: Bearer <agent_token>` (401 without one or with another);
- `POST /api/act {fields}`: the agent may send `AGENT_OPS` only (403 for any
  other op, 400 for an `actor` other than jah); answers the act with `id`,
  `t`, `actor: jah`, never writing the record;
- `POST /api/seen {host, act_id}` → `{seen}`, never moving a mark back;
- `POST /api/attribute {path, via, session?}` → 204;
- `GET /api/interface` → `{version, busy}`, as this checkout's version;
- `/ws?role=channel&host=claude-code`: a channel; `deliver(...)` sends
  `{"type": "deliver", "host", "session_id", "text"}` to the newest channel
  of that host only. Frames from a client are ignored.

`answers[path] = (status, body)` replaces the answer of a POST route.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from aiohttp import web

AGENT_OPS = frozenset({"open", "close", "suggest", "message"})
VERSION = (Path(__file__).resolve().parents[2] / "release" / "VERSION").read_text(encoding="utf-8").strip()
LOOPBACK = ("127.0.0.1", "localhost", "::1", "[::1]")


class FakeDaemon:
    def __init__(self, token: str = "agent-t0k", now: str = "2026-12-22T18:00:00-03:00"):
        self.token = token
        self.now = now
        self.requests: list[dict[str, Any]] = []
        self.answers: dict[str, tuple[int, Any]] = {}
        self.seen: dict[str, str] = {}
        self.channels: list[tuple[str, web.WebSocketResponse]] = []
        self.channel_log: list[str] = []  # hosts of every channel ever attached
        self._next = 900
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="fake-daemon", daemon=True)
        self._thread.start()
        self._runner: web.AppRunner | None = None
        self.port = asyncio.run_coroutine_threadsafe(self._start(), self._loop).result(timeout=10)

    # --- for the tests ----------------------------------------------------------

    def info(self) -> dict:
        """What the daemon writes to daemon.json (its pid is this process, which is alive)."""
        return {"port": self.port, "pid": os.getpid(), "agent_token": self.token, "started": self.now}

    def write_daemon_json(self, path: Path | None = None) -> Path:
        """Write daemon.json where the daemon would: `activity.store.daemon_file()` (env.machine_dir())."""
        if path is None:
            from activity.store import daemon_file

            path = daemon_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.info()), encoding="utf-8")
        return path

    def deliver(self, session_id: str | None, text: str, host: str = "claude-code") -> bool:
        """Send a deliver event to the newest channel of `host`; False when none is attached."""
        return asyncio.run_coroutine_threadsafe(self._deliver(session_id, text, host), self._loop).result(timeout=10)

    def send_raw(self, frame: Any, host: str = "claude-code") -> bool:
        """Send any frame to the newest channel of `host` (to check that only deliver events count)."""
        return asyncio.run_coroutine_threadsafe(self._send(frame, host), self._loop).result(timeout=10)

    def wait_for_channel(self, host: str = "claude-code", timeout: float = 15.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if any(h == host for h, _ in list(self.channels)):
                return True
            time.sleep(0.05)
        return False

    def posts(self, path: str) -> list[dict]:
        return [r for r in self.requests if r["method"] == "POST" and r["path"] == path]

    def close(self) -> None:
        """Stop listening (daemon.json, if written, stays behind: a stale file). Safe to call twice."""
        if self._loop.is_closed():
            return
        if self._runner is not None:
            asyncio.run_coroutine_threadsafe(self._stop(), self._loop).result(timeout=10)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=10)
        self._loop.close()

    # --- the server -------------------------------------------------------------

    async def _start(self) -> int:
        app = web.Application(middlewares=[self._auth])
        app.router.add_post("/api/act", self._act)
        app.router.add_post("/api/seen", self._seen)
        app.router.add_post("/api/attribute", self._attribute)
        app.router.add_get("/api/interface", self._interface)
        app.router.add_get("/ws", self._ws)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        return self._runner.addresses[0][1]

    async def _stop(self) -> None:
        for _, ws in list(self.channels):
            await ws.close()
        await self._runner.cleanup()

    @web.middleware
    async def _auth(self, request: web.Request, handler):
        body: Any = None
        if request.method == "POST" and request.can_read_body:
            try:
                body = await request.json()
            except ValueError:
                body = "<not json>"
        self.requests.append(
            {"method": request.method, "path": request.path, "auth": request.headers.get("Authorization"),
             "query": dict(request.query), "body": body}
        )
        host = (request.host or "").rsplit(":", 1)[0] if not (request.host or "").startswith("[") else "[::1]"
        if host not in LOOPBACK:
            return _error(403, "the Host must be loopback")
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return _error(401, "no credential")
        if auth[len("Bearer "):] != self.token:
            return _error(401, "unknown agent token")
        request["body"] = body
        if request.method == "POST" and request.path in self.answers:
            status, answer = self.answers[request.path]
            if status == 204:
                return web.Response(status=204)
            return web.json_response(answer, status=status)
        return await handler(request)

    async def _act(self, request: web.Request) -> web.Response:
        body = request["body"]
        fields = body.get("fields") if isinstance(body, dict) else None
        if not isinstance(fields, dict):
            return _error(400, "fields is required")
        if fields.get("actor") not in (None, "jah"):
            return _error(400, "actor is set from the credential")
        op = fields.get("op")
        if op not in AGENT_OPS:
            return _error(403, f"the agent credential may not send {op!r}")
        self._next += 1
        act = {"id": f"2026-12-22.{self._next}", "t": self.now, "actor": "jah",
               **{k: v for k, v in fields.items() if k != "actor"}}
        return web.json_response(act)

    async def _seen(self, request: web.Request) -> web.Response:
        body = request["body"]
        if not isinstance(body, dict) or not isinstance(body.get("host"), str) or not isinstance(body.get("act_id"), str):
            return _error(400, "host and act_id are required")
        host, act_id = body["host"], body["act_id"]
        if _key(act_id) is None:
            return _error(404, f"unknown act id {act_id}")
        old = self.seen.get(host)
        if old is None or _key(old) < _key(act_id):
            self.seen[host] = act_id
        return web.json_response({"seen": dict(self.seen)})

    async def _interface(self, request: web.Request) -> web.Response:
        return web.json_response({"version": VERSION, "busy": False})

    async def _attribute(self, request: web.Request) -> web.Response:
        body = request["body"]
        if not isinstance(body, dict) or not isinstance(body.get("path"), str) or not isinstance(body.get("via"), str):
            return _error(400, "path and via are required")
        return web.Response(status=204)

    async def _ws(self, request: web.Request) -> web.StreamResponse:
        if request.query.get("role") != "channel" or request.query.get("host") != "claude-code":
            return _error(403, "the agent credential connects only as role=channel&host=claude-code")
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        entry = (request.query["host"], ws)
        self.channels.append(entry)
        self.channel_log.append(entry[0])
        try:
            async for _ in ws:  # clients send nothing; a frame from one is ignored
                pass
        finally:
            if entry in self.channels:
                self.channels.remove(entry)
        return ws

    async def _deliver(self, session_id: str | None, text: str, host: str) -> bool:
        return await self._send({"type": "deliver", "host": host, "session_id": session_id, "text": text}, host)

    async def _send(self, frame: Any, host: str) -> bool:
        newest = [ws for h, ws in self.channels if h == host]
        if not newest:
            return False
        await newest[-1].send_json(frame)
        return True


def _error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


def _key(act_id: str) -> tuple[str, int] | None:
    day, _, n = act_id.rpartition(".")
    if len(day) != 10 or not n.isdigit():
        return None
    return day, int(n)
