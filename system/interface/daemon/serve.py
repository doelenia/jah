#!/usr/bin/env python3
"""`jah serve`: run the daemon on the active principal.

    python3 system/interface/daemon/serve.py [--port N] [--no-browser] [--allow-real-jah]

Jah starts it by itself (`check-interface`, engines/interfaces/running.py), with `--background`.
What it does, in order:

1. Checks the environment: Python with `aiohttp`, `watchdog` and `PyYAML`
   (it re-runs itself with `system/interface/.venv/bin/python` when that has
   them and this Python does not), a `jah.yaml` naming a principal, the new
   layout (the daemon's API runs only on it), and no daemon already running
   for this Jah.
2. Refuses to start on a real principal checkout unless `--allow-real-jah`
   is given. A real principal checkout: `JAH_ROOT` is unset and
   `repo_root()/jah.yaml` names a principal whose folder exists. Tests and
   rehearsals set `JAH_ROOT` to a copy.
3. Builds `system/interface/web/dist/` when it is missing or from another
   system version (`npm ci` if `node_modules/` is missing, then `npm run
   build`), unless `--no-build`.
4. Starts the app on 127.0.0.1, on the port it had last time (the first time:
   5240, or the next free one; `daemon/kept.py`): rebuilds `current.yaml` from the record
   (keeping `seen`), refreshes every context's `items.yaml`, watches the
   declared files.
5. Writes `daemon.json` (`{port, pid, agent_token, started}`, mode 0600) to
   this machine's state folder, `env.machine_dir()` (`$JAH_STATE/<principal>-<hash>/`
   or `~/.jah/<principal>-<hash>/`), never in the repo or the principal's tree.
6. Prints the one-time link and opens it in the browser (not with
   `--no-browser`). With `--background` it prints no link, since its output
   goes to a file and the key is never written to disk, and opens one only
   while no browser is signed in. A browser signed in once stays signed in
   after a restart.

Kill it at any time and nothing is lost: every act is on disk before its
answer, and the next start rebuilds what the daemon keeps from files. A clean
stop (Ctrl-C, SIGTERM) removes `daemon.json`.

Exit codes: 0 after a clean stop; 1 when it cannot start (already running,
port taken); 2 when it refuses (environment, real checkout, old layout).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import IO

INTERFACE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = INTERFACE_DIR.parents[1]
VENV_PYTHON = INTERFACE_DIR / ".venv" / "bin" / "python"
WEB_DIR = INTERFACE_DIR / "web"
VERSION = REPO_DIR / "system" / "release" / "VERSION"
REQUIRED = ("aiohttp", "watchdog", "yaml")
SETUP = (
    "python3 -m venv system/interface/.venv\n"
    "system/interface/.venv/bin/pip install -r system/interface/requirements.txt"
)

if str(INTERFACE_DIR) not in sys.path:
    sys.path.insert(0, str(INTERFACE_DIR))

from chat.find import find_program  # noqa: E402

log = logging.getLogger("jah.serve")


class Refused(Exception):
    """serve.py will not start; the message says why and what to do."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.code = code


def missing_packages() -> list[str]:
    import importlib.util

    return [name for name in REQUIRED if importlib.util.find_spec(name) is None]


def _reexec_in_venv(argv: list[str]) -> None:
    """Run again with the interface's own environment when this Python lacks its packages."""
    if not VENV_PYTHON.is_file() or os.environ.get("JAH_SERVE_REEXEC"):
        return
    try:
        if Path(sys.executable).resolve() == VENV_PYTHON.resolve():
            return
    except OSError:
        return
    os.environ["JAH_SERVE_REEXEC"] = "1"
    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON), str(Path(__file__).resolve()), *argv])


def real_checkout() -> str | None:
    """The principal of a real checkout, or None.

    A real principal checkout: `JAH_ROOT` is unset and `repo_root()/jah.yaml`
    names a principal whose folder exists.
    """
    import env
    import yaml

    if os.environ.get("JAH_ROOT"):
        return None
    config = env.repo_root() / "jah.yaml"
    try:
        data = yaml.safe_load(config.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    principal = data.get("active_principal") if isinstance(data, dict) else None
    if not principal:
        return None
    return str(principal) if (env.repo_root() / "users" / str(principal)).is_dir() else None


def check(args: argparse.Namespace) -> IO[str]:
    """Every refusal, before anything of the principal's is written. Raises Refused.

    Returns the daemon's place on this machine (`hold_place`), to keep until it ends.
    """
    import env
    from activity.store import daemon_info
    from interfaces.running import ALREADY, hold_place

    found = real_checkout()
    if found and not args.allow_real_jah:
        raise Refused(
            f"refused: {env.repo_root()} is a real principal checkout (principal {found!r}).\n"
            "Run the daemon on a copy (set JAH_ROOT and JAH_STATE), or pass --allow-real-jah "
            "when you mean to serve this Jah."
        )
    config = env.repo_root() / "jah.yaml"
    if not config.is_file():
        raise Refused(f"no Jah at {env.repo_root()}: jah.yaml is missing (set JAH_ROOT, or run init_jah.py)")
    try:
        principal = env.active_principal()
    except SystemExit:
        raise Refused(f"{config} names no active_principal")
    root = env.principal_root(principal)
    if not root.is_dir():
        raise Refused(f"the principal's folder is missing: {root}")

    import layout

    if layout.version() != "v1":
        raise Refused(
            "refused: this Jah is on the old layout; the daemon runs only on the new one.\n"
            "Migrate a copy first: python3 system/engines/cli.py migrate-storage plan <root> --out plan.json"
        )
    state = env.machine_dir(principal)
    users = (env.repo_root() / "users").resolve()
    if users == state.resolve() or users in state.resolve().parents:
        raise Refused(f"refused: the machine folder {state} is inside users/; set JAH_STATE elsewhere")

    place = hold_place()
    if place is None:
        info = daemon_info() or {}
        raise Refused(f"a daemon already runs for this Jah (pid {info.get('pid')}, port {info.get('port')})", code=ALREADY)
    return place


def build_web(*, quiet: bool = False) -> bool:
    """Build web/dist when it is missing or from another version. False when there is none to serve (the API still runs)."""
    page, stamp = WEB_DIR / "dist" / "index.html", WEB_DIR / "dist" / ".version"
    version = VERSION.read_text(encoding="utf-8").strip()
    if page.is_file() and stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == version:
        return True
    npm = find_program("npm")
    if npm is None:
        log.warning("npm is not installed: %s", "the web app is from before the last update" if page.is_file()
                    else "web/dist is missing, and the web app will answer 503")
        return page.is_file()
    steps = ([[npm, "ci"]] if not (WEB_DIR / "node_modules").is_dir() else []) + [[npm, "run", "build"]]
    for step in steps:
        log.info("building the web app: %s", " ".join(step[1:]))
        path = f"{Path(npm).parent}{os.pathsep}{os.environ.get('PATH', '')}"  # node sits beside npm
        done = subprocess.run(step, cwd=WEB_DIR, stdout=subprocess.DEVNULL if quiet else None, env={**os.environ, "PATH": path})
        if done.returncode != 0:
            log.warning("`npm %s` failed (exit %s): the web app is %s", " ".join(step[1:]), done.returncode,
                        "from before the last update" if page.is_file() else "missing and will answer 503")
            return page.is_file()
    if not page.is_file():
        return False
    stamp.write_text(version + "\n", encoding="utf-8")
    return True


def remove_daemon_json(path: Path, pid: int) -> None:
    """Remove daemon.json if it still names this process."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict) and data.get("pid") == pid:
        try:
            path.unlink()
        except OSError:
            pass


async def run(args: argparse.Namespace) -> int:
    import env
    from activity.store import daemon_file
    from aiohttp import web

    from daemon.app import create_app
    from daemon.kept import Kept, write_private
    from daemon.routes_interface import open_browser

    kept = Kept(env.machine_dir() / "interface.json")
    app = create_app(live=True, device=args.device, debounce=args.debounce, observer=args.watch,
                     poll_interval=args.poll_interval, kept=kept)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()  # starts the world: rebuild current.yaml, refresh items.yaml, watch
    try:
        ports = kept.ports() if args.port is None else [args.port]
        for wanted in ports:
            site = web.TCPSite(runner, "127.0.0.1", wanted)
            try:
                await site.start()
                break
            except OSError as exc:
                if site in runner.sites:
                    await site.stop()
                if wanted == ports[-1]:
                    print(f"jah serve: cannot listen on 127.0.0.1:{wanted}: {exc}", file=sys.stderr)
                    return 2
        port = runner.addresses[0][1]
        if args.port is None:
            kept.keep_port(port)
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop.set)
            except (NotImplementedError, RuntimeError):
                pass
        path = daemon_file()
        pid = os.getpid()
        write_private(path, {
            "port": port,
            "pid": pid,
            "agent_token": app["auth"].agent_token,
            "started": env.now().isoformat(timespec="seconds"),
        })
        print(f"jah serve: {env.principal_root()} on http://127.0.0.1:{port}", file=sys.stderr, flush=True)
        if args.background:  # its output is a file: no link goes there
            if not app["auth"].anyone_signed_in():  # the first time on this machine: show it
                await open_browser(app["auth"], port)
        else:
            link = f"http://127.0.0.1:{port}/open?key={app['auth'].new_open_key()}"
            print(f"jah serve: open {link}", file=sys.stderr, flush=True)
            if not args.no_browser:
                import webbrowser

                webbrowser.open(link)

        try:
            await stop.wait()
        finally:
            remove_daemon_json(path, pid)
        print("jah serve: stopped", file=sys.stderr)
        return 0
    finally:
        await runner.cleanup()


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="jah serve", description="Run the Jah daemon on the active principal.")
    parser.add_argument("--port", type=int, default=None, help="port on 127.0.0.1 (default: the one it had last time)")
    parser.add_argument("--background", action="store_true", help="started by Jah: print no link, and open one only while no browser is signed in")
    parser.add_argument("--no-browser", action="store_true", help="print the one-time link without opening it")
    parser.add_argument("--allow-real-jah", action="store_true", help="serve a real principal checkout (JAH_ROOT unset)")
    parser.add_argument("--no-build", action="store_true", help="do not build web/dist when it is missing")
    parser.add_argument("--device", default=None, help="this machine's short name (default: from the host name)")
    parser.add_argument("--debounce", type=float, default=None, help="seconds to wait after a file change (default 2)")
    parser.add_argument("--watch", default=None, choices=("auto", "fsevents", "kqueue", "polling"),
                        help="how to watch files (default: JAH_WATCH_OBSERVER, else auto)")
    parser.add_argument("--poll-interval", type=float, default=None, help="seconds between polls with --watch polling")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="jah serve: %(name)s: %(message)s")
    missing = missing_packages()
    if missing:
        if argv is None:
            _reexec_in_venv(sys.argv[1:])
        print(f"jah serve: missing Python packages: {', '.join(missing)}. Make the environment:\n{SETUP}\n"
              f"and run with system/interface/.venv/bin/python.", file=sys.stderr)
        return 2
    import daemon  # noqa: F401 - puts system/engines on sys.path

    try:
        place = check(args)
    except Refused as exc:
        print(f"jah serve: {exc}", file=sys.stderr)
        return exc.code
    with place:
        if not args.no_build:
            build_web()
        try:
            return asyncio.run(run(args))
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
