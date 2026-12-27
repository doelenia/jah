"""migrate-storage (switch-plan lane S7) on temporary copies of the fixtures.

The test of the plan (§0.2): S1 wrote `root-v1` by hand from §1; this tool
produces it from `root-v0`. `test_apply_meets_root_v1` lists every difference
(files; parsed YAML except `system_version`; bytes of other files;
`moved.yaml` and `migrations/` aside, though `moved.yaml`'s `ids` must equal
root-v1's) and compares the list with
KNOWN_DIFFERENCES, where each is recorded with the reading behind it. They
are reported to the coordinator, who decides at step 1's integration whether
the fixture or the tool changes; neither is patched here. A difference not in
the list fails the test.

Every test picks its layout through make_root, so this file runs the same
under either JAH_TEST_LAYOUT.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import yaml

import layout
from fixtures import PRINCIPAL, use_root
from storage import make_prose, migrate

CLI = Path(__file__).resolve().parents[1] / "cli.py"
CLUB = "projects/demo/program/projects/club"

# Every difference between the tool's output and root-v1, with the reading that
# explains it. Reported, not patched (switch-plan §0.2). The step-1 integration
# settled them all: A and B (README files, the seed wording of items/ and setup/)
# and D (three more starter-type prose keys) by giving root-v1 the tool's output;
# C by widening §1.2 to the starter types' prose (see make_prose.py). None is left,
# so any difference now fails the test.
KNOWN_DIFFERENCES: dict[str, str] = {}


def snapshot(root: Path) -> dict:
    """Every folder and file under a Jah root (its `system` link aside): mode and bytes."""
    out: dict = {}
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        if d == root:
            dirnames[:] = [n for n in dirnames if n != "system"]
        for name in dirnames:
            out[(d / name).relative_to(root).as_posix()] = "dir"
        for name in filenames:
            path = d / name
            out[path.relative_to(root).as_posix()] = (stat.S_IMODE(path.stat().st_mode), path.read_bytes())
    return out


def _yaml_diff(a: object, b: object, path: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for key in list(a) + [k for k in b if k not in a]:
            where = f"{path}{key}"
            if key not in b:
                out.append(f"{where} only in the tool")
            elif key not in a:
                out.append(f"{where} only in root-v1")
            else:
                out += _yaml_diff(a[key], b[key], where + ".")
        return out
    return [] if a == b else [f"{path.rstrip('.')} differs"]


def differences(got: Path, want: Path) -> list[str]:
    """Differences between two principal folders, as §3 compares them."""

    def files(base: Path) -> set[str]:
        return {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}

    def aside(rel: str) -> bool:
        return rel == "setup/moved.yaml" or rel.startswith("setup/migrations/")

    g, w = files(got), files(want)
    out = [f"only in the tool: {r}" for r in sorted(g - w) if not aside(r)]
    out += [f"only in root-v1: {r}" for r in sorted(w - g) if not aside(r)]
    for rel in sorted(g & w):
        if aside(rel):
            continue
        a, b = (got / rel).read_bytes(), (want / rel).read_bytes()
        if a == b:
            continue
        if rel.endswith((".yaml", ".yml")):
            da, db = yaml.safe_load(a), yaml.safe_load(b)
            if rel == "instance.yaml":
                da.pop("system_version", None)
                db.pop("system_version", None)
            out += [f"{rel}: {d}" for d in _yaml_diff(da, db)]
        else:
            out.append(f"{rel}: bytes differ")
    return out


def run_cli(*args: str, command: str = "migrate-storage") -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), command, *args], capture_output=True, text=True,
                          env=dict(os.environ), timeout=300)


def resolve(id_: str) -> str | None:
    """What `resolve-id` prints for an id (in this test's JAH_ROOT), or None when it does not resolve."""
    result = run_cli(id_, "--json", command="resolve-id")
    return json.loads(result.stdout)["path"] if result.returncode == 0 else None


class MigrateTestCase(unittest.TestCase):
    """A fresh root-v0 copy per test (`self.root`, `self.p`); `self.reference()` gives a root-v1 copy."""

    def setUp(self) -> None:
        self.root = use_root(self, layout="v0")
        self.p = self.root / "users" / PRINCIPAL
        self.scratch = Path(os.environ["JAH_STATE"]) / "migrate"  # plan files: inside the test's JAH_STATE
        self.scratch.mkdir()

    def reference(self) -> Path:
        saved = {k: os.environ.get(k) for k in ("JAH_ROOT", "JAH_NOW", "JAH_STATE")}
        ref = use_root(self, layout="v1")
        for key, value in saved.items():  # this test's JAH_ROOT stays the v0 copy
            os.environ[key] = value
        return ref / "users" / PRINCIPAL

    def plan_and_apply(self) -> tuple[migrate.Plan, Path]:
        planned = migrate.plan(self.root)
        saved = self.scratch / "plan.json"
        planned.save(saved)
        return planned, migrate.apply(migrate.Plan.load(saved))

    def write(self, rel: str, text: str) -> Path:
        path = self.p / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.p / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def yaml_at(self, rel: str) -> dict:
        return yaml.safe_load((self.p / rel).read_text(encoding="utf-8"))


class MeetRootV1Test(MigrateTestCase):
    def test_plan_writes_nothing(self) -> None:
        before = snapshot(self.root)
        planned = migrate.plan(self.root)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(planned.counts["contexts"], 3)
        self.assertEqual(planned.counts["stores"], 5)
        self.assertEqual(planned.counts["sessions_renamed"], 2)
        self.assertEqual(planned.undeclared, [])

    def test_apply_meets_root_v1(self) -> None:
        want = self.reference()
        self.plan_and_apply()
        found = differences(self.p, want)
        unexpected = [d for d in found if d not in KNOWN_DIFFERENCES]
        missing = [d for d in KNOWN_DIFFERENCES if d not in found]
        self.assertEqual((unexpected, missing), ([], []),
                         "differences from root-v1 changed:\n  " + "\n  ".join(found))
        self.assertTrue(self.yaml_at("instance.yaml")["system_version"])
        # moved.yaml's paths also list each dissolved folder; its ids are root-v1's
        want_ids = yaml.safe_load((want / "setup/moved.yaml").read_text(encoding="utf-8"))["ids"]
        self.assertEqual(self.yaml_at("setup/moved.yaml")["ids"], want_ids)

    def test_old_session_ids_resolve_to_the_new_ones(self) -> None:
        self.assertEqual(resolve("session.2026-12-22-001"), f"users/{PRINCIPAL}/projects/demo/sessions/2026-12-22-001")
        planned, _ = self.plan_and_apply()
        self.assertEqual(planned.session_ids, {"session.2026-12-22-001": "session.demo.2026-12-22-001",
                                               "session.2026-12-20-001": "session.club.2026-12-20-001"})
        self.assertEqual(planned.repeated_session_ids, {})
        ids = self.yaml_at("setup/moved.yaml")["ids"]
        self.assertEqual(ids["session.2026-12-22-001"], "session.demo.2026-12-22-001")
        self.assertEqual(resolve("session.2026-12-22-001"), f"users/{PRINCIPAL}/items/sessions/demo.2026-12-22-001")
        self.assertEqual(resolve("session.2026-12-20-001"), f"users/{PRINCIPAL}/items/sessions/club.2026-12-20-001")
        self.assertEqual(resolve("session.demo.2026-12-22-001"), f"users/{PRINCIPAL}/items/sessions/demo.2026-12-22-001")

    def test_items_yaml_comes_from_refresh_items(self) -> None:
        _, manifest = self.plan_and_apply()
        records = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
        derived = sorted(r["path"] for r in records if r.get("derived"))
        self.assertEqual(derived, ["personal/items.yaml", "projects/demo/items.yaml", f"{CLUB}/items.yaml"])
        self.assertEqual(layout.version(), "v1")
        self.assertEqual(layout.stale_items(), [])
        self.assertEqual(records[-1], {"op": "done"})

    def test_reverse_gives_root_v0_back_byte_for_byte(self) -> None:
        before = snapshot(self.root)
        _, manifest = self.plan_and_apply()
        self.assertNotEqual(snapshot(self.root), before)
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)

    def test_moves_rewrite_what_section_1_names(self) -> None:
        trace = (self.p / "projects/demo/sessions/2026-12-22-001/trace.md").read_bytes()
        planned, _ = self.plan_and_apply()
        session = self.yaml_at("items/sessions/demo.2026-12-22-001/instance.yaml")
        self.assertEqual((session["id"], session["in"]), ("session.demo.2026-12-22-001", ["project.demo"]))
        self.assertNotIn("main_instance", session)
        self.assertEqual(self.yaml_at("items/tasks/walk-demo/instance.yaml")["session"], "session.demo.2026-12-22-001")
        entry = self.yaml_at("items/knowledge/entries/general/demo-steps-from-outlines.yaml")
        self.assertEqual(entry["grounded_in"], ["users/test/items/sessions/demo.2026-12-22-001/output.md"])
        self.assertNotIn("protocol", self.yaml_at("projects/instance.yaml"))
        self.assertEqual(self.yaml_at("personal/documents/instance.yaml")["sensitivity"], "high")
        moved = self.yaml_at("setup/moved.yaml")
        self.assertEqual(moved["paths"]["projects/demo/sessions/2026-12-22-001"], "items/sessions/demo.2026-12-22-001")
        self.assertEqual(moved["ids"]["directory.sessions.club"], "directory.sessions.items")
        # session history is not rewritten
        self.assertEqual((self.p / "items/sessions/demo.2026-12-22-001/trace.md").read_bytes(), trace)
        self.assertEqual({s["new"] for s in planned.sessions},
                         {"session.demo.2026-12-22-001", "session.club.2026-12-20-001"})

    def test_starter_prose_the_switch_changed(self) -> None:
        self.edit("types/workflow/type.yaml", "agent_protocol:\n", "agent_protocol:\n  - \"My own line.\"\n")
        planned, _ = self.plan_and_apply()
        boot = Path(migrate.BOOTSTRAP) / "types"
        for name, key in (("page", "agent_protocol"), ("personal", "description"), ("project", "description"),
                          ("task", "agent_protocol")):
            current = yaml.safe_load((boot / name / "type.yaml").read_text(encoding="utf-8"))[key]
            self.assertEqual(self.yaml_at(f"setup/types/{name}/type.yaml")[key], current, name)
        kept = {(r["file"], r["key"]) for r in planned.unrewritten if r["area"] == "type prose"}
        self.assertEqual(kept, {("users/test/setup/types/principal/type.yaml", "description"),
                                ("users/test/setup/types/interface/type.yaml", "description"),
                                ("users/test/setup/types/workflow/type.yaml", "agent_protocol")})
        self.assertEqual(self.yaml_at("setup/types/workflow/type.yaml")["agent_protocol"][0], "My own line.")
        line = next(r["line"] for r in planned.unrewritten if r["area"] == "type prose" and r["key"] == "description"
                    and "principal" in r["file"])
        self.assertTrue((self.p / "setup/types/principal/type.yaml").read_text(encoding="utf-8")
                        .splitlines()[line - 1].startswith("description:"))

    def test_refuses_the_new_layout(self) -> None:
        ref = self.reference().parents[1]
        with self.assertRaisesRegex(migrate.MigrateError, "already on the new layout"):
            migrate.plan(ref)


class ProseTableTest(unittest.TestCase):
    """prose_before_switch.json: what make_prose.py derives from the bootstrap diff."""

    def test_every_recorded_key_still_differs_from_the_bootstrap(self) -> None:
        table = json.loads(migrate.PROSE_FILE.read_text(encoding="utf-8"))
        self.assertEqual(table["before"], make_prose.BEFORE)
        for name, keys in table["types"].items():
            current = yaml.safe_load((Path(migrate.BOOTSTRAP) / "types" / name / "type.yaml").read_text(encoding="utf-8"))
            for key, old in keys.items():
                with self.subTest(type=name, key=key):
                    self.assertNotEqual(current[key], old)

    @unittest.skipUnless(
        subprocess.run(["git", "-C", str(make_prose.REPO), "cat-file", "-e", make_prose.BEFORE + "^{commit}"],
                       capture_output=True).returncode == 0, "git history with the pre-switch commit not available")
    def test_the_file_is_what_the_diff_gives(self) -> None:
        self.assertEqual(migrate.PROSE_FILE.read_text(encoding="utf-8"), make_prose.render(make_prose.build()))


class UndeclaredTest(MigrateTestCase):
    def test_undeclared_issues_folder_in_demo(self) -> None:
        # Like projects/jah/issues/ on the principal's Jah: demo keeps its issues/ folder but stops declaring it.
        self.edit("projects/demo/instance.yaml",
                  "  issues:\n    id: directory.issues.demo\n    type: directory\n    content_type: issue\n"
                  "    storage: issues/\n", "")
        want = self.reference()
        before = snapshot(self.root)
        planned = migrate.plan(self.root)
        self.assertEqual(planned.undeclared, [{"path": "projects/demo/issues", "context": "project.demo",
                                               "content_type": "issue", "home": "items/issues"}])
        manifest = migrate.apply(planned)
        self.assertFalse((self.p / "projects/demo/issues").exists())
        self.assertEqual(self.yaml_at("items/issues/notes-lose-block-ids/instance.yaml")["in"], ["project.demo"])
        found = differences(self.p, want)
        self.assertEqual(sorted(found), sorted(KNOWN_DIFFERENCES), "\n  ".join(found))
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)

    def test_undeclared_folder_with_an_issue_of_its_own(self) -> None:
        self.write(f"{CLUB}/issues/instance.yaml",
                   "id: directory.issues.club\ntype: directory\nname: Club Issues\nrole: container\n"
                   "content_type: issue\ninstances: \"<name>/instance.yaml\"\n")
        self.write(f"{CLUB}/issues/room-booking/instance.yaml",
                   "id: issue.club.room_booking\ntype: issue\nname: Room booking\nstatus: open\n")
        before = snapshot(self.root)
        planned = migrate.plan(self.root)
        self.assertEqual([u["path"] for u in planned.undeclared], [f"{CLUB}/issues"])
        manifest = migrate.apply(planned)
        issue = self.yaml_at("items/issues/room-booking/instance.yaml")
        self.assertEqual(issue["in"], ["project.club"])
        club = self.yaml_at(f"{CLUB}/items.yaml")
        self.assertIn("issue.club.room_booking", [e["id"] for e in club["issues"]])
        self.assertEqual(self.yaml_at("setup/moved.yaml")["ids"]["directory.issues.club"], "directory.issues.items")
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)


class RefusalTest(MigrateTestCase):
    def test_apply_refuses_a_changed_tree(self) -> None:
        planned = migrate.plan(self.root)
        self.edit("projects/demo/tasks/walk-demo/description.md", "", "One more line.\n")
        before = snapshot(self.root)
        with self.assertRaisesRegex(migrate.MigrateError, "changed since plan"):
            migrate.apply(planned)
        self.assertEqual(snapshot(self.root), before)

    def test_apply_refuses_a_file_added_since_plan(self) -> None:
        planned = migrate.plan(self.root)
        self.write("projects/demo/sessions/2026-12-22-002/instance.yaml", "id: session.2026-12-22-002\ntype: session\n")
        with self.assertRaisesRegex(migrate.MigrateError, "new since plan"):
            migrate.apply(planned)
        self.assertFalse((self.p / "setup").exists())

    def test_apply_refuses_an_existing_target(self) -> None:
        planned = migrate.plan(self.root)
        (self.p / "items").mkdir()
        before = snapshot(self.root)
        with self.assertRaisesRegex(migrate.MigrateError, "items: exists"):
            migrate.apply(planned)
        self.assertEqual(snapshot(self.root), before)

    def test_plan_stops_on_an_existing_target(self) -> None:
        (self.p / "setup").mkdir()
        with self.assertRaisesRegex(migrate.MigrateError, "target exists: setup"):
            migrate.plan(self.root)

    def test_context_folder_names_must_be_unique(self) -> None:
        self.write("projects/demo/program/projects/demo/instance.yaml",
                   "id: project.demo_again\ntype: project\nname: Demo again\nfields:\n  context:\n"
                   "    id: context.demo_again\n    type: context\n    storage: context.md\n")
        self.write("projects/demo/program/projects/demo/context.md", "# Demo again\n")
        with self.assertRaisesRegex(migrate.MigrateError, "unique"):
            migrate.plan(self.root)

    def test_reverse_refuses_after_a_change(self) -> None:
        _, manifest = self.plan_and_apply()
        self.write("items/sessions/demo.2026-12-22-002/instance.yaml", "id: session.demo.2026-12-22-002\n")
        with self.assertRaisesRegex(migrate.MigrateError, "new since apply"):
            migrate.reverse(manifest)
        self.assertTrue(manifest.is_file())

    def test_a_stopped_apply_can_be_reversed(self) -> None:
        before = snapshot(self.root)
        planned = migrate.plan(self.root)
        real = migrate._write_content
        calls = {"n": 0}

        def failing(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 5:
                raise OSError("disk full (simulated)")
            return real(*args, **kwargs)

        with mock.patch.object(migrate, "_write_content", failing):
            with self.assertRaisesRegex(migrate.MigrateError, "apply stopped"):
                migrate.apply(planned)
        manifest = self.p / planned.manifest
        self.assertTrue(manifest.is_file())
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)


class MergeTest(MigrateTestCase):
    def test_collisions_take_the_origin_slug(self) -> None:
        self.write("projects/demo/rules/general/plain-words.yaml",
                   "id: rule.demo.plain_words\ntype: rule\nname: Plain Words (demo)\nscope: project\n")
        self.write(f"{CLUB}/workflows/weekly-review/instance.yaml",
                   "id: workflow.club.weekly_review\ntype: workflow\nname: Club weekly review\nscope: project\n")
        (self.p / "projects/demo/pages/files/2026-12").mkdir(parents=True)
        (self.p / "projects/demo/pages/files/2026-12/9f2c1a.png").write_bytes(b"\x89PNG demo")
        before = snapshot(self.root)
        _, manifest = self.plan_and_apply()
        self.assertEqual(self.yaml_at("setup/rules/general/plain-words.yaml")["id"], "rule.general.plain_words")
        rule = self.yaml_at("setup/rules/general/demo.plain-words.yaml")
        self.assertEqual((rule["id"], rule["in"]), ("rule.demo.plain_words", ["project.demo"]))
        self.assertEqual(self.yaml_at("setup/workflows/weekly-review/instance.yaml")["id"], "workflow.personal.weekly_review")
        self.assertEqual(self.yaml_at("setup/workflows/club.weekly-review/instance.yaml")["in"], ["project.club"])
        self.assertEqual((self.p / "items/pages/files/2026-12/demo.9f2c1a.png").read_bytes(), b"\x89PNG demo")
        self.assertTrue((self.p / "items/pages/files/2026-12/9f2c1a.png").is_file())
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)

    def test_sessions_with_one_old_id_resolve_by_context(self) -> None:
        # On the principal's Jah 89 session ids repeat across projects.
        src = self.p / "projects/demo/sessions/2026-12-22-001"
        dst = self.p / f"{CLUB}/sessions/2026-12-22-001"
        dst.mkdir()
        for f in src.iterdir():
            (dst / f.name).write_bytes(f.read_bytes())
        self.edit(f"{CLUB}/sessions/2026-12-22-001/instance.yaml", "main_instance: users/test/projects/demo",
                  f"main_instance: users/test/{CLUB}")
        before = snapshot(self.root)
        planned = migrate.plan(self.root)
        self.assertEqual(planned.repeated_session_ids,
                         {"session.2026-12-22-001": ["session.club.2026-12-22-001", "session.demo.2026-12-22-001"]})
        self.assertEqual(planned.session_ids, {"session.2026-12-20-001": "session.club.2026-12-20-001"})
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            migrate._print_plan(planned, None)
        self.assertIn("old session ids not mapped (repeated): 1 ids, held by 2 sessions\n"
                      "    session.2026-12-22-001 -> session.club.2026-12-22-001, session.demo.2026-12-22-001\n",
                      printed.getvalue())
        saved = self.scratch / "plan.json"
        planned.save(saved)
        manifest = migrate.apply(migrate.Plan.load(saved))
        # a repeated old id names several sessions, so moved.yaml maps it to none of them
        ids = self.yaml_at("setup/moved.yaml")["ids"]
        self.assertNotIn("session.2026-12-22-001", ids)
        self.assertEqual(ids["session.2026-12-20-001"], "session.club.2026-12-20-001")
        self.assertIsNone(resolve("session.2026-12-22-001"))
        self.assertEqual(resolve("session.2026-12-20-001"), f"users/{PRINCIPAL}/items/sessions/club.2026-12-20-001")
        self.assertEqual(self.yaml_at("items/sessions/club.2026-12-22-001/instance.yaml")["id"],
                         "session.club.2026-12-22-001")
        self.assertEqual(self.yaml_at("items/sessions/demo.2026-12-22-001/instance.yaml")["id"],
                         "session.demo.2026-12-22-001")
        self.assertEqual(self.yaml_at("items/tasks/walk-demo/instance.yaml")["session"], "session.demo.2026-12-22-001")
        self.assertIn("session.2026-12-22-001", (self.p / "items/activity/current.yaml").read_text(encoding="utf-8"))
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)

    def test_links_follow_the_move_outside_session_folders(self) -> None:
        self.edit("projects/demo/context.md", "\n", "\nSee [the walk](tasks/walk-demo/description.md).\n")
        self.edit("projects/demo/tasks/walk-demo/description.md", "\n", "\nBack to [the context](../../context.md).\n")
        trace = self.p / "projects/demo/sessions/2026-12-22-001/trace.md"
        trace.write_text(trace.read_text(encoding="utf-8") + "\n[a task](../../tasks/walk-demo/description.md)\n",
                         encoding="utf-8")
        trace_bytes = trace.read_bytes()
        before = snapshot(self.root)
        _, manifest = self.plan_and_apply()
        self.assertIn("[the walk](../../items/tasks/walk-demo/description.md)",
                      (self.p / "projects/demo/context.md").read_text(encoding="utf-8"))
        self.assertIn("[the context](../../../projects/demo/context.md)",
                      (self.p / "items/tasks/walk-demo/description.md").read_text(encoding="utf-8"))
        self.assertEqual((self.p / "items/sessions/demo.2026-12-22-001/trace.md").read_bytes(), trace_bytes)
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)

    def test_an_archived_project_moves_too(self) -> None:
        self.write("projects/archive/instance.yaml",
                   "id: directory.archive.projects\ntype: directory\nname: Archive\nkind: project_archive\n"
                   "content_type: project\nprotocol: users/test/types/project/README.md\n")
        self.write("projects/archive/old/instance.yaml",
                   "id: project.old\ntype: project\nname: Old\nfields:\n  context:\n    id: context.old\n"
                   "    type: context\n    storage: context.md\n  sessions:\n    id: directory.sessions.old\n"
                   "    type: directory\n    content_type: session\n    storage: sessions/\n  sources:\n"
                   "    id: directory.sources.old\n    type: directory\n    content_type: source\n"
                   "    storage: sources/\n    catalog: index.md\n")
        self.write("projects/archive/old/context.md", "# Old\n")
        self.write("projects/archive/old/sessions/2026-11-02-001/instance.yaml",
                   "id: session.2026-11-02-001\ntype: session\nname: Session 2026-11-02-001\n"
                   "main_instance: users/test/projects/archive/old\n")
        self.write("projects/archive/old/sources/index.md", "# Sources Catalog\n\n- `files/notes.md`\n")
        self.write("projects/archive/old/sources/files/notes.md", "made up\n")
        before = snapshot(self.root)
        planned = migrate.plan(self.root)
        self.assertIn({"path": "projects/archive/old/sources", "context": "project.old", "sensitivity": None,
                       "files": 1}, planned.sensitive_sources)
        manifest = migrate.apply(planned)
        session = self.yaml_at("items/sessions/old.2026-11-02-001/instance.yaml")
        self.assertEqual((session["id"], session["in"]), ("session.old.2026-11-02-001", ["project.old"]))
        catalog = (self.p / "items/sources/index.md").read_text(encoding="utf-8")
        self.assertTrue(catalog.rstrip().endswith("## project.old\n\n# Sources Catalog\n\n- `files/old/notes.md`"))
        self.assertTrue((self.p / "items/sources/files/old/notes.md").is_file())
        self.assertNotIn("protocol", self.yaml_at("projects/archive/instance.yaml"))
        self.assertTrue((self.p / "projects/archive/old/items.yaml").is_file())
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)

    def test_files_lying_loose_in_a_source_collection_stay_with_their_context(self) -> None:
        self.edit("personal/sources/instance.yaml", "content_type: source\n", "content_type: source\nsensitivity: high\n")
        self.write("personal/sources/index.md", "# Sources\n\n| [letter.txt](letter.txt) | [bank/may.txt](bank/may.txt) |\n")
        self.write("personal/sources/letter.txt", "made up\n")
        self.write("personal/sources/bank/may.txt", "made up\n")
        self.write("personal/sources/files/bank/june.txt", "made up\n")
        before = snapshot(self.root)
        planned = migrate.plan(self.root)
        self.assertEqual(planned.sensitive_sources,
                         [{"path": "personal/sources", "context": "personal.main", "sensitivity": "high", "files": 3}])
        manifest = migrate.apply(planned)
        group = self.p / "items/sources/files/personal"
        for name in ("letter.txt", "bank/may.txt", "bank/june.txt"):
            self.assertTrue((group / name).is_file(), name)
            self.assertTrue(layout.is_sensitive(group / name), name)
        self.assertFalse((self.p / "items/sources/letter.txt").exists())
        self.assertFalse((self.p / "items/sources/bank").exists())
        catalog = (self.p / "items/sources/index.md").read_text(encoding="utf-8")
        self.assertIn("](files/personal/letter.txt)", catalog)
        self.assertIn("](files/personal/bank/may.txt)", catalog)
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)

    def test_a_sensitive_source_collection_keeps_its_marking(self) -> None:
        self.edit("personal/sources/instance.yaml", "content_type: source\n", "content_type: source\nsensitivity: high\n")
        self.write("personal/sources/files/scan.md", "made up\n")
        planned = migrate.plan(self.root)
        self.assertEqual(planned.sensitive_sources,
                         [{"path": "personal/sources", "context": "personal.main", "sensitivity": "high", "files": 1}])
        migrate.apply(planned)
        self.assertEqual(self.yaml_at("items/sources/files/personal/instance.yaml")["sensitivity"], "high")
        self.assertTrue(layout.is_sensitive(self.p / "items/sources/files/personal/scan.md"))


class ReferencesTest(MigrateTestCase):
    def test_unrewritten_references_are_listed(self) -> None:
        (self.root / ".mcp.json").write_text(
            '{"command": "users/test/connectors/routes.yaml"}\n', encoding="utf-8")
        (self.root / "notes").mkdir()
        (self.root / "notes/todo.md").write_text("Read users/test/personal/rules/general/plain-words.yaml\n",
                                                 encoding="utf-8")
        trace = self.p / "projects/demo/sessions/2026-12-22-001/trace.md"
        trace.write_text(trace.read_text(encoding="utf-8") + "\nSee users/test/projects/demo/tasks/walk-demo\n",
                         encoding="utf-8")
        planned = migrate.plan(self.root)
        refs = {(r["file"], r["path"], r["area"]) for r in planned.unrewritten}
        self.assertIn((".mcp.json", "connectors/routes.yaml", "outside users/"), refs)
        self.assertIn(("notes/todo.md", "personal/rules/general/plain-words.yaml", "outside users/"), refs)
        self.assertIn(("users/test/items/sessions/demo.2026-12-22-001/trace.md", "projects/demo/tasks/walk-demo",
                       "session history"), refs)
        self.assertGreater(planned.counts["unrewritten_by_area"].get("types", 0), 0)

    def test_never_walks_into_code_repos_or_pruned_folders(self) -> None:
        mention = "users/test/projects/demo/sessions/2026-12-22-001\n"
        self.write("projects/demo/tasks/walk-demo/code/.git/HEAD", "ref: refs/heads/main\n")
        self.write("projects/demo/tasks/walk-demo/code/notes.md", mention)
        self.write("projects/demo/tasks/walk-demo/node_modules/pkg/README.md", mention)
        (self.root / "repo/.git").mkdir(parents=True)
        (self.root / "repo/README.md").write_text(mention, encoding="utf-8")
        (self.root / ".claude/worktrees/x").mkdir(parents=True)
        (self.root / ".claude/worktrees/x/.git").write_text("gitdir: elsewhere\n", encoding="utf-8")
        (self.root / ".claude/worktrees/x/notes.md").write_text(mention, encoding="utf-8")
        before = snapshot(self.root)
        planned = migrate.plan(self.root)
        code = "projects/demo/tasks/walk-demo/code"
        self.assertEqual(planned.fingerprint[code], "repo")
        self.assertFalse([k for k in planned.fingerprint if k.startswith(code + "/")])
        self.assertFalse([k for k in planned.fingerprint if "/node_modules/" in k])
        files = {r["file"] for r in planned.unrewritten}
        self.assertFalse([f for f in files if "/code/" in f or "node_modules" in f or f.startswith(("repo/", ".claude/"))])
        manifest = migrate.apply(planned)
        self.assertTrue((self.p / "items/tasks/walk-demo/code/.git/HEAD").is_file())
        migrate.reverse(manifest)
        self.assertEqual(snapshot(self.root), before)


class CommandTest(MigrateTestCase):
    def test_plan_apply_reverse(self) -> None:
        before = snapshot(self.root)
        out = self.scratch / "plan.json"
        result = run_cli("plan", str(self.root), "--out", str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("migrate-storage plan: users/test (v0 -> v1)", result.stdout)
        self.assertIn("undeclared item collections: none", result.stdout)
        self.assertIn(f"Plan written: {out.resolve()}", result.stdout)
        self.assertEqual(snapshot(self.root), before)
        result = run_cli("apply", str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = result.stdout.split("Manifest: ", 1)[1].splitlines()[0]
        self.assertTrue(Path(manifest).is_file())
        result = run_cli("apply", str(out))
        self.assertEqual(result.returncode, 1)
        self.assertIn("refused", result.stderr)
        result = run_cli("reverse", manifest)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(snapshot(self.root), before)

    def test_plan_out_must_be_outside_the_principal(self) -> None:
        result = run_cli("plan", str(self.root), "--out", str(self.p / "plan.json"))
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.p / "plan.json").exists())

    def test_usage(self) -> None:
        result = run_cli()
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
