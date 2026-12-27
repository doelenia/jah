#!/usr/bin/env python3
"""Jah's MCP server over stdio, for Claude Code and Codex.

    system/interface/.venv/bin/python system/interface/mcp_server/server.py --host claude-code
    system/interface/.venv/bin/python system/interface/mcp_server/server.py --host codex
    system/interface/.venv/bin/python system/interface/mcp_server/server.py --host claude-code --channel

Tools (`tools.py` holds what they do):

- `jah_activity(since?, cap?, format?)`: what the principal did, in full: the
  prompt note's content without its cap (or the record lines). Read-only.
- `jah_act(fields)`: makes an act as Jah (`actor: jah`, `via: <host>`),
  limited to `AGENT_OPS`; a change to a page that requires approval goes in
  as a `suggest`. `accept`, `reject` and `answer` are refused.
- `jah_list_items(context, type?)`: what is linked to a context. Read-only.

With `--channel` (Claude Code only) it is also a Claude Code channel
(channels-reference.md): it declares `experimental["claude/channel"]`,
connects to the daemon's `/ws?role=channel&host=claude-code` with the agent
credential from `daemon.json`, turns each `deliver` event into one
`notifications/claude/channel`, and offers the `reply` tool. It never declares
`claude/channel/permission`, so the permission relay stays off (dev-plan Q5,
Q11). A channel serves the MCP handshake era only (`initialize`): Claude Code
does not register a channel server that negotiates revision 2026-07-28
(channels.md). The connection to the daemon is retried while the server runs,
since the daemon may start, stop or restart (each start writes a new token).

Without `--channel` the server answers both MCP eras (the SDK's `Server.run`).
Spec: system/agent/interface.md §6; system/interface/api.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

if __package__ in (None, ""):  # run as a script: import as the package, never this folder's bare names
    _here = str(Path(__file__).resolve().parent)
    if sys.path and sys.path[0] == _here:
        sys.path.pop(0)
    for _path in (Path(__file__).resolve().parents[1], Path(__file__).resolve().parents[2] / "engines"):
        if str(_path) not in sys.path:
            sys.path.insert(0, str(_path))

import anyio
import mcp_types as types
from mcp.server.connection import Connection
from mcp.server.lowlevel.server import Server
from mcp.server.runner import serve_connection
from mcp.server.stdio import stdio_server
from mcp.shared.jsonrpc_dispatcher import JSONRPCDispatcher

from mcp_server import tools

SERVER_NAME = "jah"
HOSTS = ("claude-code", "codex")
CHANNEL_HOST = "claude-code"
CHANNEL_CAPABILITY = "claude/channel"
CHANNEL_METHOD = "notifications/claude/channel"
RETRY_MIN = 1.0   # seconds before the channel tries the daemon again
RETRY_MAX = 30.0
HEARTBEAT = 30.0  # seconds between WebSocket pings to the daemon

INSTRUCTIONS = (
    "Jah is the principal's local personal OS. jah_activity tells you what the principal did and what they have "
    "open; the note at each prompt points to it for the rest. jah_act records an act as Jah: open or close a pane, "
    "send a message to a Jah session, or suggest a change. A change to a page the principal did not ask for goes in "
    "as a suggest, which they accept or reject beside the block; when they asked for the change in words, write the "
    "file instead. Never accept, reject or answer for the principal. jah_list_items lists what is linked to a context."
)
CHANNEL_INSTRUCTIONS = (
    " Messages from the principal's Jah interface arrive as <channel source=\"...\" session_id=\"...\">: the "
    "principal's words for that Jah session, sent while you run. Reply with the reply tool, passing that session_id."
)


def tool_list(channel: bool = False) -> list[types.Tool]:
    """The tools this server offers (`reply` only with the channel)."""
    read_only = types.ToolAnnotations(read_only_hint=True)
    found = [
        types.Tool(
            name="jah_activity",
            description=(
                "What the principal did in Jah: the current view and selection, then the acts in time order, grouped "
                "by instance. With since (an act id such as 2026-12-22.7, read as a position), the acts after it; "
                "without, today's. format 'lines' gives the record lines (JSON) instead of the note. Does not move "
                "the prompt note's mark."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "since": {"type": "string", "description": "an act id; the acts after it (not included)"},
                    "cap": {"type": "integer", "description": f"most characters to return (default {tools.FULL_CAP})"},
                    "format": {"type": "string", "enum": list(tools.FORMATS), "description": "note (default) or lines"},
                },
            },
            annotations=read_only,
        ),
        types.Tool(
            name="jah_act",
            description=(
                "Record an act as Jah (actor jah; via is set by the server). fields is an act without id, t and "
                "actor (system/agent/interface.md §3). Allowed ops: open and close (at, view such as mac.side), "
                "message (at: a session id, after: the text), suggest (at, act: the proposed act, why, evidence?). "
                "An edit, insert, move or delete on a page that requires approval goes in as a suggest of that "
                "change (why required); elsewhere, change a file by writing it. To suggest where a page or some of its "
                "lines belong: edit at page.x#in, with after the whole new in: [\"project.y\"], or {\"project.y\": "
                "[\"k3f9\", \":37-72\"]} for lines, each by its id or by its range as jah_activity shows it. "
                "accept, reject and answer are the "
                "principal's and are refused."
            ),
            input_schema={
                "type": "object",
                "properties": {"fields": {"type": "object", "description": "the act: op, at and the op's fields"}},
                "required": ["fields"],
            },
        ),
        types.Tool(
            name="jah_list_items",
            description=(
                "What is linked to a context (from the items' in fields), by type: each {id, path, title}. context is "
                "a context id (project.demo, personal.main), a project name or a path; type keeps one item type."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "context": {"type": "string", "description": "context id, project name or path"},
                    "type": {"type": "string", "description": "an item type key such as page or session"},
                },
                "required": ["context"],
            },
            annotations=read_only,
        ),
    ]
    if channel:
        found.append(
            types.Tool(
                name="reply",
                description=(
                    "Answer a message that arrived over the Jah channel: it goes to the principal's interface as a "
                    "message act on that session."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "session_id": {"type": "string", "description": "the session_id of the <channel> tag"},
                        "text": {"type": "string", "description": "the message"},
                    },
                    "required": ["session_id", "text"],
                },
            )
        )
    return found


def call(name: str, arguments: dict[str, Any] | None, *, host: str, channel: bool = False) -> tuple[str, dict | None]:
    """Run one tool: its text and, for JSON answers, the same as structured content. Raises `tools.Refused`."""
    args = arguments if isinstance(arguments, dict) else {}
    if name == "jah_activity":
        text = tools.activity(
            args.get("since"),
            cap=args.get("cap", tools.FULL_CAP),
            format=args.get("format", "note"),
        )
        return text, None
    if name == "jah_act":
        result = tools.act(args.get("fields"), host=host)
    elif name == "jah_list_items":
        result = tools.list_items(args.get("context"), args.get("type"))
    elif name == "reply" and channel:
        result = tools.reply(args.get("session_id"), args.get("text"), host=host)
    else:
        raise tools.Refused(f"unknown tool {name!r}")
    return json.dumps(result, ensure_ascii=False, indent=2), result


def build_server(host: str = CHANNEL_HOST, channel: bool = False) -> Server:
    """The low-level MCP server: tools/list and tools/call over `tools.py`."""
    if host not in HOSTS:
        raise ValueError(f"host must be one of {', '.join(HOSTS)}, not {host!r}")
    offered = tool_list(channel)

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=offered)

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            text, structured = await anyio.to_thread.run_sync(
                partial(call, params.name, params.arguments, host=host, channel=channel)
            )
        except tools.Refused as exc:
            lines = [str(exc), *(f"- {issue}" for issue in exc.issues)]
            return types.CallToolResult(content=[types.TextContent(text="\n".join(lines))], is_error=True)
        except Exception as exc:  # noqa: BLE001 - shown to the agent, not a protocol error
            return types.CallToolResult(
                content=[types.TextContent(text=f"{params.name} failed: {type(exc).__name__}: {exc}")], is_error=True
            )
        return types.CallToolResult(content=[types.TextContent(text=text)], structured_content=structured)

    return Server(
        SERVER_NAME,
        version=_version(),
        instructions=INSTRUCTIONS + (CHANNEL_INSTRUCTIONS if channel else ""),
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )


def channel_params(event: Any, host: str = CHANNEL_HOST) -> dict | None:
    """The `notifications/claude/channel` params for one daemon event, or None when it is not a deliver for `host`.

    `content` is the text; `meta` carries `session_id` (meta keys must be
    identifiers, and values strings: channels-reference.md).
    """
    if not isinstance(event, dict) or event.get("type") != "deliver":
        return None
    if event.get("host") not in (None, host):
        return None
    text = event.get("text")
    if not isinstance(text, str):
        return None
    params: dict[str, Any] = {"content": text}
    session_id = event.get("session_id")
    if isinstance(session_id, str) and session_id:
        params["meta"] = {"session_id": session_id}
    return params


def channel_url(info: dict, host: str = CHANNEL_HOST) -> str:
    """The daemon's channel WebSocket for `daemon.json` contents, saying which conversation this window is in.

    Claude Code sets `CLAUDE_CODE_SESSION_ID` for its MCP servers (after `--resume`, the resumed one);
    `JAH_SESSION` is set when the window was started for a Jah session.
    """
    query = {"role": "channel", "host": host, "thread": os.environ.get("CLAUDE_CODE_SESSION_ID"),
             "session": os.environ.get("JAH_SESSION")}
    return f"ws://127.0.0.1:{info['port']}/ws?" + urlencode({k: v for k, v in query.items() if v})


async def channel_loop(
    connection: Connection,
    host: str = CHANNEL_HOST,
    *,
    retry_min: float = RETRY_MIN,
    retry_max: float = RETRY_MAX,
) -> None:
    """After the handshake, keep a channel connection to the daemon and forward each `deliver` as a notification.

    Reads `daemon.json` before each attempt (the token changes at each daemon
    start), and waits `retry_min`, doubling up to `retry_max`, between failed
    attempts. Runs until cancelled.
    """
    import aiohttp

    from activity.store import daemon_info

    await connection.initialized.wait()
    delay = retry_min
    while True:
        info = daemon_info()
        if info and isinstance(info.get("port"), int) and isinstance(info.get("agent_token"), str):
            try:
                async with aiohttp.ClientSession() as http:
                    async with http.ws_connect(
                        channel_url(info, host),
                        headers={"Authorization": f"Bearer {info['agent_token']}"},
                        heartbeat=HEARTBEAT,
                        proxy=None,
                    ) as ws:
                        _log("connected to the daemon's channel")
                        delay = retry_min
                        async for message in ws:
                            if message.type != aiohttp.WSMsgType.TEXT:
                                continue
                            try:
                                event = json.loads(message.data)
                            except ValueError:
                                continue
                            params = channel_params(event, host)
                            if params is not None:
                                await connection.notify(CHANNEL_METHOD, params)
                        _log("the daemon closed the channel")
            except (aiohttp.ClientError, OSError, ValueError) as exc:
                _log(f"channel not connected: {type(exc).__name__}: {exc}")
        await anyio.sleep(delay)
        delay = min(delay * 2, retry_max)


async def serve(host: str = CHANNEL_HOST, channel: bool = False) -> None:
    """Serve MCP over this process's stdin and stdout until the host closes them."""
    server = build_server(host, channel)
    options = server.create_initialization_options(
        experimental_capabilities={CHANNEL_CAPABILITY: {}} if channel else None
    )
    async with stdio_server() as (read_stream, write_stream):
        if not channel:
            await server.run(read_stream, write_stream, options)
            return
        # The handshake era only (as the SDK's serve_loop), keeping the connection to notify on.
        dispatcher = JSONRPCDispatcher(read_stream, write_stream, inline_methods=frozenset({"initialize"}))
        connection = Connection.for_loop(dispatcher)
        async with server.lifespan(server) as state:
            async with anyio.create_task_group() as group:
                group.start_soon(partial(channel_loop, connection, host))
                try:
                    await serve_connection(
                        server, dispatcher, connection=connection, lifespan_state=state, init_options=options
                    )
                finally:
                    group.cancel_scope.cancel()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mcp_server/server.py", description="Jah's MCP server over stdio.")
    parser.add_argument("--host", choices=HOSTS, default=CHANNEL_HOST, help="the chat host running this server (via)")
    parser.add_argument(
        "--channel", action="store_true", help="also be a Claude Code channel for messages from the interface"
    )
    args = parser.parse_args(argv)
    if args.channel and args.host != CHANNEL_HOST:
        parser.error("--channel is for --host claude-code")
    try:
        anyio.run(partial(serve, args.host, args.channel))
    except KeyboardInterrupt:
        pass
    return 0


# --- inside -------------------------------------------------------------------


def _version() -> str:
    try:
        return (Path(__file__).resolve().parents[2] / "release" / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _log(message: str) -> None:
    try:
        print(f"jah mcp: {message}", file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


if __name__ == "__main__":
    raise SystemExit(main())
