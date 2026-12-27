"""daemon/kept.py: the address and the signed-in browsers outlive a restart."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from daemon.auth import AuthState
from daemon.kept import BROWSERS_MAX, PORT, Kept


class KeptTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="jah-kept-")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "state" / "interface.json"

    def test_the_first_port_is_kept_and_tried_first(self) -> None:
        kept = Kept(self.path)
        self.assertEqual((kept.ports()[0], kept.ports()[-1]), (PORT, 0))
        kept.keep_port(PORT + 3)
        again = Kept(self.path)
        self.assertEqual(again.ports()[:2], [PORT + 3, PORT])
        again.keep_port(PORT + 4)                       # its own port was taken once: the address does not move
        self.assertEqual(Kept(self.path).port, PORT + 3)

    def test_a_browser_stays_signed_in_and_only_its_digest_is_on_disk(self) -> None:
        state = AuthState(kept=Kept(self.path))
        self.assertFalse(state.anyone_signed_in())
        token = state.redeem_open_key(state.new_open_key())
        later = AuthState(kept=Kept(self.path))
        self.assertTrue(later.check_ui(token) and later.anyone_signed_in())
        self.assertFalse(later.check_ui("another"))
        self.assertNotIn(token, self.path.read_text())
        self.assertEqual(oct(self.path.stat().st_mode & 0o777), "0o600")
        self.path.unlink()                              # how to sign every browser out
        self.assertFalse(AuthState(kept=Kept(self.path)).check_ui(token))

    def test_the_oldest_browser_goes_first(self) -> None:
        kept = Kept(self.path)
        for n in range(BROWSERS_MAX + 2):
            kept.sign_in(f"d{n}")
        self.assertEqual((len(kept.signed_in), kept.signed_in[0]), (BROWSERS_MAX, "d2"))

    def test_a_broken_file_is_a_fresh_start(self) -> None:
        self.path.parent.mkdir()
        for text in ("{", "[]", json.dumps({"port": "x", "signed_in": 3}), json.dumps({"port": True})):
            self.path.write_text(text)
            kept = Kept(self.path)
            self.assertEqual((kept.port, kept.signed_in), (None, []))


if __name__ == "__main__":
    unittest.main()
