"""Jah's MCP server for chat hosts: `jah_activity`, `jah_act`, `jah_list_items`, and the Claude Code channel.

`server.py` speaks MCP over stdio (the `mcp` SDK); `tools.py` holds what the
tools do, calling the engines. Named `mcp_server`, not `mcp`, so it never
hides the installed `mcp` package. Importing this package makes
`system/engines` importable.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ENGINES = str(Path(__file__).resolve().parents[2] / "engines")
if _ENGINES not in sys.path:
    sys.path.append(_ENGINES)
