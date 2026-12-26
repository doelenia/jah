"""compile-context's Recent Activity, Related Pages and skill sections, and `--stdout`, on the selected
fixture (dev-plan §4, J13). Old ids and paths in acts resolve through the `moved` store on v1."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import layout
from context import compile as compile_context
from context.test_compile import SECTIONS, run, session_folder, split_sections
from fixtures import RootTestCase
from pages.lib import page_path


class CompiledCase(RootTestCase):
    def compile(self, context_id: str = "project.demo", **env: str) -> dict[str, str]:
        """The compiled context of the context's fixture session, by section, through `--stdout`."""
        folder = session_folder(self.principal_root, context_id)
        result = run("compile-context", folder.relative_to(self.root).as_posix(), "--stdout", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("# Compiled Context"), result.stdout[:200])
        return {title: "\n".join(lines) for title, lines in split_sections(result.stdout).items()}

    def add_acts(self, *acts: dict, day: str = "2026-12-22") -> None:
        """Append acts to a day file of the copy's record, numbered after its last act."""
        path = layout.store_named("activity") / f"{day}.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
        n = len([line for line in lines if line.strip()])
        with path.open("a", encoding="utf-8") as fh:
            for i, fields in enumerate(acts, start=n + 1):
                act = {"id": f"{day}.{i}", "t": f"{day}T12:00:00-03:00", "actor": "principal",
                       "via": "writer@mac", **fields}
                fh.write(json.dumps(act, ensure_ascii=False) + "\n")

    def write_page(self, page_id: str, frontmatter: dict, body: str) -> Path:
        path = page_path(page_id)
        self.assertIsNotNone(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        head = {"id": page_id, "type": "page", "created": "2026-12-22T11:00-03:00", **frontmatter}
        front = "".join(f"{key}: {json.dumps(value, ensure_ascii=False)}\n" for key, value in head.items())
        path.write_text(f"---\n{front}---\n\n{body}", encoding="utf-8")
        return path


class RecentActivityTest(CompiledCase):
    def test_demo_acts_by_instance(self) -> None:
        recent = self.compile()["Recent Activity"]
        self.assertIn("Acts of the last 3 days (2026-12-20 to 2026-12-22)", recent)
        for group in ("### context.demo", "### page.demo-notes", "### page.issue-0-thoughts"):
            self.assertIn(group, recent)
        self.assertIn("- 2026-12-20.8 15:40 edit: diff +4 −0 lines [external via file]", recent)  # the context's own part
        self.assertIn("- 2026-12-21.6 10:35 accept 2026-12-21.5", recent)  # by its suggestion's `at`
        self.assertIn("- 2026-12-22.10 09:40 reject 2026-12-22.9", recent)
        self.assertIn("insert ^e5f6", recent)
        for absent in ("page.now-2026-12-22", "2026-12-22.3 ", "profile.main", "2026-12-21.10 ",
                       "personal/documents", "2026-12-22.7 "):
            self.assertNotIn(absent, recent)

    def test_old_session_id_reads_as_named_now(self) -> None:
        recent = self.compile()["Recent Activity"]
        session_id = layout.linked_items("project.demo", "session")["session"][0]["id"]
        self.assertIn(f"### {session_id}", recent)
        if layout.version() == "v1":
            # acts 2026-12-22.11-.13 name `session.2026-12-22-001`, mapped through moved.yaml
            self.assertEqual(session_id, "session.demo.2026-12-22-001")
            self.assertNotIn("### session.2026-12-22-001", recent)
        group = recent.split(f"### {session_id}", 1)[1]
        for act_id in ("2026-12-22.11 ", "2026-12-22.12 ", "2026-12-22.13 ", "2026-12-22.17 "):
            self.assertIn(act_id, group)

    def test_old_paths_and_declared_parts(self) -> None:
        self.add_acts(
            {"op": "open", "at": "projects/demo/pages/demo-notes.md", "view": "mac.main"},  # moved on v1
            {"op": "open", "at": "users/test/projects/demo/tasks/walk-demo", "view": "mac.main"},
            {"op": "open", "at": "part.program.demo", "view": "mac.main"},
            {"op": "open", "at": "directory.readings.demo", "view": "mac.main"},
            {"op": "open", "at": "projects/demo/program/readings/index.md", "view": "mac.main"},
            {"op": "open", "at": "project.demo", "view": "mac.main"},
        )
        recent = self.compile()["Recent Activity"]
        for act_id in range(24, 30):
            self.assertIn(f"- 2026-12-22.{act_id} 12:00 open in mac.main", recent)
        if layout.version() == "v1":
            self.assertIn("### items/pages/demo-notes.md", recent)
            self.assertIn("### items/tasks/walk-demo", recent)
        self.assertIn("### part.program.demo", recent)
        self.assertIn("### project.demo", recent)

    def test_nested_context_is_its_own(self) -> None:
        self.add_acts(
            {"op": "open", "at": "project.club", "view": "mac.main"},
            {"op": "open", "at": "context.club", "view": "mac.main"},
            {"op": "open", "at": "projects/demo/program/projects/club/context.md", "view": "mac.main"},
        )
        demo = self.compile()["Recent Activity"]
        for act_id in ("2026-12-22.24 ", "2026-12-22.25 ", "2026-12-22.26 "):
            self.assertNotIn(act_id, demo)
        club = self.compile("project.club")["Recent Activity"]
        for act_id in ("2026-12-22.24 ", "2026-12-22.25 ", "2026-12-22.26 "):
            self.assertIn(act_id, club)
        self.assertNotIn("page.demo-notes", club)
        self.assertNotIn("context.demo", club)

    def test_club_has_none_of_demos_acts(self) -> None:
        club = self.compile("project.club")["Recent Activity"]
        self.assertIn("*No acts on this context in the last 3 days (2026-12-20 to 2026-12-22).*", club)

    def test_window_is_today_and_the_two_days_before(self) -> None:
        recent = self.compile(JAH_NOW="2026-12-23T12:00:00-03:00")["Recent Activity"]
        self.assertIn("(2026-12-21 to 2026-12-23)", recent)
        self.assertNotIn("2026-12-20.", recent)
        self.assertIn("2026-12-21.3 ", recent)

    def test_acts_after_now_are_left_out(self) -> None:
        recent = self.compile(JAH_NOW="2026-12-22T10:00:00-03:00")["Recent Activity"]
        self.assertIn("2026-12-22.11 ", recent)  # 10:00:00
        self.assertNotIn("2026-12-22.14 ", recent)  # 10:05

    def test_at_most_the_newest_acts(self) -> None:
        self.add_acts(*({"op": "open", "at": "context.demo", "view": "mac.side"} for _ in range(70)))
        recent = self.compile()["Recent Activity"]
        listed = [line for line in recent.splitlines() if line.startswith("- 2026-")]
        self.assertEqual(len(listed), compile_context.RECENT_MAX_ACTS)
        self.assertRegex(recent, r"- \d+ earlier acts not shown \(2026-12-20\.1 to 2026-12-2\d\.\d+\)\.")
        self.assertIn("2026-12-22.93 ", recent)  # the newest is kept

    def test_no_activity_store(self) -> None:
        shutil.rmtree(layout.store_named("activity"))
        recent = self.compile()["Recent Activity"]
        self.assertIn("*No acts on this context", recent)


class RelatedPagesTest(CompiledCase):
    def test_demo_pages_whole_or_listed_blocks(self) -> None:
        pages = self.compile()["Related Pages"]
        self.assertIn("### page.demo-notes — Demo notes", pages)
        self.assertIn("· whole page", pages)
        self.assertIn("- Outline the demo flow ^d1a2\n  - open a page in the writer", pages)
        self.assertIn("### page.issue-0-thoughts — Issue 0 — thoughts", pages)
        self.assertIn("· blocks ^k3f9", pages)
        self.assertIn("- a trajectory, not a description ^k3f9", pages)
        for absent in ("Who the call is for", "invites everyone's own story", "page.now-2026-12-22",
                       "| type | count |"):
            self.assertNotIn(absent, pages)
        # newest first (issue-0-thoughts was created a day after demo-notes)
        self.assertLess(pages.index("page.issue-0-thoughts"), pages.index("page.demo-notes"))

    def test_club_has_no_pages(self) -> None:
        self.assertIn("*No pages are linked to this context.*", self.compile("project.club")["Related Pages"])

    def test_listed_block_brings_its_children(self) -> None:
        self.write_page("page.steps", {"title": "Steps", "in": {"project.demo": ["ab12", "zz99"]}},
                        "# Steps\n\n- Not listed\n- Walk the demo ^ab12\n  - open the writer\n    - type a line\n"
                        "- Sibling after\n\n```python\nprint('x')\n```\n")
        pages = self.compile()["Related Pages"]
        part = pages.split("### page.steps — Steps", 1)[1].split("### ", 1)[0]
        self.assertIn("· blocks ^ab12, ^zz99", part)
        self.assertIn("*Not in the page: ^zz99.*", part)
        self.assertIn("- Walk the demo ^ab12\n  - open the writer\n    - type a line\n```", part)
        for absent in ("Not listed", "Sibling after", "print("):
            self.assertNotIn(absent, part)
        club = self.compile("project.club")["Related Pages"]
        self.assertNotIn("page.steps", club)

    def test_fence_outlasts_the_page_code(self) -> None:
        self.write_page("page.code", {"title": "Code", "in": ["project.demo"]}, "Some code:\n\n```sh\nls\n```\n")
        part = self.compile()["Related Pages"].split("### page.code — Code", 1)[1].split("### ", 1)[0]
        self.assertIn("````markdown\nSome code:\n\n```sh\nls\n```\n````", part)

    def test_line_limits(self) -> None:
        for n in range(6):
            body = "".join(f"- line {i} of long page {n}\n" for i in range(400))
            self.write_page(f"page.long-{n}", {"title": f"Long {n}", "in": ["project.demo"],
                                                "created": f"2026-12-22T1{n}:00-03:00"}, body)
        pages = self.compile()["Related Pages"]
        shown = [line for line in pages.splitlines() if line.startswith("- line ")]
        self.assertLessEqual(len(shown), compile_context.RELATED_TOTAL_LINES)
        self.assertIn(f"*Showing {compile_context.RELATED_PAGE_LINES} of 400 lines: read `", pages)
        self.assertIn("Not shown (over the line limits, or unreadable): read these directly.", pages)
        self.assertRegex(pages, r"- `[^`]*long-\d\.md` — 4\d\d lines")
        self.assertIn("### page.long-5 — Long 5", pages)  # the newest comes first


class SkillSectionsTest(CompiledCase):
    def session_args(self) -> tuple[Path, list[dict], str, str]:
        folder = session_folder(self.principal_root, "project.demo")
        return folder, [{"id": "workflow.demo.expand_page", "_path": folder}], "Expand the demo outline", ""

    def stdout(self) -> str:
        folder = session_folder(self.principal_root, "project.demo")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(compile_context.main([folder.as_posix(), "--stdout"]), 0)
        return out.getvalue()

    def test_absent_engine_says_so(self) -> None:
        with mock.patch.dict(sys.modules, {"skills.resolve": None}):
            self.assertEqual(compile_context.compile_skill_sections(*self.session_args()),
                             {"Resolved Skills": compile_context.SKILLS_MISSING,
                              "Available Skills": compile_context.SKILLS_MISSING})
            sections = split_sections(self.stdout())
        self.assertEqual(list(sections), SECTIONS)
        for title in ("Resolved Skills", "Available Skills"):
            self.assertIn("*Skills engine not installed.*", sections[title])

    def test_present_engine_fills_both_sections(self) -> None:
        calls = []

        def skill_sections(session_path, invoked_workflows, goal, input_text):
            calls.append((session_path, invoked_workflows, goal, input_text))
            return {"Resolved Skills": "### skill.stub\n\nThe whole SKILL.md.",
                    "Available Skills": "| skill | way | description |\n|---|---|---|\n| stub | x | y |\n"}

        stub = types.ModuleType("skills.resolve")
        stub.skill_sections = skill_sections
        with mock.patch.dict(sys.modules, {"skills.resolve": stub}):
            text = self.stdout()
        sections = split_sections(text)
        self.assertEqual(list(sections), SECTIONS)
        self.assertIn("### skill.stub\n\nThe whole SKILL.md.", "\n".join(sections["Resolved Skills"]))
        self.assertIn("| stub | x | y |", "\n".join(sections["Available Skills"]))
        self.assertLess(text.index("## Available Workflows"), text.index("## Resolved Skills"))
        self.assertLess(text.index("## Available Skills"), text.index("## Session Input"))
        ((session_path, invoked, goal, input_text),) = calls
        self.assertEqual(session_path, session_folder(self.principal_root, "project.demo").resolve())
        self.assertEqual([wf["id"] for wf in invoked], ["workflow.demo.expand_page"])
        self.assertTrue(all(isinstance(wf["_path"], Path) for wf in invoked))
        self.assertEqual(goal, "Expand the demo outline into steps")
        self.assertIsInstance(input_text, str)

    def test_a_missing_section_is_named(self) -> None:
        stub = types.ModuleType("skills.resolve")
        stub.skill_sections = lambda *args: {"Resolved Skills": "only this"}
        with mock.patch.dict(sys.modules, {"skills.resolve": stub}):
            got = compile_context.compile_skill_sections(*self.session_args())
        self.assertEqual(got["Resolved Skills"], "only this\n")
        self.assertIn("gave no Available Skills section", got["Available Skills"])

    def test_other_import_errors_surface(self) -> None:
        """Only a missing `skills` or `skills.resolve` means "not installed"; an import that fails inside
        the skills engine surfaces."""
        tmp = Path(tempfile.mkdtemp(prefix="jah-skills-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "skills").mkdir()
        (tmp / "skills" / "__init__.py").write_text("", encoding="utf-8")
        (tmp / "skills" / "resolve.py").write_text("import jah_no_such_module_j13\n", encoding="utf-8")
        with mock.patch.dict(sys.modules), mock.patch.object(sys, "path", [str(tmp), *sys.path]):
            sys.modules.pop("skills", None)
            sys.modules.pop("skills.resolve", None)
            with self.assertRaises(ModuleNotFoundError) as caught:
                compile_context.compile_skill_sections(*self.session_args())
        self.assertEqual(caught.exception.name, "jah_no_such_module_j13")
        with mock.patch.dict(sys.modules), mock.patch.object(sys, "path", [str(tmp), *sys.path]):
            sys.modules.pop("skills", None)
            sys.modules.pop("skills.resolve", None)
            (tmp / "skills" / "resolve.py").write_text("raise RuntimeError('broken skills engine')\n",
                                                       encoding="utf-8")
            with self.assertRaises(RuntimeError):
                compile_context.compile_skill_sections(*self.session_args())


class StdoutTest(CompiledCase):
    def snapshot(self) -> dict[str, tuple[int, int]]:
        out = {}
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]  # never follow `system`
            for name in filenames + dirnames:
                path = Path(dirpath) / name
                st = path.lstat()
                out[path.relative_to(self.root).as_posix()] = (st.st_mtime_ns, st.st_size)
        return out

    def test_writes_nothing(self) -> None:
        items_file = layout.items_file("project.demo")
        if items_file is not None:  # v1: a stale items.yaml stays stale
            items_file.write_text("# stale\ncontext: project.demo\n", encoding="utf-8")
        before = self.snapshot()
        sections = self.compile()
        self.assertEqual(list(sections), SECTIONS)
        self.assertEqual(self.snapshot(), before)
        if items_file is not None:
            self.assertEqual(layout.stale_items("project.demo"), [items_file])

    def test_plain_command_still_writes(self) -> None:
        folder = session_folder(self.principal_root, "project.demo")
        (folder / "compiled_context.md").unlink()
        result = run("compile-context", folder.relative_to(self.root).as_posix())
        self.assertEqual(result.returncode, 0, result.stderr)
        text = (folder / "compiled_context.md").read_text(encoding="utf-8")
        self.assertEqual(list(split_sections(text)), SECTIONS)
        stdout = run("compile-context", folder.relative_to(self.root).as_posix(), "--stdout").stdout
        self.assertEqual(stdout, text)


if __name__ == "__main__":
    unittest.main()
