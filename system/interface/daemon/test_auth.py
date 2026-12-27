"""The two credentials (api.md). Auth is tested on a bare app with routes mounted
here, so the checks hold whatever create_app and the world and session routes
become once lanes J10 and J11 build them. create_app is used only for what the
contract fixes (ApiContractTest: 401 without a credential, 403 for an agent on
a UI-only route)."""

from __future__ import annotations

import asyncio
import json
import unittest
import warnings

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from daemon import auth, routes_interface, routes_sessions, routes_world
from daemon.app import create_app
from daemon.auth import Credentials, may_act, require
from daemon.bus import Bus

TOKEN = "agent-token-for-tests"
AGENT = {"Authorization": f"Bearer {TOKEN}"}
UPGRADE = {"Upgrade": "websocket", "Connection": "Upgrade"}
AUTH_REFUSED = (401, 403)


async def echo(request: web.Request) -> web.Response:
    return web.json_response({"kind": auth.get_credentials(request).kind})


@require("ui")
async def ui_only(request: web.Request) -> web.Response:
    return web.json_response({"kind": "ui"})


def mount_test_routes(app: web.Application) -> None:
    for method in ("GET", "PUT", "POST", "DELETE"):
        app.router.add_route(method, "/t/any", echo)
        app.router.add_route(method, "/t/ui", ui_only)


class AuthCase(unittest.IsolatedAsyncioTestCase):
    def make_app(self) -> web.Application:
        app = web.Application()
        auth.setup(app, agent_token=TOKEN)
        mount_test_routes(app)
        return app

    async def asyncSetUp(self) -> None:
        self.app = self.make_app()
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.origin = str(self.client.make_url("")).rstrip("/")

    async def asyncTearDown(self) -> None:
        await self.client.close()

    async def sign_in(self) -> None:
        key = self.app["auth"].new_open_key()
        resp = await self.client.get(f"/open?key={key}", allow_redirects=False)
        self.assertEqual(resp.status, 302)

    async def status(self, method: str, path: str, **kwargs) -> int:
        resp = await self.client.request(method, path, allow_redirects=False, **kwargs)
        await resp.read()
        return resp.status

    async def kind(self, method: str, path: str, **kwargs) -> str | None:
        """The credential kind a test route saw, or None when auth refused the request."""
        resp = await self.client.request(method, path, allow_redirects=False, **kwargs)
        body = await resp.read()
        if resp.status in AUTH_REFUSED:
            return None
        self.assertEqual(resp.status, 200, body)
        return json.loads(body)["kind"]


class NoCredentialTest(AuthCase):
    async def test_refused(self) -> None:
        resp = await self.client.get("/t/any")
        self.assertEqual(resp.status, 401)
        self.assertIn("Bearer", resp.headers.get("WWW-Authenticate", ""))
        self.assertIn("error", json.loads(await resp.text()))

    async def test_unknown_path_refused_too(self) -> None:
        self.assertEqual(await self.status("GET", "/index.html"), 401)


class AgentTest(AuthCase):
    async def test_agent_token_passes(self) -> None:
        for method in ("GET", "PUT", "POST", "DELETE"):
            with self.subTest(method=method):
                self.assertEqual(await self.kind(method, "/t/any", headers=AGENT), "agent")

    async def test_wrong_token(self) -> None:
        for header in ("Bearer nope", f"Basic {TOKEN}", "Bearer", f"Bearer {TOKEN}x"):
            with self.subTest(header=header):
                self.assertEqual(await self.status("GET", "/t/any", headers={"Authorization": header}), 401)

    async def test_wrong_token_is_not_rescued_by_a_cookie(self) -> None:
        await self.sign_in()
        self.assertEqual(await self.status("GET", "/t/any", headers={"Authorization": "Bearer nope"}), 401)

    async def test_agent_is_not_origin_checked(self) -> None:
        self.assertEqual(await self.kind("POST", "/t/any", headers={**AGENT, "Origin": "http://evil.example"}), "agent")
        self.assertEqual(await self.kind("GET", "/t/any", headers={**AGENT, **UPGRADE}), "agent")

    async def test_agent_cannot_reach_ui_only_routes(self) -> None:
        for method in ("GET", "PUT", "POST"):
            self.assertEqual(await self.status(method, "/t/ui", headers=AGENT), 403)


class OpenTest(AuthCase):
    async def test_open_sets_the_cookie_and_redirects(self) -> None:
        key = self.app["auth"].new_open_key()
        resp = await self.client.get(f"/open?key={key}", allow_redirects=False)
        self.assertEqual(resp.status, 302)
        self.assertEqual(resp.headers["Location"], "/")
        self.assertEqual(resp.headers["Cache-Control"], "no-store")
        cookie = resp.cookies[f"jah_ui_{self.client.port}"]     # its port, so two Jahs do not sign each other out
        self.assertGreater(int(cookie["max-age"]), 30 * 86400)   # it lasts longer than the browser's own session
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertEqual(cookie["path"], "/")
        self.assertEqual(await self.kind("GET", "/t/any"), "ui")

    async def test_key_is_one_time(self) -> None:
        key = self.app["auth"].new_open_key()
        self.assertEqual(await self.status("GET", f"/open?key={key}"), 302)
        self.client.session.cookie_jar.clear()
        self.assertEqual(await self.status("GET", f"/open?key={key}"), 403)
        self.assertEqual(await self.status("GET", "/t/any"), 401)

    async def test_bad_keys(self) -> None:
        for path in ("/open", "/open?key=", "/open?key=guess"):
            with self.subTest(path=path):
                self.assertEqual(await self.status("GET", path), 403)

    async def test_expired_key(self) -> None:
        key = self.app["auth"].new_open_key(ttl=0.01)
        await asyncio.sleep(0.05)
        self.assertEqual(await self.status("GET", f"/open?key={key}"), 403)

    async def test_stale_cookie(self) -> None:
        self.client.session.cookie_jar.update_cookies({f"jah_ui_{self.client.port}": "from-an-earlier-run"}, self.client.make_url("/"))
        self.assertEqual(await self.status("GET", "/t/any"), 401)


class UiTest(AuthCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.sign_in()

    async def test_reads(self) -> None:
        self.assertEqual(await self.kind("GET", "/t/any"), "ui")
        self.assertEqual(await self.kind("GET", "/t/any", headers={"Sec-Fetch-Site": "same-origin"}), "ui")
        self.assertEqual(await self.kind("GET", "/t/any", headers={"Sec-Fetch-Site": "none"}), "ui")

    async def test_cross_site_reads_refused(self) -> None:
        for site in ("cross-site", "same-site"):
            with self.subTest(site=site):
                self.assertEqual(await self.status("GET", "/t/any", headers={"Sec-Fetch-Site": site}), 403)

    async def test_changes_need_own_origin(self) -> None:
        for method in ("PUT", "POST", "DELETE"):
            with self.subTest(method=method):
                self.assertEqual(await self.kind(method, "/t/any", headers={"Origin": self.origin}), "ui")
                self.assertEqual(await self.kind(method, "/t/any", headers={"Sec-Fetch-Site": "same-origin"}), "ui")
                for headers in ({"Origin": "http://evil.example"}, {"Origin": "http://127.0.0.1:1"},
                                {"Origin": "null"}, {}, {"Sec-Fetch-Site": "none"}):
                    self.assertEqual(await self.status(method, "/t/any", headers=headers), 403, headers)

    async def test_ui_only_routes(self) -> None:
        headers = {"Origin": self.origin}
        self.assertEqual(await self.kind("PUT", "/t/ui", headers=headers), "ui")
        self.assertEqual(await self.kind("GET", "/t/ui"), "ui")

    async def test_websocket_needs_own_origin(self) -> None:
        self.assertEqual(await self.kind("GET", "/t/any", headers={**UPGRADE, "Origin": self.origin}), "ui")
        self.assertEqual(await self.status("GET", "/t/any", headers={**UPGRADE, "Origin": "http://localhost:3000"}), 403)
        self.assertEqual(await self.status("GET", "/t/any", headers=UPGRADE), 403)


class HostTest(AuthCase):
    async def test_only_loopback_hosts(self) -> None:
        port = self.client.port
        for host, ok in ((f"evil.example:{port}", False), (f"localhost:{port}", True), (f"127.0.0.1:{port}", True),
                         (f"[::1]:{port}", True), ("10.0.0.5", False)):
            with self.subTest(host=host):
                got = await self.kind("GET", "/t/any", headers={**AGENT, "Host": host})
                self.assertEqual(got, "agent" if ok else None)

    async def test_open_needs_loopback_too(self) -> None:
        key = self.app["auth"].new_open_key()
        self.assertEqual(await self.status("GET", f"/open?key={key}", headers={"Host": "evil.example"}), 403)
        self.assertEqual(await self.status("GET", f"/open?key={key}"), 302)  # the refused try did not use it up


class RequireTest(unittest.IsolatedAsyncioTestCase):
    async def test_kinds(self) -> None:
        with self.assertRaises(ValueError):
            require("admin")
        self.assertEqual(require("ui", "agent")(lambda r: r).required_kinds, frozenset({"ui", "agent"}))  # type: ignore[attr-defined]

    async def test_either_kind(self) -> None:
        app = web.Application()
        auth.setup(app, agent_token=TOKEN)

        @require("ui", "agent")
        async def both(request: web.Request) -> web.Response:
            return web.json_response({"kind": auth.get_credentials(request).kind})

        @require("agent")
        async def agent_only(request: web.Request) -> web.Response:
            return web.json_response({})

        class View(web.View):
            @require("agent")
            async def get(self) -> web.Response:
                return web.json_response({"view": True})

        app.router.add_get("/both", both)
        app.router.add_get("/agent", agent_only)
        app.router.add_view("/view", View)
        async with TestClient(TestServer(app)) as client:
            resp = await client.get("/both", headers=AGENT)
            self.assertEqual(await resp.json(), {"kind": "agent"})
            self.assertEqual((await client.get("/view", headers=AGENT)).status, 200)
            key = app["auth"].new_open_key()
            await client.get(f"/open?key={key}", allow_redirects=False)
            resp = await client.get("/both")
            self.assertEqual(await resp.json(), {"kind": "ui"})
            self.assertEqual((await client.get("/agent")).status, 403)
            self.assertEqual((await client.get("/view")).status, 403)


class MayActTest(unittest.TestCase):
    def test_ops_by_credential(self) -> None:
        for op in ("open", "close", "suggest", "message"):
            self.assertTrue(may_act("agent", op), op)
        for op in ("accept", "reject", "answer", "select", "view", "pin", "unpin", "insert", "start"):
            self.assertFalse(may_act("agent", op), op)
        for op in ("open", "select", "view", "close", "pin", "unpin", "accept", "reject", "answer"):
            self.assertTrue(may_act("ui", op), op)
        for op in ("suggest", "message", "insert", "edit"):
            self.assertFalse(may_act("ui", op), op)
        self.assertTrue(may_act(Credentials(kind="ui"), "accept"))
        self.assertFalse(may_act(None, "open"))
        self.assertFalse(may_act("admin", "open"))


class AppTest(unittest.IsolatedAsyncioTestCase):
    async def test_create_app(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            app = create_app()
        self.assertIsInstance(app["bus"], Bus)
        self.assertIsInstance(app["auth"], auth.AuthState)
        self.assertGreaterEqual(len(app["auth"].agent_token), 32)
        self.assertNotEqual(create_app()["auth"].agent_token, app["auth"].agent_token)
        self.assertEqual(list(app.middlewares).count(auth.middleware), 1)

    async def test_given_bus_and_token(self) -> None:
        bus = Bus()
        app = create_app(agent_token=TOKEN, bus=bus)
        self.assertIs(app["bus"], bus)
        self.assertEqual(app["auth"].agent_token, TOKEN)

    async def test_routes_of_the_api(self) -> None:
        app = create_app()
        have = {(r.method, r.resource.canonical) for r in app.router.routes()}
        for method, path in (
            ("GET", "/open"),
            ("GET", "/api/tree"), ("GET", "/api/instance"), ("GET", "/api/page"), ("GET", "/api/document"),
            ("GET", "/api/file"), ("GET", "/api/search"), ("GET", "/api/current"), ("GET", "/api/activity"),
            ("PUT", "/api/page"), ("POST", "/api/files"), ("POST", "/api/act"), ("POST", "/api/seen"),
            ("POST", "/api/attribute"), ("GET", "/ws"),
            ("POST", "/api/sessions"), ("POST", "/api/sessions/{id}/messages"), ("POST", "/api/sessions/{id}/stop"),
            ("POST", "/api/sessions/{id}/approvals/{request_id}"), ("GET", "/api/sessions/{id}"),
        ):
            self.assertIn((method, path), have)

    async def test_shutdown_ends_subscriptions(self) -> None:
        app = create_app()
        async with TestClient(TestServer(app)):
            sub = app["bus"].subscribe()
        self.assertEqual([e async for e in sub], [])


class NotSignedInTest(AuthCase):
    async def test_a_browser_page_says_how_to_open_jah(self) -> None:
        resp = await self.client.get("/", headers={"Sec-Fetch-Dest": "document"})
        self.assertEqual((resp.status, resp.content_type), (401, "text/html"))
        self.assertIn("check-interface --open", await resp.text())

    async def test_anything_else_gets_json(self) -> None:
        resp = await self.client.get("/api/current", headers={"Sec-Fetch-Dest": "empty"})
        self.assertEqual((resp.status, resp.content_type), (401, "application/json"))


class ApiContractTest(AuthCase):
    """create_app's routes keep what api.md fixes; while a route is J2's stub it answers 501."""

    def make_app(self) -> web.Application:
        return create_app(agent_token=TOKEN)

    def api_routes(self):
        for method, path, ui_only_route in (*routes_world.ROUTES, *routes_sessions.ROUTES, *routes_interface.ROUTES):
            yield method, path.replace("{id}", "session.x").replace("{request_id}", "r1"), ui_only_route

    async def test_every_api_route_refused_without_credential(self) -> None:
        for method, url, _ in self.api_routes():
            with self.subTest(route=f"{method} {url}"):
                self.assertEqual(await self.status(method, url), 401)

    async def test_ui_only_routes(self) -> None:
        for method, url in (("PUT", "/api/page"), ("POST", "/api/sessions/session.x/approvals/r1")):
            with self.subTest(route=f"{method} {url}"):
                self.assertEqual(await self.status(method, url, headers=AGENT), 403)
                await self.sign_in()
                self.assertNotIn(await self.status(method, url, headers={"Origin": self.origin}), AUTH_REFUSED)

    async def test_stubs_answer_501(self) -> None:
        await self.sign_in()
        for method, url, ui_only_route in self.api_routes():
            headers = {"Origin": self.origin} if ui_only_route else AGENT
            resp = await self.client.request(method, url, headers=headers)
            body = await resp.read()
            if resp.status != 501:
                continue  # built by its lane
            with self.subTest(route=f"{method} {url}"):
                self.assertEqual(json.loads(body)["error"], "not built yet")


if __name__ == "__main__":
    unittest.main()
