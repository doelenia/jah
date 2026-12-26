#!/usr/bin/env python3
"""The daemon's world side: one worker thread for the engines, acts onto the bus, attribution.

Everything that calls the engines runs on one worker thread (`World.run`), the
routes and the watcher alike. So engine calls never overlap, the event loop is
never blocked by a scan, and the daemon's own writes and the watcher's reading
of them happen in one order.

Acts inside the daemon (system/interface/api.md, "Inside the daemon"; dev plan
§1.4): every act the daemon writes goes through `activity.current.record_act`
(which holds `current_lock`), then out as an `act` event and a `current` event
on `app["bus"]`. The daemon keeps no copy of `current.yaml`: the file is the
present, and the `current` event carries what was just saved.

    world = app["world"]                     # or get_world(app)
    act = await world.arecord(fields)        # from a handler
    act = world.record(fields)               # from code already on the worker thread

On start (`start`), with the daemon's state rebuilt from files only:
`current.yaml` is rebuilt from the record, keeping `seen`; every context's
`items.yaml` is refreshed once (`layout.refresh_items()`); then the watcher
starts (`watcher.py`).
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import re
import socket
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from aiohttp import web

WORLD_KEY = "world"  # app["world"]: the World
DEFAULT_DEBOUNCE = 2.0  # seconds the watcher waits after a change (api.md, POST /api/attribute)
MARK_TTL = 60.0  # seconds an attribution mark waits for a change (api.md)

_DEVICE_RE = re.compile(r"[^a-z0-9-]+")


def default_device() -> str:
    """The daemon machine's short name: `JAH_DEVICE`, else the host name before its first dot.

    Lower case, with anything but letters, digits and `-` replaced, so it fits
    `writer@<device>` and `<device>.main`.
    """
    raw = os.environ.get("JAH_DEVICE") or socket.gethostname() or "local"
    name = raw.split(".", 1)[0].strip().lower()
    name = _DEVICE_RE.sub("-", name).strip("-")
    return name or "local"


def to_json(value: Any) -> Any:
    """A value made safe for JSON (YAML can hold dates and other non-JSON scalars)."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


@dataclass
class Mark:
    via: str
    session: str | None
    expires: float


class World:
    """The world side of one daemon: worker thread, bus publishing, attribution marks, watcher."""

    def __init__(
        self,
        bus: Any,
        *,
        device: str | None = None,
        debounce: float | None = None,
        observer: str | None = None,
        poll_interval: float | None = None,
    ) -> None:
        self.bus = bus
        self.device = device or default_device()
        self.debounce = DEFAULT_DEBOUNCE if debounce is None else float(debounce)
        self.observer_kind = observer or os.environ.get("JAH_WATCH_OBSERVER") or "auto"
        self.poll_interval = poll_interval
        self._executor: ThreadPoolExecutor | None = None
        self._executor_lock = threading.Lock()
        self._marks: dict[str, Mark] = {}
        self._marks_lock = threading.Lock()
        self.watcher: Any = None  # watcher.Watcher once started
        self.started = False
        self.generation = 0  # moved by every change the watcher sees or the daemon writes
        self._tree_cache: tuple[tuple, Any] | None = None

    # --- the worker thread -----------------------------------------------

    @property
    def executor(self) -> ThreadPoolExecutor:
        with self._executor_lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jah-world")
            return self._executor

    async def run(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run an engine call on the worker thread and wait for it."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self.executor, functools.partial(fn, *args, **kwargs))

    # --- acts ------------------------------------------------------------

    def publish(self, event: dict) -> None:
        """Send an event on the bus (safe from any thread)."""
        self.bus.publish(to_json(event))

    def publish_current(self) -> dict:
        """Read current.yaml and send it as a `current` event."""
        from activity.current import load_current

        current = load_current()
        self.publish({"type": "current", "current": current})
        return current

    def record(self, fields: dict) -> Any:
        """Write one act through `record_act`, then send `act` and `current` events. Returns the Act.

        Raises `activity.store.InvalidAct` (with `.issues`) and writes nothing
        when the act does not follow the spec. Call it on the worker thread
        (`await world.arecord(fields)` from a handler).
        """
        from activity.current import record_act
        from activity.model import act_to_dict

        act = record_act(fields)
        self.publish({"type": "act", "act": act_to_dict(act)})
        self.publish_current()
        return act

    async def arecord(self, fields: dict) -> Any:
        """`record` on the worker thread, from the event loop."""
        return await self.run(self.record, fields)

    # --- attribution (POST /api/attribute) ------------------------------

    def attribute(self, rel: str, via: str, session: str | None = None) -> None:
        """Mark the next watched change on `rel` (a path from the principal root) as Jah's."""
        with self._marks_lock:
            self._drop_expired()
            self._marks[rel] = Mark(via=via, session=session, expires=time.monotonic() + MARK_TTL)

    def take_mark(self, rel: str) -> Mark | None:
        """The live mark for a path, used up; None when there is none."""
        with self._marks_lock:
            self._drop_expired()
            return self._marks.pop(rel, None)

    def marks(self) -> dict[str, Mark]:
        with self._marks_lock:
            self._drop_expired()
            return dict(self._marks)

    def _drop_expired(self) -> None:
        now = time.monotonic()
        for rel in [rel for rel, mark in self._marks.items() if mark.expires < now]:
            del self._marks[rel]

    # --- what changed ----------------------------------------------------

    def bump(self) -> None:
        """Something on disk changed: cached views are stale."""
        self.generation += 1

    def tree(self) -> dict:
        """`GET /api/tree`, cached while the watcher runs (it sees every change), else built each time."""
        from daemon.views import tree
        from pages.lib import now_id

        watching = self.watcher is not None and self.watcher.ready.is_set()
        key = (self.generation, now_id())
        if watching and self._tree_cache is not None and self._tree_cache[0] == key:
            return self._tree_cache[1]
        data = tree()
        self._tree_cache = (key, data) if watching else None
        return data

    # --- the daemon's own writes -----------------------------------------

    def note_written(self, *paths: Path | str) -> None:
        """Tell the watcher about files the daemon wrote itself, so it does not record them again.

        Call it on the worker thread right after the write. A folder notes
        every tracked file inside it (a new session folder, say). Without a
        running watcher it only marks cached views stale.
        """
        self.bump()
        if self.watcher is not None:
            self.watcher.note_written(*paths)

    async def anote_written(self, *paths: Path | str) -> None:
        await self.run(self.note_written, *paths)

    def personal_id(self) -> str:
        import layout

        found = layout.contexts()
        return found[0][0] if found else "personal.main"

    def refresh_contexts(self, *member_lists: Any) -> list[Path]:
        """Rebuild the items.yaml of every context named in the lists (an empty list names personal)."""
        import layout

        if layout.version() != "v1":
            return []
        wanted: list[str] = []
        for members in member_lists:
            if members is None:
                continue
            ids = list(members) or [self.personal_id()]
            wanted += [cid for cid in ids if cid not in wanted]
        written: list[Path] = []
        for cid in wanted:
            try:
                written += layout.refresh_items(cid)
            except OSError:
                continue  # validate-structure reports a stale items.yaml
        return written

    # --- start and stop --------------------------------------------------

    def rebuild_current(self) -> dict:
        """current.yaml rebuilt from the record, keeping `seen` (the record cannot hold it)."""
        from activity.current import current_lock, load_current, rebuild_current, save_current

        with current_lock():
            seen = load_current().get("seen") or {}
            current = rebuild_current()
            current["seen"] = dict(seen)
            save_current(current)
        return current

    def prepare(self) -> None:
        """Start-up work on the worker thread: rebuild current.yaml, refresh every items.yaml."""
        import layout

        self.rebuild_current()
        layout.refresh_items()

    async def start(self, *, watch: bool = True) -> None:
        """Rebuild what the daemon keeps from files, then start watching."""
        await self.run(self.prepare)
        if watch:
            from daemon.watcher import Watcher

            self.watcher = Watcher(
                self,
                debounce=self.debounce,
                observer=self.observer_kind,
                poll_interval=self.poll_interval,
            )
            await self.watcher.start()
        self.started = True

    async def stop(self) -> None:
        watcher, self.watcher = self.watcher, None
        if watcher is not None:
            await watcher.stop()
        with self._executor_lock:
            executor, self._executor = self._executor, None
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)
        self.started = False


def get_world(app: web.Application) -> World:
    """The app's World, made on first use when the app has none (a bare app in a test)."""
    world = app.get(WORLD_KEY)
    if isinstance(world, World):
        return world
    world = World(app["bus"])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", web.NotAppKeyWarning)
        app[WORLD_KEY] = world
    return world


def install(app: web.Application, world: World, *, live: bool = False) -> World:
    """Put a World on an app. With `live`, it starts with the app (rebuild, refresh, watch) and stops with it."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", web.NotAppKeyWarning)
        app[WORLD_KEY] = world

    async def _start(app: web.Application) -> None:
        await world.start(watch=True)

    async def _stop(app: web.Application) -> None:
        await world.stop()

    if live:
        app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
    return world
