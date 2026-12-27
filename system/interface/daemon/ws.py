#!/usr/bin/env python3
"""`/ws`: the daemon's events to the web app and to a Claude Code channel (system/interface/api.md).

- `/ws?role=ui` (the UI cookie): every bus event but `deliver`: `act`,
  `current`, `file`, `session`.
- `/ws?role=channel&host=claude-code&thread=<id>&session=<id>` (the agent
  credential): one open Claude Code window, registered with
  `Bus.attach_channel`. `thread` is its conversation and `session` the Jah
  session it was started for, each when known; it receives the `deliver`
  events of that session, and is removed with `Bus.detach_channel` when it
  closes.

Every frame is one JSON object. Clients send nothing; a frame from a client is
ignored.
"""

from __future__ import annotations

import asyncio
import json
import re

from aiohttp import WSMsgType, web

from daemon.auth import get_credentials

HEARTBEAT = 30.0  # seconds between pings, so a dead peer is noticed
_HOST_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")


def _refuse(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


async def handler(request: web.Request) -> web.StreamResponse:
    creds = get_credentials(request)
    role = request.query.get("role", "")
    host = request.query.get("host", "")
    if role == "ui":
        if creds is None or creds.kind != "ui":
            return _refuse(403, "/ws?role=ui needs the UI credential")
    elif role == "channel":
        if creds is None or creds.kind != "agent":
            return _refuse(403, "/ws?role=channel needs the agent credential")
        if not _HOST_RE.fullmatch(host):
            return _refuse(400, "a channel names its host: /ws?role=channel&host=claude-code")
    else:
        return _refuse(400, "role must be ui or channel")

    ws = web.WebSocketResponse(heartbeat=HEARTBEAT)
    if not ws.can_prepare(request).ok:
        return _refuse(400, "/ws takes a WebSocket upgrade")
    await ws.prepare(request)

    bus = request.app["bus"]
    channel_id = None
    if role == "channel":
        channel_id = bus.attach_channel(host, thread=request.query.get("thread"), session=request.query.get("session"))
    subscription = bus.subscribe(channel=channel_id)

    async def send_events() -> None:
        async for event in subscription:
            if ws.closed:
                break
            await ws.send_str(json.dumps(event, ensure_ascii=False, default=str))
        if not ws.closed:  # the bus closed (shutdown) or the channel detached: end the reader too
            await ws.close()

    sender = asyncio.ensure_future(send_events())
    try:
        async for message in ws:  # clients send nothing; read only to see the close
            if message.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                break
            if sender.done():
                break
    finally:
        sender.cancel()
        try:
            await sender
        except (asyncio.CancelledError, ConnectionError, RuntimeError):
            pass
        await subscription.aclose()
        if channel_id is not None:
            bus.detach_channel(channel_id)
        if not ws.closed:
            await ws.close()
    return ws
