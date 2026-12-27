#!/usr/bin/env python3
"""The daemon's event bus: one publisher side, many subscribers, and the channel list.

Events are dicts shaped as in system/interface/api.md (`act`, `current`,
`file`, `session`, `deliver`). Every subscriber gets every event except
`deliver` (`{"type": "deliver", "host", "session_id", "text"}`), which goes
only to the channel that is in that session (the newest, when more are), and
only to subscriptions made for that channel.

A channel is one open window of a chat host. It says which conversation it is
in: the host's thread, the Jah session it was started for, or both. One that
says neither gets no messages.

`publish` may be called from any thread (the file watcher runs in its own);
subscriptions live on the event loop that created them. A slow subscriber
never blocks the publisher: past `max_queue` waiting events, its oldest event
is dropped and counted in `Subscription.dropped`.
"""

from __future__ import annotations

import asyncio
import itertools
import threading
import weakref
from collections import deque
from typing import AsyncIterator

_CLOSED = object()


class Subscription:
    """An async iterator of events. Close it (or use `async with`) when done."""

    def __init__(self, bus: "Bus", channel: str | None, max_queue: int) -> None:
        self._bus = bus
        self.channel = channel
        self._loop = asyncio.get_running_loop()
        self._queue: deque = deque()
        self._max = max_queue
        self._waiter: asyncio.Future | None = None
        self._closed = False
        self.dropped = 0

    # Runs on the subscription's loop.
    def _put(self, item: object) -> None:
        if self._closed:
            return
        if item is _CLOSED:
            self._closed = True
        elif len(self._queue) >= self._max:
            self._queue.popleft()
            self.dropped += 1
        self._queue.append(item)
        waiter = self._waiter
        if waiter is not None and not waiter.done():
            waiter.set_result(None)

    def _offer(self, item: object) -> bool:
        """Hand an item over from any thread. False when the loop is gone."""
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            self._put(item)
            return True
        if self._loop.is_closed():
            return False
        try:
            self._loop.call_soon_threadsafe(self._put, item)
        except RuntimeError:
            return False
        return True

    def __aiter__(self) -> "Subscription":
        return self

    async def __anext__(self) -> dict:
        while not self._queue:
            if self._closed:
                raise StopAsyncIteration
            self._waiter = self._loop.create_future()
            try:
                await self._waiter
            finally:
                self._waiter = None
        item = self._queue.popleft()
        if item is _CLOSED:
            self._queue.clear()
            raise StopAsyncIteration
        return item  # type: ignore[return-value]

    def close(self) -> None:
        """Stop receiving; iteration ends after the events already queued."""
        self._bus._forget(self)
        self._offer(_CLOSED)

    async def aclose(self) -> None:
        self.close()

    async def __aenter__(self) -> "Subscription":
        return self

    async def __aexit__(self, *exc: object) -> None:
        self.close()

    @property
    def closed(self) -> bool:
        return self._closed


class Bus:
    def __init__(self, max_queue: int = 1000) -> None:
        if max_queue < 1:
            raise ValueError("max_queue must be at least 1")
        self._max_queue = max_queue
        self._lock = threading.Lock()
        self._subs: "weakref.WeakSet[Subscription]" = weakref.WeakSet()
        self._channels: dict[str, list[str]] = {}
        self._channel_host: dict[str, str] = {}
        self._channel_in: dict[str, tuple[str, str]] = {}  # channel -> (thread, session), "" when it did not say
        self._counter = itertools.count(1)

    # --- events -----------------------------------------------------------

    def publish(self, event: dict) -> None:
        """Send an event to its subscribers. Never blocks; safe from any thread."""
        if not isinstance(event, dict):
            raise TypeError(f"an event is a dict, got {type(event).__name__}")
        if event.get("type") == "deliver":
            raise ValueError("a deliver event goes to one channel: use Bus.deliver")
        self._offer(event, None)

    def _offer(self, event: dict, channel: str | None) -> None:
        for sub in [s for s in self._snapshot() if s.channel == channel]:
            if not sub._offer(dict(event)):
                self._forget(sub)

    def subscribe(self, channel: str | None = None) -> AsyncIterator[dict]:
        """A new subscription, registered at once (events published after this call reach it).

        With `channel`, the subscription receives only the `deliver` events
        routed to that attached channel, and ends when the channel detaches.
        Must be called on a running event loop.
        """
        with self._lock:
            if channel is not None and channel not in self._channel_host:
                raise ValueError(f"no such channel: {channel!r}")
            sub = Subscription(self, channel, self._max_queue)
            self._subs.add(sub)
        return sub

    def deliver(self, host: str, session_id: str, text: str, thread: str | None = None) -> str | None:
        """Send a `deliver` event to the channel that is in this session: its id, or None when none is.

        `thread` is the session's conversation on the host. A channel is in the session when it named
        that thread or this session id; the newest of them gets the message.
        """
        with self._lock:
            target = next((c for c in reversed(self._channels.get(host, [])) if self._is_in(c, session_id, thread)), None)
        if target is not None:
            self._offer({"type": "deliver", "host": host, "session_id": session_id, "text": text}, target)
        return target

    def _is_in(self, channel_id: str, session_id: str, thread: str | None) -> bool:
        its_thread, its_session = self._channel_in[channel_id]
        return bool(thread and its_thread == thread) or bool(session_id and its_session == session_id)

    # --- channels ---------------------------------------------------------

    def attach_channel(self, host: str, *, thread: str | None = None, session: str | None = None) -> str:
        """Register a channel connection for a chat host (e.g. claude-code); returns its id.

        `thread` and `session` say which conversation the window is in.
        """
        if not isinstance(host, str) or not host:
            raise ValueError("a channel needs a host")
        with self._lock:
            channel_id = f"channel-{next(self._counter)}"
            self._channels.setdefault(host, []).append(channel_id)
            self._channel_host[channel_id] = host
            self._channel_in[channel_id] = (thread or "", session or "")
        return channel_id

    def detach_channel(self, channel_id: str) -> None:
        """Forget a channel and end its subscriptions. Unknown ids are ignored."""
        with self._lock:
            host = self._channel_host.pop(channel_id, None)
            self._channel_in.pop(channel_id, None)
            if host is None:
                return
            ids = self._channels.get(host, [])
            if channel_id in ids:
                ids.remove(channel_id)
            if not ids:
                self._channels.pop(host, None)
            bound = [s for s in self._subs if s.channel == channel_id]
        for sub in bound:
            sub.close()

    def channels(self, host: str) -> list[str]:
        """Channel ids attached for a host, oldest first (newest last)."""
        with self._lock:
            return list(self._channels.get(host, []))

    # --- lifecycle --------------------------------------------------------

    def close(self) -> None:
        """End every subscription and forget every channel (daemon shutdown)."""
        with self._lock:
            subs = list(self._subs)
            self._channels.clear()
            self._channel_host.clear()
            self._channel_in.clear()
        for sub in subs:
            sub.close()

    def _snapshot(self) -> list[Subscription]:
        with self._lock:
            return list(self._subs)

    def _forget(self, sub: Subscription) -> None:
        with self._lock:
            self._subs.discard(sub)
