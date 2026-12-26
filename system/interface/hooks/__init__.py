"""Chat host hooks: the prompt note (`prompt_context.py`) and write attribution (`post_tool_use.py`).

Each hook is a script a chat host runs (Claude Code, Codex). Importing this
package makes `system/engines` importable; run as scripts, the hooks do the
same themselves. Sample configs sit beside them and are never installed from
here (dev-plan J14 installs them).
"""

from __future__ import annotations

import sys
from pathlib import Path

_ENGINES = str(Path(__file__).resolve().parents[2] / "engines")
if _ENGINES not in sys.path:
    sys.path.append(_ENGINES)
