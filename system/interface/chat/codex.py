"""Codex through `codex app-server`: JSON-RPC 2.0 over stdio, one JSON message per line.

One app-server process serves every thread of a runner. The runner never answers an
approval on its own: each approval request becomes an `approval_request` event and
waits for `answer`.

Message shapes follow https://learn.chatgpt.com/docs/app-server.md (read 2026-12-23);
the few the page leaves open (the delta's field names, the approval reply) follow the
schema Codex generates (`codex app-server generate-ts`), as `chat/fakes/README.md` says.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Sequence

from chat.find import find_program
from chat.runner import Event

DEFAULT_COMMAND: tuple[str, ...] = ("codex", "app-server")
CLIENT_INFO: dict[str, str] = {"name": "jah", "title": "Jah", "version": "1"}
LINE_LIMIT = 64 * 1024 * 1024  # one JSONL message can carry a whole diff or command output

# Server requests that ask the principal to allow something, and the kind each one is.
APPROVAL_METHODS: dict[str, str] = {
    "item/commandExecution/requestApproval": "command",
    "item/fileChange/requestApproval": "fileChange",
    "item/permissions/requestApproval": "permissions",
}
# Thread items that are the agent using a tool (each becomes a `tool` event when it starts).
TOOL_ITEMS: frozenset[str] = frozenset(
    {"commandExecution", "fileChange", "mcpToolCall", "dynamicToolCall", "collabToolCall", "webSearch", "imageView"}
)


class CodexError(RuntimeError):
    """The app-server refused a request, could not be reached, or is not running."""

    def __init__(self, message: str, code: int | None = None, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


@dataclass
class _Pending:
    """A server request waiting for the principal's answer."""

    rpc_id: Any  # echoed back exactly (an int or a string)
    method: str
    kind: str
    thread: str
    turn_id: str | None
    params: dict = field(default_factory=dict)


class CodexAppServerRunner:
    """Drives `codex app-server` (one process, many threads) through the `Runner` contract.

    Keyword arguments (all optional): `command` replaces `codex app-server` (the tests use a
    fake); `env` adds environment variables; `thread_params` and `turn_params` are added to
    every `thread/start` (or `thread/resume`) and `turn/start` (e.g. `approvalPolicy`);
    `request_timeout` bounds each request in seconds (None waits forever).

    `send` on a thread this process has not loaded resumes it first (`thread/resume`), so a
    thread id kept from an earlier run works. `events()` has one reader.
    """

    host = "codex"

    def __init__(
        self,
        command: Sequence[str] | None = None,
        *,
        env: dict[str, str] | None = None,
        thread_params: dict[str, Any] | None = None,
        turn_params: dict[str, Any] | None = None,
        client_info: dict[str, str] | None = None,
        request_timeout: float | None = 120.0,
    ) -> None:
        self.command = list(command or DEFAULT_COMMAND)
        self.env = dict(env or {})
        self.thread_params = dict(thread_params or {})
        self.turn_params = dict(turn_params or {})
        self.client_info = dict(client_info or CLIENT_INFO)
        self.request_timeout = request_timeout
        self._proc: asyncio.subprocess.Process | None = None
        self._reader: asyncio.Task | None = None
        self._stderr_task: asyncio.Task | None = None
        self._stderr: deque[str] = deque(maxlen=40)
        self._next_id = 1
        self._calls: dict[int, asyncio.Future] = {}
        self._write_lock = asyncio.Lock()
        self._spawn_lock = asyncio.Lock()
        self._queue: asyncio.Queue[Event | None] = asyncio.Queue()
        self._loaded: set[str] = set()  # threads loaded in the current process
        self._cwd: dict[str, str] = {}
        self._active: dict[str, str] = {}  # thread -> the turn running on it
        self._done_turns: set[str] = set()
        self._failed_turns: set[str] = set()  # turns whose error is already an event
        self._pending: dict[str, _Pending] = {}  # request_id -> request
        self._items: dict[str, dict] = {}  # started items, to describe their approvals
        self._closing = False
        self._closed = False

    # --- the Runner contract -------------------------------------------------------

    async def start(self, cwd: Path, prompt: str, resume: str | None = None, *, session: str | None = None,
                    folder: Path | None = None) -> str:
        # One app-server runs every thread, so `session` cannot be in its environment. What needs asking is Codex's own setting.
        await self._ensure_process()
        cwd_text = str(Path(cwd))
        if resume:
            params = {"threadId": resume, "cwd": cwd_text, "excludeTurns": True, **self.thread_params}
            result = await self._request("thread/resume", params)
        else:
            result = await self._request("thread/start", {"cwd": cwd_text, **self.thread_params})
        thread = _thread_id(result, resume)
        self._loaded.add(thread)
        self._cwd[thread] = cwd_text
        await self._start_turn(thread, prompt)
        return thread

    async def send(self, thread: str, text: str) -> None:
        await self._ensure_thread(thread)
        await self._start_turn(thread, text)

    async def steer(self, thread: str, text: str) -> None:
        turn = self._active.get(thread)
        if not turn:
            raise CodexError(f"no turn is running on thread {thread}")
        await self._request("turn/steer", {"threadId": thread, "input": [_text_input(text)], "expectedTurnId": turn})

    async def stop(self, thread: str) -> None:
        turn = self._active.get(thread)
        if not turn or not self._alive():
            return
        try:
            await self._request("turn/interrupt", {"threadId": thread, "turnId": turn})
        except CodexError:
            if self._active.get(thread) == turn:
                raise  # the turn still runs: the stop failed
            # it ended on its own meanwhile: nothing left to stop

    async def answer(self, thread: str, request_id: str, allow: bool) -> None:
        key = str(request_id)
        pending = self._pending.get(key)
        if pending is None or pending.thread != thread:
            raise KeyError(f"no approval request {key!r} is waiting on thread {thread}")
        del self._pending[key]
        await self._write({"id": pending.rpc_id, "result": _decision(pending, allow)})

    async def events(self) -> AsyncIterator[Event]:
        while True:
            if self._closed and self._queue.empty():
                return
            event = await self._queue.get()
            if event is None:
                return
            yield event

    # --- optional ----------------------------------------------------------------

    def pending_approvals(self, thread: str | None = None) -> list[str]:
        """The request ids still waiting for an answer (on one thread, or on all)."""
        return [key for key, p in self._pending.items() if thread is None or p.thread == thread]

    async def close(self) -> None:
        """End the app-server process; `events()` then ends."""
        self._closed = True
        self._closing = True
        proc = self._proc
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(Exception):
                proc.stdin.close()  # type: ignore[union-attr]
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except (asyncio.TimeoutError, TimeoutError):
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                await proc.wait()
        for task in (self._reader, self._stderr_task):
            if task is not None:
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    await task
        self._queue.put_nowait(None)

    # --- the process ---------------------------------------------------------------

    def _alive(self) -> bool:
        return (
            self._proc is not None
            and self._proc.returncode is None
            and self._reader is not None
            and not self._reader.done()
        )

    async def _ensure_process(self) -> None:
        if self._closed:
            raise CodexError("the Codex runner is closed")
        async with self._spawn_lock:
            if self._alive():
                return
            if self._reader is not None and not self._reader.done():
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    await self._reader  # let the last process finish its cleanup first
            env = {**os.environ, **self.env} if self.env else None
            try:
                proc = await asyncio.create_subprocess_exec(
                    find_program(self.command[0]) or self.command[0], *self.command[1:],
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=env,
                    limit=LINE_LIMIT,
                )
            except OSError as exc:
                raise CodexError(f"cannot start {' '.join(self.command)}: {exc}") from exc
            self._proc = proc
            self._loaded = set()
            self._stderr.clear()
            self._reader = asyncio.create_task(self._read(proc))
            self._stderr_task = asyncio.create_task(self._drain_stderr(proc))
            try:
                await self._request("initialize", {"clientInfo": self.client_info})
                await self._write({"method": "initialized", "params": {}})
            except BaseException:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                raise

    async def _ensure_thread(self, thread: str) -> None:
        await self._ensure_process()
        if thread in self._loaded:
            return
        params: dict[str, Any] = {"threadId": thread, "excludeTurns": True, **self.thread_params}
        if thread in self._cwd:
            params["cwd"] = self._cwd[thread]
        await self._request("thread/resume", params)
        self._loaded.add(thread)

    async def _start_turn(self, thread: str, text: str) -> None:
        result = await self._request("turn/start", {"threadId": thread, "input": [_text_input(text)], **self.turn_params})
        turn = (result or {}).get("turn") or {}
        turn_id = turn.get("id")
        if turn_id and turn_id not in self._done_turns and turn.get("status", "inProgress") == "inProgress":
            self._active[thread] = turn_id

    async def _request(self, method: str, params: dict) -> Any:
        if not self._alive():
            raise CodexError(f"codex app-server is not running ({method})")
        request_id = self._next_id
        self._next_id += 1
        future = asyncio.get_running_loop().create_future()
        self._calls[request_id] = future
        try:
            await self._write({"method": method, "id": request_id, "params": params})
            if self.request_timeout is None:
                return await future
            try:
                return await asyncio.wait_for(future, self.request_timeout)
            except (asyncio.TimeoutError, TimeoutError) as exc:
                raise CodexError(f"{method}: no answer from codex app-server in {self.request_timeout:g}s") from exc
        finally:
            self._calls.pop(request_id, None)

    async def _write(self, message: dict) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.returncode is not None:
            raise CodexError("codex app-server is not running")
        line = (json.dumps(message, ensure_ascii=False) + "\n").encode()
        async with self._write_lock:
            try:
                proc.stdin.write(line)
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError) as exc:
                raise CodexError(f"codex app-server closed its input: {exc}") from exc

    async def _drain_stderr(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stderr is not None
        with contextlib.suppress(Exception):
            while line := await proc.stderr.readline():
                self._stderr.append(line.decode(errors="replace").rstrip())

    async def _read(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        try:
            while True:
                try:
                    line = await proc.stdout.readline()
                except ValueError:  # one line beyond LINE_LIMIT: skip it, keep reading
                    continue
                if not line:
                    break
                try:
                    message = json.loads(line)
                except ValueError:
                    self._stderr.append(f"(not JSON on stdout) {line[:200]!r}")
                    continue
                if isinstance(message, dict):
                    try:
                        self._dispatch(message)
                    except Exception as exc:  # a message we cannot read must not end the stream
                        self._stderr.append(f"(could not handle {str(message)[:200]}: {exc!r})")
        finally:
            await self._on_exit(proc)

    async def _on_exit(self, proc: asyncio.subprocess.Process) -> None:
        code = await proc.wait()
        if self._stderr_task is not None:
            with contextlib.suppress(Exception, asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(self._stderr_task), 1)
        reason = f"codex app-server exited (code {code})"
        if self._stderr:
            reason += ": " + " | ".join(list(self._stderr)[-5:])
        for future in self._calls.values():
            if not future.done():
                future.set_exception(CodexError(reason))
        if not self._closing:
            for thread, turn in list(self._active.items()):
                self._emit("error", thread, {"message": reason, "turn_id": turn})
                self._emit("turn_end", thread, {"status": "failed", "turn_id": turn})
        self._active.clear()
        self._pending.clear()
        self._items.clear()
        self._loaded = set()

    # --- what the server says ----------------------------------------------------------

    def _emit(self, kind: str, thread: str | None, data: dict) -> None:
        self._queue.put_nowait(Event(kind, thread or "", data))  # type: ignore[arg-type]

    def _dispatch(self, message: dict) -> None:
        if "method" in message:
            if message.get("id") is not None:
                self._on_server_request(message["method"], message["id"], message.get("params") or {})
            else:
                self._on_notification(message["method"], message.get("params") or {})
        elif "id" in message:
            future = self._calls.get(message["id"])
            if future is None or future.done():
                return
            error = message.get("error")
            if error:
                if not isinstance(error, dict):
                    error = {"message": str(error)}
                future.set_exception(CodexError(str(error.get("message") or error), error.get("code"), error.get("data")))
            else:
                future.set_result(message.get("result"))

    def _on_notification(self, method: str, params: dict) -> None:
        thread = params.get("threadId")
        if method == "item/agentMessage/delta":
            delta = params.get("delta")
            if delta:
                self._emit("text", thread, {"text": delta, "item_id": params.get("itemId"), "turn_id": params.get("turnId")})
        elif method == "item/started":
            item = params.get("item") or {}
            if item.get("id") and item.get("type") in ("commandExecution", "fileChange"):
                self._items[item["id"]] = item
            if item.get("type") in TOOL_ITEMS:
                self._emit("tool", thread, _tool_data(item, params.get("turnId")))
        elif method == "item/completed":
            item = params.get("item") or {}
            self._items.pop(item.get("id"), None)
        elif method == "turn/started":
            turn_id = (params.get("turn") or {}).get("id")
            if thread and turn_id and turn_id not in self._done_turns:
                self._active[thread] = turn_id
        elif method == "turn/completed":
            self._on_turn_completed(thread, params.get("turn") or {})
        elif method == "error":
            if params.get("willRetry"):
                return  # the server retries and the turn stays active
            turn_id = params.get("turnId")
            if turn_id:
                self._failed_turns.add(turn_id)
            data = {"message": _error_message(params.get("error")) or "Codex reported an error", "turn_id": turn_id}
            info = (params.get("error") or {}).get("codexErrorInfo") if isinstance(params.get("error"), dict) else None
            if info is not None:
                data["codex_error"] = info
            self._emit("error", thread, data)
        elif method == "serverRequest/resolved":
            self._pending.pop(str(params.get("requestId")), None)

    def _on_turn_completed(self, thread: str | None, turn: dict) -> None:
        turn_id = turn.get("id")
        status = turn.get("status") or "completed"
        if turn_id:
            self._done_turns.add(turn_id)
        if thread and (not turn_id or self._active.get(thread) == turn_id):
            self._active.pop(thread, None)
        for key, pending in list(self._pending.items()):  # the server clears them with the turn
            if pending.thread == thread and (turn_id is None or pending.turn_id in (None, turn_id)):
                del self._pending[key]
        if status == "failed" and turn_id not in self._failed_turns:
            self._emit("error", thread, {"message": _error_message(turn.get("error")) or "the turn failed", "turn_id": turn_id})
        self._failed_turns.discard(turn_id)
        self._emit("turn_end", thread, {"status": status, "turn_id": turn_id})

    def _on_server_request(self, method: str, rpc_id: Any, params: dict) -> None:
        thread = params.get("threadId") or ""
        kind = APPROVAL_METHODS.get(method)
        if kind is None:
            # Not an allow-or-deny question Jah can put to the principal. Left unanswered on
            # purpose: stopping the turn clears it.
            self._emit("error", thread, {
                "message": f"Codex is waiting on {method}, which Jah cannot answer: continue in Codex or stop the turn",
                "method": method,
                "unanswered": True,
            })
            return
        key = str(rpc_id)
        self._pending[key] = _Pending(rpc_id, method, kind, thread, params.get("turnId"), params)
        item = self._items.get(params.get("itemId") or "")
        data: dict[str, Any] = {
            "request_id": key,
            "description": _describe(kind, params, item),
            "kind": kind,
            "method": method,
            "turn_id": params.get("turnId"),
            "item_id": params.get("itemId"),
        }
        for name in ("reason", "command", "cwd", "grantRoot"):
            if params.get(name) is not None:
                data[name] = params[name]
        if kind == "fileChange" and item:
            data["paths"] = [c.get("path") for c in item.get("changes") or [] if isinstance(c, dict) and c.get("path")]
        if kind == "permissions":
            data["permissions"] = params.get("permissions")
        self._emit("approval_request", thread, data)


# --- shapes ------------------------------------------------------------------------------


def _text_input(text: str) -> dict:
    return {"type": "text", "text": text}


def _thread_id(result: Any, fallback: str | None) -> str:
    thread = ((result or {}).get("thread") or {}).get("id") or fallback
    if not thread:
        raise CodexError(f"codex app-server gave no thread id: {result!r}")
    return thread


def _error_message(error: Any) -> str:
    if isinstance(error, dict):
        message = error.get("message") or ""
        if error.get("additionalDetails"):
            message = f"{message} ({error['additionalDetails']})" if message else str(error["additionalDetails"])
        return message
    return str(error or "")


def _tool_data(item: dict, turn_id: str | None) -> dict:
    kind = item.get("type") or "tool"
    data: dict[str, Any] = {"name": kind, "item_type": kind, "item_id": item.get("id"), "turn_id": turn_id}
    if kind == "commandExecution":
        data["detail"] = item.get("command")
    elif kind == "fileChange":
        data["detail"] = ", ".join(c.get("path", "") for c in item.get("changes") or [] if isinstance(c, dict))
    elif kind == "mcpToolCall":
        data["name"] = f"{item.get('server')}/{item.get('tool')}" if item.get("server") else (item.get("tool") or kind)
        data["detail"] = item.get("arguments")
    elif kind in ("dynamicToolCall", "collabToolCall"):
        data["name"] = item.get("tool") or kind
        data["detail"] = item.get("arguments") or item.get("prompt")
    elif kind == "webSearch":
        data["detail"] = item.get("query")
    elif kind == "imageView":
        data["detail"] = item.get("path")
    if data.get("detail") in (None, ""):
        data.pop("detail", None)
    return data


def _describe(kind: str, params: dict, item: dict | None) -> str:
    item = item or {}
    if kind == "command":
        network = params.get("networkApprovalContext")
        command = params.get("command") or item.get("command")
        cwd = params.get("cwd") or item.get("cwd")
        if network:
            host = network.get("host") if isinstance(network, dict) else None
            protocol = network.get("protocol") if isinstance(network, dict) else None
            text = f"Allow network access to {host or 'a host'}" + (f" ({protocol})" if protocol else "")
        elif params.get("kind") == "writeStdin":
            text = "Send input to a running command" + (f": {command}" if command else "")
        elif command:
            text = f"Run `{command}`" + (f" in {cwd}" if cwd else "")
        else:
            text = "Run a command"
    elif kind == "fileChange":
        paths = [c.get("path") for c in item.get("changes") or [] if isinstance(c, dict) and c.get("path")]
        text = "Change " + ", ".join(paths) if paths else "Change files"
        if params.get("grantRoot"):
            text += f", and allow writes under {params['grantRoot']}"
    else:
        wanted = params.get("permissions") or {}
        names = [label for key, label in (("network", "network"), ("fileSystem", "file system")) if wanted.get(key)]
        text = "Grant " + " and ".join(names) + " access" if names else "Grant extra permissions"
    if params.get("reason"):
        text += f": {params['reason']}"
    return text


def _decision(pending: _Pending, allow: bool) -> dict:
    if pending.kind == "permissions":
        requested = pending.params.get("permissions") or {}
        granted = {key: value for key, value in requested.items() if value is not None} if allow else {}
        return {"permissions": granted, "scope": "turn"}
    return {"decision": "accept" if allow else "decline"}
