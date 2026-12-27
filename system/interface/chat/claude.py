"""Claude Code through `claude -p`: one process per message, resumed by session id.

Each message runs `claude -p --resume <id> --input-format stream-json --output-format
stream-json --verbose --include-partial-messages` (the first one `--session-id <new uuid>`
instead), with the message on stdin. One process writes to a session at a time (a lock per
session), since two writers to one transcript can drop messages.

A run asks before it acts, whatever the principal's own Claude Code settings allow:
`--permission-mode default` and an ask rule for every tool (`approval.ASK_EVERYTHING`) make
Claude Code send each tool call as a `can_use_tool` request on stdout, and wait for the answer
on stdin (`--permission-prompt-tool stdio`). `approval.goes_ahead` answers what needs no asking;
the rest is an `approval_request` event, answered with `answer`. A call the principal's deny
rules refuse is an `error` event with `refused: true`. `steer` raises `NotSupported`.

Message shapes follow https://code.claude.com/docs/en/headless.md and the Agent SDK
reference it links for stream-json messages (`SDKSystemMessage`, `SDKPartialAssistantMessage`,
`SDKAssistantMessage`, `SDKPermissionDeniedMessage`, `SDKResultMessage`), read 2026-12-23. The
permission requests follow the Agent SDK's own code (`SDKControlPermissionRequest` in
https://github.com/anthropics/claude-agent-sdk-python), checked against Claude Code 2.1.358 on
2026-12-26: the docs describe them only as the SDK's `canUseTool`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Sequence

from chat import approval
from chat.account import says_signed_out
from chat.find import find_program
from chat.runner import Event, NotSupported

DEFAULT_COMMAND: tuple[str, ...] = ("claude",)
LINE_LIMIT = 64 * 1024 * 1024  # one stream-json line can carry a whole tool input or result
DENIED = "The principal denied this in Jah. Do not try it another way; say what you wanted to do, or go on without it."


class ClaudeError(RuntimeError):
    """`claude` could not be started, or the thread is unknown to this runner."""


@dataclass
class _Session:
    cwd: str
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    proc: asyncio.subprocess.Process | None = None
    task: asyncio.Task | None = None
    stopping: bool = False
    jah_session: str | None = None  # the Jah session this chat belongs to
    folder: str | None = None  # that session's folder, where it writes without asking
    waiting: dict[str, dict] = field(default_factory=dict)  # request_id -> the tool call the principal has to answer


@dataclass
class _RunState:
    open: bool = True  # a turn is in progress (no `result` yet)
    message_id: str | None = None  # the assistant message being streamed
    streamed: set = field(default_factory=set)  # message ids whose text came as deltas
    delta_since_assistant: bool = False
    refused: set = field(default_factory=set)  # tool_use ids already reported as refused, or denied by the principal


class ClaudePrintRunner:
    """Drives Claude Code headless (`claude -p`) through the `Runner` contract.

    Keyword arguments (all optional): `command` replaces `claude` (the tests use a fake);
    `extra_args` are added to every run (e.g. `--model`); `env` adds
    environment variables; `partial_messages=False` drops `--include-partial-messages`,
    so text comes whole per message instead of streamed; `stop_grace` is how long `stop`
    waits after SIGINT, then after SIGTERM, before it kills the process.

    `send` needs a thread this runner started or resumed (it must know the folder); after
    a restart, call `start(cwd, text, resume=thread)`. `events()` has one reader.
    """

    host = "claude-code"

    def __init__(
        self,
        command: Sequence[str] | None = None,
        *,
        extra_args: Sequence[str] = (),
        env: dict[str, str] | None = None,
        partial_messages: bool = True,
        stop_grace: float = 5.0,
    ) -> None:
        self.command = list(command or DEFAULT_COMMAND)
        self.extra_args = list(extra_args)
        self.env = dict(env or {})
        self.partial_messages = partial_messages
        self.stop_grace = stop_grace
        self._sessions: dict[str, _Session] = {}
        self._queue: asyncio.Queue[Event | None] = asyncio.Queue()
        self._closed = False

    # --- the Runner contract -------------------------------------------------------

    async def start(self, cwd: Path, prompt: str, resume: str | None = None, *, session: str | None = None,
                    folder: Path | None = None) -> str:
        if self._closed:
            raise ClaudeError("the Claude runner is closed")
        if resume:
            thread, first = resume, ["--resume", resume]
        else:
            thread = str(uuid.uuid4())
            first = ["--session-id", thread]
        state = self._sessions.get(thread)
        if state is None:
            state = self._sessions[thread] = _Session(cwd=str(Path(cwd)))
        else:
            state.cwd = str(Path(cwd))
        state.jah_session = session
        state.folder = str(folder) if folder else None
        await self._run(thread, state, prompt, first)
        return thread

    async def send(self, thread: str, text: str) -> None:
        if self._closed:
            raise ClaudeError("the Claude runner is closed")
        session = self._sessions.get(thread)
        if session is None:
            raise ClaudeError(f"unknown thread {thread}: call start(cwd, text, resume={thread!r})")
        await self._run(thread, session, text, ["--resume", thread])

    async def steer(self, thread: str, text: str) -> None:
        raise NotSupported("Claude Code headless cannot add to a running turn; send it after the turn ends")

    async def stop(self, thread: str) -> None:
        session = self._sessions.get(thread)
        proc = session.proc if session else None
        if session is None or proc is None or proc.returncode is not None:
            return
        session.stopping = True
        await _end_process(proc, self.stop_grace)
        if session.task is not None:
            await asyncio.wait({session.task})  # its turn_end is queued when stop returns

    async def answer(self, thread: str, request_id: str, allow: bool) -> None:
        session = self._sessions.get(thread)
        given = session.waiting.pop(str(request_id), None) if session else None
        if session is None or given is None or session.proc is None or session.proc.returncode is not None:
            raise KeyError(f"no approval request {request_id!r} is waiting on thread {thread}")
        _reply(session.proc, str(request_id), given if allow else None)
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):  # it ended meanwhile: the turn says so
            await session.proc.stdin.drain()

    async def events(self) -> AsyncIterator[Event]:
        while True:
            if self._closed and self._queue.empty():
                return
            event = await self._queue.get()
            if event is None:
                return
            yield event

    # --- optional ----------------------------------------------------------------

    def running(self, thread: str) -> bool:
        """Whether a `claude -p` process is running for this thread."""
        session = self._sessions.get(thread)
        return bool(session and session.proc and session.proc.returncode is None)

    async def close(self) -> None:
        """Stop every running process; `events()` then ends."""
        self._closed = True
        for session in list(self._sessions.values()):
            proc = session.proc
            if proc is not None and proc.returncode is None:
                session.stopping = True
                await _end_process(proc, min(self.stop_grace, 1.0))
            if session.task is not None:
                await asyncio.wait({session.task})
        self._queue.put_nowait(None)

    # --- one run ---------------------------------------------------------------------

    async def _run(self, thread: str, session: _Session, prompt: str, first: list[str]) -> None:
        args = [find_program(self.command[0]) or self.command[0], *self.command[1:], "-p", *first, "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
        if self.partial_messages:
            args.append("--include-partial-messages")
        args += self.extra_args
        # Last, so nothing before them turns the asking off.
        args += ["--permission-mode", "default", "--permission-prompt-tool", "stdio",
                 "--settings", json.dumps(approval.ASK_EVERYTHING)]
        env = {**os.environ, **(self.env or {})}
        env.pop("JAH_SESSION", None)  # never the daemon's own
        if session.jah_session:
            env["JAH_SESSION"] = session.jah_session
        await session.lock.acquire()  # released by _pump when the process ends
        if self._closed:
            session.lock.release()
            raise ClaudeError("the Claude runner is closed")
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                cwd=session.cwd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                limit=LINE_LIMIT,
            )
        except OSError as exc:
            session.lock.release()
            raise ClaudeError(f"cannot start {' '.join(self.command)} in {session.cwd}: {exc}") from exc
        except BaseException:
            session.lock.release()
            raise
        session.proc = proc
        session.stopping = False
        session.task = asyncio.create_task(self._pump(thread, session, proc, prompt))

    async def _pump(self, thread: str, session: _Session, proc: asyncio.subprocess.Process, prompt: str) -> None:
        state = _RunState()
        stderr: deque[str] = deque(maxlen=40)
        stderr_task = asyncio.create_task(_drain(proc.stderr, stderr))
        try:
            assert proc.stdin is not None and proc.stdout is not None
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                _write(proc, {"type": "user", "message": {"role": "user", "content": prompt},
                              "parent_tool_use_id": None, "session_id": thread})
                await proc.stdin.drain()  # stdin stays open for the answers, until the turn's result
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
                    stderr.append(f"(not JSON on stdout) {line[:200]!r}")
                    continue
                if isinstance(message, dict):
                    self._handle(thread, session, state, message)
            code = await proc.wait()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(stderr_task, 1)
            if state.open:
                if session.stopping:
                    self._emit("turn_end", thread, {"status": "interrupted"})
                else:
                    message = f"claude exited with code {code} before the turn ended"
                    if stderr:
                        message += ": " + " | ".join(list(stderr)[-5:])
                    self._emit("error", thread, {"message": message, "exit_code": code})
                    self._emit("turn_end", thread, {"status": "failed"})
        except Exception as exc:  # whatever happens, the turn ends
            self._emit("error", thread, {"message": f"reading claude's output failed: {exc!r}"})
            self._emit("turn_end", thread, {"status": "failed"})
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
        finally:
            stderr_task.cancel()
            session.waiting.clear()
            session.proc = None
            session.lock.release()

    def _handle(self, thread: str, session: _Session, state: _RunState, message: dict) -> None:
        kind = message.get("type")
        parent = message.get("parent_tool_use_id")
        if kind == "stream_event":
            if parent:
                return
            state.open = True
            event = message.get("event") or {}
            if event.get("type") == "message_start":
                state.message_id = (event.get("message") or {}).get("id")
            elif event.get("type") == "content_block_delta":
                delta = event.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    if state.message_id:
                        state.streamed.add(state.message_id)
                    state.delta_since_assistant = True
                    self._emit("text", thread, {"text": delta["text"]})
        elif kind == "assistant":
            state.open = True
            body = message.get("message") or {}
            streamed = state.delta_since_assistant or (body.get("id") is not None and body.get("id") in state.streamed)
            for block in body.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    data: dict[str, Any] = {"name": block.get("name") or "tool", "tool_use_id": block.get("id")}
                    if parent:
                        data["parent_tool_use_id"] = parent
                    detail = _tool_detail(block.get("input"))
                    if detail:
                        data["detail"] = detail
                    self._emit("tool", thread, data)
                elif block.get("type") == "text" and not parent and not streamed and block.get("text"):
                    self._emit("text", thread, {"text": block["text"]})
            state.delta_since_assistant = False
        elif kind == "user":
            state.open = True
        elif kind == "control_request":
            self._asked(thread, session, state, message)
        elif kind == "control_cancel_request":  # Claude no longer needs the answer
            session.waiting.pop(str(message.get("request_id")), None)
        elif kind == "system" and message.get("subtype") == "permission_denied":
            self._refusal(thread, state, message.get("tool_name"), message.get("tool_use_id"),
                          message.get("decision_reason") or message.get("message"))
        elif kind == "result":
            for denial in message.get("permission_denials") or []:  # the authoritative record
                if isinstance(denial, dict):
                    self._refusal(thread, state, denial.get("tool_name"), denial.get("tool_use_id"), None)
            if session.stopping:
                status = "interrupted"
            elif message.get("is_error") or message.get("subtype") != "success":
                status = "failed"
                error: dict[str, Any] = {"message": _result_error(message), "subtype": message.get("subtype")}
                if says_signed_out(error["message"]):
                    error["sign_in"] = True
                self._emit("error", thread, error)
            else:
                status = "completed"
            data = {"status": status}
            if message.get("session_id"):
                data["session_id"] = message["session_id"]
            self._emit("turn_end", thread, data)
            state.open = False
            session.waiting.clear()
            if session.proc is not None:  # with nothing left to answer, the process ends
                _close_stdin(session.proc)

    def _asked(self, thread: str, session: _Session, state: _RunState, message: dict) -> None:
        """Claude Code asks whether it may use a tool: answer it here when the rule does, else ask the principal."""
        request_id, request = str(message.get("request_id")), message.get("request") or {}
        proc = session.proc
        if proc is None:
            return
        if request.get("subtype") != "can_use_tool":
            _write(proc, {"type": "control_response", "response": {
                "subtype": "error", "request_id": request_id, "error": f"Jah does not answer {request.get('subtype')}"}})
            return
        state.open = True
        tool, given = str(request.get("tool_name") or "a tool"), request.get("input")
        given = given if isinstance(given, dict) else {}
        if not approval.also_asked(request) and approval.goes_ahead(tool, given, session.cwd, session.folder):
            _reply(proc, request_id, given)
            return
        if request.get("tool_use_id"):  # the result lists a denied call again: the principal knows already
            state.refused.add(request["tool_use_id"])
        session.waiting[request_id] = given
        self._emit("approval_request", thread, approval.request_data(request_id, tool, given, session.cwd))

    def _refusal(self, thread: str, state: _RunState, tool: str | None, tool_use_id: str | None, reason: str | None) -> None:
        if tool_use_id and tool_use_id in state.refused:
            return
        if tool_use_id:
            state.refused.add(tool_use_id)
        message = f"Claude Code refused {tool or 'a tool'}" + (f": {reason}" if reason else "")
        data: dict[str, Any] = {"message": message, "refused": True, "tool": tool, "tool_use_id": tool_use_id}
        if reason:
            data["reason"] = reason
        self._emit("error", thread, data)

    def _emit(self, kind: str, thread: str, data: dict) -> None:
        self._queue.put_nowait(Event(kind, thread, data))  # type: ignore[arg-type]


def _write(proc: asyncio.subprocess.Process, message: dict) -> None:
    """One message on the run's stdin. A run that has ended takes none."""
    if proc.stdin is not None and not proc.stdin.is_closing():
        proc.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())


def _reply(proc: asyncio.subprocess.Process, request_id: str, given: dict | None) -> None:
    """The answer to a `can_use_tool` request: allowed with its input as it was, or denied (None)."""
    answer = {"behavior": "deny", "message": DENIED} if given is None else {"behavior": "allow", "updatedInput": given}
    _write(proc, {"type": "control_response",
                  "response": {"subtype": "success", "request_id": request_id, "response": answer}})


def _close_stdin(proc: asyncio.subprocess.Process) -> None:
    if proc.stdin is not None and not proc.stdin.is_closing():
        proc.stdin.close()


async def _drain(stream: asyncio.StreamReader | None, into: deque[str]) -> None:
    if stream is None:
        return
    with contextlib.suppress(Exception):
        while line := await stream.readline():
            into.append(line.decode(errors="replace").rstrip())


async def _end_process(proc: asyncio.subprocess.Process, grace: float) -> None:
    """SIGINT (Claude Code ends the turn), then SIGTERM, then SIGKILL, `grace` seconds apart."""
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            proc.send_signal(sig)
        except ProcessLookupError:
            return
        try:
            await asyncio.wait_for(proc.wait(), grace)
            return
        except (asyncio.TimeoutError, TimeoutError):
            continue
    with contextlib.suppress(ProcessLookupError):
        proc.kill()
    await proc.wait()


def _result_error(message: dict) -> str:
    result = message.get("result")
    if isinstance(result, str) and result.strip():
        return result.strip()
    errors = [str(e) for e in message.get("errors") or [] if e]
    if errors:
        return "; ".join(errors)
    return f"Claude Code ended the turn with {message.get('subtype') or 'an error'}"


def _tool_detail(given: Any) -> str | None:
    """What a tool was used on, from its input: a command, a file, a search."""
    if isinstance(given, dict):
        for key in ("command", "file_path", "notebook_path", "pattern", "query", "url", "skill", "path", "description"):
            if isinstance(given.get(key), str) and given[key].strip():
                return given[key]
    return None
