"""The session routes (api.md "Session routes") on a root-v1 copy, driven through J9's fake hosts.

Runners are the real ones (`chat.codex`, `chat.claude`) started on `chat/fakes/`
scripts through `JAH_CHAT_COMMAND_CODEX` and `JAH_CHAT_COMMAND_CLAUDE`, as the
step-2 check runs them. The recordings are J9's; the first turn's text is
loosened to `$any` in a temporary copy, because the daemon puts a header before
the principal's first prompt (`sessions.first_message`); later turns stay exact.

The daemon's API runs only on the new layout (dev-plan §1.1), so the API tests
skip under JAH_TEST_LAYOUT=v0.
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import yaml
from aiohttp.test_utils import TestClient, TestServer

from activity.current import record_act
from activity.store import read_acts
from chat.fakes import FAKE_CLAUDE, FAKE_CODEX, RECORDINGS, read_log
from daemon import conversation
from daemon import sessions as sessions_mod
from daemon.app import create_app
from daemon.routes_sessions import SESSIONS_KEY
from fixtures import PRINCIPAL, selected_layout, use_root

TOKEN = "agent-token-for-session-tests"
AGENT = {"Authorization": f"Bearer {TOKEN}"}
V0_SKIP = unittest.skipIf(selected_layout() == "v0", "the daemon's API runs only on the new layout (dev-plan §1.1)")
WAIT = 20.0


def loosen_first_turn(name: str, folder: Path) -> Path:
    """A copy of a Codex recording whose first `turn/start` accepts any text."""
    data = json.loads((RECORDINGS / name).read_text(encoding="utf-8"))
    for step in data["steps"]:
        client = step.get("client")
        if isinstance(client, dict) and client.get("method") == "turn/start":
            client["params"]["input"][0]["text"] = "$any"
            break
    out = folder / name
    out.write_text(json.dumps(data), encoding="utf-8")
    return out


def resume_recording(folder: Path, thread: str, reply: str) -> Path:
    """A Codex exchange after a restart: initialize, thread/resume of `thread`, one turn."""
    steps = [
        {"client": {"method": "initialize", "id": "$any", "params": {"clientInfo": {"name": "jah"}}}},
        {"server": {"id": "$id", "result": {"userAgent": "fake", "codexHome": "/tmp", "platformFamily": "unix",
                                            "platformOs": "macos"}}},
        {"client": {"method": "initialized"}},
        {"client": {"method": "thread/resume", "id": "$any", "params": {"threadId": thread}}},
        {"server": {"id": "$id", "result": {"thread": {"id": thread}}}},
        {"client": {"method": "turn/start", "id": "$any",
                    "params": {"threadId": thread, "input": [{"type": "text", "text": "Where were we?"}]}}},
        {"server": {"id": "$id", "result": {"turn": {"id": "turn_r", "status": "inProgress", "items": [], "error": None}}}},
        {"server": {"method": "item/agentMessage/delta",
                    "params": {"threadId": thread, "turnId": "turn_r", "itemId": "m", "delta": reply}}},
        {"server": {"method": "turn/completed",
                    "params": {"threadId": thread, "turn": {"id": "turn_r", "status": "completed", "items": [], "error": None}}}},
    ]
    out = folder / "codex_resume.json"
    out.write_text(json.dumps({"note": "resume after a restart", "steps": steps}), encoding="utf-8")
    return out


class SessionApiCase(unittest.IsolatedAsyncioTestCase):
    """A daemon app on a fresh root-v1 copy, signed in with the UI cookie."""

    app_options: dict = {}  # more `create_app` arguments

    async def asyncSetUp(self) -> None:
        self.root = use_root(self)
        self.principal_root = self.root / "users" / PRINCIPAL
        self.tmp = Path(tempfile.mkdtemp(prefix="jah-sessions-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = unittest.mock.patch.dict(os.environ, {})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.codex_log = self.tmp / "codex.log"
        self.claude_log = self.tmp / "claude.log"
        await self.open_app()

    async def asyncTearDown(self) -> None:
        await self.close_app()

    async def open_app(self) -> None:
        self.app = create_app(agent_token=TOKEN, **self.app_options)
        self.bus = self.app["bus"]
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.ui = {"Origin": str(self.client.make_url("")).rstrip("/")}
        key = self.app["auth"].new_open_key()
        resp = await self.client.get(f"/open?key={key}", allow_redirects=False)
        self.assertEqual(resp.status, 302)
        self.events = self.bus.subscribe()

    async def close_app(self) -> None:
        if self.client is not None:
            self.events.close()
            await self.client.close()
            self.client = None

    def use_codex(self, recording: Path) -> None:
        os.environ["JAH_CHAT_COMMAND_CODEX"] = shlex.join(
            [sys.executable, str(FAKE_CODEX), str(recording), "--log", str(self.codex_log)])

    def use_claude(self, name: str) -> None:
        os.environ["JAH_CHAT_COMMAND_CLAUDE"] = shlex.join(
            [sys.executable, str(FAKE_CLAUDE), "--script", str(RECORDINGS / name), "--log", str(self.claude_log)])

    # --- requests -------------------------------------------------------------------

    async def call(self, method: str, path: str, body: dict | None = None, *, headers: dict | None = None):
        kwargs = {"headers": headers if headers is not None else self.ui}
        if body is not None:
            kwargs["json"] = body
        resp = await self.client.request(method, path, **kwargs)
        text = await resp.text()
        return resp.status, (json.loads(text) if text else None)

    async def start(self, **body) -> dict:
        status, data = await self.call("POST", "/api/sessions", body)
        self.assertEqual(status, 200, data)
        return data

    async def until(self, test, timeout: float = WAIT) -> list[dict]:
        """Bus events up to and including the first that passes `test`."""
        seen: list[dict] = []
        stream = self.events.__aiter__()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                self.fail(f"no matching bus event in {timeout}s; got {[e.get('type') for e in seen]} "
                          f"{[e.get('event') for e in seen if e.get('type') == 'session']}")
            try:
                event = await asyncio.wait_for(stream.__anext__(), remaining)
            except (asyncio.TimeoutError, TimeoutError):
                continue
            seen.append(event)
            if test(event):
                return seen

    @staticmethod
    def session_event(session_id: str, kind: str, **data):
        def test(event: dict) -> bool:
            if event.get("type") != "session" or event.get("session_id") != session_id:
                return False
            inner = event["event"]
            return inner["kind"] == kind and all(inner["data"].get(k) == v for k, v in data.items())
        return test

    def folder(self, session_id: str) -> Path:
        return self.principal_root / "items" / "sessions" / session_id.removeprefix("session.")

    def instance(self, session_id: str) -> dict:
        return yaml.safe_load((self.folder(session_id) / "instance.yaml").read_text(encoding="utf-8"))

    def acts(self, op: str, session_id: str) -> list:
        return [a for a in read_acts() if a.op == op and a.fields.get("session") == session_id]

    @staticmethod
    def spoken(events: list[dict]) -> list[str]:
        """The conversation as lines: `principal: …`, `jah: …`, and the host's reply as `host: …`."""
        out: list[str] = []
        for event in events:
            text = event["data"].get("text")
            if event["kind"] == "message":
                out.append(f"{event['data']['actor']}: {text}")
            elif event["kind"] == "text":
                if out and out[-1].startswith("host: ") and open_reply:
                    out[-1] += text
                else:
                    out.append(f"host: {text}")
            open_reply = event["kind"] == "text"
        return out

    def session_folders(self) -> set[str]:
        return {p.name for p in (self.principal_root / "items" / "sessions").iterdir() if p.is_dir()}


@V0_SKIP
class StartTest(SessionApiCase):
    async def test_start_makes_a_session_with_in_target_and_host_thread(self) -> None:
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        data = await self.start(host="codex", target="page.issue-0-thoughts#^k3f9",
                                workflow_id="workflow.demo.expand_page", prompt="Summarize the notes.")
        sid = data["session_id"]
        self.assertEqual(sid, "session.demo.2026-12-22-002")
        self.assertEqual(data["thread"], "thr_fake1")

        doc = self.instance(sid)
        self.assertEqual(doc["id"], sid)
        self.assertEqual(doc["in"], ["project.demo"])  # the target's `in`
        self.assertEqual(doc["target"], "page.issue-0-thoughts#^k3f9")
        self.assertEqual(doc["workflow_id"], "workflow.demo.expand_page")
        self.assertEqual(doc["host_thread"], "thr_fake1")
        self.assertEqual(doc["goal"], "Summarize the notes.")
        folder = self.folder(sid)
        self.assertIn("Summarize the notes.", (folder / "input.md").read_text(encoding="utf-8"))
        self.assertTrue((folder / "compiled_context.md").read_text(encoding="utf-8").strip(), "compile-context ran")

        starts = self.acts("start", sid)
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0].actor, "principal")
        self.assertEqual(starts[0].fields["at"], sid)
        self.assertEqual(starts[0].fields["target"], "page.issue-0-thoughts#^k3f9")
        self.assertTrue(starts[0].via.startswith("session@"))

        seen = await self.until(self.session_event(sid, "turn_end"))
        acts = [e["act"] for e in seen if e["type"] == "act"]
        self.assertIn(starts[0].id, [a["id"] for a in acts], "the start act went onto the bus")
        self.assertIn("current", [e["type"] for e in seen])
        texts = "".join(e["event"]["data"]["text"] for e in seen
                        if e["type"] == "session" and e["event"]["kind"] == "text")
        self.assertEqual(texts, "Reading the notes. Done.")

        # The host works in the Jah root and gets the header, then the prompt as written.
        got = [entry["got"] for entry in read_log(self.codex_log) if "got" in entry]
        thread_start = next(m for m in got if m.get("method") == "thread/start")
        self.assertEqual(Path(thread_start["params"]["cwd"]).resolve(), self.root)
        first = next(m for m in got if m.get("method") == "turn/start")["params"]["input"][0]["text"]
        self.assertIn(f"Jah session {sid}", first)
        self.assertIn("users/test/items/sessions/demo.2026-12-22-002/compiled_context.md", first)
        self.assertIn("page.issue-0-thoughts#^k3f9", first)
        self.assertTrue(first.endswith("\n\nSummarize the notes."))

        # The host and thread are kept on this machine, outside users/.
        import env

        stored = json.loads((env.machine_dir() / "sessions.json").read_text(encoding="utf-8"))
        self.assertEqual(stored[sid]["host"], "codex")
        self.assertEqual(stored[sid]["thread"], "thr_fake1")

        status, state = await self.call("GET", f"/api/sessions/{sid}", headers=AGENT)
        self.assertEqual(status, 200)
        self.assertEqual(state["status"], "idle")
        self.assertEqual(state["host"], "codex")
        self.assertEqual(state["path"], "items/sessions/demo.2026-12-22-002")
        self.assertEqual(state["workflow_id"], "workflow.demo.expand_page")
        self.assertEqual(state["pending_approvals"], [])
        self.assertEqual(state["events"][-1]["kind"], "turn_end")

    async def test_context_order(self) -> None:
        """context, else project, else the target's `in`, else personal.main (dev-plan §1.4)."""
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        data = await self.start(host="codex", prompt="Summarize the notes.")
        self.assertEqual(self.instance(data["session_id"])["in"], ["personal.main"])
        self.assertEqual(data["session_id"], "session.personal.2026-12-22-001")
        await self.until(self.session_event(data["session_id"], "turn_end"))

        choose = sessions_mod.choose_context
        self.assertEqual(choose("project.club", "demo", "page.issue-0-thoughts")[0], "project.club")
        self.assertEqual(choose(None, "demo", "page.now-2026-12-22")[0], "project.demo")
        self.assertEqual(choose(None, "project.demo", None)[0], "project.demo")
        self.assertEqual(choose(None, None, "page.issue-0-thoughts#^k3f9:0-4")[0], "project.demo")
        self.assertEqual(choose(None, None, "page.demo-notes")[0], "project.demo")
        self.assertEqual(choose(None, None, "page.now-2026-12-22#^n7c1")[0], "personal.main")
        self.assertEqual(choose(None, None, "project.club")[0], "project.club")  # a context is its own
        self.assertEqual(choose(None, None, None)[0], "personal.main")
        with self.assertRaises(sessions_mod.NotFound):
            choose("project.nowhere", None, None)
        with self.assertRaises(sessions_mod.NotFound):
            choose(None, "nowhere", None)
        with self.assertRaises(sessions_mod.NotFound):
            choose(None, None, "page.nowhere")
        with self.assertRaises(sessions_mod.BadRequest):
            choose(None, None, "#bad")

    async def test_refusals_make_no_folder(self) -> None:
        before = self.session_folders()
        cases = [
            ({"host": "gemini", "prompt": "hi"}, 400),
            ({"host": "codex"}, 400),
            ({"host": "codex", "prompt": "   "}, 400),
            ({"host": "codex", "prompt": "hi", "context": "project.nowhere"}, 404),
            ({"host": "codex", "prompt": "hi", "project": "nowhere"}, 404),
            ({"host": "codex", "prompt": "hi", "workflow_id": "workflow.nowhere"}, 404),
            ({"host": "codex", "prompt": "hi", "target": "page.nowhere"}, 404),
            ({"host": "codex", "prompt": "hi", "target": "#bad"}, 400),
        ]
        for body, expected in cases:
            with self.subTest(body=body):
                status, data = await self.call("POST", "/api/sessions", body)
                self.assertEqual(status, expected, data)
                self.assertIn("error", data)
        status, _ = await self.call("POST", "/api/sessions", {"host": "codex", "prompt": "hi"}, headers=AGENT)
        self.assertEqual(status, 403)
        os.environ["JAH_CHAT_COMMAND_CODEX"] = str(self.tmp / "no-such-codex")
        status, data = await self.call("POST", "/api/sessions", {"host": "codex", "prompt": "hi"})
        self.assertEqual(status, 502, data)
        self.assertIn("JAH_CHAT_COMMAND_CODEX", data["error"])
        self.assertEqual(self.session_folders(), before)
        self.assertEqual([a for a in read_acts() if a.op == "start" and a.t.startswith("2026-12-22T18")], [])

    async def test_a_signed_out_host_takes_no_session_and_can_sign_in(self) -> None:
        program = self.tmp / "claude"
        program.write_text(f"#!/bin/sh\ncase \"$*\" in\n\"auth status\") echo '{{\"loggedIn\": false}}';;\n"
                           f"\"auth login\") touch {shlex.quote(str(self.tmp / 'asked'))};;\nesac\n", encoding="utf-8")
        program.chmod(0o755)
        os.environ["JAH_CHAT_COMMAND_CLAUDE"] = shlex.quote(str(program))
        before = self.session_folders()
        status, data = await self.call("POST", "/api/sessions", {"host": "claude-code", "prompt": "hi"})
        self.assertEqual((status, data["sign_in"]), (409, True), data)
        self.assertIn("Claude Code is not signed in", data["error"])
        self.assertEqual(self.session_folders(), before)
        _, data = await self.call("GET", "/api/hosts")
        claude = next(h for h in data["hosts"] if h["host"] == "claude-code")
        self.assertEqual((claude["installed"], claude["signed_in"]), (True, False))
        self.assertEqual((await self.call("POST", "/api/hosts/claude-code/sign-in", headers=AGENT))[0], 403)
        self.assertEqual((await self.call("POST", "/api/hosts/nobody/sign-in"))[0], 404)
        self.assertFalse((self.tmp / "asked").exists())
        self.assertEqual((await self.call("POST", "/api/hosts/claude-code/sign-in"))[0], 202)
        for _ in range(200):
            if (self.tmp / "asked").exists():
                break
            await asyncio.sleep(0.02)
        self.assertTrue((self.tmp / "asked").exists())

    async def test_a_host_that_fails_to_start_answers_502(self) -> None:
        crash = self.tmp / "crash.json"
        crash.write_text(json.dumps({"note": "dies at once", "steps": [{"exit": 1}]}), encoding="utf-8")
        self.use_codex(crash)
        status, data = await self.call("POST", "/api/sessions", {"host": "codex", "context": "demo", "prompt": "hi"})
        self.assertEqual(status, 502, data)
        sid = data["session_id"]  # the Jah session was made; the host could not take it
        self.assertEqual(self.instance(sid)["in"], ["project.demo"])
        self.assertNotIn("host_thread", self.instance(sid))
        status, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(state["status"], "idle")
        self.assertEqual(state["events"][-1]["kind"], "error")

    async def test_unknown_session(self) -> None:
        for method, path, body in (
            ("GET", "/api/sessions/session.nowhere", None),
            ("POST", "/api/sessions/session.nowhere/messages", {"text": "hi"}),
            ("POST", "/api/sessions/session.nowhere/stop", {}),
            ("POST", "/api/sessions/session.nowhere/approvals/0", {"allow": True}),
            ("GET", "/api/sessions/page.demo-notes", None),
        ):
            with self.subTest(route=f"{method} {path}"):
                status, data = await self.call(method, path, body)
                self.assertEqual(status, 404, data)


@V0_SKIP
class MessageTest(SessionApiCase):
    async def test_a_message_streams_text_and_a_turn_end(self) -> None:
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        sid = (await self.start(host="codex", context="project.demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))

        status, data = await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "And the tasks?"})
        self.assertEqual((status, data), (202, {}))
        seen = await self.until(self.session_event(sid, "turn_end", status="completed"))
        kinds = [e["event"]["kind"] for e in seen if e["type"] == "session"]
        self.assertIn("text", kinds)
        self.assertEqual(kinds[-1], "turn_end")
        self.assertEqual("".join(e["event"]["data"]["text"] for e in seen
                                 if e["type"] == "session" and e["event"]["kind"] == "text"), "Two tasks.")
        messages = self.acts("message", sid)
        self.assertEqual([(m.actor, m.fields["at"], m.fields["after"]) for m in messages],
                         [("principal", sid, "And the tasks?")])
        # The act is written once the host has the message, so it may follow the reply on the bus.
        if messages[0].id not in [e["act"]["id"] for e in seen if e["type"] == "act"]:
            await self.until(lambda e: e.get("type") == "act" and e["act"]["id"] == messages[0].id)

        status, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(state["status"], "idle")
        self.assertEqual([e["kind"] for e in state["events"]].count("turn_end"), 2)

    async def test_bad_messages(self) -> None:
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        sid = (await self.start(host="codex", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))
        for body in ({}, {"text": ""}, {"text": "hi", "attach": "page.demo-notes"}, {"text": "hi", "attach": ["#x"]}):
            with self.subTest(body=body):
                status, _ = await self.call("POST", f"/api/sessions/{sid}/messages", body)
                self.assertEqual(status, 400)
        status, _ = await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "hi"}, headers=AGENT)
        self.assertEqual(status, 403)
        self.assertEqual(self.acts("message", sid), [])

    async def test_claude_cannot_take_a_message_while_a_turn_runs_and_stop_ends_it(self) -> None:
        self.use_claude("claude_stop.json")
        sid = (await self.start(host="claude-code", context="demo", prompt="Write a long essay."))["session_id"]
        await self.until(self.session_event(sid, "text"))
        status, data = await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "Shorter, please."})
        self.assertEqual(status, 409, data)
        status, _ = await self.call("POST", f"/api/sessions/{sid}/stop", {})
        self.assertEqual(status, 202)
        await self.until(self.session_event(sid, "turn_end", status="interrupted"))
        self.assertEqual(len(self.acts("stop", sid)), 1)
        self.assertEqual(self.acts("message", sid), [])
        runs = read_log(self.claude_log)
        self.assertEqual(len(runs), 1)
        self.assertIn(f"Jah session {sid}", runs[0]["stdin"])
        self.assertEqual(Path(runs[0]["cwd"]).resolve(), self.root)
        self.assertEqual(self.instance(sid)["host_thread"], runs[0]["argv"][runs[0]["argv"].index("--session-id") + 1])


@V0_SKIP
class StopTest(SessionApiCase):
    async def test_stop_ends_the_turn(self) -> None:
        self.use_codex(loosen_first_turn("codex_stop.json", self.tmp))
        sid = (await self.start(host="codex", context="demo", prompt="Write a long essay."))["session_id"]
        await self.until(self.session_event(sid, "text"))
        status, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(state["status"], "running")
        status, data = await self.call("POST", f"/api/sessions/{sid}/stop")
        self.assertEqual((status, data), (202, {}))
        await self.until(self.session_event(sid, "turn_end", status="interrupted"))
        stops = self.acts("stop", sid)
        self.assertEqual([(s.actor, s.fields["at"]) for s in stops], [("principal", sid)])
        got = [entry["got"] for entry in read_log(self.codex_log) if "got" in entry]
        self.assertIn("turn/interrupt", [m.get("method") for m in got])
        status, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(state["status"], "idle")


@V0_SKIP
class ApprovalTest(SessionApiCase):
    async def test_a_claude_session_asks_and_writes_in_its_own_folder(self) -> None:
        self.use_claude("claude_approval.json")
        sid = (await self.start(host="claude-code", context="demo", prompt="Run the tests."))["session_id"]
        seen = await self.until(self.session_event(sid, "approval_request", request_id="req-run"))
        self.assertEqual(seen[-1]["event"]["data"]["command"], "npm test")
        _, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(([p["request_id"] for p in state["pending_approvals"]], state["status"]), (["req-run"], "running"))
        status, _ = await self.call("POST", f"/api/sessions/{sid}/approvals/req-run", {"allow": True}, headers=AGENT)
        self.assertEqual(status, 403)  # Claude cannot answer itself
        status, _ = await self.call("POST", f"/api/sessions/{sid}/approvals/req-run", {"allow": True})
        self.assertEqual(status, 200)
        await self.until(self.session_event(sid, "approval_request", request_id="req-write"))  # notes.md is not in its folder
        status, _ = await self.call("POST", f"/api/sessions/{sid}/approvals/req-write", {"allow": False})
        self.assertEqual(status, 200)
        await self.until(self.session_event(sid, "turn_end"))
        self.assertEqual([(a.actor, a.fields["ref"], a.fields["after"]) for a in self.acts("answer", sid)],
                         [("principal", "req-run", "allow"), ("principal", "req-write", "deny")])
        folder = Path(self.app[SESSIONS_KEY]._sessions[sid].path).resolve()
        self.assertEqual(self.app[SESSIONS_KEY]._runners["claude-code"]._sessions[state["thread"]].folder, str(folder))

    async def test_a_codex_approval_is_an_event_and_only_the_ui_answers_it(self) -> None:
        self.use_codex(loosen_first_turn("codex_approval.json", self.tmp))
        sid = (await self.start(host="codex", context="demo", prompt="Run the tests and fix the typo."))["session_id"]
        seen = await self.until(self.session_event(sid, "approval_request", request_id="0"))
        request = seen[-1]["event"]["data"]
        self.assertIn("pytest -q", request["description"])
        status, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual([p["request_id"] for p in state["pending_approvals"]], ["0"])

        url = f"/api/sessions/{sid}/approvals/0"
        status, _ = await self.call("POST", url, {"allow": True}, headers=AGENT)
        self.assertEqual(status, 403)  # an agent never answers
        status, _ = await self.call("POST", url, {"allow": "yes"})
        self.assertEqual(status, 400)
        status, _ = await self.call("POST", f"/api/sessions/{sid}/approvals/9", {"allow": True})
        self.assertEqual(status, 404)
        self.assertEqual(self.acts("answer", sid), [])

        status, data = await self.call("POST", url, {"allow": True})
        self.assertEqual((status, data), (200, {}))
        status, _ = await self.call("POST", url, {"allow": True})
        self.assertEqual(status, 409)  # already answered

        await self.until(self.session_event(sid, "approval_request", request_id="1"))
        status, _ = await self.call("POST", f"/api/sessions/{sid}/approvals/1", {"allow": False})
        self.assertEqual(status, 200)
        await self.until(self.session_event(sid, "turn_end", status="completed"))

        answers = self.acts("answer", sid)
        self.assertEqual([(a.actor, a.fields["ref"], a.fields["after"]) for a in answers],
                         [("principal", "0", "allow"), ("principal", "1", "deny")])
        log = read_log(self.codex_log)
        self.assertFalse([entry for entry in log if "mismatch" in entry], log)
        got = [entry["got"] for entry in log if "got" in entry]
        self.assertIn({"id": 0, "result": {"decision": "accept"}}, got)
        self.assertIn({"id": 1, "result": {"decision": "decline"}}, got)
        status, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(state["pending_approvals"], [])


@V0_SKIP
class ChannelTest(SessionApiCase):
    async def test_with_a_channel_a_message_is_one_deliver_event(self) -> None:
        self.use_claude("claude_turn.json")
        sid = (await self.start(host="claude-code", context="demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))

        _, state = await self.call("GET", f"/api/sessions/{sid}")
        channel = self.bus.attach_channel("claude-code", thread=state["thread"])
        delivered = self.bus.subscribe(channel=channel)
        self.addCleanup(delivered.close)
        status, _ = await self.call("POST", f"/api/sessions/{sid}/messages",
                                    {"text": "Look at this.", "attach": ["page.demo-notes#^d1a2"]})
        self.assertEqual(status, 202)
        event = await asyncio.wait_for(delivered.__anext__(), WAIT)
        self.assertEqual((event["type"], event["host"], event["session_id"]), ("deliver", "claude-code", sid))
        self.assertTrue(event["text"].startswith("Look at this.\n\nAttached in Jah:\n- page.demo-notes#^d1a2:"))
        with self.assertRaises((asyncio.TimeoutError, TimeoutError)):
            await asyncio.wait_for(delivered.__anext__(), 0.3)  # one event only
        self.assertEqual(len(read_log(self.claude_log)), 1, "no new claude -p run")
        messages = self.acts("message", sid)
        self.assertEqual([(m.fields["after"], m.fields["attach"]) for m in messages],
                         [("Look at this.", ["page.demo-notes#^d1a2"])])

    async def test_a_window_on_another_conversation_gets_nothing(self) -> None:
        self.use_claude("claude_turn.json")
        sid = (await self.start(host="claude-code", context="demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))
        for more in ({}, {"thread": "another", "session": "session.demo.2026-12-22-999"}):
            channel = self.bus.attach_channel("claude-code", **more)
            delivered = self.bus.subscribe(channel=channel)
            self.addCleanup(delivered.close)
        status, _ = await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "And the tasks?"})
        self.assertEqual(status, 202)
        await self.until(self.session_event(sid, "turn_end"))
        self.assertEqual(read_log(self.claude_log)[1]["stdin"], "And the tasks?")  # its own conversation answers
        with self.assertRaises((asyncio.TimeoutError, TimeoutError)):
            await asyncio.wait_for(delivered.__anext__(), 0.2)

    async def test_the_channels_reply_and_messages_from_elsewhere_are_events_once(self) -> None:
        self.use_claude("claude_turn.json")
        sid = (await self.start(host="claude-code", context="demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))
        channel = self.bus.attach_channel("claude-code", session=sid)
        delivered = self.bus.subscribe(channel=channel)
        self.addCleanup(delivered.close)
        await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "Look at this."})
        seen = await self.until(self.session_event(sid, "message"))
        # Nothing runs under the daemon: the running Claude Code has it, and no turn_end will come.
        self.assertEqual(seen[-1]["event"]["data"]["running"], False)
        status, act = await self.call("POST", "/api/act", {"fields": {
            "op": "message", "at": sid, "after": "Looked. *Two* things.", "via": "claude-code"}}, headers=AGENT)
        self.assertEqual(status, 200, act)
        seen = await self.until(self.session_event(sid, "message"))
        self.assertEqual({k: seen[-1]["event"]["data"][k] for k in ("id", "actor", "via", "text")},
                         {"id": act["id"], "actor": "jah", "via": "claude-code", "text": "Looked. *Two* things."})
        _, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(self.spoken(state["events"])[-2:], ["principal: Look at this.", "jah: Looked. *Two* things."])

    async def test_a_message_comes_before_its_reply(self) -> None:
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        sid = (await self.start(host="codex", context="demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))
        record = self.app[SESSIONS_KEY]._record

        async def slow(fields: dict):  # the whole reply arrives while the act is being written
            await asyncio.sleep(0.5)
            return await record(fields)

        with unittest.mock.patch.object(self.app[SESSIONS_KEY], "_record", slow):
            await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "And the tasks?"})
        seen = await self.until(self.session_event(sid, "turn_end"))
        kinds = [e["event"]["kind"] for e in seen if e["type"] == "session"]
        self.assertEqual((kinds[0], kinds.count("message"), kinds[-1]), ("message", 1, "turn_end"))
        self.assertTrue([e for e in seen if e["type"] == "session"][0]["event"]["data"]["running"])

    async def test_without_a_channel_claude_runs_again(self) -> None:
        self.use_claude("claude_turn.json")
        sid = (await self.start(host="claude-code", context="demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))
        status, _ = await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "And the tasks?"})
        self.assertEqual(status, 202)
        await self.until(self.session_event(sid, "turn_end"))
        runs = read_log(self.claude_log)
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[1]["stdin"], "And the tasks?")
        self.assertEqual([run["jah_session"] for run in runs], [sid, sid], "each run knows its Jah session")
        self.assertIn("--resume", runs[1]["argv"])


@V0_SKIP
class RestartTest(SessionApiCase):
    async def test_after_a_restart_the_session_is_known_and_resumes(self) -> None:
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        sid = (await self.start(host="codex", context="demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))
        await self.close_app()

        self.codex_log = self.tmp / "codex-2.log"
        self.use_codex(resume_recording(self.tmp, "thr_fake1", "Back again."))
        await self.open_app()
        status, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(status, 200, state)
        self.assertEqual((state["host"], state["thread"], state["status"]), ("codex", "thr_fake1", "idle"))
        status, _ = await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "Where were we?"})
        self.assertEqual(status, 202)
        seen = await self.until(self.session_event(sid, "turn_end"))
        self.assertIn("Back again.", [e["event"]["data"].get("text") for e in seen if e["type"] == "session"])
        log = read_log(self.codex_log)
        self.assertFalse([entry for entry in log if "mismatch" in entry], log)

    async def test_the_conversation_is_there_after_a_restart_each_part_once(self) -> None:
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        sid = (await self.start(host="codex", context="demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))
        await self.call("POST", f"/api/sessions/{sid}/messages", {"text": "And the tasks?"})
        await self.until(self.session_event(sid, "turn_end"))
        status, live = await self.call("GET", f"/api/sessions/{sid}")
        await self.close_app()
        # Written with the daemon off, through the engines, as `jah_act` does.
        late = record_act({"actor": "jah", "via": "claude-code", "op": "message", "at": sid, "after": "While you were out."})

        await self.open_app()
        status, state = await self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(status, 200, state)
        self.assertEqual(self.spoken(state["events"]), self.spoken(live["events"]) + ["jah: While you were out."])
        self.assertEqual([line for line in self.spoken(state["events"]) if line.startswith("principal")],
                         ["principal: And the tasks?"])
        self.assertIn("host: Two tasks.", self.spoken(state["events"]))
        self.assertEqual(state["events"][-1]["data"]["id"], late.id)
        self.assertEqual(self.instance(sid)["host_thread"], "thr_fake1")
        kept = [p for p in Path(os.environ["JAH_STATE"]).rglob("sessions/*.jsonl")]
        self.assertEqual([oct(p.stat().st_mode & 0o777) for p in kept], ["0o600"])
        self.assertFalse(list(self.principal_root.rglob("*session.demo*.jsonl")), "never in the principal's tree")

    async def test_a_turn_cut_by_a_kill_is_closed_as_interrupted(self) -> None:
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        sid = (await self.start(host="codex", context="demo", prompt="Summarize the notes."))["session_id"]
        await self.until(self.session_event(sid, "turn_end"))
        await self.close_app()
        path = conversation.transcript_path(sid)
        conversation.append(path, {"kind": "text", "thread": "thr_fake1", "data": {"text": "Half a rep"}})
        with path.open("a", encoding="utf-8") as fh:
            fh.write('{"t": "2026-12-22T18:00')  # the line being written when it was killed
        before = path.read_text(encoding="utf-8")
        kinds = [json.loads(line)["kind"] for line in before.split("\n")[:-1]]
        self.assertNotIn(("text", "text"), list(zip(kinds[:-1], kinds[1:-1])), "a finished reply is one line, not one for each piece")
        for _ in range(2):  # the second restart finds it closed already
            await self.open_app()
            _, state = await self.call("GET", f"/api/sessions/{sid}")
            await self.close_app()
        self.assertEqual([(e["kind"], e["data"]) for e in state["events"]][-2:],
                         [("text", {"text": "Half a rep"}), ("turn_end", {"status": "cut_short"})])
        self.assertEqual(path.read_text(encoding="utf-8").count("cut_short"), 1, "closed once")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
        await self.open_app()

    async def test_messages_of_a_session_made_elsewhere_show_under_its_old_id_too(self) -> None:
        sid = "session.demo.2026-12-22-001"
        _, before = await self.call("GET", f"/api/sessions/{sid}")
        recorded = [a.id for a in read_acts() if a.op == "message" and a.fields["at"] in (sid, "session.2026-12-22-001")]
        self.assertTrue(recorded, "the fixture's record holds a message to this session under its old id")
        self.assertEqual([e["data"]["id"] for e in before["events"]], recorded)

    async def test_a_session_no_host_ran_answers_without_host(self) -> None:
        status, state = await self.call("GET", "/api/sessions/session.demo.2026-12-22-001")
        self.assertEqual(status, 200, state)
        self.assertIsNone(state["host"])
        self.assertEqual(state["thread"], "thr_demo_0001")
        self.assertEqual(state["target"], "page.demo-notes#^d1a2")
        status, data = await self.call("POST", "/api/sessions/session.demo.2026-12-22-001/messages", {"text": "hi"})
        self.assertEqual(status, 409, data)

    async def test_a_session_of_a_subtype_of_session_is_one(self) -> None:
        folder = self.folder("session.demo.2026-12-20-001")
        folder.mkdir()
        doc = {"id": "session.demo.2026-12-20-001", "type": "thinking_session", "goal": "Think", "in": ["project.demo"]}
        (folder / "instance.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")
        self.assertEqual((await self.call("GET", f"/api/sessions/{doc['id']}"))[0], 404)  # not a type yet
        registry = self.principal_root / "setup" / "registry.yaml"
        types = yaml.safe_load(registry.read_text(encoding="utf-8"))
        types["types"]["thinking_session"] = {"id": "type.thinking_session", "path": "types/session", "extends": "session"}
        registry.write_text(yaml.safe_dump(types), encoding="utf-8")
        status, state = await self.call("GET", f"/api/sessions/{doc['id']}")
        self.assertEqual((status, state["host"]), (200, None), state)


@V0_SKIP
class ComposeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = use_root(self)

    def test_attachments_go_with_their_text(self) -> None:
        text = sessions_mod.compose_message("Look.", ["page.demo-notes#^d1a2", "page.issue-0-thoughts#^k3f9:0-5"])
        lines = text.splitlines()
        self.assertEqual(lines[:3], ["Look.", "", "Attached in Jah:"])
        self.assertIn("- page.demo-notes#^d1a2:", lines)
        from pages.lib import find_block, read_page

        page = read_page(self.root / "users/test/items/pages/issue-0-thoughts.md")
        block = find_block(page, "k3f9")
        self.assertIn("  > " + block.text[:5], lines)
        self.assertEqual(sessions_mod.compose_message("Plain.", []), "Plain.")

    def test_a_sensitive_target_goes_by_address_only(self) -> None:
        text = sessions_mod.compose_message("Check.", ["personal/documents/insurance.md"])
        self.assertIn("- personal/documents/insurance.md (sensitive: its text is not sent", text)
        body = (self.root / "users/test/personal/documents/insurance.md").read_text(encoding="utf-8")
        for line in body.splitlines():
            if len(line.strip()) > 12:
                self.assertNotIn(line.strip(), text)


@V0_SKIP
class WatchedSessionTest(SessionApiCase):
    """Sessions beside a running watcher: one act per step, and no second record of the daemon's own files."""

    app_options = {"live": True, "device": "desk", "debounce": 0.15, "observer": "polling", "poll_interval": 0.05}

    async def test_a_start_is_recorded_once_and_its_files_are_not(self) -> None:
        watcher = self.app["world"].watcher
        await asyncio.wait_for(watcher.ready.wait(), WAIT)
        before = {a.id for a in read_acts()}
        self.use_codex(loosen_first_turn("codex_turn.json", self.tmp))
        started = await self.start(host="codex", target="page.demo-notes#^d1a2", prompt="Summarize the notes.")
        session_id = started["session_id"]
        await self.until(self.session_event(session_id, "turn_end"))
        compiled = (self.folder(session_id) / "compiled_context.md").read_text(encoding="utf-8")
        self.assertTrue(compiled.startswith("# Compiled Context\n"), compiled[:200])
        self.assertIn("Summarize the notes.", compiled)
        self.assertEqual(self.instance(session_id)["host_thread"], started["thread"])

        loop = asyncio.get_running_loop()
        end = loop.time() + 1.5  # ten times the debounce
        while loop.time() < end:
            await asyncio.sleep(0.1)
        new = [a for a in read_acts() if a.id not in before]
        self.assertEqual([(a.op, a.actor, a.fields.get("session")) for a in new],
                         [("start", "principal", session_id)])
        self.assertEqual(new[0].via, "session@desk")

        # An outside change in the same folder is still seen.
        with (self.folder(session_id) / "input.md").open("a", encoding="utf-8") as handle:
            handle.write("\nAdded by hand.\n")
        while loop.time() < end + WAIT and not [a for a in read_acts() if a.id not in before and a.actor == "external"]:
            await asyncio.sleep(0.05)
        outside = [a for a in read_acts() if a.id not in before and a.op != "start"]
        self.assertEqual([(a.op, a.actor) for a in outside], [("edit", "external")])


class EventRoutingTest(unittest.IsolatedAsyncioTestCase):
    """What a session keeps from its runner's events, without a host."""

    async def test_turn_end_voids_pending_and_a_reused_id_is_new(self) -> None:
        from daemon.bus import Bus

        bus = Bus()
        manager = sessions_mod.SessionManager(bus, device="test")
        session = sessions_mod.Session("session.x", "codex", Path("/tmp/x"), thread="thr")
        request = {"kind": "approval_request", "thread": "thr", "data": {"request_id": "0", "description": "Run"}}
        manager._on_event(session, request)
        self.assertEqual(list(session.pending), ["0"])
        session.answered.add("0")
        session.pending.clear()
        manager._on_event(session, {"kind": "approval_request", "thread": "thr",
                                    "data": {"request_id": "1", "description": "Edit"}})
        manager._on_event(session, {"kind": "turn_end", "thread": "thr", "data": {"status": "completed"}})
        self.assertEqual((session.pending, session.void, session.status), ({}, {"1"}, "idle"))
        manager._on_event(session, request)  # after an app-server restart, ids start at 0 again
        self.assertEqual(list(session.pending), ["0"])
        self.assertNotIn("0", session.answered)
        self.assertEqual([e["kind"] for e in session.events],
                         ["approval_request", "approval_request", "turn_end", "approval_request"])
        bus.close()


class FirstMessageTest(unittest.TestCase):
    def test_goal_is_the_first_line(self) -> None:
        self.assertEqual(sessions_mod.goal_from("\n  Expand   the outline.\nThen more."), "Expand the outline.")
        long = sessions_mod.goal_from("x" * 500)
        self.assertEqual(len(long), sessions_mod.GOAL_MAX)
        self.assertTrue(long.endswith("…"))

    def test_going_on_from_an_earlier_session(self) -> None:
        folder = Path("/jah/items/sessions/demo.2")
        with unittest.mock.patch.object(sessions_mod, "_session_folder", lambda target: target == "session.demo.1"):
            text = sessions_mod.first_message("session.demo.2", folder, "Finish it.", target="session.demo.1")
            other = sessions_mod.first_message("session.demo.2", folder, "Finish it.", target="page.x")
        self.assertIn("goes on from an earlier session, session.demo.1", text)
        self.assertTrue(text.endswith("---\n\nFinish it."))
        self.assertNotIn("earlier session", other)

    def test_the_command_that_goes_on_in_a_terminal(self) -> None:
        with unittest.mock.patch("chat.find.find_program", lambda name: "/Apps/Claude Code/claude"), \
                unittest.mock.patch.object(sessions_mod, "_cwd", lambda: Path("/my jah")):
            self.assertEqual(sessions_mod.resume_command("abc-1"), "cd '/my jah' && '/Apps/Claude Code/claude' --resume abc-1")

    def test_host_command_setting(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"JAH_CHAT_COMMAND_CODEX": "python3 'my fake.py' rec.json"}):
            self.assertEqual(sessions_mod.host_command("codex"), ["python3", "my fake.py", "rec.json"])
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JAH_CHAT_COMMAND_CLAUDE", None)
            self.assertEqual(sessions_mod.host_command("claude-code"), ["claude"])   # found by chat/find.py at each start


if __name__ == "__main__":
    unittest.main()
