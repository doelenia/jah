#!/usr/bin/env python3
"""The daemon's session side: Jah sessions held on a chat host (system/interface/api.md, "Session routes").

A start makes a Jah session the way an agent would: a folder by `new-session`
(`session.new.create_session`) in the sessions home, with `in: [<context>]`,
then `compile-context`, then a thread on the host. The context is chosen in
this order (dev-plan §1.4, Q10):

1. `context`, when given;
2. else `project`, still accepted as a name for one;
3. else the first context in the target's `in` (a target that is itself a
   context is its own);
4. else the personal context (`personal.main`).

`session_id` is the session's instance id, in every route and event. The
host's thread id goes into the session's `host_thread` once `Runner.start`
returns it, and into `sessions.json` in this machine's state folder
(`env.machine_dir()`), which also keeps the host: a host's threads live on the
machine that ran them, so after a restart the daemon can resume one.

The host works in the Jah root, so it loads the root's agent instructions. Its
first message is the principal's prompt after a short header naming the
session and its compiled context (`first_message`), so it does not start a
second session. Each message's attachments go with their text
(`compose_message`); a sensitive target goes by address only.

Every step is an act (`start`, `message`, `stop`, `answer`), written through the
daemon's one writer, `World.record` (`record_act`, then `act` and `current`
events on the bus; dev-plan §1.4, "Acts inside the daemon"). The files a start
writes are noted to the watcher, which does not record them again. Runner events are
published as `{"type": "session", "session_id", "event": {kind, thread, data}}`.
Each `message` act on a session goes out the same way, as an event of kind
`message`, whoever wrote it and from wherever; the reply to a message waits
until its act is written, so the conversation has one order. `conversation.py`
keeps the events on this machine, so a restart gives them back.
For `host: claude-code` with a channel attached (`Bus.channels`), a message
goes out as one `deliver` event instead of a new `claude -p` run.

A host that says it is signed out takes no session (409, `sign_in: true`), so a start makes no
folder for a chat that cannot happen; `accounts` (`chat.account`) opens its sign-in page.

Settings, read when a runner is made: `JAH_CHAT_COMMAND_CODEX` replaces
`codex app-server` and `JAH_CHAT_COMMAND_CLAUDE` replaces `claude` (a shell-style
command line, split with `shlex`), so tests and the step-2 check can run J9's
fakes in `chat/fakes/`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shlex
import shutil
import sys
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from daemon import conversation
from daemon.conversation import message_event

log = logging.getLogger("jah.sessions")

HOST_COMMAND_ENV: dict[str, str] = {
    "codex": "JAH_CHAT_COMMAND_CODEX",
    "claude-code": "JAH_CHAT_COMMAND_CLAUDE",
}
HOST_NAMES: dict[str, str] = {"codex": "Codex", "claude-code": "Claude Code"}
DEFAULT_COMMANDS: dict[str, tuple[str, ...]] = {
    "codex": ("codex", "app-server"),
    "claude-code": ("claude",),
}
STATE_FILE = "sessions.json"
GOAL_MAX = 200                 # characters of the prompt kept as the session's goal
ATTACH_TEXT_MAX = 4000         # characters of one attachment's text sent to the host
EVENTS_MAX = 5000              # events kept per session for GET
LATE_MAX = 200                 # `message` acts kept for a session still being read from disk
ORPHANS_MAX = 500              # events kept for a thread not mapped yet
COMPILE_TIMEOUT = 300.0        # seconds for compile-context
PERSONAL_CONTEXT = "personal.main"

CLI = Path(__file__).resolve().parents[2] / "engines" / "cli.py"


# --- refusals -------------------------------------------------------------------------


class SessionRefused(Exception):
    """A session request the daemon refuses: `status` is the HTTP status, `extra` more JSON fields."""

    status = 400

    def __init__(self, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.message = message
        self.extra = extra


class BadRequest(SessionRefused):
    status = 400


class NotFound(SessionRefused):
    status = 404


class Conflict(SessionRefused):
    status = 409


class HostFailed(SessionRefused):
    """The chat host could not start or answer."""

    status = 502


class CompileFailed(SessionRefused):
    status = 500


class NoJah(SessionRefused):
    """The daemon's root holds no Jah (no jah.yaml): the engines would exit."""

    status = 500


def _require_jah() -> None:
    import env

    if not env.jah_config_path().is_file():
        raise NoJah(f"no Jah at {env.repo_root()}: jah.yaml not found")


# --- one session ------------------------------------------------------------------------


@dataclass
class Session:
    session_id: str
    host: str | None
    path: Path                      # the session folder (absolute)
    thread: str | None = None
    target: str | None = None
    workflow_id: str | None = None
    context_id: str | None = None
    status: str = "idle"            # "running" while a turn is in progress
    pending: dict[str, dict] = field(default_factory=dict)   # request_id -> approval_request data
    void: set[str] = field(default_factory=set)              # requests cleared when their turn ended
    answered: set[str] = field(default_factory=set)
    events: list[dict] = field(default_factory=list)
    resume: bool = False            # restored after a restart: the next turn resumes the thread
    drawn: set[str] = field(default_factory=set)             # `message` act ids already among the events
    held: list[dict] | None = None  # events waiting for the act of the message they answer
    transcript: Path | None = None  # where the events are kept (`conversation.transcript_path`)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def state(self) -> dict:
        """`GET /api/sessions/{id}`."""
        out: dict[str, Any] = {
            "session_id": self.session_id,
            "host": self.host,
            "thread": self.thread or "",
            "path": _from_principal(self.path),
        }
        if self.target:
            out["target"] = self.target
        if self.workflow_id:
            out["workflow_id"] = self.workflow_id
        if self.host == "claude-code" and self.thread:
            out["resume_command"] = resume_command(self.thread)
        out["status"] = self.status
        out["pending_approvals"] = [{"request_id": rid, "data": data} for rid, data in self.pending.items()]
        out["events"] = list(self.events)
        return out


# --- the manager ----------------------------------------------------------------------------


RunnerFactory = Callable[[str], Any]


class SessionManager:
    """Holds this daemon run's sessions and one runner per chat host.

    `bus` is the app's `Bus`. Optional: `runner_factory(host) -> Runner`
    replaces the default (`chat.get_runner` with the `JAH_CHAT_COMMAND_*`
    settings); `device` names this machine in `via` (`session@<device>`);
    `world` is the app's `World`: acts then go through its one writer, session
    folders are made on its worker thread, and the watcher is told about the
    files written here, so it does not record them a second time.
    """

    def __init__(
        self,
        bus: Any,
        *,
        runner_factory: RunnerFactory | None = None,
        device: str | None = None,
        world: Any = None,
    ) -> None:
        self.bus = bus
        self.runner_factory = runner_factory
        self.world = world
        self.device = device or (world.device if world is not None else device_name())
        self._runners: dict[str, Any] = {}
        self._readers: dict[str, asyncio.Task] = {}
        self._sessions: dict[str, Session] = {}
        self._by_thread: dict[tuple[str, str], str] = {}
        self._orphans: dict[tuple[str, str], list[Any]] = {}
        self._acts: asyncio.Task | None = None                 # reads `message` acts off the bus
        self._late: deque[dict] = deque(maxlen=LATE_MAX)
        self._state_lock = threading.Lock()
        self._closed = False
        from chat.account import Accounts

        self.accounts = Accounts(host_command)

    @property
    def via(self) -> str:
        return f"session@{self.device}"

    # --- routes -----------------------------------------------------------------------

    async def start(
        self,
        *,
        host: Any,
        prompt: Any,
        context: Any = None,
        project: Any = None,
        workflow_id: Any = None,
        target: Any = None,
    ) -> Session:
        """`POST /api/sessions`: a new session on `host`, its first turn under way."""
        from chat import RUNNERS

        if not isinstance(host, str) or host not in RUNNERS:
            raise BadRequest(f"host must be one of {', '.join(sorted(RUNNERS))}, got {host!r}")
        if not isinstance(prompt, str) or not prompt.strip():
            raise BadRequest("prompt must be the first message, as text")
        _require_jah()
        self._listen()
        context = _optional_text("context", context)
        project = _optional_text("project", project)
        workflow_id = _optional_text("workflow_id", workflow_id)
        target = _optional_text("target", target)
        if target is not None:
            _parse(target, "target")

        context_id, _ = await asyncio.to_thread(choose_context, context, project, target)
        if workflow_id is not None and not await asyncio.to_thread(_known_id, workflow_id):
            raise NotFound(f"unknown workflow: {workflow_id}")
        runner = self._runner(host)  # before any folder is made: a missing host makes nothing
        if self.runner_factory is None and (await self.accounts.of(host)).signed_in is False:
            raise Conflict(f"{HOST_NAMES[host]} is not signed in on this Mac", sign_in=True)

        from session.new import ArchivedProject, ContextNotFound, NoSessionPlace, SessionError, create_session

        def make() -> Path:
            made = create_session(context_id, goal_from(prompt), target=target, workflow_id=workflow_id,
                                  input_text=prompt)
            self._note(made)  # in the same job, so the watcher cannot look in between
            return made

        try:
            folder = await self._run(make)
        except ContextNotFound as exc:
            raise NotFound(str(exc)) from exc
        except ArchivedProject as exc:
            raise Conflict(str(exc)) from exc
        except (NoSessionPlace, SessionError) as exc:
            raise BadRequest(str(exc)) from exc

        session_id = await asyncio.to_thread(_instance_id, folder)
        await self._compile(folder, session_id)

        session = Session(session_id, host, folder, target=target, workflow_id=workflow_id, context_id=context_id,
                          transcript=conversation.transcript_path(session_id))
        self._sessions[session_id] = session
        start: dict[str, Any] = {"actor": "principal", "via": self.via, "op": "start", "at": session_id,
                                 "session": session_id}
        if target:
            start["target"] = target
        await self._record(start)

        text = first_message(session_id, folder, prompt, target=target, workflow_id=workflow_id)
        session.status = "running"
        try:
            thread = await runner.start(_cwd(), text, session=session_id, folder=folder)
        except Exception as exc:  # the host could not take the session
            session.status = "idle"
            message = f"{host} could not start: {exc}"
            self._publish_event(session, {"kind": "error", "thread": "", "data": {"message": message}})
            raise HostFailed(message, session_id=session_id) from exc
        await self._bind(session, thread)
        return session

    async def message(self, session_id: str, text: Any, attach: Any = None) -> None:
        """`POST /api/sessions/{id}/messages`: the next turn, or a steer while one runs."""
        if not isinstance(text, str) or not text.strip():
            raise BadRequest("text must be the message, as text")
        addresses = _attach_list(attach)
        session = await self.session(session_id)
        async with session.lock:
            body = await asyncio.to_thread(compose_message, text, addresses)
            session.held = []  # a quick reply waits until the message itself is written
            try:
                delivered = None
                if session.host == "claude-code":  # a Claude Code window open on this session takes it
                    delivered = self.bus.deliver("claude-code", session.session_id, body, thread=session.thread)
                if delivered is None:
                    await self._send(session, body)
                fields: dict[str, Any] = {"actor": "principal", "via": self.via, "op": "message",
                                          "at": session.session_id, "after": text, "session": session.session_id}
                if addresses:
                    fields["attach"] = addresses
                self._on_message(session, await self._record(fields))
            finally:
                held, session.held = session.held, None
                for payload in held:
                    self._on_event(session, payload)

    async def stop(self, session_id: str) -> None:
        """`POST /api/sessions/{id}/stop`: stops the running turn."""
        session = await self.session(session_id)
        if session.thread and session.host:
            runner = self._runners.get(session.host)
            if runner is not None:
                try:
                    await runner.stop(session.thread)
                except Exception as exc:
                    raise HostFailed(f"{session.host} could not stop the turn: {exc}") from exc
        await self._record({"actor": "principal", "via": self.via, "op": "stop", "at": session.session_id,
                            "session": session.session_id})

    async def answer(self, session_id: str, request_id: str, allow: Any) -> None:
        """`POST /api/sessions/{id}/approvals/{request_id}` (UI only): the principal's answer goes to the host."""
        if not isinstance(allow, bool):
            raise BadRequest("allow must be true or false")
        session = await self.session(session_id)
        async with session.lock:
            if request_id in session.answered:
                raise Conflict(f"approval request {request_id} was already answered")
            if request_id in session.void:
                raise Conflict(f"approval request {request_id} ended with its turn")
            if request_id not in session.pending:
                raise NotFound(f"no approval request {request_id} in {session_id}")
            runner = self._runners.get(session.host or "")
            if runner is None or not session.thread:
                raise Conflict(f"{session_id} has no running host thread")
            from chat.runner import NotSupported

            try:
                await runner.answer(session.thread, request_id, allow)
            except KeyError as exc:
                session.pending.pop(request_id, None)
                session.void.add(request_id)
                raise Conflict(f"approval request {request_id} is no longer waiting") from exc
            except NotSupported as exc:
                raise Conflict(str(exc)) from exc
            except Exception as exc:
                raise HostFailed(f"{session.host} could not take the answer: {exc}") from exc
            session.pending.pop(request_id, None)
            session.answered.add(request_id)
            await self._record({"actor": "principal", "via": self.via, "op": "answer", "ref": request_id,
                                "after": "allow" if allow else "deny", "session": session.session_id})

    async def sign_in(self, host: str) -> None:
        """`POST /api/hosts/{host}/sign-in`: the host's own sign-in page, in the principal's browser."""
        if host not in HOST_COMMAND_ENV:
            raise NotFound(f"unknown host: {host}")
        try:
            await self.accounts.sign_in(host)
        except (LookupError, OSError) as exc:
            raise HostFailed(str(exc)) from exc

    async def state(self, session_id: str) -> dict:
        """`GET /api/sessions/{id}`."""
        return (await self.session(session_id)).state()

    async def session(self, session_id: str) -> Session:
        """A session of this run, or one restored from its folder and `sessions.json`; else NotFound."""
        if not isinstance(session_id, str) or not session_id:
            raise NotFound("unknown session")
        found = self._sessions.get(session_id)
        if found is not None:
            return found
        self._listen()
        try:
            _require_jah()
            restored = await asyncio.to_thread(self._restore, session_id)
        except NoJah:
            restored = None
        if restored is None:
            raise NotFound(f"unknown session: {session_id}")
        found = self._sessions.setdefault(restored.session_id, restored)
        if found.host and found.thread:
            self._by_thread.setdefault((found.host, found.thread), found.session_id)
        for act in list(self._late):  # written while the folder was being read
            if act.get("at") == found.session_id:
                self._on_message(found, _act(act))
        return found

    async def close(self, *_: Any) -> None:
        """Stop reading events and close every runner (daemon shutdown)."""
        self._closed = True
        await self.accounts.close()
        if self._acts is not None:
            self._acts.cancel()
            with contextlib.suppress(BaseException):
                await self._acts
        for runner in list(self._runners.values()):
            closer = getattr(runner, "close", None)
            if closer is not None:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(closer(), 10)
        for task in list(self._readers.values()):
            task.cancel()
        for task in list(self._readers.values()):
            with contextlib.suppress(BaseException):
                await task
        self._readers.clear()
        self._runners.clear()

    # --- inside -------------------------------------------------------------------------

    def busy(self) -> bool:
        """Whether a turn runs here now, which a restart would cut short."""
        return any(session.status == "running" for session in self._sessions.values())

    def _runner(self, host: str) -> Any:
        runner = self._runners.get(host)
        if runner is not None:
            return runner
        if self._closed:
            raise HostFailed("the daemon is shutting down")
        factory = self.runner_factory or default_runner
        try:
            runner = factory(host)
        except SessionRefused:
            raise
        except Exception as exc:
            raise HostFailed(f"{host} cannot be used here: {exc}") from exc
        self._runners[host] = runner
        self._readers[host] = asyncio.get_running_loop().create_task(self._read(host, runner))
        return runner

    async def _read(self, host: str, runner: Any) -> None:
        """The one reader of a runner's events: route each by thread to its session."""
        try:
            async for event in runner.events():
                payload = {"kind": event.kind, "thread": event.thread, "data": dict(event.data or {})}
                session_id = self._by_thread.get((host, event.thread))
                if session_id is None:
                    if event.thread:
                        kept = self._orphans.setdefault((host, event.thread), [])
                        if len(kept) < ORPHANS_MAX:
                            kept.append(payload)
                    continue
                self._on_event(self._sessions[session_id], payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a runner whose events break: its sessions hear of it
            for session in self._sessions.values():
                if session.host == host and session.status == "running":
                    self._on_event(session, {"kind": "error", "thread": session.thread or "",
                                             "data": {"message": f"lost the {host} event stream: {exc!r}"}})
                    self._on_event(session, {"kind": "turn_end", "thread": session.thread or "",
                                             "data": {"status": "failed"}})
        finally:
            if self._runners.get(host) is runner and not self._closed:
                # The stream ended (the runner closed): the next use makes a new runner.
                self._runners.pop(host, None)
                self._readers.pop(host, None)

    async def _bind(self, session: Session, thread: str) -> None:
        session.thread = thread
        session.resume = False
        assert session.host is not None
        self._by_thread[(session.host, thread)] = session.session_id
        for payload in self._orphans.pop((session.host, thread), []):
            self._on_event(session, payload)
        from session.new import set_session_field

        def keep() -> None:
            set_session_field(session.path, "host_thread", thread)
            self._note(session.path)

        await self._run(keep)
        await asyncio.to_thread(self._remember, session)

    def _listen(self) -> None:
        """Follow the bus for `message` acts written anywhere else (the channel's reply, `jah_act`)."""
        if self._acts is None and not self._closed:
            self._acts = asyncio.get_running_loop().create_task(self._read_acts(self.bus.subscribe()))

    async def _read_acts(self, events: Any) -> None:
        async for event in events:
            act = event.get("act") if event.get("type") == "act" else None
            if not isinstance(act, dict) or act.get("op") != "message":
                continue
            session = self._sessions.get(str(act.get("at") or ""))
            if session is not None:
                self._on_message(session, _act(act))
            else:
                self._late.append(act)

    def _on_message(self, session: Session, act: Any) -> None:
        """A `message` act on a session, once: an event of its conversation."""
        if act.id in session.drawn:
            return
        session.drawn.add(act.id)
        self._publish_event(session, message_event(act, session.thread or "", running=session.status == "running"))

    def _on_event(self, session: Session, payload: dict) -> None:
        if session.held is not None:
            session.held.append(payload)
            return
        kind, data = payload["kind"], payload["data"]
        if kind == "approval_request" and data.get("request_id") is not None:
            request_id = str(data["request_id"])
            # A host may reuse an id (Codex numbers its requests per app-server process).
            session.answered.discard(request_id)
            session.void.discard(request_id)
            session.pending[request_id] = data
        elif kind == "turn_end":
            session.status = "idle"
            session.void.update(session.pending)  # the host clears them with the turn
            session.pending.clear()
        self._publish_event(session, payload)

    def _publish_event(self, session: Session, payload: dict) -> None:
        session.events.append(payload)
        if len(session.events) > EVENTS_MAX:
            del session.events[: len(session.events) - EVENTS_MAX]
        if session.transcript is not None:
            try:
                conversation.append(session.transcript, payload)
            except OSError as exc:  # the conversation still goes on; only a restart would miss this
                log.warning("could not keep an event of %s: %s", session.session_id, exc)
        self.bus.publish({"type": "session", "session_id": session.session_id, "event": payload})

    async def _send(self, session: Session, body: str) -> None:
        if not session.host or not session.thread:
            raise Conflict(f"{session.session_id} has no thread on a chat host; start a new session")
        runner = self._runner(session.host)
        from chat.runner import NotSupported

        if session.status == "running" and not session.resume:
            try:
                await runner.steer(session.thread, body)
                return
            except NotSupported as exc:
                raise Conflict(f"{session.host} cannot take a message while a turn runs: {exc}") from exc
            except Exception:
                pass  # no turn to steer: it ended meanwhile, so the message starts the next one
        session.status = "running"
        try:
            if session.resume:
                thread = await runner.start(_cwd(), body, resume=session.thread, session=session.session_id,
                                            folder=session.path)
                if thread != session.thread:
                    await self._bind(session, thread)
                session.resume = False
            else:
                await runner.send(session.thread, body)
        except Exception as exc:
            session.status = "idle"
            raise HostFailed(f"{session.host} could not take the message: {exc}") from exc

    async def _record(self, fields: dict) -> Any:
        """One act: `record_act` (current.yaml too, under its lock), then `act` and `current` on the bus."""
        if self.world is not None:
            return await self.world.arecord(fields)

        from activity.current import load_current, record_act
        from activity.model import act_to_dict

        act = await asyncio.to_thread(record_act, fields)
        current = await asyncio.to_thread(load_current)
        self.bus.publish({"type": "act", "act": act_to_dict(act)})
        self.bus.publish({"type": "current", "current": current})
        return act

    async def _run(self, fn: Callable[..., Any], *args: Any) -> Any:
        """An engine call off the event loop: on the world's worker thread when there is a world."""
        if self.world is not None:
            return await self.world.run(fn, *args)
        return await asyncio.to_thread(fn, *args)

    def _note(self, *paths: Path) -> None:
        """Tell the watcher these files are the daemon's own (on the worker thread)."""
        if self.world is not None:
            self.world.note_written(*paths)

    async def _compile(self, folder: Path, session_id: str) -> None:
        """compile-context for the new session, run as a subprocess with `--stdout`.

        The daemon writes `compiled_context.md` itself and notes it in the same
        job, so the watcher never sees a file it was not told about.
        """
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(CLI), "compile-context", str(folder), "--stdout",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, cwd=str(_cwd()),
                env={**os.environ, "PYTHONUTF8": "1"},  # its stdout is the file
            )
        except OSError as exc:
            raise CompileFailed(f"compile-context could not run: {exc}", session_id=session_id) from exc
        try:
            out, err = await asyncio.wait_for(proc.communicate(), COMPILE_TIMEOUT)
        except (asyncio.TimeoutError, TimeoutError) as exc:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            raise CompileFailed(f"compile-context took more than {COMPILE_TIMEOUT:g}s", session_id=session_id) from exc
        if proc.returncode != 0:
            tail = " | ".join(err.decode(errors="replace").strip().splitlines()[-5:])
            raise CompileFailed(f"compile-context failed (exit {proc.returncode}): {tail}", session_id=session_id)

        def keep() -> None:
            path = folder / "compiled_context.md"
            path.write_bytes(out)
            self._note(path)

        await self._run(keep)

    # --- machine state (sessions.json) ----------------------------------------------------------

    def _state_path(self) -> Path:
        import env

        return env.machine_dir() / STATE_FILE

    def _load_state(self) -> dict:
        path = self._state_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _remember(self, session: Session) -> None:
        with self._state_lock:
            path = self._state_path()
            data = self._load_state()
            data[session.session_id] = {"host": session.host, "thread": session.thread,
                                        "path": _from_principal(session.path)}
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
            os.replace(tmp, path)

    def _restore(self, session_id: str) -> Session | None:
        """A session from an earlier run (or made outside the daemon): its folder, and its host if known here."""
        folder = _session_folder(session_id)
        if folder is None:
            return None
        doc = _read_yaml(folder / "instance.yaml")
        real_id = str(doc.get("id") or session_id)
        with self._state_lock:
            stored = self._load_state()
        known = stored.get(real_id) or stored.get(session_id) or {}
        if not isinstance(known, dict):
            known = {}
        host = known.get("host") if known.get("host") in HOST_COMMAND_ENV else None
        thread = str(doc.get("host_thread") or known.get("thread") or "") or None
        import layout

        try:
            context_id = layout.session_context(folder).context_id
        except Exception:
            context_id = None
        from addresses.index import retired_ids

        events = conversation.load(real_id, old_ids=retired_ids(real_id), since=_day(doc.get("created_at")),
                                   thread=thread or "", limit=EVENTS_MAX)
        return Session(real_id, host, folder, thread=thread, target=_text_or_none(doc.get("target")),
                       workflow_id=_text_or_none(doc.get("workflow_id")), context_id=context_id,
                       resume=bool(host and thread), events=events,
                       drawn={str(e["data"].get("id")) for e in events if e["kind"] == "message"},
                       transcript=conversation.transcript_path(real_id))


# --- the runners --------------------------------------------------------------------------------


def host_command(host: str) -> list[str]:
    """The command a host's runner starts: `JAH_CHAT_COMMAND_CODEX` / `JAH_CHAT_COMMAND_CLAUDE`, else the default."""
    raw = os.environ.get(HOST_COMMAND_ENV.get(host, ""), "").strip()
    if raw:
        return shlex.split(raw)
    return list(DEFAULT_COMMANDS.get(host, ()))


def resume_command(thread: str) -> str:
    """The command that goes on with a Claude Code session in a terminal, from any folder and with no `claude` on its PATH."""
    from chat.find import find_program

    return f"cd {shlex.quote(str(_cwd()))} && {shlex.quote(find_program('claude') or 'claude')} --resume {shlex.quote(thread)}"


def default_runner(host: str) -> Any:
    """`chat.get_runner(host, command=host_command(host))`; HostFailed when the command is not here."""
    from chat import get_runner
    from chat.find import find_program

    command = host_command(host)
    if not command:
        raise HostFailed(f"no command for host {host}")
    program = command[0]
    if not (find_program(program) or (os.sep in program and Path(program).is_file())):
        setting = HOST_COMMAND_ENV.get(host)
        raise HostFailed(f"{host} is not installed here: {program} not found (set {setting} to use another command)")
    try:
        return get_runner(host, command=command)
    except (ValueError, NotImplementedError) as exc:
        raise HostFailed(str(exc)) from exc


# --- choosing the context ---------------------------------------------------------------------------


def choose_context(context: str | None, project: str | None, target: str | None) -> tuple[str, Path]:
    """The session's context as dev-plan §1.4 orders it: (context id, folder). NotFound / BadRequest."""
    import layout

    for name, ref in (("context", context), ("project", project)):
        if ref:
            found = layout.resolve_context(ref)
            if found is None:
                raise NotFound(f"unknown {name}: {ref}")
            return found
    if target:
        for context_id in target_contexts(target):
            found = layout.resolve_context(context_id)
            if found is not None:
                return found
    found = layout.resolve_context(PERSONAL_CONTEXT)
    if found is None:
        contexts = layout.contexts()
        if not contexts:
            raise NotFound("no context is declared: not even personal")
        found = contexts[0]
    return found


def target_contexts(target: str) -> list[str]:
    """The contexts a target belongs to: itself when it is a context, else its membership (`in`). NotFound."""
    import layout
    from addresses.grammar import Address, is_instance_id
    from addresses.index import resolve_path

    address = _parse(target, "target")
    if is_instance_id(address.target) and address.target in {cid for cid, _ in layout.contexts()}:
        return [address.target]
    path = resolve_path(Address(address.target))
    if path is None:
        raise NotFound(f"unknown target: {target}")
    for cid, cpath in layout.contexts():
        if _same(cpath, path):
            return [cid]
    return layout.membership(_instance_data(path), path)


def _instance_data(path: Path) -> dict:
    if path.is_dir():
        return _read_yaml(path / "instance.yaml")
    if path.suffix == ".md":
        from pages.lib import read_frontmatter

        try:
            data = read_frontmatter(path)
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}
    if path.suffix in (".yaml", ".yml"):
        return _read_yaml(path)
    return {}


# --- what the host reads -----------------------------------------------------------------------------


def goal_from(prompt: str) -> str:
    """The session's one-line goal: the prompt's first line with text, at most GOAL_MAX characters."""
    line = next((ln.strip() for ln in prompt.splitlines() if ln.strip()), prompt.strip())
    line = re.sub(r"\s+", " ", line)
    return line if len(line) <= GOAL_MAX else line[: GOAL_MAX - 1].rstrip() + "…"


def first_message(session_id: str, folder: Path, prompt: str, *, target: str | None = None,
                  workflow_id: str | None = None) -> str:
    """The host's first message: a header naming the session, then the principal's prompt as written."""
    rel = _from_root(folder)
    lines = [
        f"This conversation is Jah session {session_id}. Jah has already made its folder, {rel}/, "
        "and compiled its context.",
        f"Read {rel}/compiled_context.md first and follow it. Keep this session's files in that folder; "
        "do not run new-session again.",
    ]
    if target and _session_folder(target):
        lines.append(f"It goes on from an earlier session, {target}: read that session's input.md, output.md and "
                     "trace.md before you answer.")
        if workflow_id:
            lines.append(f"Its workflow is {workflow_id}.")
    elif target and workflow_id:
        lines.append(f"It was started on {target} with the workflow {workflow_id}.")
    elif target:
        lines.append(f"It was started on {target}.")
    elif workflow_id:
        lines.append(f"Its workflow is {workflow_id}.")
    return "\n".join(lines) + "\n\n---\n\n" + prompt


def compose_message(text: str, attach: list[str] | None = None) -> str:
    """A message for the host: the text, then each attached address with its text (a sensitive one by address only)."""
    if not attach:
        return text
    parts = [text, "", "Attached in Jah:"]
    for address in attach:
        quoted = address_text(address)
        if quoted is None:
            parts.append(f"- {address}")
        elif quoted == "":
            parts.append(f"- {address} (sensitive: its text is not sent; read it if you need it)")
        else:
            parts.append(f"- {address}:")
            parts.extend("  > " + line if line else "  >" for line in quoted.splitlines())
    return "\n".join(parts)


def address_text(address: str) -> str | None:
    """The text an address points at: a block's text, a range of it (code points), or a whole page.

    "" for a sensitive target (its text is not sent), None when the address has
    no text to show (an instance folder, an unknown id).
    """
    import layout
    from addresses.index import resolve_path

    try:
        parsed = _parse(address, "attach")
        path = resolve_path(parsed)
    except (SessionRefused, ValueError, OSError):
        return None
    if path is None or not path.is_file():
        return None
    try:
        if layout.is_sensitive(path):
            return ""
    except Exception:
        return ""
    if path.suffix != ".md":
        return None
    from pages.drawn import range_text
    from pages.lib import read_page

    try:
        text = range_text(read_page(path), parsed)
    except Exception:
        return None
    if text is None:
        return None
    if parsed.block is None and parsed.start is None:
        text = text.strip()
    if len(text) > ATTACH_TEXT_MAX:
        text = text[: ATTACH_TEXT_MAX - 1] + "…"
    return text


# --- small helpers -----------------------------------------------------------------------------------


def device_name() -> str:
    """This machine's short name, for `via` (`session@<device>`): the world's (`daemon.world.default_device`)."""
    from daemon.world import default_device

    return default_device()


def _act(line: dict) -> Any:
    from activity.model import act_from_dict

    return act_from_dict(line)


def _day(value: Any) -> date | None:
    """The day before a `created_at` (which may be written in UTC), or None."""
    try:
        return date.fromisoformat(str(value)[:10]) - timedelta(days=1)
    except (ValueError, OverflowError):
        return None


def _optional_text(name: str, value: Any) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or "\n" in value:
        raise BadRequest(f"{name} must be one line of text, got {value!r}")
    return value.strip() or None


def _parse(text: str, name: str) -> Any:
    from addresses.grammar import parse_address

    try:
        return parse_address(text)
    except (ValueError, TypeError) as exc:
        raise BadRequest(f"{name} is not an address: {text!r} ({exc})") from exc


def _attach_list(attach: Any) -> list[str]:
    if attach is None:
        return []
    if not isinstance(attach, list) or not all(isinstance(a, str) and a for a in attach):
        raise BadRequest("attach must be a list of addresses")
    for item in attach:
        _parse(item, "attach item")
    return list(attach)


def _known_id(id_: str) -> bool:
    from addresses.index import resolve_id

    return resolve_id(id_) is not None


def _session_folder(session_id: str) -> Path | None:
    from addresses.grammar import is_instance_id
    from addresses.index import resolve_id

    if not is_instance_id(session_id):
        return None
    path = resolve_id(session_id)
    if path is None or not path.is_dir():
        return None
    from interfaces.lib import type_chain

    if "session" not in type_chain(_read_yaml(path / "instance.yaml").get("type")):
        return None
    return path


def _instance_id(folder: Path) -> str:
    doc = _read_yaml(Path(folder) / "instance.yaml")
    return str(doc.get("id") or f"session.{Path(folder).name}")


def _read_yaml(path: Path) -> dict:
    import yaml

    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _text_or_none(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None


def _cwd() -> Path:
    import env

    return env.repo_root()


def _from_root(path: Path) -> str:
    import env

    try:
        return Path(path).resolve().relative_to(env.repo_root()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _from_principal(path: Path) -> str:
    import env

    try:
        return Path(path).resolve().relative_to(env.principal_root().resolve()).as_posix()
    except ValueError:
        return _from_root(path)


def _same(a: Path | None, b: Path | None) -> bool:
    if a is None or b is None:
        return False
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return Path(a) == Path(b)
