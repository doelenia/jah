"""pages/drawn.py: a block's text as drawn, the same as the web app draws it (interface.md §2).

`system/tests/fixtures/drawn.json` holds [markdown, drawn] pairs made with the
web app's markdown-it; `web/src/shell/drawn.test.ts` reads the same file.
"""

from __future__ import annotations

import json
import unittest
import unittest.mock

import layout
from activity.current import record_act
from activity.note import render_note
from addresses.grammar import parse_address
from fixtures import FIXTURES_DIR, PRINCIPAL, selected_layout, use_root
from pages.drawn import drawn_text, range_text
from pages.lib import page_from_text

PAGE = """---
id: page.marks
type: page
title: Marks
created: 2026-12-22
---

- a **bold** word, [a link](https://a.b/c) and *the* `end` ^k3f9
- no id **here** at all

> [!callout] 💡
> Inside
"""


class DrawnTextTest(unittest.TestCase):
    def test_every_shared_case(self) -> None:
        cases = json.loads((FIXTURES_DIR / "drawn.json").read_text(encoding="utf-8"))
        self.assertGreater(len(cases), 50)
        for source, drawn in cases:
            with self.subTest(source=source):
                self.assertEqual(drawn_text(source), drawn)

    def test_range_text(self) -> None:
        page = page_from_text(PAGE)
        drawn = "a bold word, a link and the end"
        for word in ("bold", "a link", "the", "end"):
            start = drawn.index(word)
            address = parse_address(f"page.marks#^k3f9:{start}-{start + len(word)}")
            self.assertEqual(range_text(page, address), word)
        start = page.body.index("no id")
        self.assertEqual(range_text(page, parse_address(f"page.marks:{start}-{start + 5}")), "no id")
        self.assertEqual(range_text(page, parse_address("page.marks#^k3f9")), drawn)
        self.assertIsNone(range_text(page, parse_address("page.marks#^zzzz:0-1")))
        self.assertIsNone(range_text(page, parse_address("page.marks#^k3f9:0-999")))


@unittest.skipIf(selected_layout() == "v0", "the old layout has no page home, so the note reads the record only")
class SelectionInTheNoteTest(unittest.TestCase):
    """The prompt note says the words the principal selected, whatever marks or ids the block has."""

    def setUp(self) -> None:
        self.root = use_root(self)
        self.page = self.root / "users" / PRINCIPAL / "items" / "pages" / "marks.md"
        self.page.write_text(PAGE, encoding="utf-8")

    def note(self, at: str) -> str:
        record_act({"actor": "principal", "via": "writer@mac", "op": "select", "at": at, "view": "mac.main"})
        return render_note("codex", 10000)[0]

    def test_after_marks_and_in_a_block_without_an_id(self) -> None:
        drawn = "a bold word, a link and the end"
        start = drawn.index("the end")
        self.assertIn('→ "the end"', self.note(f"page.marks#^k3f9:{start}-{start + 7}"))
        start = page_from_text(PAGE).body.index("at all")
        self.assertIn('→ "at all"', self.note(f"page.marks:{start}-{start + 6}"))

    def test_a_sensitive_page_gives_the_address_only(self) -> None:
        with unittest.mock.patch.object(layout, "is_sensitive", return_value=True):
            note = self.note("page.marks#^k3f9:2-6")
        self.assertIn("mac selection: page.marks#^k3f9:2-6\n", note)


if __name__ == "__main__":
    unittest.main()
