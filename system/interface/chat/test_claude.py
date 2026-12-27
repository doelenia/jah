from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from chat import get_runner
from chat.claude import ClaudeError, ClaudePrintRunner
from chat.fakes import claude_command, claude_runner, collect, missing_keys, read_answers, read_log
from chat.runner import NotSupported, Runner

BASE_ARGS = ["-p", "--input-format", "--output-format", "stream-json", "--verbose"]


def texts(events) -> list[str]:
    return [e.data["text"] for e in events if e.kind == "text"]


class ClaudeRunnerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="jah-claude-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.log = self.tmp / "log.jsonl"

    def runner(self, name: str, **kwargs) -> ClaudePrintRunner:
        runner = claude_runner(name, self.log, **kwargs)
        self.addAsyncCleanup(runner.close)
        return runner

    def assertContract(self, events) -> None:
        for event in events:
            self.assertEqual(missing_keys(event), [], (event.kind, event.data))

    def assertArgs(self, argv: list[str], *expected: str) -> None:
        for arg in [*BASE_ARGS, *expected]:
            self.assertIn(arg, argv)

    def test_keeps_the_contract(self) -> None:
        self.assertIsInstance(ClaudePrintRunner(), Runner)
        runner = get_runner("claude-code", command=claude_command("claude_turn.json", Path("unused.jsonl")))
        self.assertIsInstance(runner, ClaudePrintRunner)
        self.assertEqual(runner.host, "claude-code")

    async def test_start_text_tool_turn_end_then_send(self) -> None:
        runner = self.runner("claude_turn.json")
        thread = await runner.start(self.tmp, "Summarize the notes.")
        self.assertEqual(str(uuid.UUID(thread)), thread)

        events = await collect(runner)
        self.assertContract(events)
        self.assertEqual({e.thread for e in events}, {thread})
        self.assertEqual(texts(events), ["Reading ", "the notes.", " Done."])  # deltas, not the whole messages again
        self.assertEqual([e.data["name"] for e in events if e.kind == "tool"], ["Read"])
        self.assertTrue([e.data.get("detail") for e in events if e.kind == "tool"][0], "says which file it read")
        self.assertEqual(events[-1].data, {"status": "completed", "session_id": thread})

        await runner.send(thread, "And the tasks?")
        events = await collect(runner)
        self.assertEqual(texts(events), ["Two ", "tasks."])
        self.assertEqual(events[-1].data["status"], "completed")

        first, second = read_log(self.log)
        self.assertArgs(first["argv"], "--session-id", thread, "--include-partial-messages")
        self.assertNotIn("--resume", first["argv"])
        self.assertEqual((first["stdin"], Path(first["cwd"]).resolve()), ("Summarize the notes.", self.tmp))
        self.assertArgs(second["argv"], "--resume", thread)
        self.assertNotIn("--session-id", second["argv"])
        self.assertEqual(second["stdin"], "And the tasks?")

    async def test_one_writer_per_session(self) -> None:
        runner = self.runner("claude_turn.json")
        thread = await runner.start(self.tmp, "Summarize the notes.")
        second = asyncio.create_task(runner.send(thread, "And the tasks?"))
        await asyncio.sleep(0.15)
        self.assertFalse(second.done())  # waits for the first run to end
        self.assertEqual(len(read_log(self.log)), 1)
        self.assertEqual(texts(await collect(runner)), ["Reading ", "the notes.", " Done."])
        await second
        self.assertEqual(texts(await collect(runner)), ["Two ", "tasks."])
        self.assertEqual(len(read_log(self.log)), 2)

    async def test_resume_a_session_from_an_earlier_run(self) -> None:
        runner = self.runner("claude_whole.json")
        old = "4f1c2b9e-0d3a-4c5e-9f00-1a2b3c4d5e6f"
        thread = await runner.start(self.tmp, "Where were we?", resume=old)
        self.assertEqual(thread, old)
        await collect(runner)
        self.assertArgs(read_log(self.log)[0]["argv"], "--resume", old)

    async def test_whole_messages_without_partial_streaming(self) -> None:
        runner = self.runner("claude_whole.json", partial_messages=False)
        await runner.start(self.tmp, "Summarize the notes.")
        events = await collect(runner)
        self.assertEqual(texts(events), ["Reading the notes.", " Done."])
        self.assertEqual([e.data["name"] for e in events if e.kind == "tool"], ["Read"])
        self.assertNotIn("--include-partial-messages", read_log(self.log)[0]["argv"])

    async def test_a_refused_tool_becomes_an_error_event(self) -> None:
        runner = self.runner("claude_refusal.json")
        await runner.start(self.tmp, "Run the tests and fix the typo.")
        events = await collect(runner)
        self.assertContract(events)
        self.assertFalse(any(e.kind == "approval_request" for e in events))
        refusals = [e.data for e in events if e.kind == "error"]
        self.assertEqual([(r["tool"], r["tool_use_id"], r["refused"]) for r in refusals],
                         [("Bash", "toolu_01", True), ("Write", "toolu_02", True)])  # each once, Write from the result
        self.assertIn("haven't granted it", refusals[0]["message"])
        self.assertEqual(events[-1].data["status"], "completed")

    async def test_every_run_asks_whatever_the_settings_allow(self) -> None:
        runner = self.runner("claude_turn.json", extra_args=["--permission-mode", "bypassPermissions"])
        thread = await runner.start(self.tmp, "Summarize the notes.")
        await collect(runner)
        await runner.send(thread, "And the tasks?")
        await collect(runner)
        for run in read_log(self.log):
            argv = run["argv"]
            self.assertEqual(argv[-6:-1], ["--permission-mode", "default", "--permission-prompt-tool", "stdio", "--settings"])  # the last word
            self.assertEqual(json.loads(argv[-1])["permissions"]["ask"], ["*"])

    async def test_a_tool_call_waits_for_the_answer(self) -> None:
        runner = self.runner("claude_approval.json")
        thread = await runner.start(self.tmp, "Run the tests and fix the notes.")
        events = await collect(runner, "approval_request")
        self.assertContract(events)
        self.assertEqual([e.data["name"] for e in events if e.kind == "tool"], ["Read", "Bash"])  # the read went ahead
        self.assertEqual(events[-1].data, {"request_id": "req-run", "tool": "Bash", "kind": "command", "description": "Run `npm test`",
                                           "command": "npm test", "cwd": str(self.tmp), "reason": "Run the tests"})
        with self.assertRaises(KeyError):
            await runner.answer(thread, "req-other", True)
        with self.assertRaises(KeyError):
            await runner.answer("another-thread", "req-run", True)
        await runner.answer(thread, "req-run", True)

        events = await collect(runner, "approval_request")
        self.assertEqual((events[-1].data["description"], events[-1].data["detail"]), ("Write notes.md", "the demo\n"))
        await runner.answer(thread, "req-write", False)
        with self.assertRaises(KeyError):
            await runner.answer(thread, "req-write", True)  # one answer each

        events = await collect(runner)
        self.assertEqual([e.kind for e in events], ["text", "turn_end"])  # what the principal denied is not reported as refused too
        read, ran, wrote = read_answers(self.log)
        self.assertEqual((read["request_id"], read["response"]), ("req-read", {"behavior": "allow", "updatedInput": {"file_path": "notes.md"}}))
        self.assertEqual(ran["response"], {"behavior": "allow", "updatedInput": {"command": "npm test", "description": "Run the tests"}})
        self.assertEqual((wrote["response"]["behavior"], "principal denied" in wrote["response"]["message"]), ("deny", True))

        await runner.send(thread, "Again.")  # the process ended with its turn, so this one starts; Claude withdraws its request
        await collect(runner, "text")
        with self.assertRaises(KeyError):
            await runner.answer(thread, "req-gone", True)
        await collect(runner)

        await runner.send(thread, "And again.")
        await collect(runner, "approval_request")
        await runner.stop(thread)
        self.assertEqual((await collect(runner))[-1].data["status"], "interrupted")
        with self.assertRaises(KeyError):
            await runner.answer(thread, "req-open", True)

    async def test_it_writes_in_its_own_folder_without_asking(self) -> None:
        runner = self.runner("claude_approval.json")
        thread = await runner.start(self.tmp, "Run the tests and fix the notes.", folder=self.tmp)
        await collect(runner, "approval_request")
        await runner.answer(thread, "req-run", False)
        self.assertEqual([e.kind for e in await collect(runner)], ["tool", "text", "turn_end"])
        self.assertEqual([a["response"]["behavior"] for a in read_answers(self.log)], ["allow", "deny", "allow"])

    async def test_steer_is_not_supported(self) -> None:
        runner = self.runner("claude_turn.json")
        with self.assertRaises(NotSupported):
            await runner.steer("any", "more")

    async def test_stop_ends_the_turn_then_kills_a_stubborn_run(self) -> None:
        runner = self.runner("claude_stop.json", stop_grace=0.3)
        thread = await runner.start(self.tmp, "Write a long essay.")
        await collect(runner, "text")
        await runner.stop(thread)  # SIGINT is enough for run 0
        events = await collect(runner)
        self.assertEqual([e.kind for e in events], ["turn_end"])
        self.assertEqual(events[-1].data["status"], "interrupted")
        self.assertFalse(runner.running(thread))

        await runner.send(thread, "Go on.")  # run 1 ignores SIGINT and SIGTERM
        await collect(runner, "text")
        loop = asyncio.get_running_loop()
        began = loop.time()
        await runner.stop(thread)
        self.assertGreaterEqual(loop.time() - began, 0.5)  # waited out SIGINT and SIGTERM, then killed
        events = await collect(runner)
        self.assertEqual(events[-1].data["status"], "interrupted")
        self.assertFalse(runner.running(thread))
        await runner.stop(thread)  # nothing running: nothing to do

    async def test_failures_end_the_turn_with_an_error(self) -> None:
        runner = self.runner("claude_fail.json")
        thread = await runner.start(self.tmp, "hello")
        events = await collect(runner)
        self.assertContract(events)
        self.assertEqual([e.kind for e in events], ["error", "turn_end"])
        self.assertIn("code 1", events[0].data["message"])
        self.assertIn("Invalid API key", events[0].data["message"])
        self.assertEqual(events[-1].data["status"], "failed")

        await runner.send(thread, "hello again")
        events = await collect(runner)
        self.assertEqual([e.kind for e in events], ["error", "turn_end"])  # the result's error, once
        self.assertEqual(events[0].data["message"], "Not logged in · Please run /login")
        self.assertEqual(events[-1].data["status"], "failed")

    async def test_cannot_start(self) -> None:
        runner = ClaudePrintRunner(command=[str(self.tmp / "no-claude")])
        self.addAsyncCleanup(runner.close)
        with self.assertRaises(ClaudeError):
            await runner.start(self.tmp, "hello")
        good = self.runner("claude_turn.json")
        with self.assertRaises(ClaudeError):
            await good.start(self.tmp / "missing-folder", "hello")
        with self.assertRaises(ClaudeError):
            await good.send("never-started", "hello")


if __name__ == "__main__":
    unittest.main()
