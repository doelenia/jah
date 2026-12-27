"""Tests for pages.suggest: a suggested change is checked when it is made, and a placement can name a line by its range."""

from __future__ import annotations

from fixtures import RootTestCase

from activity.current import record_act
from activity.store import InvalidAct
from pages.lib import _span, apply_act, find_block, read_page, write_page

NOW = "page.now-2026-12-22"
NOTES = "page.demo-notes"


class PlacementTest(RootTestCase):
    layout = "v1"

    def setUp(self) -> None:
        super().setUp()
        self.path = self.principal_root / "items/pages/now-2026-12-22.md"
        page = read_page(self.path)
        write_page(self.path, page.frontmatter, page.body + "- Book the *small* room\n- Buy tape\n")
        self.page = read_page(self.path)

    def span(self, words: str) -> str:
        block = next(b for b in self.page.blocks if words in b.text)
        start, end = _span(self.page.body, block)
        return f":{start}-{end}"

    def suggest(self, after, at: str = f"{NOW}#in", **act) -> dict:
        return record_act({"actor": "jah", "via": "claude-code", "op": "suggest", "at": at, "why": "It is about the demo.",
                           "act": {"op": "edit", "at": at, "after": after, **act}}).fields["act"]

    def test_a_line_without_an_id_is_named_by_its_range_and_gets_its_id_on_accept(self) -> None:
        ref = self.span("small")
        text = self.path.read_text(encoding="utf-8")
        act = self.suggest({"project.demo": [ref, "n7c1"]})
        self.assertEqual(act, {"op": "edit", "at": f"{NOW}#in", "before": None, "after": {"project.demo": [ref, "n7c1"]},
                               "words": {ref: "Book the *small* room"}})
        self.assertEqual(self.path.read_text(encoding="utf-8"), text, "a suggestion writes nothing into the page")
        apply_act(act)
        page = read_page(self.path)
        made, given = page.frontmatter["in"]["project.demo"]
        self.assertEqual(given, "n7c1")
        self.assertEqual(find_block(page, made).text, "Book the *small* room")
        self.assertEqual([b.text for b in page.blocks], [b.text for b in self.page.blocks])

    def test_the_line_is_found_again_when_it_moved(self) -> None:
        act = self.suggest({"project.demo": [self.span("small"), self.span("tape")]})
        write_page(self.path, self.page.frontmatter, "- A new first line\n" + self.page.body.lstrip("\n"))
        apply_act(act)
        page = read_page(self.path)
        self.assertEqual([find_block(page, i).text for i in page.frontmatter["in"]["project.demo"]],
                         ["Book the *small* room", "Buy tape"])

    def test_a_line_that_is_gone_or_there_twice_is_stale(self) -> None:
        act = self.suggest({"project.demo": [self.span("tape")]})
        for body in (self.page.body.replace("Buy tape", "Buy glue"),
                     "- Buy tape\n- one more\n- Buy tape\n"):
            write_page(self.path, self.page.frontmatter, body)
            with self.assertRaisesRegex(ValueError, "stale act"):
                apply_act(act)
            self.assertNotIn("in", read_page(self.path).frontmatter)

    def test_a_whole_page_can_be_placed(self) -> None:
        self.assertEqual(self.suggest(["project.demo"])["after"], ["project.demo"])
        self.assertEqual(self.suggest({"project.demo": "all"})["after"], {"project.demo": "all"})

    def test_what_could_never_be_accepted_is_refused_with_the_reason(self) -> None:
        for after, at, extra, reason in (
            ({"project.demo": ["n7c1"]}, f"{NOW}#about", {}, "its `in`"),
            ({"project.nowhere": ["n7c1"]}, f"{NOW}#in", {}, "no context 'project.nowhere'"),
            ({"project.demo": ["zzzz"]}, f"{NOW}#in", {}, "no block \\^zzzz"),
            ({"project.demo": ["the first line"]}, f"{NOW}#in", {}, "by its id"),
            ({"project.demo": [":9000-9010"]}, f"{NOW}#in", {}, "no block at"),
            ("project.demo", f"{NOW}#in", {}, "whole new `in`"),
            (["project.demo"], f"{NOW}#in", {"before": ["project.club"]}, "before is not"),
            ("Ask Lin twice", f"{NOW}#^n7c1", {"before": "Ask Bo"}, "Ask Lin about the demo date"),
        ):
            with self.subTest(after=after, at=at), self.assertRaisesRegex(InvalidAct, reason):
                self.suggest(after, at, **extra)

    def test_before_is_filled_in(self) -> None:
        self.assertEqual(self.suggest("Ask Lin about the date", f"{NOW}#^n7c1")["before"], "Ask Lin about the demo date")
        self.assertEqual(self.suggest(["project.demo"], f"{NOTES}#in")["before"], read_page(self.principal_root / "items/pages/demo-notes.md").frontmatter["in"])


class OldLayoutTest(RootTestCase):
    layout = "v0"

    def test_nothing_is_checked_there(self) -> None:
        act = {"op": "edit", "at": f"{NOW}#about", "before": None, "after": {"project.demo": ["n7c1"]}}
        made = record_act({"actor": "jah", "via": "codex", "op": "suggest", "at": act["at"], "why": "x", "act": act})
        self.assertEqual(made.fields["act"], act)
