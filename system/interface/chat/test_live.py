"""Live tests against the real hosts. Skipped unless JAH_LIVE_CHAT=1.

    JAH_LIVE_CHAT=1 system/interface/.venv/bin/python system/tests/run.py -v chat.test_live

They need `codex` and `claude` on PATH, signed in (Codex with ChatGPT, Claude Code with
claude.ai). Each runs in an empty temporary folder with prompts that need no tool, so no
approval is asked; they use the principal's own model, and Codex its own permission settings.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from chat.fakes import collect, missing_keys

LIVE = os.environ.get("JAH_LIVE_CHAT") == "1"
TIMEOUT = float(os.environ.get("JAH_LIVE_CHAT_TIMEOUT", "240"))
SKIP = "live chat tests run only with JAH_LIVE_CHAT=1"


class _Live:
    binary = ""

    def make_runner(self):
        raise NotImplementedError

    async def asyncSetUp(self) -> None:
        if shutil.which(self.binary) is None:
            self.skipTest(f"{self.binary} is not installed")
        self.tmp = Path(tempfile.mkdtemp(prefix="jah-live-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.runner = self.make_runner()
        self.addAsyncCleanup(self.runner.close)

    async def test_start_then_send(self) -> None:
        thread = await self.runner.start(self.tmp, "Reply with the single word pong. Do not use any tool.")
        events = await collect(self.runner, timeout=TIMEOUT)
        for event in events:
            self.assertEqual(missing_keys(event), [], (event.kind, event.data))
        self.assertEqual(events[-1].data.get("status"), "completed", [(e.kind, e.data) for e in events])
        self.assertIn("pong", "".join(e.data["text"] for e in events if e.kind == "text").lower())

        await self.runner.send(thread, "Now reply with the single word ping. Do not use any tool.")
        events = await collect(self.runner, timeout=TIMEOUT)
        self.assertEqual(events[-1].data.get("status"), "completed", [(e.kind, e.data) for e in events])
        self.assertIn("ping", "".join(e.data["text"] for e in events if e.kind == "text").lower())

    async def test_stop(self) -> None:
        thread = await self.runner.start(self.tmp, "Count from 1 to 400, one number per line. Do not use any tool.")
        await collect(self.runner, "text", timeout=TIMEOUT)
        await self.runner.stop(thread)
        events = await collect(self.runner, timeout=TIMEOUT)
        self.assertEqual(events[-1].data.get("status"), "interrupted", [(e.kind, e.data) for e in events])


@unittest.skipUnless(LIVE, SKIP)
class LiveCodexTest(_Live, unittest.IsolatedAsyncioTestCase):
    binary = "codex"

    def make_runner(self):
        from chat.codex import CodexAppServerRunner

        return CodexAppServerRunner()


@unittest.skipUnless(LIVE, SKIP)
class LiveClaudeTest(_Live, unittest.IsolatedAsyncioTestCase):
    binary = "claude"

    def make_runner(self):
        from chat.claude import ClaudePrintRunner

        return ClaudePrintRunner()


if __name__ == "__main__":
    unittest.main()
