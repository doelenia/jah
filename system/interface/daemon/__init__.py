"""The Jah daemon (`jah serve`): local HTTP and WebSocket server over the engines.

Interface code calls the engines rather than copying them, so importing this
package makes `system/engines` importable.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ENGINES = str(Path(__file__).resolve().parents[2] / "engines")
if _ENGINES not in sys.path:
    sys.path.append(_ENGINES)
