"""Whether a host is signed in, and its own sign-in, on small stand-ins for `claude` and `codex`."""

from __future__ import annotations

import asyncio
import shlex
import stat
import tempfile
import unittest
from pathlib import Path

from chat.account import Accounts, says_signed_out


class AccountCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def program(self, name: str, script: str) -> str:
        path = self.folder / name
        path.write_text(f"#!/bin/sh\ncd {shlex.quote(str(self.folder))}\n{script}\n", encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    def accounts(self, **commands: list[str]) -> Accounts:
        made = Accounts(lambda host: commands.get(host.replace("-", "_"), []))
        self.addAsyncCleanup(made.close)
        return made

    async def test_claude_says_whether_it_is_signed_in(self) -> None:
        program = self.program("claude", '[ "$*" = "auth status" ] && cat said')
        accounts = self.accounts(claude_code=[program])
        for said, expected in (('{"loggedIn": true}', True), ('{"loggedIn": false}', False), ("what?", None)):
            (self.folder / "said").write_text(said, encoding="utf-8")
            with self.subTest(said=said):
                self.assertEqual((await accounts.of("claude-code")).signed_in, expected)

    async def test_codex_is_asked_without_its_app_server(self) -> None:
        program = self.program("codex", 'echo "$*" > asked; echo "Not logged in"; exit 1')
        accounts = self.accounts(codex=[program, "app-server"])
        self.assertIs((await accounts.of("codex")).signed_in, False)
        self.assertEqual((self.folder / "asked").read_text(encoding="utf-8").strip(), "login status")

    async def test_a_host_that_is_not_here(self) -> None:
        accounts = self.accounts(claude_code=[str(self.folder / "nothing")])
        self.assertEqual([a.installed for a in await accounts.all()], [False, False])
        with self.assertRaises(LookupError):
            await accounts.sign_in("claude-code")

    async def test_sign_in_runs_the_hosts_own_command_until_it_ends(self) -> None:
        program = self.program("claude", (
            'case "$*" in\n'
            '"auth login") echo x >> opened; while [ ! -f done ]; do sleep 0.02; done; echo \'{"loggedIn": true}\' > said;;\n'
            '"auth status") cat said;;\nesac'))
        (self.folder / "said").write_text('{"loggedIn": false}', encoding="utf-8")
        accounts = self.accounts(claude_code=[program])
        await accounts.sign_in("claude-code")
        await accounts.sign_in("claude-code")  # the first page was closed: a second one, and one waits
        waiting = await accounts.of("claude-code")
        self.assertEqual((waiting.signed_in, waiting.signing_in), (False, True))
        (self.folder / "done").touch()
        for _ in range(200):
            now = await accounts.of("claude-code")
            if not now.signing_in:
                break
            await asyncio.sleep(0.02)
        self.assertEqual((now.signed_in, now.signing_in), (True, False))


class SignedOutTest(unittest.TestCase):
    def test_what_claude_says(self) -> None:
        self.assertTrue(says_signed_out("Not logged in · Please run /login"))
        self.assertTrue(says_signed_out("OAuth token has expired. Please run /login"))
        self.assertFalse(says_signed_out("The file login.py has expired tokens in it"))


if __name__ == "__main__":
    unittest.main()
