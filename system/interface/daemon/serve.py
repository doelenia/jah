#!/usr/bin/env python3
"""`jah serve`: run the daemon on the active principal.

    python3 system/interface/daemon/serve.py [--port N] [--no-browser] [--allow-real-jah]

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
3. Builds `system/interface/web/dist/` when it is missing (`npm ci` if
   `node_modules/` is missing, then `npm run build`), unless `--no-build`.
4. Starts the app on 127.0.0.1: rebuilds `current.yaml` from the record
   (keeping `seen`), refreshes every context's `items.yaml`, watches the
   declared files.
5. Writes `daemon.json` (`{port, pid, agent_token, started}`, mode 0600) to
   this machine's state folder, `env.machine_dir()` (`$JAH_STATE/<principal>-<hash>/`
   or `~/.jah/<principal>-<hash>/`), never in the repo or the principal's tree.
6. Prints the one-time link and opens it in the browser (not with
   `--no-browser`). The key is never written to disk; a restart needs the
   new link.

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
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

INTERFACE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = INTERFACE_DIR.parents[1]
VENV_PYTHON = INTERFACE_DIR / ".venv" / "bin" / "python"
WEB_DIR = INTERFACE_DIR / "web"
REQUIRED = ("aiohttp", "watchdog", "yaml")
SETUP = (
    "python3 -m venv system/interface/.venv\n"
    "system/interface/.venv/bin/pip install -r system/interface/requirements.txt"
)

if str(INTERFACE_DIR) not in sys.path:
    sys.path.insert(0, str(INTERFACE_DIR))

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


def check(args: argparse.Namespace) -> None:
    """Every refusal, before anything is written. Raises Refused."""
    import env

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

    from activity.store import daemon_info

    info = daemon_info()
    if info is not None:
        raise Refused(f"a daemon already runs for this Jah (pid {info.get('pid')}, port {info.get('port')})", code=1)


def build_web(*, quiet: bool = False) -> bool:
    """Build web/dist when it is missing. False when it could not be built (the API still runs)."""
    if (WEB_DIR / "dist" / "index.html").is_file():
        return True
    npm = shutil.which("npm")
    if npm is None:
        log.warning("web/dist is missing and npm is not installed: the web app will answer 503")
        return False
    steps = ([[npm, "ci"]] if not (WEB_DIR / "node_modules").is_dir() else []) + [[npm, "run", "build"]]
    for step in steps:
        log.info("building the web app: %s", " ".join(step[1:]))
        done = subprocess.run(step, cwd=WEB_DIR, stdout=subprocess.DEVNULL if quiet else None)
        if done.returncode != 0:
            log.warning("`npm %s` failed (exit %s): the web app will answer 503", " ".join(step[1:]), done.returncode)
            return False
    return (WEB_DIR / "dist" / "index.html").is_file()


def write_daemon_json(path: Path, info: dict) -> None:
    """daemon.json, atomically, readable only by the principal's user."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(prefix=".daemon.", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(info, fh, indent=2)
            fh.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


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

    app = create_app(live=True, device=args.device, debounce=args.debounce, observer=args.watch,
                     poll_interval=args.poll_interval)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()  # starts the world: rebuild current.yaml, refresh items.yaml, watch
    try:
        site = web.TCPSite(runner, "127.0.0.1", args.port)
        try:
            await site.start()
        except OSError as exc:
            print(f"jah serve: cannot listen on 127.0.0.1:{args.port}: {exc}", file=sys.stderr)
            return 1
        port = runner.addresses[0][1]
        path = daemon_file()
        pid = os.getpid()
        write_daemon_json(path, {
            "port": port,
            "pid": pid,
            "agent_token": app["auth"].agent_token,
            "started": env.now().isoformat(timespec="seconds"),
        })
        key = app["auth"].new_open_key()
        link = f"http://127.0.0.1:{port}/open?key={key}"
        print(f"jah serve: {env.principal_root()} on http://127.0.0.1:{port}", file=sys.stderr)
        print(f"jah serve: open {link}", file=sys.stderr, flush=True)
        if not args.no_browser:
            import webbrowser

            webbrowser.open(link)

        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop.set)
            except (NotImplementedError, RuntimeError):
                pass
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
    parser.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free port)")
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
        check(args)
    except Refused as exc:
        print(f"jah serve: {exc}", file=sys.stderr)
        return exc.code
    if not args.no_build:
        build_web()
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
