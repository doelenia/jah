from __future__ import annotations

import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path

from chat import get_runner
from chat.codex import CodexAppServerRunner, CodexError, _decision, _Pending
from chat.fakes import codex_command, codex_runner, collect, missing_keys, read_log
from chat.runner import Runner


def got(log: Path) -> list[dict]:
    entries = read_log(log)
    mismatches = [e["mismatch"] for e in entries if "mismatch" in e]
    if mismatches:
        raise AssertionError(f"the fake app-server got what its recording did not expect: {mismatches}")
    return [e["got"] for e in entries]


class CodexRunnerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="jah-codex-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.log = self.tmp / "log.jsonl"

    def runner(self, name: str, **kwargs) -> CodexAppServerRunner:
        runner = codex_runner(name, self.log, **kwargs)
        self.addAsyncCleanup(runner.close)
        return runner

    def assertContract(self, events) -> None:
        for event in events:
            self.assertEqual(missing_keys(event), [], (event.kind, event.data))

    def test_keeps_the_contract(self) -> None:
        self.assertIsInstance(CodexAppServerRunner(), Runner)
        runner = get_runner("codex", command=codex_command("codex_turn.json", Path("unused.jsonl")))
        self.assertIsInstance(runner, CodexAppServerRunner)
        self.assertEqual(runner.host, "codex")

    async def test_start_text_tool_turn_end_then_send(self) -> None:
        runner = self.runner("codex_turn.json")
        thread = await runner.start(self.tmp, "Summarize the notes.")
        self.assertEqual(thread, "thr_fake1")

        events = await collect(runner)
        self.assertContract(events)
        self.assertEqual({e.thread for e in events}, {thread})
        self.assertEqual([e.data["text"] for e in events if e.kind == "text"], ["Reading ", "the notes.", " Done."])
        tools = [e.data for e in events if e.kind == "tool"]
        self.assertEqual([(t["name"], t.get("detail")) for t in tools], [("commandExecution", "cat notes.md")])
        self.assertEqual(events[-1].data["status"], "completed")
        self.assertEqual(events[-1].data["turn_id"], "turn_1")

        await runner.send(thread, "And the tasks?")
        events = await collect(runner)
        self.assertEqual([e.data["text"] for e in events if e.kind == "text"], ["Two tasks."])
        self.assertEqual((events[-1].kind, events[-1].data["status"]), ("turn_end", "completed"))

        sent = got(self.log)
        self.assertEqual([m.get("method") for m in sent], ["initialize", "initialized", "thread/start", "turn/start", "turn/start"])
        self.assertEqual(sent[2]["params"]["cwd"], str(self.tmp))
        self.assertNotIn("id", sent[1])  # `initialized` is a notification
        self.assertTrue(all("jsonrpc" not in m for m in sent))  # omitted on the wire

    async def test_approval_request_waits_for_the_answer(self) -> None:
        runner = self.runner("codex_approval.json")
        thread = await runner.start(self.tmp, "Run the tests and fix the typo.")

        events = await collect(runner, "approval_request")
        request = events[-1].data
        self.assertContract(events)
        self.assertEqual(request["request_id"], "0")
        self.assertEqual(request["kind"], "command")
        self.assertIn("pytest -q", request["description"])
        self.assertIn("Run the test suite", request["description"])

        await asyncio.sleep(0.3)  # the runner never answers on its own
        self.assertFalse(any("result" in m for m in got(self.log)))
        self.assertEqual(runner.pending_approvals(thread), ["0"])

        with self.assertRaises(KeyError):
            await runner.answer(thread, "99", True)
        with self.assertRaises(KeyError):
            await runner.answer("thr_other", "0", True)
        await runner.answer(thread, "0", True)
        with self.assertRaises(KeyError):
            await runner.answer(thread, "0", True)  # already answered

        events = await collect(runner, "approval_request")
        request = events[-1].data
        self.assertEqual((request["request_id"], request["kind"]), ("1", "fileChange"))
        self.assertEqual(request["description"], "Change notes.md: Fix a typo")
        self.assertEqual(request["paths"], ["notes.md"])
        await runner.answer(thread, "1", False)

        events = await collect(runner)
        self.assertEqual(events[-1].data["status"], "completed")
        self.assertIn("unchanged", "".join(e.data["text"] for e in events if e.kind == "text"))
        self.assertEqual(runner.pending_approvals(), [])

        answers = [m for m in got(self.log) if "result" in m]
        self.assertEqual(answers, [{"id": 0, "result": {"decision": "accept"}}, {"id": 1, "result": {"decision": "decline"}}])

    async def test_stop_interrupts_the_turn(self) -> None:
        runner = self.runner("codex_stop.json")
        thread = await runner.start(self.tmp, "Write a long essay.")
        await collect(runner, "text")
        await runner.stop(thread)
        events = await collect(runner)
        self.assertEqual(events[-1].data["status"], "interrupted")
        interrupt = [m for m in got(self.log) if m.get("method") == "turn/interrupt"]
        self.assertEqual(interrupt[0]["params"], {"threadId": thread, "turnId": "turn_1"})
        await runner.stop(thread)  # no turn running: nothing to do

    async def test_steer_adds_to_the_running_turn(self) -> None:
        runner = self.runner("codex_steer.json")
        thread = await runner.start(self.tmp, "Run the tests.")
        await collect(runner, "text")
        await runner.steer(thread, "Only the fast ones.")
        events = await collect(runner)
        self.assertEqual([e.data["text"] for e in events if e.kind == "text"], [", the fast ones only."])
        with self.assertRaises(CodexError):
            await runner.steer(thread, "too late")  # no turn is running

    async def test_resume_and_a_failed_turn(self) -> None:
        runner = self.runner("codex_resume_error.json")
        thread = await runner.start(self.tmp, "Continue the review.", resume="thr_old")
        self.assertEqual(thread, "thr_old")
        events = await collect(runner)
        self.assertContract(events)
        errors = [e.data["message"] for e in events if e.kind == "error"]
        self.assertEqual(errors, ["You've hit your usage limit."])  # the retried one is not shown, the final one once
        self.assertEqual(events[-1].data["status"], "failed")
        resume = got(self.log)[2]
        self.assertEqual(resume["method"], "thread/resume")
        self.assertEqual(resume["params"]["cwd"], str(self.tmp))

    async def test_a_request_jah_cannot_answer_is_left_to_the_principal(self) -> None:
        runner = self.runner("codex_unanswerable.json")
        thread = await runner.start(self.tmp, "Post the summary to the team.")
        events = await collect(runner, "error")
        self.assertTrue(events[-1].data["unanswered"])
        self.assertEqual(events[-1].data["method"], "item/tool/requestUserInput")
        self.assertEqual(runner.pending_approvals(), [])
        await runner.stop(thread)
        events = await collect(runner)
        self.assertEqual(events[-1].data["status"], "interrupted")
        self.assertFalse(any(m.get("id") == 5 for m in got(self.log)))  # never answered

    async def test_app_server_dying_ends_the_turn(self) -> None:
        runner = self.runner("codex_crash.json")
        thread = await runner.start(self.tmp, "Summarize the notes.")
        events = await collect(runner)
        self.assertContract(events)
        errors = [e for e in events if e.kind == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("exited (code 1)", errors[0].data["message"])
        self.assertEqual((events[-1].thread, events[-1].data["status"]), (thread, "failed"))

        # The next message starts a new app-server, which resumes the thread first.
        after = self.tmp / "after.jsonl"
        runner.command = codex_command("codex_after_crash.json", after)
        await runner.send(thread, "Try again.")
        events = await collect(runner)
        self.assertEqual([e.data["text"] for e in events if e.kind == "text"], ["Back."])
        self.assertEqual(events[-1].data["status"], "completed")
        resume = got(after)[2]
        self.assertEqual((resume["method"], resume["params"]["cwd"]), ("thread/resume", str(self.tmp)))

    async def test_missing_binary(self) -> None:
        runner = CodexAppServerRunner(command=[str(self.tmp / "no-codex"), "app-server"])
        self.addAsyncCleanup(runner.close)
        with self.assertRaises(CodexError):
            await runner.start(self.tmp, "hello")

    def test_permission_grants(self) -> None:
        requested = {"network": {"enabled": True}, "fileSystem": None}
        pending = _Pending(7, "item/permissions/requestApproval", "permissions", "t", "u", {"permissions": requested})
        self.assertEqual(_decision(pending, True), {"permissions": {"network": {"enabled": True}}, "scope": "turn"})
        self.assertEqual(_decision(pending, False), {"permissions": {}, "scope": "turn"})


if __name__ == "__main__":
    unittest.main()
