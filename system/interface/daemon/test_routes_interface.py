"""daemon/routes_interface.py: how the interface is, and opening it in the principal's browser."""

from __future__ import annotations

import unittest
from unittest import mock

from daemon.routes_world import VERSION
from daemon.testkit import DaemonCase


class InterfaceRoutesTest(DaemonCase):
    async def test_how_it_is(self) -> None:
        self.assertEqual(await self.ok(await self.agent("GET", "/api/interface")),
                         {"version": VERSION, "busy": False})

    async def test_open_gives_the_link_to_the_browser_and_not_to_the_agent(self) -> None:
        with mock.patch("webbrowser.open", return_value=True) as browser:
            resp = await self.agent("POST", "/api/interface/open")
            self.assertEqual((resp.status, await resp.json()), (202, {}))
        link = browser.call_args.args[0]
        self.assertTrue(link.startswith(f"http://127.0.0.1:{self.client.port}/open?key="), link)
        resp = await self.client.get(link.split(str(self.client.port), 1)[1], allow_redirects=False)
        self.assertEqual(resp.status, 302)

    async def test_no_browser_here(self) -> None:
        with mock.patch("webbrowser.open", return_value=False):
            self.assertEqual((await self.agent("POST", "/api/interface/open")).status, 500)


if __name__ == "__main__":
    unittest.main()
