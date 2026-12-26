"""The skills engine (dev-plan lane K1) on temporary copies of the fixtures.

Scope tests pin `root-v1` (`layout="v1"`), whatever JAH_TEST_LAYOUT says: on
v0, `layout.in_scope` does not treat `skill` as a setup type, and K1 does not
touch `layout.py`. Every test skill is written into the test's own copy; the
shared fixture holds the `skill` type and an empty `setup/skills/` only.
Tests that find skills in a type package run on the selected layout, so they
cover both.

Available Skills is tested through `skill_sections` itself: compile's two
sections come from J13, which imports it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

import layout
from fixtures import PRINCIPAL, use_root
from skills import export, lib, resolve, validate

ENGINES = Path(__file__).resolve().parents[1]
SYSTEM_DIR = ENGINES.parent
CLI = ENGINES / "cli.py"
GOAL = "Expand the demo outline into steps"


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=120)


def skill_body(name: str, description: str | None = None, extra: str = "", body: str = "") -> str:
    description = description or f"Turn an outline into numbered steps ({name}). Use when expanding an outline."
    return (f"---\nname: {name}\ndescription: {description}\n{extra}---\n\n# {name}\n\n"
            f"## The way\nOne outline line, one step.\n{body}")


class SkillTestCase(unittest.TestCase):
    layout: str | None = "v1"

    def setUp(self) -> None:
        self.root = use_root(self, layout=self.layout)
        self.p = self.root / "users" / PRINCIPAL

    def home(self) -> Path:
        home = layout.store_for("skill")
        self.assertIsNotNone(home, "root-v1 declares setup/skills/")
        return home

    def add_skill(self, name: str, folder: Path | None = None, in_: list[str] | None = None,
                  status: str = "active", skill_md: str | None = None, check: bool = True,
                  **fields: object) -> Path:
        path = (folder or self.home()) / name
        path.mkdir(parents=True)
        data: dict = {"id": f"skill.{name}", "type": "skill", "name": name,
                      "domain": "turning an outline into steps",
                      "way": "Each outline line becomes one step a stranger can do.", "status": status}
        if in_ is not None:
            data["in"] = in_
        data.update(fields)
        data["fields"] = {"skill": {"type": "document", "storage": "SKILL.md"},
                          "check": {"type": "document", "storage": "check.md"}}
        (path / "instance.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        (path / "SKILL.md").write_text(skill_md if skill_md is not None else skill_body(name), encoding="utf-8")
        if check:
            (path / "check.md").write_text(f"# Check: {name}\n\n- every step is one outline line\n", encoding="utf-8")
        return path

    def session(self, context_id: str) -> Path:
        (entry,) = layout.linked_items(context_id, "session")["session"]
        return self.p / entry["path"]

    def workflow(self, wid: str) -> dict:
        for folder in layout.collections("workflow"):
            for child in sorted(folder.iterdir()):
                inst = child / "instance.yaml"
                if inst.is_file():
                    data = yaml.safe_load(inst.read_text(encoding="utf-8"))
                    if data.get("id") == wid:
                        data["_path"] = child
                        return data
        self.fail(f"no workflow {wid}")

    def set_field(self, instance: Path, key: str, value: object) -> None:
        data = yaml.safe_load(instance.read_text(encoding="utf-8"))
        data[key] = value
        instance.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


class ScopeTest(SkillTestCase):
    """A demo skill shows in demo's sessions only; nested projects do not inherit (v1)."""

    def test_project_skill_shows_in_demo_and_not_in_club(self) -> None:
        self.add_skill("outline-to-steps", in_=["project.demo"])
        demo = resolve.skill_sections(self.session("project.demo"), [], GOAL, "")
        club = resolve.skill_sections(self.session("project.club"), [], GOAL, "")
        self.assertEqual(set(demo), {"Resolved Skills", "Available Skills"})
        self.assertIn("| skill.outline-to-steps |", demo["Available Skills"])
        self.assertIn("resolve-skill <id>", demo["Available Skills"])
        self.assertNotIn("skill.outline-to-steps", club["Available Skills"])
        self.assertEqual(club["Available Skills"], resolve.NONE_AVAILABLE)
        for body in list(demo.values()) + list(club.values()):
            self.assertFalse(body.lstrip().startswith("##"), "bodies carry no `##` heading")
            self.assertTrue(body.endswith("\n"))

    def test_a_skill_with_no_in_applies_everywhere(self) -> None:
        self.add_skill("plain-steps")
        club = resolve.skill_sections(self.session("project.club"), [], GOAL, "")
        self.assertIn("| skill.plain-steps |", club["Available Skills"])

    def test_the_goal_decides_and_applies_to_points(self) -> None:
        self.add_skill("outline-to-steps", in_=["project.demo"])
        self.add_skill("tax-forms", in_=["project.demo"], domain="filling tax forms", way="Line by line.",
                       skill_md=skill_body("tax-forms", "Fill a tax form line by line. Use for taxes."))
        self.add_skill("page-polish", domain="polishing", way="Read aloud.",
                       skill_md=skill_body("page-polish", "Polish prose by reading it aloud. Use on drafts."),
                       applies_to=["workflow.demo.expand_page"])
        session = self.session("project.demo")
        plain = resolve.skill_sections(session, [], GOAL, "")["Available Skills"]
        self.assertIn("skill.outline-to-steps", plain)
        self.assertNotIn("skill.tax-forms", plain)
        self.assertNotIn("skill.page-polish", plain)
        invoked = resolve.skill_sections(session, [self.workflow("workflow.demo.expand_page")], GOAL, "")
        rows = [line for line in invoked["Available Skills"].splitlines() if line.startswith("| skill.")]
        self.assertEqual([r.split(" |")[0] for r in rows], ["| skill.page-polish", "| skill.outline-to-steps"])

    def test_at_most_eight_and_the_context_first(self) -> None:
        for n in range(10):
            self.add_skill(f"outline-way-{n}")
        self.add_skill("zz-outline-demo", in_=["project.demo"])
        body = resolve.skill_sections(self.session("project.demo"), [], GOAL, "")["Available Skills"]
        rows = [line for line in body.splitlines() if line.startswith("| skill.")]
        self.assertEqual(len(rows), resolve.AVAILABLE_LIMIT)
        self.assertTrue(rows[0].startswith("| skill.zz-outline-demo |"))

    def test_draft_and_deprecated_skills_are_not_offered(self) -> None:
        self.add_skill("outline-draft", status="draft")
        self.add_skill("outline-old", status="deprecated")
        body = resolve.skill_sections(self.session("project.demo"), [], GOAL, "")["Available Skills"]
        self.assertEqual(body, resolve.NONE_AVAILABLE)


class ResolvedTest(SkillTestCase):
    def test_a_workflow_that_lists_a_skill_resolves_it_in_full(self) -> None:
        path = self.add_skill("outline-to-steps", in_=["project.demo"])
        wf = self.workflow("workflow.demo.expand_page")
        self.set_field(wf["_path"] / "instance.yaml", "skills", ["skill.outline-to-steps"])
        wf = self.workflow("workflow.demo.expand_page")
        out = resolve.skill_sections(self.session("project.demo"), [wf], GOAL, "")
        resolved = out["Resolved Skills"]
        self.assertIn("### skill.outline-to-steps", resolved)
        self.assertIn((path / "SKILL.md").read_text(encoding="utf-8").strip(), resolved)
        self.assertIn("**named by:** workflow.demo.expand_page", resolved)
        self.assertIn("check.md", resolved)
        self.assertNotIn("skill.outline-to-steps", out["Available Skills"])

    def test_the_session_names_skills_and_scope_does_not_filter_them(self) -> None:
        self.add_skill("club-agenda", in_=["project.club"], domain="agendas", way="Agenda first.",
                       skill_md=skill_body("club-agenda", "Write the agenda before the meeting. Use for meetings."))
        self.add_skill("outline-draft", status="draft")
        session = self.session("project.demo")
        self.set_field(session / "instance.yaml", "skills", ["skill.club-agenda", "skill.outline-draft", "skill.nope"])
        resolved = resolve.skill_sections(session, [], GOAL, "")["Resolved Skills"]
        self.assertIn("### skill.club-agenda", resolved)
        self.assertIn("**named by:** the session", resolved)
        self.assertIn("`skill.outline-draft` (named by the session) is draft", resolved)
        self.assertIn("`skill.nope` (named by the session) does not resolve", resolved)

    def test_nothing_named(self) -> None:
        out = resolve.skill_sections(self.session("project.demo"), [], GOAL, "")
        self.assertEqual(out["Resolved Skills"], resolve.NONE_NAMED)


class ResolveSkillCliTest(SkillTestCase):
    def test_prints_skill_md_and_lists_references(self) -> None:
        path = self.add_skill("outline-to-steps")
        (path / "references").mkdir()
        (path / "references" / "cases.md").write_text("# Cases\n", encoding="utf-8")
        result = run_cli("resolve-skill", "skill.outline-to-steps")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("## The way", result.stdout)
        self.assertIn("references/cases.md", result.stdout)
        self.assertEqual(run_cli("resolve-skill", "outline-to-steps").returncode, 0)
        record = run_cli("resolve-skill", "skill.outline-to-steps", "--json")
        self.assertIn('"status": "active"', record.stdout)

    def test_unknown_and_draft(self) -> None:
        self.add_skill("outline-draft", status="draft")
        self.assertEqual(run_cli("resolve-skill", "skill.nope").returncode, 1)
        draft = run_cli("resolve-skill", "skill.outline-draft")
        self.assertEqual(draft.returncode, 1)
        self.assertIn("is draft", draft.stderr)
        self.assertEqual(run_cli("resolve-skill", "skill.outline-draft", "--all").returncode, 0)


class ValidateTest(SkillTestCase):
    def issues(self) -> list[str]:
        return validate.validate()[1]

    def test_the_fixture_and_a_clean_skill_pass(self) -> None:
        self.assertEqual(self.issues(), [])
        self.add_skill("outline-to-steps", in_=["project.demo"], offers=["workflow.demo.expand_page"])
        self.assertEqual(self.issues(), [])
        layout.refresh_items()
        result = run_cli("validate-skills")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Skill validation passed. 1 skill(s), 1 active.", result.stdout)
        for command in ("validate-structure", "validate-registry"):
            with self.subTest(command=command):
                checked = run_cli(command)
                self.assertEqual(checked.returncode, 0, checked.stdout)

    def test_flags_a_users_path_a_name_mismatch_and_an_unknown_id(self) -> None:
        self.add_skill("leaky", skill_md=skill_body("leaky", body="\nSee users/test/personal/profile.md first.\n"))
        self.add_skill("misnamed", skill_md=skill_body("other-name"))
        wf = self.workflow("workflow.demo.expand_page")
        self.set_field(wf["_path"] / "instance.yaml", "skills", ["skill.missing"])
        issues = self.issues()
        self.assertTrue(any("leaky/SKILL.md" in i and "path under users/" in i for i in issues), issues)
        self.assertTrue(any("misnamed/SKILL.md" in i and "differs from its folder" in i for i in issues), issues)
        self.assertTrue(any("expand-page/instance.yaml" in i and "unknown skill 'skill.missing'" in i
                            for i in issues), issues)
        result = run_cli("validate-skills")
        self.assertEqual(result.returncode, 1)
        self.assertIn("issue(s) found", result.stdout)

    def test_flags_what_is_private_or_not_the_standard(self) -> None:
        profile = layout.field_path(layout.field_path(self.p, "personal"), "profile")
        line = "Prefers plain words and short sentences in every written answer."
        profile.write_text(profile.read_text(encoding="utf-8") + f"\n- {line}\n", encoding="utf-8")
        self.add_skill("contexty", skill_md=skill_body("contexty", body="\nUsed for project.demo only.\n"))
        self.add_skill("linky", skill_md=skill_body("linky", body="\nRead [the page](jah:page.demo-notes).\n"))
        self.add_skill("copied", skill_md=skill_body("copied", body=f"\n{line}\n"))
        self.add_skill("extra-key", skill_md=skill_body("extra-key", extra="version: 2\n"))
        self.add_skill("Bad_Name", skill_md=skill_body("Bad_Name"))
        self.add_skill("no-check", check=False)
        self.add_skill("long-desc", skill_md=skill_body("long-desc", "x" * 1100))
        rec = self.add_skill("wrong-id")
        self.set_field(rec / "instance.yaml", "id", "skill.something-else")
        loose = self.home() / "loose"
        loose.mkdir()
        (loose / "SKILL.md").write_text(skill_body("loose"), encoding="utf-8")
        broken = self.add_skill("broken")
        (broken / "instance.yaml").write_text("id: skill.broken\nin: [project.demo]\\nstatus: active\n", encoding="utf-8")
        retyped = self.add_skill("retyped")
        self.set_field(retyped / "instance.yaml", "type", "workflow")
        text = "\n".join(self.issues())
        self.assertIn("names the context project.demo", text)
        self.assertIn("jah: link", text)
        self.assertIn("repeats the principal's profile or preferences", text)
        self.assertIn("'version' is not in the Agent Skills standard", text)
        self.assertIn("must be lowercase letters", text)
        self.assertIn("no-check: no check.md", text)
        self.assertIn("description is 1100 characters", text)
        self.assertIn("a skill's id is 'skill.wrong-id'", text)
        self.assertIn("loose: has a SKILL.md but no instance.yaml", text)
        self.assertIn("broken/instance.yaml: is not a YAML mapping", text)
        self.assertIn("retyped/instance.yaml: has type 'workflow', not skill", text)

    def test_names_are_unique_across_places(self) -> None:
        self.add_skill("outline-to-steps")
        package = self.p / "setup/types/page"
        self.set_field(package / "instance.yaml", "fields",
                       dict(yaml.safe_load((package / "instance.yaml").read_text(encoding="utf-8"))["fields"],
                            skills={"type": "directory", "content_type": "skill", "storage": "skills/"}))
        self.add_skill("outline-to-steps", folder=package / "skills")
        text = "\n".join(self.issues())
        self.assertIn("skill name 'outline-to-steps' is not unique", text)


class ExportTest(SkillTestCase):
    def test_links_active_skills_and_skips_a_real_folder(self) -> None:
        self.add_skill("outline-to-steps")
        self.add_skill("social-nerve")
        self.add_skill("outline-draft", status="draft")
        real = self.root / ".claude/skills/social-nerve"
        real.mkdir(parents=True)
        (real / "SKILL.md").write_text("hand made\n", encoding="utf-8")

        planned = export.plan(self.root)
        self.assertFalse((self.root / ".agents").exists(), "a dry run writes nothing")
        result = run_cli("export-skills")
        self.assertEqual(result.returncode, 0, result.stderr)
        done = {(a.action, a.entry) for a in export.plan(self.root)}
        self.assertEqual({(a.action, a.entry) for a in planned if a.action != "linked"},
                         {("skipped", ".claude/skills/social-nerve")})

        for host in (".claude/skills", ".agents/skills"):
            link = self.root / host / "outline-to-steps"
            self.assertTrue(link.is_symlink(), host)
            self.assertFalse(os.path.isabs(os.readlink(link)), "links are relative")
            self.assertEqual(link.resolve(), (self.home() / "outline-to-steps").resolve())
            self.assertTrue((link / "SKILL.md").is_file())
            self.assertFalse((self.root / host / "outline-draft").exists(), "drafts are not exported")
        self.assertTrue((self.root / ".agents/skills/social-nerve").is_symlink())
        self.assertFalse(real.is_symlink())
        self.assertEqual((real / "SKILL.md").read_text(encoding="utf-8"), "hand made\n")
        self.assertIn("skipped", result.stdout)
        self.assertIn(("unchanged", ".claude/skills/outline-to-steps"), done)
        self.assertIn(("skipped", ".claude/skills/social-nerve"), done)

    def test_retired_skills_lose_their_links_and_foreign_links_stay(self) -> None:
        path = self.add_skill("outline-to-steps")
        export.export(self.root)
        foreign_target = Path(tempfile.mkdtemp(prefix="jah-foreign-"))
        self.addCleanup(shutil.rmtree, foreign_target, True)
        os.symlink(foreign_target, self.root / ".claude/skills/someone-elses")
        self.set_field(path / "instance.yaml", "status", "deprecated")
        actions = {(a.action, a.entry) for a in export.export(self.root)}
        self.assertIn(("removed", ".claude/skills/outline-to-steps"), actions)
        self.assertIn(("removed", ".agents/skills/outline-to-steps"), actions)
        self.assertFalse((self.root / ".claude/skills/outline-to-steps").exists())
        self.assertTrue(path.is_dir(), "the skill itself stays")
        self.assertTrue((self.root / ".claude/skills/someone-elses").is_symlink())

    def test_a_link_to_an_old_place_under_users_is_pointed_again(self) -> None:
        self.add_skill("outline-to-steps")
        host = self.root / ".claude/skills"
        host.mkdir(parents=True)
        os.symlink("../../users/test/setup/workflows/expand-page", host / "outline-to-steps")
        actions = {(a.action, a.entry) for a in export.export(self.root)}
        self.assertIn(("updated", ".claude/skills/outline-to-steps"), actions)
        self.assertEqual((host / "outline-to-steps").resolve(), (self.home() / "outline-to-steps").resolve())


class EitherLayoutTest(SkillTestCase):
    """Skills a type package declares are found on the selected layout (v0 or v1)."""

    layout = None

    def test_a_type_package_skill_resolves_on_either_layout(self) -> None:
        package = layout.types_root() / "page"
        data = yaml.safe_load((package / "instance.yaml").read_text(encoding="utf-8"))
        data["fields"]["skills"] = {"id": "directory.skills.page", "type": "directory",
                                    "content_type": "skill", "storage": "skills/"}
        (package / "instance.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        self.add_skill("page-polish", folder=package / "skills")
        self.assertEqual([s.id for s in lib.find_skills()], ["skill.page-polish"])
        result = run_cli("resolve-skill", "skill.page-polish")
        self.assertEqual(result.returncode, 0, result.stderr)
        session = self.session("project.demo")
        self.set_field(session / "instance.yaml", "skills", ["skill.page-polish"])
        resolved = resolve.skill_sections(session, [], GOAL, "")["Resolved Skills"]
        self.assertIn("### skill.page-polish", resolved)
        self.assertEqual(validate.validate()[1], [])

    def test_no_skills(self) -> None:
        self.assertEqual(lib.find_skills(), [])
        out = resolve.skill_sections(self.session("project.demo"), [], GOAL, "")
        self.assertEqual(out, {"Resolved Skills": resolve.NONE_NAMED, "Available Skills": resolve.NONE_AVAILABLE})
        self.assertEqual(export.export(self.root), [])
        self.assertFalse((self.root / ".claude").exists())
        result = run_cli("validate-skills")
        self.assertEqual(result.returncode, 0, result.stdout)


class ContractTest(unittest.TestCase):
    def test_resolve_does_not_import_compile_at_load(self) -> None:
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import skills.resolve; "
                "print('context.compile' in sys.modules)")
        result = subprocess.run([sys.executable, "-c", code, str(ENGINES)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.stdout.strip(), "False", result.stderr)

    def test_the_cli_lists_the_three_commands(self) -> None:
        import cli

        for name, module in (("resolve-skill", "skills.resolve"), ("validate-skills", "skills.validate"),
                             ("export-skills", "skills.export")):
            self.assertEqual(cli.COMMANDS[name], (module, "main"))
        self.assertIn("export-skills", cli.usage())


class InitTest(unittest.TestCase):
    """`system/` copied to a scratch folder runs its own init_jah.py and gets the skills home."""

    def test_init_jah_seeds_setup_skills(self) -> None:
        scratch = Path(tempfile.mkdtemp(prefix="jah-init-")).resolve()
        self.addCleanup(shutil.rmtree, scratch, True)
        shutil.copytree(SYSTEM_DIR, scratch / "system", symlinks=True,
                        ignore=shutil.ignore_patterns(".venv", "node_modules", "dist", "__pycache__", ".DS_Store",
                                                      "fixtures"))
        env = {k: v for k, v in os.environ.items() if k not in ("JAH_ROOT", "JAH_NOW", "JAH_STATE")}
        env["JAH_STATE"] = str(scratch / ".state")
        init = subprocess.run([sys.executable, str(scratch / "system/release/scripts/init_jah.py"), "test"],
                              capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(init.returncode, 0, init.stdout + init.stderr)
        setup = scratch / "users/test/setup"
        home = yaml.safe_load((setup / "skills/instance.yaml").read_text(encoding="utf-8"))
        self.assertEqual((home["content_type"], home["id"]), ("skill", "directory.skills.setup"))
        declared = yaml.safe_load((setup / "instance.yaml").read_text(encoding="utf-8"))["fields"]["skills"]
        self.assertEqual(declared["storage"], "skills/")
        self.assertTrue((setup / "types/skill/type.yaml").is_file())
        self.assertTrue((setup / "types/skill/SKILL.template.md").is_file())
        registry = yaml.safe_load((setup / "registry.yaml").read_text(encoding="utf-8"))
        self.assertEqual(registry["types"]["skill"]["path"], "types/skill")
        env["JAH_ROOT"] = str(scratch)
        cli = scratch / "system/engines/cli.py"
        for command, passed in (("validate-registry", "Registry validation passed."),
                                ("validate-structure", "Structural validation passed."),
                                ("validate-skills", "Skill validation passed.")):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, str(cli), command], capture_output=True, text=True,
                                        env=env, timeout=120)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(passed, result.stdout)


if __name__ == "__main__":
    unittest.main()
