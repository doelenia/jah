"""Tests for pages.lib on the shared fixture (and the writer's markdown fixtures, read-only)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from fixtures import SYSTEM_DIR, RootTestCase, old_layout_only

from activity.model import Act, validate_act
from addresses.grammar import parse_address
from pages.lib import (
    about_map,
    apply_act,
    diff_blocks,
    ensure_block_id,
    page_dirs,
    page_from_text,
    parse_blocks,
    read_page,
    write_page,
)

WRITER_FIXTURES = SYSTEM_DIR / "interface" / "web" / "src" / "markdown" / "fixtures"


def readme_sample(principal_root: Path) -> str:
    """The file-format sample from the page type's README, as written there."""
    text = (principal_root / "types" / "page" / "README.md").read_text(encoding="utf-8")
    match = re.search(r"```markdown\n(.*?)```", text, re.S)
    assert match, "the page README has a ```markdown sample"
    return match.group(1)


def shape(page) -> list[tuple]:
    return [(b.index, b.kind, b.depth, b.parent, b.checked, b.level, b.block_id, b.text) for b in page.blocks]


def as_act(fields: dict) -> Act:
    rest = {k: v for k, v in fields.items() if k != "op"}
    return Act(id="2026-12-22.99", t="2026-12-22T18:00:00-03:00", actor="external", via="file", op=fields["op"],
               fields=rest)


@old_layout_only
class FormatTest(RootTestCase):
    def test_readme_sample_parses_into_the_right_blocks(self) -> None:
        page = page_from_text(readme_sample(self.principal_root))
        self.assertEqual(page.id, "page.issue-0-thoughts")
        self.assertEqual(page.frontmatter["title"], "Issue 0 — thoughts")
        self.assertEqual(page.frontmatter["created"], "2026-12-21T10:02-03:00")
        self.assertEqual(shape(page), [
            (0, "heading", 0, None, None, 1, None, "Who the call is for"),
            (1, "callout", 0, None, None, None, None, "💡"),
            (2, "paragraph", 1, 1, None, None, None, "The call is for people who already act on a conviction."),
            (3, "todo", 1, 1, False, None, None, "ask about the date"),
            (4, "todo", 1, 1, True, None, None, "draft the thesis line"),
            (5, "bullet", 0, None, None, None, None, "Thesis"),
            (6, "bullet", 1, 5, None, None, "k3f9", "a trajectory, not a description"),
            (7, "bullet", 1, 5, None, None, None, "invites everyone's own story"),
            (8, "paragraph", 0, None, None, None, None,
             "See [Demo context](jah:context.demo) and [the earlier draft](https://example.com/draft)."),
            (9, "paragraph", 0, None, None, None, None, "![whiteboard after the call](files/2026-12/9f2c1a.png)"),
        ])

    def test_readme_sample_writes_back_unchanged(self) -> None:
        sample = readme_sample(self.principal_root)
        path = self.principal_root / "personal" / "pages" / "readme-sample.md"
        path.write_text(sample, encoding="utf-8")
        page = read_page(path)
        write_page(path, page.frontmatter, page.body)
        self.assertEqual(path.read_bytes(), sample.encode("utf-8"))
        # A fresh file (nothing to keep) is written the same way for this frontmatter.
        fresh = self.principal_root / "personal" / "pages" / "fresh.md"
        write_page(fresh, page.frontmatter, page.body)
        self.assertEqual(read_page(fresh).frontmatter, page.frontmatter)
        self.assertEqual(read_page(fresh).body, page.body)

    def test_fixture_pages_write_back_unchanged(self) -> None:
        for rel in ("personal/pages/issue-0-thoughts.md", "personal/now/2026-12-22.md",
                    "projects/demo/pages/demo-notes.md"):
            with self.subTest(page=rel):
                path = self.principal_root / rel
                before = path.read_bytes()
                page = read_page(path)
                write_page(path, page.frontmatter, page.body)
                self.assertEqual(path.read_bytes(), before)

    def test_now_title_stays_a_string(self) -> None:
        page = read_page(self.principal_root / "personal" / "now" / "2026-12-22.md")
        self.assertEqual(page.frontmatter["title"], "2026-12-22")
        self.assertEqual([b.block_id for b in page.blocks], ["n7c1", "n8d2"])

    def test_writer_fixtures_round_trip(self) -> None:
        if not WRITER_FIXTURES.is_dir():
            self.skipTest("the writer's markdown fixtures are not in this checkout")
        files = sorted(WRITER_FIXTURES.glob("*.md"))
        self.assertTrue(files)
        for source in files:
            with self.subTest(fixture=source.name):
                path = self.principal_root / "personal" / "pages" / source.name
                path.write_bytes(source.read_bytes())
                page = read_page(path)
                write_page(path, page.frontmatter, page.body)
                self.assertEqual(path.read_bytes(), source.read_bytes())

    def test_writer_fixture_shapes(self) -> None:
        if not WRITER_FIXTURES.is_dir():
            self.skipTest("the writer's markdown fixtures are not in this checkout")
        page = read_page(WRITER_FIXTURES / "block-ids.md")
        ids = {b.text: b.block_id for b in page.blocks}
        self.assertEqual(ids["A heading with an id"], "h3ad")
        self.assertEqual(ids["a checklist item with an id"], "t4sk")
        self.assertIsNone(ids[next(t for t in ids if t.startswith("A caret mid-line"))])
        callouts = read_page(WRITER_FIXTURES / "callout-blocks.md")
        warn = next(b for b in callouts.blocks if b.block_id == "w4rn")
        self.assertEqual((warn.kind, warn.text), ("callout", "⚠️"))
        inside = [b for b in callouts.blocks if b.parent == warn.index]
        self.assertEqual([b.kind for b in inside], ["paragraph", "paragraph"])
        deep = read_page(WRITER_FIXTURES / "lists-four-deep.md")
        self.assertEqual(max(b.depth for b in deep.blocks), 3)
        foreign = read_page(WRITER_FIXTURES / "foreign-style.md")
        kinds = [b.kind for b in foreign.blocks]
        self.assertEqual(kinds[0], "heading")
        self.assertIn("raw", kinds)
        self.assertEqual(kinds.count("code"), 2)

    def test_changed_frontmatter_rewrites_only_that_key(self) -> None:
        path = self.principal_root / "personal" / "pages" / "issue-0-thoughts.md"
        before = path.read_text(encoding="utf-8")
        page = read_page(path)
        frontmatter = dict(page.frontmatter, title="Issue 0 — notes")
        write_page(path, frontmatter, page.body)
        after = path.read_text(encoding="utf-8")
        self.assertEqual(after, before.replace("title: Issue 0 — thoughts", "title: Issue 0 — notes"))

    def test_comments_survive_a_frontmatter_change(self) -> None:
        if not WRITER_FIXTURES.is_dir():
            self.skipTest("the writer's markdown fixtures are not in this checkout")
        path = self.principal_root / "personal" / "pages" / "foreign-style.md"
        path.write_bytes((WRITER_FIXTURES / "foreign-style.md").read_bytes())
        page = read_page(path)
        write_page(path, dict(page.frontmatter, about={"project.demo": "all"}), page.body)
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n# A comment the writer keeps.\nid: page.foreign-style\n"))
        self.assertIn('title: "Written elsewhere"\n', text)
        self.assertIn("about:\n  project.demo: all\n---\n", text)
        self.assertEqual(read_page(path).body, page.body)

    def test_about_map(self) -> None:
        pr = self.principal_root
        self.assertEqual(about_map(read_page(pr / "personal/pages/issue-0-thoughts.md")), {"project.demo": ["k3f9"]})
        self.assertEqual(about_map(read_page(pr / "projects/demo/pages/demo-notes.md")), {"project.demo": "all"})
        self.assertEqual(about_map(read_page(pr / "personal/now/2026-12-22.md")), {})

    def test_page_dirs(self) -> None:
        rels = [p.relative_to(self.principal_root).as_posix() for p in page_dirs()]
        self.assertEqual(rels, ["personal/now", "personal/pages", "projects/demo/pages"])


@old_layout_only
class BlockIdTest(RootTestCase):
    def test_a_block_earns_an_id_at_the_end_of_its_line(self) -> None:
        page = read_page(self.principal_root / "projects/demo/pages/demo-notes.md")
        open_item = next(b for b in page.blocks if b.text == "open a page in the writer")
        body, block_id = ensure_block_id(page, open_item.index)
        self.assertRegex(block_id, r"^[a-z0-9]{4}$")
        self.assertNotIn(block_id, {"d1a2", "d3b4", "e5f6"})
        self.assertIn(f"  - open a page in the writer ^{block_id}\n", body)
        self.assertEqual(body.replace(f" ^{block_id}", ""), page.body)
        again = page_from_text("---\nid: page.demo-notes\n---\n" + body)
        self.assertEqual(again.blocks[open_item.index].block_id, block_id)
        self.assertEqual(again.blocks[open_item.index].text, "open a page in the writer")

    def test_a_block_with_an_id_keeps_it(self) -> None:
        page = read_page(self.principal_root / "projects/demo/pages/demo-notes.md")
        index = next(b.index for b in page.blocks if b.block_id == "d1a2")
        self.assertEqual(ensure_block_id(page, index), (page.body, "d1a2"))

    def test_callouts_and_headings_take_ids_and_code_does_not(self) -> None:
        page = page_from_text("# Title\n\n> [!callout] 💡\n> inside\n\n```\ncode\n```\n")
        body, cid = ensure_block_id(page, 1)
        self.assertIn(f"> [!callout] 💡 ^{cid}\n", body)
        body, hid = ensure_block_id(page, 0)
        self.assertTrue(body.startswith(f"# Title ^{hid}\n"))
        self.assertEqual(page_from_text(body).blocks[0].block_id, hid)
        with self.assertRaises(ValueError):
            ensure_block_id(page, 3)
        with self.assertRaises(IndexError):
            ensure_block_id(page, 9)


@old_layout_only
class DiffTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.principal_root / "projects/demo/pages/demo-notes.md"
        self.text = self.path.read_text(encoding="utf-8")
        self.before = read_page(self.path)

    def after(self, text: str):
        return page_from_text(text, self.path)

    def check_valid(self, acts: list[dict]) -> None:
        for fields in acts:
            self.assertEqual(validate_act(as_act(fields)), [], fields)

    def test_no_change_no_acts(self) -> None:
        self.assertEqual(diff_blocks(self.before, self.after(self.text)), [])

    def test_a_changed_line_is_one_edit(self) -> None:
        acts = diff_blocks(self.before, self.after(self.text.replace("Outline the demo flow", "Outline the demo flow, step by step")))
        self.assertEqual(acts, [{"op": "edit", "at": "page.demo-notes#^d1a2", "before": "Outline the demo flow",
                                 "after": "Outline the demo flow, step by step"}])
        self.check_valid(acts)

    def test_a_changed_line_without_an_id_is_one_edit_by_range(self) -> None:
        new_text = self.text.replace("accept a suggestion", "accept a suggestion from Jah")
        after = self.after(new_text)
        acts = diff_blocks(self.before, after)
        self.assertEqual(len(acts), 1)
        act = acts[0]
        self.assertEqual((act["op"], act["before"], act["after"]), ("edit", "accept a suggestion", "accept a suggestion from Jah"))
        address = parse_address(act["at"])
        self.assertEqual(address.target, "page.demo-notes")
        self.assertEqual(after.body[address.start:address.end], "  - accept a suggestion from Jah")
        self.check_valid(acts)

    def test_a_dragged_block_is_one_move(self) -> None:
        moved = self.text.replace("- Collect feedback after the walk ^d3b4\n", "") + "- Collect feedback after the walk ^d3b4\n"
        acts = diff_blocks(self.before, self.after(moved))
        self.assertEqual(acts, [{"op": "move", "at": "page.demo-notes#^d3b4", "before": 1, "after": 5}])
        self.check_valid(acts)

    def test_the_fixture_move_has_the_fixtures_shape(self) -> None:
        # The record's 2026-12-21.16: d3b4 dragged from index 4 to index 1.
        head = self.text.split("# Demo notes")[0]
        old = head + "# Demo notes\n\n- Outline the demo flow ^d1a2\n  - open a page in the writer\n  - accept a suggestion\n- Collect feedback after the walk ^d3b4\n"
        new = head + "# Demo notes\n\n- Collect feedback after the walk ^d3b4\n- Outline the demo flow ^d1a2\n  - open a page in the writer\n  - accept a suggestion\n"
        acts = diff_blocks(self.after(old), self.after(new))
        self.assertEqual(acts, [{"op": "move", "at": "page.demo-notes#^d3b4", "before": 4, "after": 1}])

    def test_a_block_without_an_id_dragged_is_one_move(self) -> None:
        old = "- one\n- two\n- three\n- four\n"
        new = "- two\n- three\n- four\n- one\n"
        acts = diff_blocks(self.after(old), self.after(new))
        self.assertEqual(len(acts), 1)
        self.assertEqual((acts[0]["op"], acts[0]["before"], acts[0]["after"]), ("move", 0, 3))

    def test_an_item_dragged_with_its_children_is_one_move(self) -> None:
        old = "- one\n  - two\n    - three\n    - three b\n- one again\n  - other\n"
        new = "- one\n- one again\n  - other\n  - two\n    - three\n    - three b\n"
        acts = diff_blocks(self.after(old), self.after(new))
        self.assertEqual(len(acts), 1, acts)
        self.assertEqual((acts[0]["op"], acts[0]["before"], acts[0]["after"]), ("move", 1, 3))
        self.assertNotIn("depth_before", acts[0])

    def test_an_item_dragged_without_its_children_is_one_move(self) -> None:
        old = "- a\n  - a1\n- b ^bbbb\n  - b1\n  - b2\n- c\n"
        new = "- a\n  - a1\n  - b1\n  - b2\n- c\n- b ^bbbb\n"
        acts = diff_blocks(self.after(old), self.after(new))
        self.assertEqual(acts, [{"op": "move", "at": "projects/demo/pages/demo-notes.md#^bbbb", "before": 2, "after": 5}])

    def test_indenting_an_item_is_a_move_with_depths(self) -> None:
        new = self.text.replace("- Collect feedback after the walk ^d3b4", "- Collect feedback after the walk ^d3b4")
        new = new.replace("\n  - time each step ^e5f6", "\n    - time each step ^e5f6")
        acts = diff_blocks(self.before, self.after(new))
        self.assertEqual(acts, [{"op": "move", "at": "page.demo-notes#^e5f6", "before": 5, "after": 5,
                                 "depth_before": 1, "depth_after": 2}])

    def test_a_ticked_box_is_an_edit_of_the_line(self) -> None:
        path = self.principal_root / "personal/pages/issue-0-thoughts.md"
        old = read_page(path)
        new = page_from_text(path.read_text(encoding="utf-8").replace("> - [ ] ask about the date", "> - [x] ask about the date"), path)
        acts = diff_blocks(old, new)
        self.assertEqual(len(acts), 1)
        self.assertEqual((acts[0]["op"], acts[0]["before"], acts[0]["after"]),
                         ("edit", "- [ ] ask about the date", "- [x] ask about the date"))

    def test_insert_and_delete(self) -> None:
        new = self.text.replace("  - accept a suggestion\n", "  - accept a suggestion\n  - write the summary\n")
        new = new.replace("# Demo notes\n", "# Demo notes, draft\n")
        acts = diff_blocks(self.before, self.after(new))
        self.assertEqual([a["op"] for a in acts], ["edit", "insert"])
        insert = acts[1]
        self.assertEqual((insert["after"], insert["index"], insert["depth"], insert["md"]),
                         ("write the summary", 5, 1, "- write the summary"))
        self.check_valid(acts)
        gone = self.text.replace("  - open a page in the writer\n", "")
        acts = diff_blocks(self.before, self.after(gone))
        self.assertEqual(len(acts), 1)
        self.assertEqual((acts[0]["op"], acts[0]["before"], acts[0]["index"]), ("delete", "open a page in the writer", 3))
        address = parse_address(acts[0]["at"])
        self.assertEqual(self.before.body[address.start:address.end], "  - open a page in the writer")
        self.check_valid(acts)

    def test_frontmatter_changes(self) -> None:
        new = self.text.replace("title: Demo notes", "title: Demo walk notes").replace("  project.demo: all", "  project.demo: [d1a2]")
        acts = diff_blocks(self.before, self.after(new))
        self.assertEqual(acts, [
            {"op": "rename", "at": "page.demo-notes", "before": "Demo notes", "after": "Demo walk notes"},
            {"op": "edit", "at": "page.demo-notes#about", "before": {"project.demo": "all"},
             "after": {"project.demo": ["d1a2"]}},
        ])
        self.check_valid(acts)

    def test_a_new_page_is_a_create_and_inserts(self) -> None:
        acts = diff_blocks(None, self.before)
        self.assertEqual(acts[0], {"op": "create", "at": "page.demo-notes", "after": {
            "type": "page", "title": "Demo notes", "created": "2026-12-20T15:30-03:00", "about": {"project.demo": "all"}}})
        self.assertEqual([a["op"] for a in acts[1:]], ["insert"] * len(self.before.blocks))
        self.assertEqual(acts[2]["at"], "page.demo-notes#^d3b4")
        self.check_valid(acts)


@old_layout_only
class ApplyTest(RootTestCase):
    """Applying the one act a change makes turns the old page into the new one."""

    def round_trip(self, rel: str, old_text: str, new_text: str) -> list[dict]:
        path = self.principal_root / rel
        path.write_text(old_text, encoding="utf-8")
        acts = diff_blocks(read_page(path), page_from_text(new_text, path))
        self.assertEqual(len(acts), 1, acts)
        apply_act(as_act(acts[0]))
        self.assertEqual(path.read_text(encoding="utf-8"), new_text)
        return acts

    def test_round_trips(self) -> None:
        rel = "projects/demo/pages/demo-notes.md"
        base = (self.principal_root / rel).read_text(encoding="utf-8")
        cases = {
            "edit with id": base.replace("Outline the demo flow", "Outline the whole demo"),
            "edit by range": base.replace("accept a suggestion", "accept one suggestion"),
            "insert in a list": base.replace("  - accept a suggestion\n", "  - accept a suggestion\n  - write it up\n"),
            "insert a paragraph": base + "\nA closing thought.\n",
            "delete": base.replace("  - open a page in the writer\n", ""),
            "move": base.replace("- Collect feedback after the walk ^d3b4\n", "") + "- Collect feedback after the walk ^d3b4\n",
            "indent": base.replace("\n  - time each step ^e5f6", "\n    - time each step ^e5f6"),
            "tick": base.replace("- Collect feedback", "- [ ] Collect feedback"),
        }
        for name, new_text in cases.items():
            with self.subTest(change=name):
                self.round_trip(rel, base, new_text)

    def test_round_trip_inside_a_callout(self) -> None:
        rel = "personal/pages/issue-0-thoughts.md"
        base = (self.principal_root / rel).read_text(encoding="utf-8")
        for name, new_text in {
            "tick": base.replace("> - [ ] ask about the date", "> - [x] ask about the date"),
            "edit": base.replace("already act on a conviction.", "already act on what they believe."),
            "insert": base.replace("> - [x] draft the thesis line\n", "> - [x] draft the thesis line\n> - [ ] send it\n"),
        }.items():
            with self.subTest(change=name):
                self.round_trip(rel, base, new_text)

    def test_an_accepted_suggestion_changes_only_its_block(self) -> None:
        path = self.principal_root / "personal/pages/issue-0-thoughts.md"
        before = path.read_text(encoding="utf-8")
        # The shape of the record's suggestion 2026-12-22.9.
        apply_act({"op": "edit", "at": "page.issue-0-thoughts#^k3f9", "before": "a trajectory, not a description",
                   "after": "a trajectory, not a subject description"})
        self.assertEqual(path.read_text(encoding="utf-8"),
                         before.replace("not a description ^k3f9", "not a subject description ^k3f9"))

    def test_an_about_suggestion_sets_the_field(self) -> None:
        path = self.principal_root / "personal/now/2026-12-22.md"
        before = path.read_text(encoding="utf-8")
        # The shape of the record's suggestion 2026-12-22.8.
        apply_act({"op": "edit", "at": "page.now-2026-12-22#about", "before": None, "after": {"project.demo": ["n7c1"]}})
        page = read_page(path)
        self.assertEqual(page.frontmatter["about"], {"project.demo": ["n7c1"]})
        self.assertEqual(page.frontmatter["title"], "2026-12-22")
        self.assertTrue(path.read_text(encoding="utf-8").startswith(before.split("---\n")[0] + "---\nid: page.now-2026-12-22\n"))
        self.assertIn('title: "2026-12-22"\n', path.read_text(encoding="utf-8"))
        self.assertTrue(path.read_text(encoding="utf-8").endswith(before.split("---\n", 2)[2]))

    def test_a_stale_act_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            apply_act({"op": "edit", "at": "page.issue-0-thoughts#^k3f9", "before": "something else", "after": "x"})
        with self.assertRaises(ValueError):
            apply_act({"op": "edit", "at": "page.issue-0-thoughts#about", "before": None, "after": {"project.demo": "all"}})
        with self.assertRaises(LookupError):
            apply_act({"op": "edit", "at": "page.issue-0-thoughts#^zzzz", "before": None, "after": "x"})

    def test_rename(self) -> None:
        apply_act({"op": "rename", "at": "page.demo-notes", "before": "Demo notes", "after": "Demo walk"})
        self.assertEqual(read_page(self.principal_root / "projects/demo/pages/demo-notes.md").frontmatter["title"], "Demo walk")


class ParseTest(unittest.TestCase):
    def test_lists_and_paragraphs(self) -> None:
        blocks = parse_blocks("para one\ncontinues\n\n1. first\n2. second\n   - nested\n\n- [x] done ^ab12\n")
        self.assertEqual([(b.kind, b.depth, b.text) for b in blocks], [
            ("paragraph", 0, "para one\ncontinues"),
            ("ordered", 0, "first"),
            ("ordered", 0, "second"),
            ("bullet", 1, "nested"),
            ("todo", 0, "done"),
        ])
        self.assertEqual(blocks[-1].block_id, "ab12")
        self.assertTrue(blocks[-1].checked)

    def test_setext_rule_and_fence(self) -> None:
        blocks = parse_blocks("Title\n=====\n\n---\n\n~~~\n- not a list\n~~~\n")
        self.assertEqual([(b.kind, b.level, b.text) for b in blocks],
                         [("heading", 1, "Title"), ("rule", None, ""), ("code", None, "- not a list")])

    def test_an_escaped_caret_is_not_an_id(self) -> None:
        blocks = parse_blocks("ends like an id \\^abcd\n")
        self.assertIsNone(blocks[0].block_id)


if __name__ == "__main__":
    unittest.main()
