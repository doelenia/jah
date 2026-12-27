"""interfaces/running.py: the interface is looked for first, and started when it is off."""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from fixtures import RootTestCase

from activity.store import daemon_file, daemon_info, daemon_request
from daemon.testkit import own_port
from interfaces import running
from mcp_server.fake_daemon import FakeDaemon

CLI = running.SYSTEM_DIR / "engines" / "cli.py"
NEW_LAYOUT = os.environ.get("JAH_TEST_LAYOUT", "v1") == "v1"


class RunningCase(RootTestCase):
    """With the interface switched on again (run.py switches it off for every other test)."""

    def setUp(self) -> None:
        super().setUp()
        self.state = Path(os.environ["JAH_STATE"])
        self.opened = self.state / "opened"          # what "the browser" was given
        browser = self.state / "browser.sh"
        browser.write_text(f'#!/bin/sh\nprintf "%s\\n" "$1" >> "{self.opened}"\n')
        browser.chmod(0o755)
        serve = self.state / "serve.py"              # the real one, without building the web app
        serve.write_text("import os, sys\n"
                         f"os.execv(sys.executable, [sys.executable, {str(running.SERVE)!r}, '--no-build', *sys.argv[1:]])\n")
        env = {"JAH_INTERFACE": "", "BROWSER": f"{browser} %s", "JAH_WATCH_OBSERVER": "polling",
               "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s", "JAH_SESSION": "session.x", "CLAUDE_CONFIG_DIR": "/c"}
        env.update({name: "" for name in running.SANDBOXES})
        for patch in (mock.patch.dict(os.environ, env), mock.patch.object(running, "SERVE", serve),
                      mock.patch.object(running, "VENV_PYTHON", Path(sys.executable))):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.stop)
        own_port()

    def stop(self, sig: int = signal.SIGTERM) -> None:
        info = daemon_info()
        if info and info["pid"] != os.getpid():
            os.kill(info["pid"], sig)
            self.until(lambda: self.free(), "the interface to end")
            try:
                os.waitpid(info["pid"], os.WNOHANG)
            except ChildProcessError:
                pass

    def free(self) -> bool:
        place = running.hold_place()
        if place:
            place.close()
        return place is not None

    def until(self, condition, what: str, timeout: float = 20.0):
        end = time.monotonic() + timeout
        while not (value := condition()):
            if time.monotonic() > end:
                self.fail(f"timed out waiting for {what}")
            time.sleep(0.05)
        return value


@unittest.skipUnless(NEW_LAYOUT, "the interface runs only on the new layout")
class StartTest(RunningCase):
    def test_off_is_started_and_on_is_left_alone(self) -> None:
        first = running.ensure()
        self.assertTrue(first.on and first.started, first)
        self.assertEqual(first.line(), f"Jah's interface is on: {first.url} (just started)")
        pid = daemon_info()["pid"]
        self.assertEqual(os.getsid(pid), pid, "it does not end with the chat that started it")
        second = running.ensure()
        self.assertEqual((second.on, second.started, second.url), (True, False, first.url))
        self.assertEqual(daemon_info()["pid"], pid)

    def test_a_killed_one_comes_back_at_the_same_address(self) -> None:
        url = running.ensure().url
        self.stop(signal.SIGKILL)
        self.assertTrue(daemon_file().is_file(), "a kill leaves daemon.json behind")
        again = running.ensure()
        self.assertEqual((again.started, again.url), (True, url))

    def test_a_reused_pid_does_not_keep_it_off(self) -> None:
        daemon_file().parent.mkdir(parents=True, exist_ok=True)
        daemon_file().write_text(json.dumps({"port": 9, "pid": os.getpid(), "agent_token": "old", "started": "x"}))
        self.assertTrue(running.ensure().started)

    def test_two_chats_at_once_start_one(self) -> None:
        found: list[running.Running] = []
        threads = [threading.Thread(target=lambda: found.append(running.ensure())) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([f.on for f in found], [True] * 4, found)
        self.assertEqual(len({f.url for f in found}), 1)
        self.assertEqual(sum(f.started for f in found), 1)

    def test_the_browser_opens_by_itself_only_until_it_is_signed_in(self) -> None:
        running.ensure()
        link = self.until(lambda: self.opened.is_file() and self.opened.read_text().strip(), "the browser")
        self.assertIn("/open?key=", link)
        self.assertNotIn("key=", (daemon_file().parent / "serve.log").read_text())
        jar = urllib.request.HTTPCookieProcessor()
        browser = urllib.request.build_opener(urllib.request.ProxyHandler({}), jar)
        self.sign_in(browser, link)

        self.stop()
        again = running.ensure()
        self.assertTrue(again.started)
        with browser.open(f"{again.url}api/current", timeout=10) as resp:  # the same cookie, after a restart
            self.assertEqual(resp.status, 200)
        self.assertEqual(len(self.opened.read_text().splitlines()), 1)
        running.open_in_browser()
        self.until(lambda: len(self.opened.read_text().splitlines()) == 2, "the browser, when asked")

    def sign_in(self, browser, link: str) -> None:
        try:
            browser.open(link, timeout=10).close()
        except urllib.error.HTTPError as exc:  # signed in; the web app itself may not be built here
            self.assertEqual(exc.code, 503)

    def test_one_from_before_an_update_is_restarted_unless_a_turn_runs(self) -> None:
        running.ensure()
        pid = daemon_info()["pid"]
        with mock.patch.object(running, "_version", return_value="99.0.0"):
            with mock.patch("activity.store.daemon_request", return_value={"version": "1", "busy": True}):
                self.assertFalse(running.ensure().started)
            self.assertEqual(daemon_info()["pid"], pid)
            self.assertTrue(running.ensure().started)
        self.assertNotEqual(daemon_info()["pid"], pid)
        self.assertEqual(daemon_request("GET", "/api/interface")["busy"], False)

    def test_new_session_checks_it_first(self) -> None:
        running.ensure()
        done = subprocess.run([sys.executable, str(CLI), "new-session", "demo", "A goal"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stderr.startswith("Jah's interface is on: http://127.0.0.1:"), done.stderr)
        self.assertNotIn("interface", done.stdout)


class OffTest(RunningCase):
    def why(self, **env: str) -> str:
        with mock.patch.dict(os.environ, env):
            found = running.ensure()
        self.assertFalse(found.on)
        self.assertIsNone(daemon_info())
        return found.line()

    def test_why_it_is_off(self) -> None:
        self.assertIn("JAH_INTERFACE is off", self.why(JAH_INTERFACE="off"))
        self.assertIn("sandboxed shell", self.why(CODEX_SANDBOX="seatbelt"))
        if not NEW_LAYOUT:
            self.assertIn("old layout", self.why())
            return
        with mock.patch.object(running, "VENV_PYTHON", self.state / "none"):
            self.assertIn("environment is not made yet", self.why())
        broken = self.state / "broken.py"
        with mock.patch.object(running, "SERVE", broken):
            broken.write_text("import sys\nprint('it fell over', file=sys.stderr)\nsys.exit(3)\n")
            self.assertEqual(self.why(), "Jah's interface is off: it fell over")

    def test_no_jah_never_raises(self) -> None:
        config = self.root / "jah.yaml"
        self.addCleanup(config.write_text, config.read_text())
        config.write_text("{}\n")
        self.assertIn("no Jah is set up here", running.ensure().line())

    def test_look_never_starts(self) -> None:
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["check-interface", "--look"]), redirect_stdout(out):
            self.assertEqual(running.main(), 1)
        self.assertEqual(out.getvalue(), "Jah's interface is off: it is not running\n")

    def test_a_running_one_is_found_whatever_would_keep_it_from_starting(self) -> None:
        daemon = FakeDaemon()
        self.addCleanup(daemon.close)
        daemon.write_daemon_json()
        with mock.patch.dict(os.environ, {"CODEX_SANDBOX": "seatbelt"}):
            self.assertEqual(running.ensure().url, f"http://127.0.0.1:{daemon.port}/")

    def test_the_chat_that_starts_it_leaves_no_trace_in_it(self) -> None:
        env = running._own_env()
        self.assertEqual({"CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "JAH_SESSION"} & set(env), set())
        self.assertEqual(env["CLAUDE_CONFIG_DIR"], "/c")
        self.assertEqual(env["JAH_ROOT"], os.environ["JAH_ROOT"])


if __name__ == "__main__":
    unittest.main()
