"""compile-context on both fixtures: the session's context, scope, membership, Linked Items, and the
same sections on both layouts."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

import layout
from context import compile as compile_context
from fixtures import FIXTURE_NOW, RootTestCase, use_root
from knowledge.lib import entries_dir

CLI = Path(__file__).resolve().parents[1] / "cli.py"

SECTIONS = [
    "Session Goal", "Agency (read first — do not skip)", "Operation Checklist (read first — do not skip)",
    "Constitution", "Agent Protocol", "System Principles", "Scoped Types", "Personal Profile",
    "Personal Preferences", "Rule Index", "Session-start Rules", "Project Context", "Project Instance",
    "Grown Project Fields", "Linked Items", "Recent Activity", "Linked Task", "Related Tasks",
    "Related Sessions", "Related Pages", "Matched Knowledge", "Directory Boundaries", "Principal Connectors",
    "Resolved Workflows", "Available Workflows", "Resolved Skills", "Available Skills", "Session Input",
    "Required Output Files", "Approval Boundaries",
]
# S5's sections (rules and knowledge): compared by the coordinator once S5 is merged (switch-plan §4, S4).
S5_SECTIONS = {"Rule Index", "Session-start Rules", "Matched Knowledge"}
# K1's sections: the skills engine fills them, and its scope is v1-only (dev-plan §4, K1), so their
# bodies are not compared across layouts; context/test_recent_pages.py tests how they are placed.
SKILL_SECTIONS = {"Resolved Skills", "Available Skills"}
DEMO_LINKED = {"interface": 1, "issue": 1, "page": 2, "rule": 1, "session": 1, "task": 2, "workflow": 1}
CLUB_LINKED = {"rule": 1, "session": 1}


def run(*args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env={**os.environ, **env}, timeout=120)


def session_folder(principal_root: Path, context_id: str) -> Path:
    """The fixture's one session linked to a context, found through layout."""
    (entry,) = layout.linked_items(context_id, "session")["session"]
    return principal_root / entry["path"]


def split_sections(text: str) -> dict[str, list[str]]:
    """The compiled context by top-level section (catalogs embedded in it may hold `## ` lines of their own)."""
    out: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        title = line[3:] if line.startswith("## ") else None
        if title in SECTIONS and title not in out:
            current = title
            out[current] = []
        elif current is not None:
            out[current].append(line)
    return out


PATH = re.compile(r"(users/test/|items/|setup/|personal/|projects/)[^\s`'\")|]*")
SESSION_ID = re.compile(r"session\.(?:demo\.|club\.)?(\d{4}-\d{2}-\d{2}-\d+)")


def shape(lines: list[str]) -> list[str]:
    """A section with paths aside: paths and session ids normalized, and the YAML embedded from
    instance files left out (the fixtures' files differ by layout: `in` for `project`, directory ids)."""
    out: list[str] = []
    in_yaml = False
    for line in lines:
        if line.startswith("```yaml"):
            in_yaml = True
            out.append("```yaml …")
            continue
        if in_yaml:
            in_yaml = line != "```"
            continue
        line = SESSION_ID.sub(r"session.\1", PATH.sub("<path>", line))
        out.append(line)
    return out


def linked_counts(lines: list[str]) -> dict[str, int]:
    counts = {}
    for line in lines:
        match = re.match(r"\| (\w+) \| (\d+) \|$", line)
        if match:
            counts[match.group(1)] = int(match.group(2))
    return counts


class CompileTest(RootTestCase):
    def compile(self, context_id: str = "project.demo") -> tuple[Path, str]:
        folder = session_folder(self.principal_root, context_id)
        result = run("compile-context", folder.relative_to(self.root).as_posix())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.root / result.stdout.strip(), folder / "compiled_context.md")
        return folder, (folder / "compiled_context.md").read_text(encoding="utf-8")

    def test_sections_in_order(self) -> None:
        _, text = self.compile()
        self.assertEqual(list(split_sections(text)), SECTIONS)
        self.assertIn("Expand the demo outline into steps", text)
        self.assertIn("### Invoked: workflow.demo.expand_page", text)
        self.assertIn("Run **scope expansion** for project `demo`", text)

    def test_session_path_from_the_principal_root(self) -> None:
        folder = session_folder(self.principal_root, "project.demo")
        result = run("compile-context", folder.relative_to(self.principal_root).as_posix())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((folder / "compiled_context.md").read_text(encoding="utf-8").startswith("# Compiled Context"))

    def test_linked_items(self) -> None:
        _, text = self.compile()
        lines = split_sections(text)["Linked Items"]
        self.assertEqual(linked_counts(lines), DEMO_LINKED)
        joined = "\n".join(lines)
        self.assertIn("list-items project.demo", joined)
        if layout.version() == "v1":
            self.assertIn("List: `projects/demo/items.yaml` (rebuilt at session start)", joined)
        else:
            self.assertIn("This layout keeps no `items.yaml`", joined)
        _, club = self.compile("project.club")
        self.assertEqual(linked_counts(split_sections(club)["Linked Items"]), CLUB_LINKED)

    def test_refreshes_the_contexts_items_yaml(self) -> None:
        items_file = layout.items_file("project.demo")
        if layout.version() != "v1":
            self.assertIsNone(items_file)
            self.compile()
            self.assertFalse((self.principal_root / "projects/demo/items.yaml").exists())
            return
        items_file.write_text("# stale\ncontext: project.demo\n", encoding="utf-8")
        self.assertEqual(layout.stale_items("project.demo"), [items_file])
        self.compile()
        self.assertEqual(layout.stale_items(), [])
        stored = yaml.safe_load(items_file.read_text(encoding="utf-8"))
        self.assertEqual(stored["context"], "project.demo")
        self.assertIn("session.demo.2026-12-22-001", [e["id"] for e in stored["sessions"]])

    def test_workflows_follow_scope(self) -> None:
        # Personal workflows apply everywhere; a project's in its own sessions; nested contexts do not inherit.
        _, demo = self.compile()
        sections = split_sections(demo)
        self.assertIn("### Invoked: workflow.demo.expand_page", "\n".join(sections["Resolved Workflows"]))
        self.assertIn("| workflow.personal.weekly_review |", "\n".join(sections["Available Workflows"]))
        self.assertIn("**in:** project.demo", "\n".join(sections["Resolved Workflows"]))
        _, club = self.compile("project.club")
        self.assertNotIn("workflow.demo.expand_page", club)
        self.assertIn("### Invoked: workflow.personal.weekly_review", club)
        self.assertIn("**in:** personal.main", club)

    def test_preferences_apply_everywhere(self) -> None:
        for context_id in ("project.demo", "project.club"):
            with self.subTest(context=context_id):
                _, text = self.compile(context_id)
                prefs = "\n".join(split_sections(text)["Personal Preferences"])
                self.assertIn("id: preference.health", prefs)
                self.assertIn("### Preference: health/general.md", prefs)

    def test_tasks_by_membership(self) -> None:
        _, demo = self.compile()
        sections = split_sections(demo)
        self.assertIn("### task.demo.walk_demo", "\n".join(sections["Linked Task"]))
        _, club = self.compile("project.club")
        sections = split_sections(club)
        self.assertIn("*No task linked.", "\n".join(sections["Linked Task"]))
        self.assertNotIn("task.demo", "\n".join(sections["Related Tasks"]))

    def test_related_sessions_by_membership(self) -> None:
        made = run("new-session", "demo", "Expand the outline once more")
        self.assertEqual(made.returncode, 0, made.stderr)
        made = run("new-session", "club", "Expand the club outline")
        self.assertEqual(made.returncode, 0, made.stderr)
        demo_first = self.principal_root / (
            "items/sessions/demo.2026-12-22-001" if layout.version() == "v1" else "projects/demo/sessions/2026-12-22-001")
        result = run("compile-context", demo_first.relative_to(self.root).as_posix())
        self.assertEqual(result.returncode, 0, result.stderr)
        related = "\n".join(split_sections((demo_first / "compiled_context.md").read_text(encoding="utf-8"))["Related Sessions"])
        self.assertIn("2026-12-22-002 | Expand the outline once more | created |", related)
        self.assertNotIn("Expand the club outline", related)
        self.assertNotIn("| 2026-12-22-001 |", related.replace("demo.", ""))  # the session itself

    def test_grown_fields_leave_out_nested_contexts_and_items(self) -> None:
        _, text = self.compile()
        grown = "\n".join(split_sections(text)["Grown Project Fields"])
        self.assertIn("### Project field: `program` (`program/`)", grown)
        self.assertIn("first-reading.md", grown)
        self.assertNotIn("club", grown)
        for field in ("rules", "sources", "pages", "interfaces", "issues"):
            self.assertNotIn(f"### Project field: `{field}`", grown)

    def test_grown_fields_stay_within_the_limits(self) -> None:
        """A designed part with a large file, many matched files, a code repository and node_modules:
        the section stays bounded and lists paths with counts for what it does not show."""
        program = layout.context_path("project.demo") / "program"
        notes = program / "notes"
        notes.mkdir()
        big = notes / "outline-draft.md"  # matches the goal ("Expand the demo outline into steps")
        big.write_text("".join(f"big line {i}\n" for i in range(20000)), encoding="utf-8")
        (notes / "outline-minified.md").write_text("x" * 50000 + "\n", encoding="utf-8")  # one long line
        for i in range(40):
            (notes / f"steps-{i:02d}.md").write_text("".join(f"step {i} line {j}\n" for j in range(400)),
                                                     encoding="utf-8")
        repo = program / "repo" / "app"
        (repo / ".git").mkdir(parents=True)
        (repo / "README.md").write_text("repo readme outline\n", encoding="utf-8")
        (repo / "outline-in-repo.md").write_text("inside the repository\n", encoding="utf-8")
        modules = program / "web" / "node_modules" / "pkg"
        modules.mkdir(parents=True)
        (modules / "outline-module.md").write_text("inside node_modules\n", encoding="utf-8")

        _, text = self.compile()
        grown = split_sections(text)["Grown Project Fields"]
        joined = "\n".join(grown)
        bound = compile_context.GROWN_TOTAL_LINES + 2 * compile_context.GROWN_LIST_ROWS + 30  # one part
        self.assertLess(len(grown), bound)
        shown = [line for line in grown if line.startswith("big line ")]
        self.assertEqual(len(shown), compile_context.GROWN_FILE_LINES)
        self.assertIn(f"*Showing the first {compile_context.GROWN_FILE_LINES} of 20000 lines", joined)
        self.assertIn("| `notes/` | 42 | 36001 | 0 | — |", joined)
        self.assertLess(max(len(line) for line in grown), compile_context.GROWN_LINE_CHARS + 50)
        self.assertIn("*(line cut)*", joined)
        self.assertIn("| `repo/` | 0 | 0 | 0 | 1 code repository |", joined)
        self.assertIn("Not shown (over the line limits)", joined)
        self.assertRegex(joined, r"- `[^`]*program/notes/steps-\d\d\.md` — 400 lines")
        self.assertRegex(joined, r"- \*… and \d+ more files? \(\d+ lines\)\.\*")
        for absent in ("inside the repository", "repo readme outline", "inside node_modules", "outline-module"):
            self.assertNotIn(absent, joined)
        self.assertNotIn("club", joined)
        self.assertIn("### Project field: `program` (`program/`)", joined)

    def test_boundaries_profile_and_connectors(self) -> None:
        _, text = self.compile()
        sections = split_sections(text)
        boundaries = "\n".join(sections["Directory Boundaries"])
        for type_key in ("knowledge", "source", "rule", "preference", "document", "workflow", "session", "task"):
            self.assertIn(f"### {type_key} — `", boundaries)
        self.assertIn("### source — `projects/demo/program/readings/`", boundaries)
        self.assertNotIn("club", boundaries)
        self.assertIn("topics.yaml", boundaries)
        self.assertNotIn("*(missing", "\n".join(sections["Personal Profile"]))
        self.assertIn("### Connector Routes", "\n".join(sections["Principal Connectors"]))
        self.assertNotIn("knowledge-base", "\n".join(sections["Approval Boundaries"] + sections["Operation Checklist (read first — do not skip)"]))

    def test_parse_session_names_the_context(self) -> None:
        for context_id, rel in (("project.demo", "projects/demo"), ("project.club", "projects/demo/program/projects/club")):
            with self.subTest(context=context_id):
                folder = session_folder(self.principal_root, context_id)
                path, context_path, goal, session = compile_context.parse_session(folder)
                self.assertEqual(path, folder.resolve())
                self.assertEqual(context_path, self.principal_root / rel)
                self.assertEqual(session["id"], layout.linked_items(context_id, "session")["session"][0]["id"])
        with self.assertRaises(FileNotFoundError):
            compile_context.parse_session(self.principal_root / "no-such-session")


class MatchedKnowledgeTest(RootTestCase):
    """Matched Knowledge shows the start of a long summary and says how to read the rest."""

    ENTRY_ID = "knowledge.demo-steps-from-outlines"

    def section(self, summary: str) -> list[str]:
        """Matched Knowledge of the demo session, its one entry given this summary."""
        path = entries_dir() / "general/demo-steps-from-outlines.yaml"
        entry = yaml.safe_load(path.read_text(encoding="utf-8"))
        entry["summary"] = summary
        path.write_text(yaml.safe_dump(entry, sort_keys=False, allow_unicode=True), encoding="utf-8")
        folder = session_folder(self.principal_root, "project.demo")
        result = run("compile-context", "--stdout", folder.relative_to(self.root).as_posix())
        self.assertEqual(result.returncode, 0, result.stderr)
        return split_sections(result.stdout)["Matched Knowledge"]

    def test_long_summary_is_cut_with_a_pointer(self) -> None:
        summary = " ".join(f"Step {i} comes from a line of the outline." for i in range(3000))
        lines = self.section(summary)
        self.assertLess(len("\n".join(lines)), compile_context.SUMMARY_CHARS + 600)
        (shown,) = [line.removeprefix("- **summary:** ") for line in lines if line.startswith("- **summary:** ")]
        self.assertTrue(summary.startswith(shown))
        self.assertTrue(shown.endswith("of the outline."))
        self.assertLessEqual(len(shown), compile_context.SUMMARY_CHARS)
        self.assertGreater(len(shown), compile_context.SUMMARY_CHARS - 60)
        (note,) = [line for line in lines if line.startswith("- **summary cut:** ")]
        self.assertIn(f"{len(shown):,} of {len(summary):,} characters shown", note)
        command = re.search(r"`python3 system/engines/cli\.py (.+)`$", note).group(1)
        self.assertEqual(command, f"resolve-knowledge {self.ENTRY_ID}")
        self.assertEqual(yaml.safe_load(run(*command.split()).stdout)["summary"], summary)

    def test_short_summary_is_whole(self) -> None:
        slack = compile_context.SUMMARY_CHARS + compile_context.SUMMARY_SLACK
        for summary in ("One line.", "x" * slack):  # a little over the limit is not worth a note
            with self.subTest(length=len(summary)):
                lines = self.section(summary)
                self.assertIn(f"- **summary:** {summary}", lines)
                self.assertNotIn("summary cut", "\n".join(lines))
        self.assertIn("summary cut", "\n".join(self.section("x" * (slack + 1))))

    def test_cut_text(self) -> None:
        cut = compile_context.cut_text
        for text, limit, expected in (
            ("One two. Three four.", 20, "One two. Three four."),
            ("One two. Three four. Five", 22, "One two. Three four."),
            ("One two. Three four. Five", 20, "One two. Three four."),  # a sentence ending right at the limit
            ('He said "one two." Then he left', 24, 'He said "one two."'),
            ("One. Two three four five six", 20, "One. Two three four"),  # the sentence end is too far back
            ("One two three four", 13, "One two three"),  # a word ending right at the limit
            ("Version 1.25 is out now", 14, "Version 1.25"),  # a dot inside a number ends nothing
            ("First line\nsecond line goes on", 16, "First line"),
            ("第一句话在这里。第二句话在这里。", 10, "第一句话在这里。"),
            ("x" * 30, 10, "x" * 10),
        ):
            with self.subTest(text=text, limit=limit):
                self.assertEqual(cut(text, limit), expected)
                self.assertLessEqual(len(cut(text, limit)), limit)


class PersonalTypeWorkflowTest(RootTestCase):
    """A personal workflow with `scope: type` is offered only by `workflow_id` or a matching `target_type`,
    never by membership or the goal matcher; a project's workflows go to its sessions whatever their scope."""

    TIDY = {
        "id": "workflow.page.tidy",
        "type": "workflow",
        "name": "Tidy page",
        "description": "Expand the demo outline into steps, tidily.",  # the goal matcher would pick it
        "scope": "type",
        "operates_on": "type.page",
        "status": "active",
    }

    def setUp(self) -> None:
        super().setUp()
        if layout.version() == "v1":
            folder = layout.store_for("workflow") / "tidy-page"
        else:  # v0: a personal workflow, declared in personal's workflows list
            personal = layout.field_path(self.principal_root, "personal")
            folder = layout.field_path(personal, "workflows") / "tidy-page"
            doc = yaml.safe_load((personal / "instance.yaml").read_text(encoding="utf-8"))
            doc["fields"]["workflows"].append({"id": self.TIDY["id"], "type": "workflow", "storage": "workflows/tidy-page/"})
            (personal / "instance.yaml").write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        folder.mkdir(parents=True)
        (folder / "instance.yaml").write_text(yaml.safe_dump(self.TIDY, sort_keys=False), encoding="utf-8")

    def session(self, context: str, goal: str, **fields: str) -> Path:
        made = run("new-session", context, goal)
        self.assertEqual(made.returncode, 0, made.stderr)
        folder = self.root / made.stdout.strip()
        if fields:
            instance = folder / "instance.yaml"
            doc = yaml.safe_load(instance.read_text(encoding="utf-8"))
            doc.update(fields)
            instance.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        return folder

    def workflows(self, folder: Path) -> tuple[str, str]:
        result = run("compile-context", folder.relative_to(self.root).as_posix())
        self.assertEqual(result.returncode, 0, result.stderr)
        sections = split_sections((folder / "compiled_context.md").read_text(encoding="utf-8"))
        return "\n".join(sections["Resolved Workflows"]), "\n".join(sections["Available Workflows"])

    def test_not_offered_by_membership_or_the_goal(self) -> None:
        for context in ("demo", "club", "personal.main"):
            if context == "personal.main" and layout.version() == "v0":
                continue  # no personal sessions on v0
            with self.subTest(context=context):
                resolved, available = self.workflows(self.session(context, "Expand the demo outline into steps"))
                self.assertNotIn("workflow.page.tidy", resolved + available)
        resolved, _ = self.workflows(self.session("demo", "Expand the demo outline into steps"))
        self.assertIn("### Invoked: workflow.demo.expand_page", resolved)

    def test_offered_when_the_session_targets_its_type(self) -> None:
        resolved, _ = self.workflows(self.session("club", "Anything", target_type="type.page"))
        self.assertIn("### Invoked: workflow.page.tidy", resolved)
        resolved, available = self.workflows(self.session("club", "Anything", target_type="type.task"))
        self.assertNotIn("workflow.page.tidy", resolved + available)

    def test_offered_when_the_session_names_it(self) -> None:
        resolved, available = self.workflows(self.session("demo", "Anything", workflow_id="workflow.page.tidy"))
        self.assertIn("### Invoked: workflow.page.tidy", resolved)
        self.assertNotIn("workflow.page.tidy", available)

    def test_project_workflows_keep_any_scope(self) -> None:
        expand = layout.linked_items("project.demo", "workflow")["workflow"][0]["path"]
        instance = self.principal_root / expand / "instance.yaml"
        doc = yaml.safe_load(instance.read_text(encoding="utf-8"))
        doc["scope"] = "type"
        instance.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        resolved, available = self.workflows(self.session("demo", "Expand the outline into steps"))
        self.assertIn("workflow.demo.expand_page", resolved + available)
        resolved, _ = self.workflows(self.session("demo", "Anything", target_type="type.page"))
        self.assertIn("### Invoked: workflow.demo.expand_page", resolved)
        resolved, available = self.workflows(self.session("club", "Anything", target_type="type.page"))
        self.assertNotIn("workflow.demo.expand_page", resolved + available)  # never a parent's


class SameSectionsOnBothLayoutsTest(unittest.TestCase):
    """The demo session's compiled context on root-v1 matches root-v0 section by section, paths aside
    (switch-plan §4, S4 done-when), S5's rules and knowledge sections aside."""

    def compiled(self, fixture: str, context_id: str) -> dict[str, list[str]]:
        root = use_root(self, FIXTURE_NOW, fixture)
        folder = session_folder(root / "users/test", context_id)
        result = run("compile-context", folder.relative_to(root).as_posix())
        self.assertEqual(result.returncode, 0, result.stderr)
        return split_sections((folder / "compiled_context.md").read_text(encoding="utf-8"))

    def test_same_sections(self) -> None:
        for context_id in ("project.demo", "project.club"):
            v0 = self.compiled("v0", context_id)
            v1 = self.compiled("v1", context_id)
            self.assertEqual(list(v0), SECTIONS)
            self.assertEqual(list(v1), SECTIONS)
            for title in SECTIONS:
                if title in S5_SECTIONS or title in SKILL_SECTIONS:
                    continue
                with self.subTest(context=context_id, section=title):
                    if title == "Linked Items":  # the items.yaml line exists on v1 only
                        self.assertEqual(linked_counts(v0[title]), linked_counts(v1[title]))
                    elif title == "Grown Project Fields":  # counts follow the fixtures' files
                        self.assertEqual([re.sub(r"\d+", "<n>", x) for x in shape(v0[title])],
                                         [re.sub(r"\d+", "<n>", x) for x in shape(v1[title])])
                    elif title == "Directory Boundaries":
                        # v0: personal's and the context's own collections; v1: the homes, which every
                        # context shares (club declares no tasks on v0, and writes to the tasks home on v1).
                        kinds = [set(re.findall(r"^### (\w+) — `", "\n".join(v), re.M)) for v in (v0[title], v1[title])]
                        self.assertLessEqual(kinds[0], kinds[1])
                        if context_id == "project.demo":
                            self.assertEqual(kinds[0], kinds[1])
                        for v in (v0[title], v1[title]):
                            other = "project.club" if context_id == "project.demo" else "project.demo"
                            self.assertNotIn(f"## {other}", v)
                    else:
                        self.assertEqual(shape(v0[title]), shape(v1[title]))


if __name__ == "__main__":
    unittest.main()
