"""serve.py: what it refuses, where daemon.json goes, and a kill and restart of the real process.

The process tests run serve.py on a make_root copy (root-v1), with JAH_STATE
set by make_root and the polling observer. Skipped under JAH_TEST_LAYOUT=v0,
where the daemon refuses to start.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import yaml

from daemon import serve
from daemon.testkit import V1_ONLY, own_port
from fixtures import PRINCIPAL, selected_layout, use_root

SERVE = Path(serve.__file__).resolve()


class RealCheckoutTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = Path(tempfile.mkdtemp(prefix="jah-real-")).resolve()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.fake, ignore_errors=True))
        (self.fake / "jah.yaml").write_text("active_principal: someone\n")
        (self.fake / "users" / "someone").mkdir(parents=True)
        saved = os.environ.pop("JAH_ROOT", None)
        self.addCleanup(lambda: os.environ.__setitem__("JAH_ROOT", saved) if saved is not None else None)
        patcher = mock.patch("env.repo_root", return_value=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_refuses_without_the_flag(self) -> None:
        self.assertEqual(serve.real_checkout(), "someone")
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch("daemon.serve.run") as run:
            code = serve.main(["--no-build", "--no-browser"])
        self.assertEqual(code, 2)
        run.assert_not_called()
        self.assertIn("real principal checkout", err.getvalue())
        self.assertIn("--allow-real-jah", err.getvalue())
        self.assertEqual(sorted(p.name for p in self.fake.iterdir()), ["jah.yaml", "users"])

    def test_the_flag_passes_that_check(self) -> None:
        with self.assertRaises(serve.Refused) as caught:
            serve.check(serve.parse(["--allow-real-jah"]))
        self.assertNotIn("real principal checkout", str(caught.exception))  # it stops later: this fake is not v1

    def test_jah_root_is_not_a_real_checkout(self) -> None:
        os.environ["JAH_ROOT"] = str(self.fake)
        self.addCleanup(os.environ.pop, "JAH_ROOT", None)
        self.assertIsNone(serve.real_checkout())


class ProcessCase(unittest.TestCase):
    def setUp(self) -> None:
        if selected_layout() != "v1":
            self.skipTest(V1_ONLY)
        self.root = use_root(self)
        self.principal_root = self.root / "users" / PRINCIPAL
        import env
        from activity.store import daemon_file

        self.state = Path(os.environ["JAH_STATE"])
        self.daemon_json = daemon_file()
        self.assertEqual(self.daemon_json.parent, env.machine_dir())
        self.port = own_port()
        self.procs: list[subprocess.Popen] = []
        self.addCleanup(self._kill_all)

    def _kill_all(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                proc.kill()
                proc.wait(10)

    def start(self) -> tuple[subprocess.Popen, list[str]]:
        env = {**os.environ, "JAH_WATCH_OBSERVER": "polling", "PYTHONUNBUFFERED": "1"}
        proc = subprocess.Popen([sys.executable, str(SERVE), "--no-browser", "--no-build", "--debounce", "0.2",
                                 "--poll-interval", "0.1"], env=env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        lines: list[str] = []

        def read() -> None:
            for line in proc.stderr:
                lines.append(line)

        threading.Thread(target=read, daemon=True).start()
        end = time.time() + 30
        while time.time() < end:
            if proc.poll() is not None:
                self.fail(f"serve.py exited {proc.returncode}: {''.join(lines)}")
            if any("/open?key=" in line for line in lines) and self.daemon_json.is_file():
                info = json.loads(self.daemon_json.read_text())
                if info.get("pid") == proc.pid:
                    return proc, lines
            time.sleep(0.05)
        self.fail(f"serve.py did not start: {''.join(lines)}")

    def call(self, method: str, path: str, body: dict | None = None, headers: dict | None = None):
        info = json.loads(self.daemon_json.read_text())
        request = urllib.request.Request(
            f"http://127.0.0.1:{info['port']}{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {info['agent_token']}", "Content-Type": "application/json", **(headers or {})})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=10) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else None)


class DaemonJsonTest(ProcessCase):
    def test_daemon_json_lands_in_jah_state_and_a_clean_stop_removes_it(self) -> None:
        before = sorted(str(p) for p in self.root.rglob("*") if "system" not in p.relative_to(self.root).parts[:1])
        proc, lines = self.start()
        info = json.loads(self.daemon_json.read_text())
        self.assertEqual(set(info), {"port", "pid", "agent_token", "started"})
        self.assertEqual(info["pid"], proc.pid)
        self.assertGreaterEqual(len(info["agent_token"]), 32)
        self.assertTrue(info["started"].startswith("2026-12-22T18:00:00"))
        self.assertTrue(str(self.daemon_json).startswith(str(self.state)))
        self.assertEqual(oct(self.daemon_json.stat().st_mode & 0o777), "0o600")
        self.assertEqual(list(self.root.rglob("daemon.json")), [], "nothing under the Jah root for daemon.json")
        status, current = self.call("GET", "/api/current")
        self.assertEqual(status, 200)
        self.assertIn("device", current)

        # The one-time link: it sets the cookie once.
        link = next(line for line in lines if "/open?key=" in line).split("open ", 1)[1].strip()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(link, timeout=10) as resp:
            self.assertEqual(resp.status, 302)
            self.assertIn(f"jah_ui_{info['port']}=", resp.headers.get("Set-Cookie", ""))
        with self.assertRaises(urllib.error.HTTPError) as spent:
            opener.open(link, timeout=10)
        self.assertEqual(spent.exception.code, 403)

        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(20), 0)
        self.assertFalse(self.daemon_json.exists())
        after = sorted(str(p) for p in self.root.rglob("*") if "system" not in p.relative_to(self.root).parts[:1])
        self.assertEqual([p for p in after if p not in before], [], "the daemon wrote nothing new under the Jah root")

    def test_a_second_daemon_is_refused(self) -> None:
        self.start()
        env = {**os.environ, "JAH_WATCH_OBSERVER": "polling"}
        done = subprocess.run([sys.executable, str(SERVE), "--no-browser", "--no-build"], env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("already runs", done.stderr)

    def test_the_address_stays(self) -> None:
        proc, _ = self.start()
        self.assertEqual(json.loads(self.daemon_json.read_text())["port"], self.port)
        self.assertEqual(oct((self.daemon_json.parent / "interface.json").stat().st_mode & 0o777), "0o600")
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(20), 0)
        _, lines = self.start()
        self.assertEqual(json.loads(self.daemon_json.read_text())["port"], self.port)
        self.assertFalse(any("cannot listen" in line for line in lines))

    def test_a_taken_port_moves_it_for_this_run_only(self) -> None:
        with socket.create_server(("127.0.0.1", self.port)):
            proc, _ = self.start()
            self.assertNotEqual(json.loads(self.daemon_json.read_text())["port"], self.port)
            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(20), 0)
        self.start()
        self.assertEqual(json.loads(self.daemon_json.read_text())["port"], self.port)

    def test_background_opens_the_first_link_and_never_shows_it(self) -> None:
        opened = self.state / "opened"
        browser = self.state / "browser.sh"
        browser.write_text(f'#!/bin/sh\nprintf "%s" "$1" > "{opened}"\n')
        browser.chmod(0o755)
        env = {**os.environ, "JAH_WATCH_OBSERVER": "polling", "PYTHONUNBUFFERED": "1", "BROWSER": f"{browser} %s"}
        proc = subprocess.Popen([sys.executable, str(SERVE), "--background", "--no-build"], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.procs.append(proc)
        end = time.time() + 30
        while not (opened.is_file() and opened.read_text()) and time.time() < end:
            time.sleep(0.05)
        self.assertIn("/open?key=", opened.read_text())
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=20)
        self.assertIn("on http://127.0.0.1:", out)
        self.assertNotIn("key=", out)


class KillTest(ProcessCase):
    def test_after_a_kill_current_is_rebuilt_and_matches(self) -> None:
        from activity.current import load_current, rebuild_current

        proc, _ = self.start()
        status, act = self.call("POST", "/api/act", {"fields": {"op": "open", "via": "codex", "at": "page.demo-notes", "view": "mac.side"}})
        self.assertEqual(status, 200)
        status, _ = self.call("POST", "/api/seen", {"host": "codex", "act_id": act["id"]})
        self.assertEqual(status, 200)
        proc.kill()  # no clean stop
        proc.wait(10)
        self.assertTrue(self.daemon_json.exists(), "a kill leaves daemon.json behind; its pid is dead")

        path = self.principal_root / "items/activity/current.yaml"
        stale = yaml.safe_load(path.read_text())
        stale["views"], stale["recent"], stale["open_suggestions"] = {}, [], []
        path.write_text(yaml.safe_dump(stale))

        proc, _ = self.start()
        expected = rebuild_current()
        expected["seen"] = {"claude-code": "2026-12-21.18", "codex": act["id"]}
        self.assertEqual(load_current(), expected)
        self.assertEqual(load_current()["views"]["mac"]["side"], "page.demo-notes")
        self.assertEqual(load_current()["open_suggestions"], ["2026-12-22.8"])
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(20), 0)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

    def http_error_302(self, req, fp, code, msg, headers):
        return fp


if __name__ == "__main__":
    unittest.main()
