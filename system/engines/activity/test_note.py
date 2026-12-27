"""activity/note.py on the shared fixture: what a chat host is told, and the caps."""

from __future__ import annotations

import json
import os
import unittest
import unittest.mock

from fixtures import RootTestCase, selected_layout

from activity import current as cur
from activity import note

CAP = 10_000
TOKENS = 2_500

# Where the activity store is in each layout (the code finds it through layout.store_named).
ACTIVITY = {"v0": "activity", "v1": "items/activity"}[selected_layout()]


def fits(test: unittest.TestCase, text: str, cap: int = CAP) -> None:
    test.assertLessEqual(len(text), cap)
    test.assertLessEqual(len(text) / note.CHARS_PER_TOKEN, cap / note.CHARS_PER_TOKEN)


class NoteTest(RootTestCase):
    def test_the_fixture_note(self) -> None:
        text, last = note.render_note("claude-code", CAP)
        self.assertEqual(last, "2026-12-22.23")
        fits(self, text)
        self.assertTrue(text.startswith("# Jah activity\n23 new acts since 2026-12-21.18"))
        now, acts = text.index("## Now"), text.index("## Acts")
        self.assertLess(now, acts)
        head = text[now:acts]
        self.assertIn("- mac main: page.issue-0-thoughts", head)
        self.assertIn("- mac side: context.demo", head)
        self.assertIn('- mac selection: page.issue-0-thoughts#^k3f9:2-12 → "trajectory"', head)
        self.assertIn("- open suggestions: 2026-12-22.8 on page.now-2026-12-22#about", head)
        # grouped by instance, groups in the order of their first act, acts in time order
        order = [
            "### page.now-2026-12-22",
            "### personal/documents/insurance.md",
            "### page.issue-0-thoughts",
            "### session.2026-12-22-001",
            "### page.demo-notes",
            "### context.demo",
        ]
        positions = [text.index(header) for header in order]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(text.count("### "), len(order))
        group = text[text.index("### page.now-2026-12-22") : text.index("### personal/documents/insurance.md")]
        ids = [line.split()[1] for line in group.splitlines()[1:]]
        self.assertEqual(ids, ["2026-12-22.1", "2026-12-22.2", "2026-12-22.3", "2026-12-22.4", "2026-12-22.5", "2026-12-22.6", "2026-12-22.8", "2026-12-22.18"])
        # content, marks and the sensitive act
        self.assertIn('- 2026-12-22.3 09:13 insert ^n7c1: "Ask Lin about the demo date"', text)
        self.assertIn("- 2026-12-22.7 09:20 edit (content not recorded) [external via file]", text)
        self.assertIn('[jah via codex, session.2026-12-22-001] — why: "Asked: expand the outline into steps."', text)
        self.assertIn("2026-12-22.8 09:30 suggest edit #about", text)
        self.assertIn("(open) [jah via claude-code]", text)
        self.assertIn('2026-12-22.10 09:40 reject 2026-12-22.9 — why: "Keep my words."', text)
        self.assertNotIn("not shown", text)
        # every new act is in it once
        for n in range(1, 24):
            self.assertEqual(text.count(f"- 2026-12-22.{n} "), 1, n)
        self.assertNotIn("2026-12-21.18 ", text.split("\n", 2)[2])

    def test_a_selection_across_blocks_shows_its_words(self) -> None:
        from pages.lib import read_page

        page = "page.issue-0-thoughts"
        path = note._page_file(page)
        if path is None:
            self.skipTest("the old layout has no page home")
        body = read_page(path).body
        start = body.index("Who the call")
        end = body.index("conviction") + len("conviction")
        cur.record_act({"actor": "principal", "via": "writer@mac", "op": "select", "at": f"{page}:{start}-{end}", "view": "mac.main"})
        text, _ = note.render_note("claude-code", CAP)
        line = next(l for l in text.splitlines() if l.startswith("- mac selection: "))
        self.assertIn(f'{page}:{start}-{end} → "Who the call', line)
        self.assertIn("conviction", line)

    def test_a_selection_over_list_lines_leaves_their_ids_out(self) -> None:
        from pages.lib import read_page

        page = "page.issue-0-thoughts"
        path = note._page_file(page)
        if path is None:
            self.skipTest("the old layout has no page home")
        body = read_page(path).body
        self.assertRegex(body, r" \^[a-z0-9]{4}\n", "the fixture page has a line with an id")
        words = note._selected_text(f"{page}:0-{len(body)}", note._Lookup([], None))
        self.assertNotRegex(words, r" \^[a-z0-9]{4}(\n|$)")

    def test_nothing_new_says_nothing(self) -> None:
        cur.advance_seen("claude-code", "2026-12-22.23")
        self.assertEqual(note.render_note("claude-code", CAP), ("", None))

    def test_since_overrides_seen(self) -> None:
        text, last = note.render_note("claude-code", CAP, since="2026-12-22.20")
        self.assertEqual(last, "2026-12-22.23")
        self.assertIn("3 new acts since 2026-12-22.20", text)
        self.assertNotIn("2026-12-22.20 ", text.split("\n", 2)[2])

    def test_a_host_without_a_mark_hears_today(self) -> None:
        text, last = note.render_note("codex", CAP)
        self.assertEqual(last, "2026-12-22.23")
        self.assertIn("23 new acts today", text)
        os.environ["JAH_NOW"] = "2026-12-23T08:00:00-03:00"
        self.assertEqual(note.render_note("codex", CAP), ("", None))

    def test_a_bad_mark_is_read_as_none(self) -> None:
        present = cur.load_current()
        present["seen"]["codex"] = "garbage"
        cur.save_current(present)
        text, last = note.render_note("codex", CAP)
        self.assertEqual(last, "2026-12-22.23")
        self.assertIn("today", text)

    def test_it_never_builds_the_index(self) -> None:
        boom = AssertionError("render_note touched the id index")
        with unittest.mock.patch("addresses.index.build_index", side_effect=boom), unittest.mock.patch(
            "addresses.index.resolve_id", side_effect=boom
        ), unittest.mock.patch("addresses.index.resolve_path", side_effect=boom):
            text, last = note.render_note("claude-code", CAP)
        self.assertEqual(last, "2026-12-22.23")
        self.assertTrue(text)

    def test_bad_cap(self) -> None:
        for cap in (0, -5, 2.5, True, "100"):
            with self.subTest(cap=cap), self.assertRaises(ValueError):
                note.render_note("claude-code", cap)  # type: ignore[arg-type]

    def test_format_act(self) -> None:
        from activity.store import get_act

        self.assertEqual(note.format_act(get_act("2026-12-22.3")), '2026-12-22.3 09:13 insert ^n7c1: "Ask Lin about the demo date"')
        self.assertIn("(open) [jah via claude-code]", note.format_act(get_act("2026-12-22.8"), open_suggestions=["2026-12-22.8"]))
        self.assertNotIn("(open)", note.format_act(get_act("2026-12-22.8")))
        self.assertEqual(note.format_act(get_act("2026-12-21.10")), "2026-12-21.10 11:20 edit (content not recorded)")
        edit = get_act("2026-12-20.8")
        self.assertIn("edit: diff +4 \u22120 lines [external via file]", note.format_act(edit))

    def test_host_caps(self) -> None:
        self.assertEqual(note.HOST_CAPS["claude-code"], 10_000)
        self.assertEqual(note.HOST_CAPS["codex"] / note.CHARS_PER_TOKEN, TOKENS)


class HeavyNoteTest(RootTestCase):
    """A long day: far more than fits, many suggestions, a second device."""

    def setUp(self) -> None:
        super().setUp()
        day = self.principal_root / ACTIVITY / "2026-12-22.jsonl"
        lines = []
        word = "lorem ipsum dolor sit amet " * 20
        for n in range(24, 2024):
            block = f"{n % 10000:04d}"[-4:]
            if n % 7 == 0:
                fields = {"actor": "jah", "via": "claude-code", "op": "suggest", "at": f"page.demo-notes#^{block}",
                          "act": {"op": "edit", "at": f"page.demo-notes#^{block}", "before": word, "after": word.upper()},
                          "why": "x " * 200}
            elif n % 11 == 0:
                fields = {"actor": "principal", "via": "writer@phone", "op": "open", "at": f"page.p{n}", "view": "phone.main"}
            else:
                fields = {"actor": "principal", "via": "writer@mac", "op": "edit", "at": f"page.p{n % 40}#^{block}",
                          "before": word, "after": word + str(n)}
            lines.append(json.dumps({"id": f"2026-12-22.{n}", "t": "2026-12-22T17:59:00-03:00", **fields}, ensure_ascii=False))
        with day.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        with cur.current_lock():
            rebuilt = cur.rebuild_current()
            rebuilt["seen"] = cur.load_current()["seen"]
            cur.save_current(rebuilt)

    def test_cut_to_the_cap_keeps_the_newest(self) -> None:
        for host, cap in note.HOST_CAPS.items():
            with self.subTest(host=host):
                text, last = note.render_note(host, cap)
                fits(self, text, cap)
                self.assertLessEqual(len(text), CAP)
                self.assertLessEqual(len(text) / 4, TOKENS)
                self.assertEqual(last, "2026-12-22.2023")
                self.assertIn("- 2026-12-22.2023 ", text)
                self.assertIn("earlier acts not shown (2026-12-22.1 to ", text)
                self.assertIn("jah_activity(", text)
                self.assertIn("## Now", text)
                self.assertIn("- phone main: page.p2013", text)
                self.assertIn("and ", text.split("## Acts")[0])  # more suggestions than shown

    def test_small_caps_still_fit(self) -> None:
        for cap in (40, 300, 1200, 5000):
            with self.subTest(cap=cap):
                text, last = note.render_note("claude-code", cap)
                self.assertLessEqual(len(text), cap)
                self.assertEqual(last, "2026-12-22.2023")


if __name__ == "__main__":
    unittest.main()
