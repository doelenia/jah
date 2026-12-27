"""Tests for pages.lib on the shared fixture, in the layout `JAH_TEST_LAYOUT` selects (and the writer's
markdown fixtures, read-only). `LinksTest` and `OldLayoutLinksTest` pick their layout.
"""

from __future__ import annotations

import re
import unittest
from datetime import date
from pathlib import Path

import yaml

from fixtures import SYSTEM_DIR, RootTestCase, selected_layout

from activity.model import Act, validate_act
from addresses.grammar import parse_address
from pages.lib import (
    about_map,
    apply_act,
    diff_blocks,
    ensure_block_id,
    is_now,
    now_id,
    page_dirs,
    page_from_text,
    page_path,
    parse_blocks,
    read_page,
    write_page,
)

WRITER_FIXTURES = SYSTEM_DIR / "interface" / "web" / "src" / "markdown" / "fixtures"

# Each layout's places, from the principal root. `in` is the page's contexts (`about` before the switch).
PLACES = {
    "v0": {"issue": "personal/pages/issue-0-thoughts.md", "now": "personal/now/2026-12-22.md",
           "notes": "projects/demo/pages/demo-notes.md", "pages": "personal/pages",
           "readme": "types/page/README.md", "in": "about",
           "page_dirs": ["personal/now", "personal/pages", "projects/demo/pages"],
           "new": {"page.now-2026-12-23": "personal/now/2026-12-23.md", "page.brand-new": "personal/pages/brand-new.md"}},
    "v1": {"issue": "items/pages/issue-0-thoughts.md", "now": "items/pages/now-2026-12-22.md",
           "notes": "items/pages/demo-notes.md", "pages": "items/pages",
           "readme": "setup/types/page/README.md", "in": "in",
           "page_dirs": ["items/pages"],
           "new": {"page.now-2026-12-23": "items/pages/now-2026-12-23.md", "page.brand-new": "items/pages/brand-new.md"}},
}
P = PLACES[selected_layout()]
IN = P["in"]


def readme_sample(principal_root: Path) -> str:
    """The file-format sample from the page type's README, as written there."""
    text = (principal_root / P["readme"]).read_text(encoding="utf-8")
    match = re.search(r"```markdown\n(.*?)```", text, re.S)
    assert match, "the page README has a ```markdown sample"
    return match.group(1)


def shape(page) -> list[tuple]:
    return [(b.index, b.kind, b.depth, b.parent, b.checked, b.level, b.block_id, b.text) for b in page.blocks]


def as_act(fields: dict) -> Act:
    rest = {k: v for k, v in fields.items() if k != "op"}
    return Act(id="2026-12-22.99", t="2026-12-22T18:00:00-03:00", actor="external", via="file", op=fields["op"],
               fields=rest)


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
        path = self.principal_root / P["pages"] / "readme-sample.md"
        path.write_text(sample, encoding="utf-8")
        page = read_page(path)
        write_page(path, page.frontmatter, page.body)
        self.assertEqual(path.read_bytes(), sample.encode("utf-8"))
        # A fresh file (nothing to keep) is written the same way for this frontmatter.
        fresh = self.principal_root / P["pages"] / "fresh.md"
        write_page(fresh, page.frontmatter, page.body)
        self.assertEqual(read_page(fresh).frontmatter, page.frontmatter)
        self.assertEqual(read_page(fresh).body, page.body)

    def test_fixture_pages_write_back_unchanged(self) -> None:
        for rel in (P["issue"], P["now"], P["notes"]):
            with self.subTest(page=rel):
                path = self.principal_root / rel
                before = path.read_bytes()
                page = read_page(path)
                write_page(path, page.frontmatter, page.body)
                self.assertEqual(path.read_bytes(), before)

    def test_now_title_stays_a_string(self) -> None:
        page = read_page(self.principal_root / P["now"])
        self.assertEqual(page.frontmatter["title"], "2026-12-22")
        self.assertEqual([b.block_id for b in page.blocks], ["n7c1", "n8d2"])

    def test_writer_fixtures_round_trip(self) -> None:
        if not WRITER_FIXTURES.is_dir():
            self.skipTest("the writer's markdown fixtures are not in this checkout")
        files = sorted(WRITER_FIXTURES.glob("*.md"))
        self.assertTrue(files)
        for source in files:
            with self.subTest(fixture=source.name):
                path = self.principal_root / P["pages"] / source.name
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
        path = self.principal_root / P["issue"]
        before = path.read_text(encoding="utf-8")
        page = read_page(path)
        frontmatter = dict(page.frontmatter, title="Issue 0 — notes")
        write_page(path, frontmatter, page.body)
        after = path.read_text(encoding="utf-8")
        self.assertEqual(after, before.replace("title: Issue 0 — thoughts", "title: Issue 0 — notes"))

    def test_comments_survive_a_frontmatter_change(self) -> None:
        if not WRITER_FIXTURES.is_dir():
            self.skipTest("the writer's markdown fixtures are not in this checkout")
        path = self.principal_root / P["pages"] / "foreign-style.md"
        path.write_bytes((WRITER_FIXTURES / "foreign-style.md").read_bytes())
        page = read_page(path)
        write_page(path, dict(page.frontmatter, **{IN: {"project.demo": "all"}}), page.body)
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n# A comment the writer keeps.\nid: page.foreign-style\n"))
        self.assertIn('title: "Written elsewhere"\n', text)
        self.assertIn(f"{IN}:\n  project.demo: all\n---\n", text)
        self.assertEqual(read_page(path).body, page.body)

    def test_about_map_reads_in(self) -> None:
        pr = self.principal_root
        self.assertEqual(about_map(read_page(pr / P["issue"])), {"project.demo": ["k3f9"]})
        self.assertEqual(about_map(read_page(pr / P["notes"])), {"project.demo": "all"})
        self.assertEqual(about_map(read_page(pr / P["now"])), {})
        # `in` may be a list (each context whole), and it wins over `about`.
        self.assertEqual(about_map(page_from_text("---\nid: page.x\nin: [project.demo, project.club]\n---\n")),
                         {"project.demo": "all", "project.club": "all"})
        self.assertEqual(about_map(page_from_text("---\nid: page.x\nin: project.demo\nabout: {project.club: all}\n---\n")),
                         {"project.demo": "all"})
        # `about` is the old layout's field only.
        only_about = page_from_text("---\nid: page.x\nabout: {project.demo: all}\n---\n")
        self.assertEqual(about_map(only_about), {"project.demo": "all"} if IN == "about" else {})

    def test_page_dirs(self) -> None:
        rels = [p.relative_to(self.principal_root).as_posix() for p in page_dirs()]
        self.assertEqual(rels, P["page_dirs"])


class BlockIdTest(RootTestCase):
    def test_a_block_earns_an_id_at_the_end_of_its_line(self) -> None:
        page = read_page(self.principal_root / P["notes"])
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
        page = read_page(self.principal_root / P["notes"])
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


class DiffTest(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.principal_root / P["notes"]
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
        self.assertEqual(acts, [{"op": "move", "at": P["notes"] + "#^bbbb", "before": 2, "after": 5}])

    def test_indenting_an_item_is_a_move_with_depths(self) -> None:
        new = self.text.replace("- Collect feedback after the walk ^d3b4", "- Collect feedback after the walk ^d3b4")
        new = new.replace("\n  - time each step ^e5f6", "\n    - time each step ^e5f6")
        acts = diff_blocks(self.before, self.after(new))
        self.assertEqual(acts, [{"op": "move", "at": "page.demo-notes#^e5f6", "before": 5, "after": 5,
                                 "depth_before": 1, "depth_after": 2}])

    def test_a_ticked_box_is_an_edit_of_the_line(self) -> None:
        path = self.principal_root / P["issue"]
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
            {"op": "edit", "at": f"page.demo-notes#{IN}", "before": {"project.demo": "all"},
             "after": {"project.demo": ["d1a2"]}},
        ])
        self.check_valid(acts)

    def test_a_new_page_is_a_create_and_inserts(self) -> None:
        acts = diff_blocks(None, self.before)
        self.assertEqual(acts[0], {"op": "create", "at": "page.demo-notes", "after": {
            "type": "page", "title": "Demo notes", "created": "2026-12-20T15:30-03:00", IN: {"project.demo": "all"}}})
        self.assertEqual([a["op"] for a in acts[1:]], ["insert"] * len(self.before.blocks))
        self.assertEqual(acts[2]["at"], "page.demo-notes#^d3b4")
        self.check_valid(acts)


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
        rel = P["notes"]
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
        rel = P["issue"]
        base = (self.principal_root / rel).read_text(encoding="utf-8")
        for name, new_text in {
            "tick": base.replace("> - [ ] ask about the date", "> - [x] ask about the date"),
            "edit": base.replace("already act on a conviction.", "already act on what they believe."),
            "insert": base.replace("> - [x] draft the thesis line\n", "> - [x] draft the thesis line\n> - [ ] send it\n"),
        }.items():
            with self.subTest(change=name):
                self.round_trip(rel, base, new_text)

    def test_an_accepted_suggestion_changes_only_its_block(self) -> None:
        path = self.principal_root / P["issue"]
        before = path.read_text(encoding="utf-8")
        # The shape of the record's suggestion 2026-12-22.9.
        apply_act({"op": "edit", "at": "page.issue-0-thoughts#^k3f9", "before": "a trajectory, not a description",
                   "after": "a trajectory, not a subject description"})
        self.assertEqual(path.read_text(encoding="utf-8"),
                         before.replace("not a description ^k3f9", "not a subject description ^k3f9"))

    def test_an_in_suggestion_sets_the_field(self) -> None:
        path = self.principal_root / P["now"]
        before = path.read_text(encoding="utf-8")
        # The shape of the record's suggestion 2026-12-22.8.
        apply_act({"op": "edit", "at": f"page.now-2026-12-22#{IN}", "before": None, "after": {"project.demo": ["n7c1"]}})
        page = read_page(path)
        self.assertEqual(page.frontmatter[IN], {"project.demo": ["n7c1"]})
        self.assertEqual(page.frontmatter["title"], "2026-12-22")
        self.assertTrue(path.read_text(encoding="utf-8").startswith(before.split("---\n")[0] + "---\nid: page.now-2026-12-22\n"))
        self.assertIn('title: "2026-12-22"\n', path.read_text(encoding="utf-8"))
        self.assertTrue(path.read_text(encoding="utf-8").endswith(before.split("---\n", 2)[2]))

    def test_a_stale_act_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            apply_act({"op": "edit", "at": "page.issue-0-thoughts#^k3f9", "before": "something else", "after": "x"})
        with self.assertRaises(ValueError):
            apply_act({"op": "edit", "at": f"page.issue-0-thoughts#{IN}", "before": None, "after": {"project.demo": "all"}})
        with self.assertRaises(LookupError):
            apply_act({"op": "edit", "at": "page.issue-0-thoughts#^zzzz", "before": None, "after": "x"})

    def test_rename(self) -> None:
        apply_act({"op": "rename", "at": "page.demo-notes", "before": "Demo notes", "after": "Demo walk"})
        self.assertEqual(read_page(self.principal_root / P["notes"]).frontmatter["title"], "Demo walk")


class WherePagesLiveTest(RootTestCase):
    def test_now_ids(self) -> None:
        self.assertEqual(now_id(), "page.now-2026-12-22")  # by env.now()
        self.assertEqual(now_id(date(2026, 1, 2)), "page.now-2026-01-02")
        self.assertTrue(is_now("page.now-2026-12-22"))
        self.assertFalse(is_now("page.demo-notes"))
        self.assertFalse(is_now("page.now-"))
        self.assertFalse(is_now(None))

    def test_page_path(self) -> None:
        rel = lambda path: path.relative_to(self.principal_root).as_posix()  # noqa: E731
        self.assertEqual(rel(page_path("page.now-2026-12-22")), P["now"])
        self.assertEqual(rel(page_path("page.demo-notes")), P["notes"])
        for page_id, expected in P["new"].items():
            with self.subTest(page=page_id):
                self.assertEqual(rel(page_path(page_id)), expected)
        with self.assertRaises(ValueError):
            page_path("context.demo")


def _items(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _listed(path: Path, page_id: str) -> list[dict]:
    return [e for e in _items(path).get("pages", []) if e["id"] == page_id]


class LinksTest(RootTestCase):
    """A page write that creates a page or changes its `in` rebuilds the contexts' items.yaml (new layout)."""

    layout = "v1"

    def setUp(self) -> None:
        super().setUp()
        import layout

        self.layout_module = layout
        self.demo = self.principal_root / "projects/demo/items.yaml"
        self.club = self.principal_root / "projects/demo/program/projects/club/items.yaml"
        self.personal = self.principal_root / "personal/items.yaml"

    def assert_current(self) -> None:
        self.assertEqual(self.layout_module.stale_items(), [])

    def test_a_new_page_is_listed_in_its_context(self) -> None:
        path = page_path("page.brand-new")
        write_page(path, {"id": "page.brand-new", "type": "page", "title": "Brand new", "in": ["project.demo"]}, "- one\n")
        self.assertEqual(_listed(self.demo, "page.brand-new"),
                         [{"id": "page.brand-new", "path": "items/pages/brand-new.md", "title": "Brand new"}])
        self.assert_current()

    def test_a_new_page_with_no_in_is_listed_in_personal(self) -> None:
        path = page_path("page.loose")
        write_page(path, {"id": "page.loose", "type": "page", "title": "Loose"}, "- one\n")
        self.assertEqual(len(_listed(self.personal, "page.loose")), 1)
        self.assertEqual(_listed(self.demo, "page.loose"), [])
        self.assert_current()

    def test_changing_in_moves_the_listing(self) -> None:
        path = self.principal_root / "items/pages/demo-notes.md"
        page = read_page(path)
        write_page(path, dict(page.frontmatter, **{"in": {"project.club": "all"}}), page.body)
        self.assertEqual(_listed(self.demo, "page.demo-notes"), [])
        self.assertEqual(len(_listed(self.club, "page.demo-notes")), 1)
        self.assert_current()

    def test_an_accepted_in_suggestion_moves_the_listing(self) -> None:
        apply_act({"op": "edit", "at": "page.now-2026-12-22#in", "before": None, "after": {"project.demo": ["n7c1"]}})
        self.assertEqual(len(_listed(self.demo, "page.now-2026-12-22")), 1)
        self.assertEqual(_listed(self.personal, "page.now-2026-12-22"), [])
        self.assert_current()

    def test_a_new_title_is_relisted(self) -> None:
        apply_act({"op": "rename", "at": "page.demo-notes", "before": "Demo notes", "after": "Demo walk"})
        self.assertEqual(_listed(self.demo, "page.demo-notes")[0]["title"], "Demo walk")
        self.assert_current()

    def test_a_body_change_leaves_items_yaml_alone(self) -> None:
        before = {path: path.read_bytes() for path in (self.demo, self.club, self.personal)}
        path = self.principal_root / "items/pages/demo-notes.md"
        page = read_page(path)
        write_page(path, page.frontmatter, page.body + "- one more\n")
        self.assertEqual({path: path.read_bytes() for path in before}, before)

    def test_a_page_outside_the_principals_tree_touches_nothing(self) -> None:
        before = {path: path.read_bytes() for path in (self.demo, self.club, self.personal)}
        outside = self.root / "elsewhere" / "loose.md"
        write_page(outside, {"id": "page.outside", "type": "page", "in": ["project.demo"]}, "- x\n")
        self.assertTrue(outside.is_file())
        self.assertEqual({path: path.read_bytes() for path in before}, before)


class OldLayoutLinksTest(RootTestCase):
    """The old layout has no items.yaml: a page write writes none."""

    layout = "v0"

    def test_no_items_yaml_is_written(self) -> None:
        write_page(page_path("page.brand-new"), {"id": "page.brand-new", "type": "page", "about": {"project.demo": "all"}},
                   "- one\n")
        self.assertEqual(sorted(self.principal_root.rglob("items.yaml")), [])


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
