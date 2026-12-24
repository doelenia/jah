#!/usr/bin/env python3
"""`jah serve`: run the daemon on the active principal. Stub until lane J10.

When built, it writes `daemon.json` ({port, pid, agent_token, started}) to
`activity.store.daemon_file()`, in this machine's state folder
(`env.machine_dir()`: `$JAH_STATE/<principal>-<hash>/` or
`~/.jah/<principal>-<hash>/`), never in the repo or the principal's tree.

Run as: python3 system/interface/daemon/serve.py
"""

from __future__ import annotations

import sys


def main() -> int:
    print("jah serve: not built yet (lane J10)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
