from __future__ import annotations

import unittest

from addresses.grammar import (
    BLOCK_ID_RE,
    Address,
    format_address,
    is_instance_id,
    parse_address,
)


class ParseTest(unittest.TestCase):
    def test_instance_id_alone(self) -> None:
        self.assertEqual(parse_address("page.issue-0-thoughts"), Address("page.issue-0-thoughts"))

    def test_block_and_range(self) -> None:
        a = parse_address("page.issue-0-thoughts#^k3f9:2-12")
        self.assertEqual(a, Address("page.issue-0-thoughts", block="k3f9", start=2, end=12))

    def test_field_anchor(self) -> None:
        self.assertEqual(parse_address("page.issue-0-thoughts#about"), Address("page.issue-0-thoughts", field="about"))
        self.assertEqual(parse_address("session.demo.2026-12-22-001#in").field, "in")

    def test_path_target_with_range(self) -> None:
        a = parse_address("projects/jah/design/README.md:0-40")
        self.assertEqual(a, Address("projects/jah/design/README.md", start=0, end=40))

    def test_path_with_spaces_and_colon(self) -> None:
        self.assertEqual(parse_address("projects/a b/notes: draft.md").target, "projects/a b/notes: draft.md")

    def test_empty_range_is_a_caret(self) -> None:
        self.assertEqual(parse_address("context.demo:5-5"), Address("context.demo", start=5, end=5))

    def test_ids_that_look_like_dates(self) -> None:
        self.assertEqual(parse_address("session.2026-12-22-002").target, "session.2026-12-22-002")
        self.assertEqual(parse_address("page.now-2026-12-22#^n7c1").block, "n7c1")

    def test_invalid(self) -> None:
        for bad in (
            "",
            "#^k3f9",
            "page.x#^K3F9",  # uppercase
            "page.x#^k3f",  # three characters
            "page.x#^k3f99",  # five
            "page.x#",  # empty anchor
            "page.x#^",  # empty block id
            "page.x#a b",  # space in a field name
            "page.x#^k3f9#about",  # two anchors
            "page.x:12-2",  # end before start
            "/abs/path.md",
            "../outside.md",
            "projects/../../etc/passwd",
            " page.x",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_address(bad)

    def test_not_a_string(self) -> None:
        with self.assertRaises(ValueError):
            parse_address(None)  # type: ignore[arg-type]


class FormatTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        for text in (
            "page.issue-0-thoughts",
            "page.issue-0-thoughts#^k3f9",
            "page.issue-0-thoughts#^k3f9:2-12",
            "page.issue-0-thoughts#about",
            "page.issue-0-thoughts:0-100",
            "projects/jah/design/README.md",
            "personal/profile.md#title",
        ):
            with self.subTest(text=text):
                self.assertEqual(format_address(parse_address(text)), text)

    def test_parse_of_format(self) -> None:
        a = Address("context.demo", field="title", start=1, end=3)
        self.assertEqual(parse_address(format_address(a)), a)


class AddressTest(unittest.TestCase):
    def test_frozen(self) -> None:
        a = Address("context.demo")
        with self.assertRaises(AttributeError):
            a.target = "other"  # type: ignore[misc]

    def test_block_or_field_not_both(self) -> None:
        with self.assertRaises(ValueError):
            Address("page.x", block="k3f9", field="about")

    def test_range_needs_both_ends(self) -> None:
        with self.assertRaises(ValueError):
            Address("page.x", start=1)
        with self.assertRaises(ValueError):
            Address("page.x", end=1)

    def test_range_bounds(self) -> None:
        with self.assertRaises(ValueError):
            Address("page.x", start=-1, end=2)
        with self.assertRaises(ValueError):
            Address("page.x", start=True, end=2)  # type: ignore[arg-type]

    def test_target_may_not_end_in_a_range(self) -> None:
        with self.assertRaises(ValueError):
            Address("page.x:1-2")


class InstanceIdTest(unittest.TestCase):
    def test_ids(self) -> None:
        for target in (
            "page.issue-0-thoughts",
            "context.ausna",
            "session.2026-12-22-002",
            "workflow.jah.blog",
            "task.jah.dynamic_rule_following",
            "directory.projects.katakuchi",
            "interface.writer",
            "type_package.page",
            "ausna-issue.issue-0",
            "page.now-2026-12-22",
            "fellowship.山田.demo",
            "fellowship.zoë-müller.demo",
            "fellowship.zoe\u0308.demo",  # the same letter, written as two
            "page.नमस्ते",
        ):
            with self.subTest(target=target):
                self.assertTrue(is_instance_id(target))

    def test_paths(self) -> None:
        for target in (
            "projects/jah/design/README.md",
            "personal/profile.md",
            "registry.yaml",
            "instance.yaml",
            "README.md",
            "notes",
            "",
            "Page.x",
            "page.a b",
            "page.a#b",
            "page.a:1-2",
            "page.-a",
            "page.“quoted”",
            "山.demo",
        ):
            with self.subTest(target=target):
                self.assertFalse(is_instance_id(target))


class BlockIdTest(unittest.TestCase):
    def test_pattern(self) -> None:
        self.assertTrue(BLOCK_ID_RE.fullmatch("k3f9"))
        self.assertTrue(BLOCK_ID_RE.fullmatch("0000"))
        self.assertFalse(BLOCK_ID_RE.fullmatch("k3F9"))
        self.assertFalse(BLOCK_ID_RE.fullmatch("k3f"))
        self.assertEqual(BLOCK_ID_RE.search("a trajectory ^k3f9").group(0), "traj")  # unanchored by design
        import re

        self.assertEqual(re.search(rf"\^({BLOCK_ID_RE.pattern})$", "a trajectory ^k3f9").group(1), "k3f9")


if __name__ == "__main__":
    unittest.main()
