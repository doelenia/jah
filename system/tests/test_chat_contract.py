from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from unittest import mock
from typing import AsyncIterator

import chat
from chat import RUNNERS, get_runner
from chat.runner import EVENT_KINDS, Event, NotSupported, Runner


class FakeRunner:
    host = "fake"

    def __init__(self, **kwargs: object) -> None:
        self.kwargs = kwargs

    async def start(self, cwd: Path, prompt: str, resume: str | None = None) -> str:
        return "thread-1"

    async def send(self, thread: str, text: str) -> None: ...

    async def steer(self, thread: str, text: str) -> None:
        raise NotSupported("steer")

    async def stop(self, thread: str) -> None: ...

    async def answer(self, thread: str, request_id: str, allow: bool) -> None:
        raise NotSupported("answer")

    async def events(self) -> AsyncIterator[Event]:
        yield Event("turn_end", "thread-1", {})


class ContractTest(unittest.TestCase):
    def test_runner_table(self) -> None:
        self.assertEqual(RUNNERS, {"codex": "chat.codex:CodexAppServerRunner", "claude-code": "chat.claude:ClaudePrintRunner"})

    def test_event(self) -> None:
        self.assertEqual(EVENT_KINDS, {"text", "tool", "approval_request", "turn_end", "error"})
        e = Event(kind="text", thread="t1", data={"text": "hi"})
        self.assertEqual((e.kind, e.thread, e.data), ("text", "t1", {"text": "hi"}))
        with self.assertRaises(ValueError):
            Event(kind="chunk", thread="t1", data={})  # type: ignore[arg-type]

    def test_protocol(self) -> None:
        self.assertIsInstance(FakeRunner(), Runner)
        self.assertNotIsInstance(object(), Runner)
        self.assertTrue(issubclass(NotSupported, Exception))

    def test_unknown_host(self) -> None:
        with self.assertRaises(ValueError):
            get_runner("gemini")

    def test_lazy_import(self) -> None:
        module = types.ModuleType("chat.fake_for_test")
        module.FakeRunner = FakeRunner  # type: ignore[attr-defined]
        sys.modules["chat.fake_for_test"] = module
        try:
            with mock.patch.dict(chat.RUNNERS, {"fake": "chat.fake_for_test:FakeRunner"}):
                runner = get_runner("fake", binary="/bin/true")
            self.assertIsInstance(runner, FakeRunner)
            self.assertEqual(runner.kwargs, {"binary": "/bin/true"})
        finally:
            del sys.modules["chat.fake_for_test"]

    def test_runner_not_built_yet(self) -> None:
        with mock.patch.dict(chat.RUNNERS, {"later": "chat.not_written_yet:Runner"}):
            with self.assertRaises(NotImplementedError) as ctx:
                get_runner("later")
        self.assertIn("not built yet", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
