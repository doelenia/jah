"""The knowledge engine on both fixtures: the store through declarations, paths through moved.yaml,
source catalogs through `layout.collections("source")` (switch-plan §1.4, S5)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from fixtures import PRINCIPAL, RootTestCase

from knowledge.lib import (
    ANYWHERE,
    ELSEWHERE,
    OWN,
    context_rank,
    entries_dir,
    find_by_applies_to,
    index_path,
    iter_entries,
    knowledge_base_dir,
    load_entry_by_id,
    match_entries,
    resolve_path,
    source_catalog_path,
    source_catalogs,
    source_id_in_catalog,
)

CLI = Path(__file__).resolve().parents[1] / "cli.py"
ENTRY_ID = "knowledge.demo-steps-from-outlines"
READING = "source.demo.first_reading"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


class KnowledgeOnBothLayouts:
    """Shared tests; each subclass names its fixture and where the knowledge store sits."""

    layout: str
    store: str  # from the principal root
    demo_session: str
    demo_sources: str  # demo's own source catalog (the home's, on v1)
    readings = "projects/demo/program/readings/index.md"

    def p(self, rel: str) -> Path:
        return self.principal_root / rel

    def entry_file(self) -> Path:
        return self.p(f"{self.store}/entries/general/demo-steps-from-outlines.yaml")

    def edit_entry(self, **changes: object) -> None:
        path = self.entry_file()
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data.update(changes)
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")

    def add_entry(self, slug: str, summary: str = "Made up for the test.", **fields: object) -> str:
        """A new entry in the store and its catalog; its id."""
        entry_id = f"knowledge.{slug}"
        entry = {"id": entry_id, "topic": "general.uncategorized", "status": "active", "maturity": "tentative",
                 "audit": "unaudited", "provenance": "user", "summary": summary, "grounded_in": [], **fields}
        rel = f"entries/general/{slug}.yaml"
        (self.p(self.store) / rel).write_text(yaml.safe_dump(entry, allow_unicode=True), encoding="utf-8")
        catalog = self.p(self.store) / "index.yaml"
        data = yaml.safe_load(catalog.read_text(encoding="utf-8"))
        data["entries"][entry_id] = {"path": rel}
        catalog.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return entry_id

    def matched(self, goal: str, input_text: str = "", project: str | None = "demo", **options: object) -> list[str]:
        return [e["id"] for e in match_entries(goal, input_text, project_name=project, **options)]

    def validate(self) -> subprocess.CompletedProcess:
        return run("validate-knowledge")

    # -- the store
    def test_store_through_declarations(self) -> None:
        self.assertEqual(knowledge_base_dir(), self.p(self.store))
        self.assertEqual(index_path(), self.p(f"{self.store}/index.yaml"))
        self.assertEqual(entries_dir(), self.p(f"{self.store}/entries"))
        self.assertEqual([e["id"] for e in iter_entries()], [ENTRY_ID])
        entry = load_entry_by_id(ENTRY_ID)
        self.assertEqual(entry["_path"], self.entry_file())
        self.assertEqual([e["id"] for e in find_by_applies_to("project.demo")], [ENTRY_ID])
        self.assertEqual([e["id"] for e in match_entries("expand the demo outline into steps", "")], [ENTRY_ID])

    def test_validate_knowledge_passes(self) -> None:
        result = self.validate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Knowledge validation OK", result.stdout)
        self.assertNotIn("WARN", result.stdout)

    def test_resolve_knowledge(self) -> None:
        result = run("resolve-knowledge", ENTRY_ID, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["id"], ENTRY_ID)
        result = run("resolve-knowledge", "--applies-to", "project.demo")
        self.assertIn(ENTRY_ID, result.stdout)

    def test_resolve_knowledge_stays_whole(self) -> None:
        summary = " ".join(f"Sentence number {i} of a very long summary." for i in range(3000))
        self.assertGreater(len(summary), 100_000)
        self.edit_entry(summary=summary)
        shown = run("resolve-knowledge", ENTRY_ID)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(yaml.safe_load(shown.stdout)["summary"], summary)
        self.assertEqual(json.loads(run("resolve-knowledge", ENTRY_ID, "--json").stdout)["summary"], summary)
        self.assertEqual(match_entries("expand the outline", "", project_name="demo")[0]["summary"], summary)

    # -- matching: which entries a session gets, and in what order
    def test_own_context_then_none_then_others(self) -> None:
        # Audit and maturity would put them the other way round.
        best = {"audit": "endorsed", "maturity": "stable"}
        club = self.add_entry("agenda-for-the-club", applies_to=["project.club"], **best)
        plain = self.add_entry("agenda-in-general", summary="An agenda fits on one page.", audit="reviewed")
        skill = self.add_entry("agenda-by-skill", summary="An agenda is a list.", applies_to=["skill.write-short"])
        workflow = self.add_entry("by-workflow", applies_to=["workflow.demo.expand_page"])
        goal = "Write the agenda of the club"
        self.assertEqual(self.matched(goal), [workflow, ENTRY_ID, plain, skill, club])
        self.assertEqual(self.matched(goal, limit=2), [workflow, ENTRY_ID])
        self.assertEqual(self.matched(goal, project="club"), [club, plain, skill])  # nothing from its parent
        self.assertEqual(self.matched(goal, authoritative_only=True), [plain, club])

    def test_own_context_always_matches(self) -> None:
        self.assertEqual(self.matched("Fix the sidebar width"), [ENTRY_ID])
        self.assertEqual(self.matched("Fix the sidebar width", project="club"), [])
        self.assertEqual(self.matched("Fix the sidebar width", project=None), [])

    def test_another_context_needs_more_than_a_shared_word(self) -> None:
        words = "Fix the sidebar width, plan the week, translate the menu, finish the assignment. "
        club = self.add_entry("quiet-room-seating", summary=words * 500, applies_to=["project.club"])
        for goal in ("Fix the sidebar width", "Translate the menu and finish the assignment", "Paint the quiet corner",
                     "Clubs and clubhouses"):
            for project in ("demo", None):
                with self.subTest(goal=goal, project=project):
                    self.assertNotIn(club, self.matched(goal, words * 20, project=project))
        self.assertNotIn(club, self.matched("Fix the sidebar", "Notes from the club, about seating in a quiet room."))
        for goal, text in (("Tell the club about it", ""), ("Seating for the quiet floor", ""),
                           ("Continue", "See project.club for more."), ("Continue", f"Use {club}.")):
            with self.subTest(goal=goal, input=text):
                self.assertEqual(self.matched(goal, text), [ENTRY_ID, club])

    def test_the_projects_own_name_does_not_match_everything(self) -> None:
        plain = self.add_entry("tea-before-talks", summary="Serve tea first.")
        self.assertEqual(self.matched("Tidy the demo"), [ENTRY_ID])
        self.assertEqual(self.matched("Serve something before the demo"), [ENTRY_ID, plain])

    def test_order_within_a_context(self) -> None:
        own = {"applies_to": ["project.demo"]}
        reviewed = self.add_entry("a-reviewed-one", audit="reviewed", **own)
        stable = self.add_entry("b-reviewed-stable-one", audit="reviewed", maturity="stable", **own)
        seating = self.add_entry("quiet-room-seating", **own)
        self.assertEqual(self.matched("Fix the sidebar"), [stable, reviewed, ENTRY_ID, seating])
        self.assertEqual(self.matched("Choose a quiet room"), [seating, stable, reviewed, ENTRY_ID])
        # The context's name in an id says nothing about what the goal needs.
        self.assertEqual(self.matched("Tidy the demo"), [stable, reviewed, ENTRY_ID, seating])

    def test_context_rank_reads_names_and_ids(self) -> None:
        contexts = {"personal.main": "personal", "project.us_taxes": "us-taxes", "project.old_club.demo": "old-club",
                    "project.demo": "demo"}
        for refs, project, rank in (
            (["project.us_taxes"], "us-taxes", OWN),
            (["project.us-taxes"], "us_taxes", OWN),
            (["workflow.us_taxes.filing"], "us-taxes", OWN),
            (["type.page", "project.demo"], "demo", OWN),
            (["project.old_club.demo"], "old-club", OWN),
            (["personal.main"], "personal", OWN),
            ("project.demo", "demo", OWN),
            (["project.demo-two"], "demo", ELSEWHERE),
            (["workflow.us_taxes.filing"], "demo", ELSEWHERE),
            (["project.demo"], "old-club", ELSEWHERE),
            (["project.gone"], "demo", ELSEWHERE),
            (["project.demo"], None, ELSEWHERE),
            (["type.page", "skill.write-short"], "demo", ANYWHERE),
            (["personal.main"], "demo", ANYWHERE),
            ([], "demo", ANYWHERE),
            (None, None, ANYWHERE),
        ):
            with self.subTest(applies_to=refs, project=project):
                self.assertEqual(context_rank({"applies_to": refs}, project, contexts), rank)

    # -- paths
    def test_canonical_path_from_the_principal_root(self) -> None:
        output = f"{self.demo_session}/output.md"
        for ref in (f"users/{PRINCIPAL}/{output}", output):
            with self.subTest(ref=ref):
                self.edit_entry(canonical_path=ref)
                result = self.validate()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                shown = run("resolve-knowledge", ENTRY_ID, "--content")
                self.assertIn("--- canonical content (preview) ---", shown.stdout)

    def test_missing_canonical_path_fails(self) -> None:
        self.edit_entry(canonical_path=f"users/{PRINCIPAL}/nowhere/output.md")
        result = self.validate()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"ERROR: {ENTRY_ID}: canonical_path missing: users/{PRINCIPAL}/nowhere/output.md", result.stdout)

    def test_missing_grounded_path_warns(self) -> None:
        self.edit_entry(grounded_in=[f"users/{PRINCIPAL}/nowhere/output.md", "https://example.org/x", "project.demo"])
        result = self.validate()
        self.assertEqual(result.returncode, 0)
        self.assertIn(f"WARN: {ENTRY_ID}: grounded_in path missing: users/{PRINCIPAL}/nowhere/output.md", result.stdout)
        self.assertEqual(result.stdout.count("WARN"), 1)

    # -- source catalogs
    def test_source_catalogs_of_a_context(self) -> None:
        catalogs = [(c.relative_to(self.principal_root).as_posix(), s) for c, s in source_catalogs("project.demo")]
        self.assertEqual(catalogs[0][0], self.demo_sources)
        self.assertIn((self.readings, None), catalogs)
        self.assertEqual(source_catalog_path("project.demo"), self.p(self.demo_sources))
        self.assertEqual(source_catalogs("demo"), source_catalogs("project.demo"))
        self.assertEqual(source_catalogs("project.nowhere"), [])
        club = [c.relative_to(self.principal_root).as_posix() for c, _ in source_catalogs("project.club")]
        self.assertNotIn(self.readings, club)  # nested contexts do not reach their parent's catalogs

    def test_grounded_source_ids(self) -> None:
        self.edit_entry(grounded_in=[
            {"source_id": READING, "scope": "project.demo"},
            {"source_id": "source.demo.nowhere", "scope": "project.demo"},
            {"source_id": READING, "scope": "project.nowhere"},
        ])
        result = self.validate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn(f"source_id {READING}", result.stdout)
        self.assertIn(f"WARN: {ENTRY_ID}: source_id source.demo.nowhere not in users/{PRINCIPAL}/{self.demo_sources}",
                      result.stdout)
        self.assertIn(f"WARN: {ENTRY_ID}: no sources catalog for scope project.nowhere", result.stdout)
        self.assertTrue(source_id_in_catalog(self.p(self.readings), READING))


class KnowledgeOldLayoutTest(KnowledgeOnBothLayouts, RootTestCase):
    layout = "v0"
    store = "knowledge-base"
    demo_session = "projects/demo/sessions/2026-12-22-001"
    demo_sources = "projects/demo/sources/index.md"


class KnowledgeNewLayoutTest(KnowledgeOnBothLayouts, RootTestCase):
    layout = "v1"
    store = "items/knowledge"
    demo_session = "items/sessions/demo.2026-12-22-001"
    demo_sources = "items/sources/index.md"

    def test_old_paths_follow_moved_yaml(self) -> None:
        cases = (("users/test/projects/demo/sessions/2026-12-22-001/output.md",
                  "items/sessions/demo.2026-12-22-001/output.md"),
                 ("knowledge-base/index.yaml", "items/knowledge/index.yaml"),
                 ("connectors/routes.yaml", "setup/connectors/routes.yaml"),
                 ("personal/rules/general/plain-words.yaml", "setup/rules/general/plain-words.yaml"))
        for old, new in cases:
            with self.subTest(old=old):
                self.assertEqual(resolve_path(old), self.p(new))
        self.assertEqual(resolve_path("projects/demo/context.md"), self.p("projects/demo/context.md"))
        self.assertEqual(resolve_path("nowhere/x.md"), self.p("nowhere/x.md"))

    def test_old_canonical_and_grounded_paths_resolve(self) -> None:
        old = "users/test/projects/demo/sessions/2026-12-22-001/output.md"
        self.edit_entry(canonical_path=old, grounded_in=[old])
        result = self.validate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("WARN", result.stdout)

    def test_merged_catalog_sections(self) -> None:
        home = self.p(self.demo_sources)
        self.assertEqual(source_catalogs("project.club")[0], (home, "project.club"))
        text = home.read_text(encoding="utf-8")
        home.write_text(text.replace("## project.club\n", "## project.club\n\n- **id:** source.club.agenda\n"),
                        encoding="utf-8")
        self.assertTrue(source_id_in_catalog(home, "source.club.agenda", "project.club"))
        self.assertFalse(source_id_in_catalog(home, "source.club.agenda", "project.demo"))
        self.edit_entry(grounded_in=[{"source_id": "source.club.agenda", "scope": "project.demo"},
                                     {"source_id": "source.club.agenda", "scope": "project.club"}])
        result = self.validate()
        self.assertEqual(result.stdout.count("source_id source.club.agenda not in"), 1, result.stdout)
