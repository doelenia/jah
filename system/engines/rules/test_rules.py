"""resolve-rules, load_rules and check-write on both fixtures (switch-plan §1.1, §1.4, §3 step 1)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from fixtures import PRINCIPAL, RootTestCase

import layout
from rules.check_write import classify_write_level, is_type_system_target
from rules.lib import context_of, load_rules, project_id_from_path, resolve_session

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


class RulesOnBothLayouts:
    """Shared tests; each subclass names its fixture and where its sessions and rules sit."""

    layout: str
    demo_session: str  # from the principal root
    club_session: str
    registry: str
    personal_rule: str
    demo_rule: str
    club_path = "projects/demo/program/projects/club"

    def p(self, rel: str) -> Path:
        return self.principal_root / rel

    def jah_rel(self, rel: str) -> str:
        return f"users/{PRINCIPAL}/{rel}"

    def resolved(self, session: str, trigger: str = "session_start") -> dict:
        result = run("resolve-rules", self.jah_rel(session), "--trigger", trigger, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def ids(self, data: dict) -> list[str]:
        return [rule["id"] for rule in data["rules"]]

    # -- resolve-rules (§3 step 1)
    def test_demo_session_gets_personal_and_demo_rules(self) -> None:
        data = self.resolved(self.demo_session)
        self.assertEqual(data["project_id"], "project.demo")
        self.assertEqual(self.ids(data), ["rule.general.plain_words", "rule.demo.outline_first"])

    def test_club_session_gets_personal_and_club_rules_only(self) -> None:
        data = self.resolved(self.club_session)
        self.assertEqual(data["project_id"], "project.club")
        self.assertEqual(self.ids(data), ["rule.general.plain_words", "rule.club.agenda_first"])

    def test_trigger_still_filters(self) -> None:
        self.assertEqual(self.ids(self.resolved(self.demo_session, "pre_write")), ["rule.general.plain_words"])

    def test_markdown_output_and_session_path_forms(self) -> None:
        for ref in (self.jah_rel(self.demo_session), self.demo_session, str(self.p(self.demo_session))):
            with self.subTest(ref=ref):
                result = run("resolve-rules", ref, "--trigger", "session_start")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("**Rule ids:** `rule.general.plain_words`, `rule.demo.outline_first`", result.stdout)
        result = run("resolve-rules", "users/test/nowhere", "--trigger", "session_start")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Session not found", result.stderr)

    # -- load_rules (signature kept for compile-context)
    def test_load_rules_by_context_path(self) -> None:
        cases = (("projects/demo", ["rule.demo.outline_first", "rule.general.plain_words"]),
                 (self.club_path, ["rule.club.agenda_first", "rule.general.plain_words"]),
                 ("personal", ["rule.general.plain_words"]))
        for rel, expected in cases:
            with self.subTest(context=rel):
                rules = load_rules(self.principal_root, self.p(rel))
                self.assertEqual(sorted(r["id"] for r in rules), expected)
                self.assertTrue(all(isinstance(r["_path"], Path) and r["_path"].is_file() for r in rules))

    def test_load_rules_reads_where_the_layout_declares(self) -> None:
        paths = {r["id"]: r["_path"] for r in load_rules(self.principal_root, self.p("projects/demo"))}
        self.assertEqual(paths["rule.general.plain_words"], self.p(self.personal_rule))
        self.assertEqual(paths["rule.demo.outline_first"], self.p(self.demo_rule))

    def test_context_ids_are_declared_ids(self) -> None:
        self.assertEqual(project_id_from_path(self.p("projects/demo")), "project.demo")
        self.assertEqual(project_id_from_path(self.p(self.club_path)), "project.club")
        self.assertEqual(context_of(self.p("personal"))[0], "personal.main")

    def test_session_context_from_layout(self) -> None:
        session = resolve_session(self.jah_rel(self.club_session))
        self.assertEqual(session.path, self.p(self.club_session))
        self.assertEqual(session.context_id, "project.club")
        self.assertEqual(session.context_path, self.p(self.club_path))
        self.assertEqual(session.goal, "Plan the club's first meeting")

    def test_personal_rule_narrowed_by_applies_to(self) -> None:
        rule = self.p(self.personal_rule)
        rule.write_text(rule.read_text(encoding="utf-8") + "applies_to:\n  - project.club\n", encoding="utf-8")
        self.assertNotIn("rule.general.plain_words", self.ids(self.resolved(self.demo_session)))
        self.assertIn("rule.general.plain_words", self.ids(self.resolved(self.club_session)))

    def test_pattern_applies_to_does_not_narrow_scope(self) -> None:
        rule = self.p(self.personal_rule)
        rule.write_text(rule.read_text(encoding="utf-8") + "applies_to:\n  - demo outline\n", encoding="utf-8")
        loaded = load_rules(self.principal_root, self.p(self.club_path))
        self.assertIn("rule.general.plain_words", [r["id"] for r in loaded])

    # -- check-write (§3 step 1)
    def check(self, target: str, session: str | None = None) -> str:
        result = run("check-write", self.jah_rel(session or self.demo_session), "--target", target)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()[1]

    def test_check_write_levels(self) -> None:
        cases = ((self.jah_rel("personal/profile.md"), "L4"),
                 (self.jah_rel(self.registry), "L4"),
                 (self.jah_rel(f"{self.demo_session}/output.md"), "L2"),
                 (self.jah_rel(self.demo_session), "L2"),
                 (self.jah_rel(f"{self.club_session}/output.md"), "L3"),
                 (self.jah_rel("projects/demo/context.md"), "L3"),
                 (self.jah_rel(self.demo_rule), "L3"),
                 ("system/engines/layout.py", "L5"),
                 ("system/agent/agency.md", "L5"))
        for target, level in cases:
            with self.subTest(target=target):
                self.assertEqual(self.check(target), f"level: {level}")

    def test_check_write_l2_only_inside_the_current_session(self) -> None:
        self.assertEqual(self.check(self.jah_rel(f"{self.club_session}/output.md"), self.club_session), "level: L2")
        self.assertEqual(self.check(self.jah_rel(f"{self.demo_session}/output.md"), self.club_session), "level: L3")

    def test_check_write_target_forms(self) -> None:
        session = self.p(self.demo_session)
        self.assertEqual(classify_write_level("personal/profile.md", session), "L4")
        self.assertEqual(classify_write_level(str(self.p(self.registry)), session), "L4")
        self.assertEqual(classify_write_level(f"./{self.jah_rel(self.demo_session)}/trace.md", session), "L2")

    def test_check_write_advises_on_l4(self) -> None:
        result = run("check-write", self.jah_rel(self.demo_session), "--target", self.jah_rel(self.registry), "--strict")
        self.assertEqual(result.returncode, 1)
        self.assertIn("is L4", result.stderr)
        self.assertIn("type-system work", result.stderr)

    def test_type_system_targets(self) -> None:
        self.assertTrue(is_type_system_target(self.jah_rel(self.registry)))
        self.assertTrue(is_type_system_target(str(layout.types_root() / "page" / "README.md")))
        self.assertTrue(is_type_system_target(self.jah_rel("projects/demo/instance.yaml")))
        self.assertTrue(is_type_system_target("system/bootstrap/types/page/type.yaml"))
        self.assertFalse(is_type_system_target(self.jah_rel("projects/demo/context.md")))


class RulesOldLayoutTest(RulesOnBothLayouts, RootTestCase):
    layout = "v0"
    demo_session = "projects/demo/sessions/2026-12-22-001"
    club_session = "projects/demo/program/projects/club/sessions/2026-12-20-001"
    registry = "registry.yaml"
    personal_rule = "personal/rules/general/plain-words.yaml"
    demo_rule = "projects/demo/rules/writing/outline-first.yaml"

    def test_membership_by_place_and_by_project_field(self) -> None:
        # The demo rule has no `project` field (its place says demo); the club rule names project.club.
        rule = self.p(self.demo_rule)
        rule.write_text(rule.read_text(encoding="utf-8") + "project: project.club\n", encoding="utf-8")
        self.assertEqual(self.ids(self.resolved(self.demo_session)), ["rule.general.plain_words"])
        self.assertIn("rule.demo.outline_first", self.ids(self.resolved(self.club_session)))


class RulesNewLayoutTest(RulesOnBothLayouts, RootTestCase):
    layout = "v1"
    demo_session = "items/sessions/demo.2026-12-22-001"
    club_session = "items/sessions/club.2026-12-20-001"
    registry = "setup/registry.yaml"
    personal_rule = "setup/rules/general/plain-words.yaml"
    demo_rule = "setup/rules/writing/outline-first.yaml"

    def test_rules_follow_their_in(self) -> None:
        rule = self.p(self.demo_rule)
        rule.write_text(rule.read_text(encoding="utf-8").replace("in: [project.demo]", "in: [project.club]"),
                        encoding="utf-8")
        self.assertEqual(self.ids(self.resolved(self.demo_session)), ["rule.general.plain_words"])
        self.assertEqual(self.ids(self.resolved(self.club_session)),
                         ["rule.general.plain_words", "rule.club.agenda_first", "rule.demo.outline_first"])

    def test_personal_main_in_applies_everywhere(self) -> None:
        rule = self.p(self.personal_rule)
        rule.write_text(rule.read_text(encoding="utf-8") + "in: [personal.main]\n", encoding="utf-8")
        self.assertIn("rule.general.plain_words", self.ids(self.resolved(self.club_session)))
