#!/usr/bin/env python3
"""Helpers for the daemon's tests: a running app on a `make_root` copy, with both credentials.

    class MyTest(DaemonCase):
        live = True              # start the world: rebuild, refresh, watch (polling)
        async def test_x(self):
            await self.sign_in()
            resp = await self.ui("PUT", "/api/page", json={...})

The daemon's API runs only on the new layout, so a DaemonCase is skipped under
`JAH_TEST_LAYOUT=v0` and says so. Not a test module itself (no `test_` prefix).
"""

from __future__ import annotations

import asyncio
import json
import socket
import unittest
from pathlib import Path
from typing import Any, Callable

from aiohttp.test_utils import TestClient, TestServer

from fixtures import PRINCIPAL, selected_layout, use_root

TOKEN = "agent-token-for-daemon-tests"
AGENT = {"Authorization": f"Bearer {TOKEN}"}
V1_ONLY = "the daemon's API runs only on the new layout (v1); skipped under JAH_TEST_LAYOUT=v0"
DEBOUNCE = 0.15
POLL = 0.05


def skip_unless_v1(obj):
    return unittest.skipIf(selected_layout() != "v1", V1_ONLY)(obj)


def own_port() -> int:
    """Give this test's Jah a free port as its kept address, so tests run side by side."""
    import env
    from daemon.kept import Kept

    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    Kept(env.machine_dir() / "interface.json").keep_port(port)
    return port


class DaemonCase(unittest.IsolatedAsyncioTestCase):
    live = False
    device = "mac"

    def setUp(self) -> None:
        if selected_layout() != "v1":
            self.skipTest(V1_ONLY)
        super().setUp()
        self.root = use_root(self)
        self.principal_root = self.root / "users" / PRINCIPAL

    def make_app(self):
        from daemon.app import create_app

        return create_app(agent_token=TOKEN, live=self.live, device=self.device, debounce=DEBOUNCE,
                          observer="polling", poll_interval=POLL)

    async def asyncSetUp(self) -> None:
        self.app = self.make_app()
        self.world = self.app["world"]
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.origin = str(self.client.make_url("")).rstrip("/")

    async def asyncTearDown(self) -> None:
        await self.client.close()

    # --- requests --------------------------------------------------------

    async def sign_in(self) -> None:
        key = self.app["auth"].new_open_key()
        resp = await self.client.get(f"/open?key={key}", allow_redirects=False)
        self.assertEqual(resp.status, 302)

    async def ui(self, method: str, path: str, **kwargs: Any):
        headers = {"Origin": self.origin, **kwargs.pop("headers", {})}
        return await self.client.request(method, path, headers=headers, allow_redirects=False, **kwargs)

    async def agent(self, method: str, path: str, **kwargs: Any):
        headers = {**AGENT, **kwargs.pop("headers", {})}
        return await self.client.request(method, path, headers=headers, allow_redirects=False, **kwargs)

    async def ok(self, resp, status: int = 200) -> Any:
        body = await resp.text()
        self.assertEqual(resp.status, status, body)
        return json.loads(body) if body else None

    # --- files and the record ---------------------------------------------

    def p(self, rel: str) -> Path:
        return self.principal_root / rel

    def acts(self, day: str = "2026-12-22") -> list[dict]:
        path = self.p(f"items/activity/{day}.jsonl")
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def new_acts(self, before: int, day: str = "2026-12-22") -> list[dict]:
        return self.acts(day)[before:]

    async def wait_for(self, condition: Callable[[], Any], timeout: float = 8.0, what: str = "condition") -> Any:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            value = condition()
            if value:
                return value
            if loop.time() > end:
                self.fail(f"timed out waiting for {what}")
            await asyncio.sleep(0.05)

    async def settle(self, quiet: float = 0.6) -> None:
        """Let the watcher see and process everything pending (a quiet spell with nothing pending)."""
        watcher = self.world.watcher
        loop = asyncio.get_running_loop()
        end = loop.time() + 10
        calm_since = None
        while loop.time() < end:
            await asyncio.sleep(0.05)
            if watcher is None or watcher.pending == 0:
                calm_since = calm_since or loop.time()
                if loop.time() - calm_since >= quiet:
                    return
            else:
                calm_since = None
        self.fail("the watcher did not settle")
