"""Tests for interfaces.lib on the shared fixture, in the layout `JAH_TEST_LAYOUT` selects.

`PLACES` holds each layout's paths; the answers are the same on both.
`NewLayoutScopeTest` always runs on `root-v1` (links by `in`, no inheritance).
"""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

from fixtures import RootTestCase, selected_layout

from interfaces.lib import (
    actions_for,
    contexts_of,
    describe_instance,
    list_interfaces,
    project_of,
    resolve_interface,
    type_chain,
)

PLACES = {
    "v0": {
        "issue": "personal/pages/issue-0-thoughts.md", "now": "personal/now/2026-12-22.md",
        "notes": "projects/demo/pages/demo-notes.md", "pages": "projects/demo/pages",
        "writer": "types/page/interfaces/writer", "session": "projects/demo/sessions/2026-12-22-001",
        "now_dir": "personal/now", "outline": "projects/demo/interfaces/outline",
        "my_interfaces": "personal/interfaces", "my_workflows": "personal/workflows",
        "registry": "registry.yaml", "types": "types", "task": "projects/demo/tasks/walk-demo",
    },
    "v1": {
        "issue": "items/pages/issue-0-thoughts.md", "now": "items/pages/now-2026-12-22.md",
        "notes": "items/pages/demo-notes.md", "pages": "items/pages",
        "writer": "setup/types/page/interfaces/writer", "session": "items/sessions/demo.2026-12-22-001",
        "now_dir": "items/pages", "outline": "setup/interfaces/outline",
        "my_interfaces": "setup/interfaces", "my_workflows": "setup/workflows",
        "registry": "setup/registry.yaml", "types": "setup/types", "task": "items/tasks/walk-demo",
    },
}
READING = "projects/demo/program/readings/files/program/first-reading.md"
CLUB = "projects/demo/program/projects/club"


def ids(alternatives: list[dict]) -> list[str]:
    return [a["id"] for a in alternatives]


class _Interfaces(RootTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.places = PLACES[self.layout or selected_layout()]

    def at(self, name: str) -> Path:
        return self.principal_root / self.places.get(name, name)


class ResolveTest(_Interfaces):
    def test_a_personal_page_opens_in_the_writer(self) -> None:
        resolved = resolve_interface(self.at("issue"))
        self.assertEqual((resolved.interface_id, resolved.renderer, resolved.options), ("interface.writer", "writer", {}))
        self.assertEqual(resolved.path, self.at("writer"))
        self.assertEqual(ids(resolved.alternatives), ["interface.reader", "interface.fields"])
        self.assertEqual(resolved.alternatives[0], {"id": "interface.reader", "renderer": "reader", "name": "Reader"})

    def test_now_opens_in_the_writer(self) -> None:
        self.assertEqual(resolve_interface(self.at("now")).interface_id, "interface.writer")

    def test_demo_notes_open_in_the_outline(self) -> None:
        resolved = resolve_interface(self.at("notes"))
        self.assertEqual((resolved.interface_id, resolved.renderer, resolved.options),
                         ("interface.outline", "writer", {"mode": "outline"}))
        self.assertEqual(ids(resolved.alternatives), ["interface.writer", "interface.reader", "interface.fields"])

    def test_a_context_opens_in_the_reader(self) -> None:
        resolved = resolve_interface(self.at("projects/demo/context.md"))
        self.assertEqual((resolved.interface_id, resolved.renderer), ("interface.reader", "reader"))
        self.assertEqual(ids(resolved.alternatives), ["interface.fields"])

    def test_other_instances(self) -> None:
        session = self.places["session"]
        expected = {
            session: "interface.session",
            f"{session}/instance.yaml": "interface.session",
            self.places["now_dir"]: "interface.collection",
            "personal/profile.md": "interface.reader",
            "personal/documents/insurance.md": "interface.reader",
            f"{session}/trace.md": "interface.reader",
            "projects/demo": "interface.fields",
            self.places["outline"]: "interface.fields",
        }
        for rel, interface_id in expected.items():
            with self.subTest(target=rel):
                self.assertEqual(resolve_interface(self.at(rel)).interface_id, interface_id)
        self.assertIsNone(resolve_interface(self.at("nothing/here.md")))

    def test_nearest_scope_wins_a_tie(self) -> None:
        folder = self.at("my_interfaces") / "plain"
        folder.mkdir(parents=True)
        (folder / "instance.yaml").write_text(
            "id: interface.plain\ntype: interface\nname: Plain\nshows: [type.page]\nrenderer: reader\nstatus: active\n",
            encoding="utf-8")
        resolved = resolve_interface(self.at("issue"))
        self.assertEqual(resolved.interface_id, "interface.plain")
        self.assertEqual(ids(resolved.alternatives), ["interface.writer", "interface.reader", "interface.fields"])
        # Inside the demo project its own outline is nearer still.
        self.assertEqual(resolve_interface(self.at("notes")).interface_id, "interface.outline")

    def test_only_active_interfaces_resolve(self) -> None:
        path = self.at("outline") / "instance.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace("status: active", "status: draft"), encoding="utf-8")
        self.assertEqual(resolve_interface(self.at("notes")).interface_id, "interface.writer")
        self.assertNotIn("interface.outline", [i["id"] for i in list_interfaces()])

    def test_a_standalone_interface_opens_as_itself_and_code_renderers_open_in_fields(self) -> None:
        registry = self.at("registry")
        data = yaml.safe_load(registry.read_text(encoding="utf-8"))
        data["types"]["search-interface"] = {"id": "type.search-interface", "path": "types/search-interface",
                                             "extends": "interface"}
        registry.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        tdir = self.at("types") / "search-interface"
        tdir.mkdir()
        (tdir / "type.yaml").write_text("id: type.search-interface\nextends: type.interface\n"
                                        "renderer: types/search-interface/build.py\n", encoding="utf-8")
        folder = self.at("my_interfaces") / "terms"
        folder.mkdir(parents=True)
        (folder / "instance.yaml").write_text("id: interface.terms\ntype: search-interface\nname: Terms\nstatus: active\n",
                                              encoding="utf-8")
        resolved = resolve_interface(folder)
        self.assertEqual((resolved.interface_id, resolved.renderer, resolved.path, resolved.alternatives),
                         ("interface.terms", "fields", folder, []))
        self.assertEqual(resolved.options, {"code": "types/search-interface/build.py"})

    def test_an_undeclared_interfaces_folder_is_not_read(self) -> None:
        # The context package declares no `interfaces` field: a folder of that name there is not looked at.
        folder = self.at("types") / "context" / "interfaces" / "loud"
        folder.mkdir(parents=True)
        (folder / "instance.yaml").write_text(
            "id: interface.loud\ntype: interface\nname: Loud\nshows: [type.context]\nrenderer: writer\nstatus: active\n",
            encoding="utf-8")
        self.assertNotIn("interface.loud", [i["id"] for i in list_interfaces()])
        self.assertEqual(resolve_interface(self.at("projects/demo/context.md")).interface_id, "interface.reader")


class ListAndActionsTest(_Interfaces):
    def test_list_interfaces(self) -> None:
        everywhere = [(i["id"], i["scope"]) for i in list_interfaces()]
        self.assertEqual(everywhere[0], ("interface.outline", "project"))
        self.assertEqual({i for i, _ in everywhere}, {"interface.outline", "interface.writer", "interface.reader",
                                                      "interface.fields", "interface.collection", "interface.session"})
        personal = [i["id"] for i in list_interfaces(self.at("issue"))]
        self.assertNotIn("interface.outline", personal)
        self.assertIn("interface.outline", [i["id"] for i in list_interfaces(self.at("notes"))])

    def test_actions(self) -> None:
        self.assertEqual(actions_for(self.at("notes")),
                         [{"id": "workflow.demo.expand_page", "name": "Expand page", "inputs": ["target"]}])
        self.assertEqual(actions_for(self.at("issue")), [])
        self.assertEqual(actions_for(self.at("projects/demo/context.md")), [])
        self.assertEqual(actions_for(self.at("nothing/here.md")), [])

    def test_personal_workflows_and_ancestors(self) -> None:
        for name, operates_on, status in (("tidy", "type.base", "active"), ("sort-tasks", "type.task", "active"),
                                          ("old", "type.page", "deprecated")):
            folder = self.at("my_workflows") / name
            folder.mkdir(parents=True)
            (folder / "instance.yaml").write_text(
                f"id: workflow.personal.{name.replace('-', '_')}\ntype: workflow\nname: {name}\nscope: personal\n"
                f"operates_on: {operates_on}\nstatus: {status}\n", encoding="utf-8")
        self.assertEqual([a["id"] for a in actions_for(self.at("notes"))],
                         ["workflow.demo.expand_page", "workflow.personal.tidy"])
        self.assertEqual([a["id"] for a in actions_for(self.at("issue"))], ["workflow.personal.tidy"])
        self.assertEqual([a["id"] for a in actions_for(self.at("task"))],
                         ["workflow.personal.sort_tasks", "workflow.personal.tidy"])
        self.assertNotIn("inputs", actions_for(self.at("projects/demo/context.md"))[0])

    def test_a_workflow_on_a_context_as_a_whole_and_its_own_run(self) -> None:
        def add(name: str, more: str) -> Path:
            folder = self.at("my_workflows") / name
            folder.mkdir(parents=True)
            (folder / "instance.yaml").write_text(
                f"id: workflow.personal.{name}\ntype: workflow\nname: {name}\nscope: personal\n{more}", encoding="utf-8")
            return folder

        everywhere = add("review", "status: active\n")
        demo = add("weekly", "status: active\napplies_to: [project.demo]\n")
        draft = add("later", "status: draft\n")
        ids = lambda path: [a["id"] for a in actions_for(path)]
        self.assertEqual(ids(self.at("projects/demo")), ["workflow.personal.weekly"])
        self.assertEqual(ids(self.at("personal")), ["workflow.personal.review", "workflow.personal.weekly_review"])
        self.assertEqual(ids(self.at("issue")), [])  # not on every instance
        self.assertEqual(actions_for(everywhere), [{"id": "workflow.personal.review", "name": "review", "self": True}])
        self.assertEqual(ids(demo), ["workflow.personal.weekly"])
        self.assertEqual(ids(draft), [])

    def test_describe_and_project_of(self) -> None:
        page = describe_instance(self.at("notes"))
        self.assertEqual((page["id"], page["type"], page["kind"]), ("page.demo-notes", "page", "page"))
        self.assertEqual(page["fields"]["title"], "Demo notes")
        context = describe_instance(self.at("projects/demo/context.md"))
        self.assertEqual((context["id"], context["type"], context["kind"]), ("context.demo", "context", "field"))
        session = describe_instance(self.at("session"))
        self.assertEqual(session["type"], "session")
        self.assertEqual(project_of(self.at("notes")), self.at("projects/demo"))
        self.assertIsNone(project_of(self.at("now")))
        self.assertEqual(type_chain("type.context"), ["context", "document", "base"])
        self.assertEqual(type_chain("page"), ["page", "base"])

    def test_contexts_of(self) -> None:
        expected = {
            "notes": ["project.demo"],
            "issue": [],  # its `in` names one block of demo, not the page
            "now": [],
            "projects/demo": ["project.demo"],
            "projects/demo/context.md": ["project.demo"],
            f"{self.places['session']}/trace.md": ["project.demo"],
            READING: ["project.demo"],  # declared by demo's designed part
            f"{CLUB}/context.md": ["project.club"],
            "personal/documents/insurance.md": [],
            self.places["outline"]: ["project.demo"],
            self.places["writer"]: [],
        }
        for rel, contexts in expected.items():
            with self.subTest(target=rel):
                self.assertEqual(contexts_of(self.at(rel)), contexts)


class NewLayoutScopeTest(_Interfaces):
    """Links by `in`: a project's interfaces and workflows apply inside it only, never in a nested context."""

    layout = "v1"

    def page(self, name: str, in_: str) -> Path:
        path = self.principal_root / "items" / "pages" / f"{name}.md"
        path.write_text(f"---\nid: page.{name}\ntype: page\ntitle: {name}\nin: {in_}\n---\n\n- one\n", encoding="utf-8")
        return path

    def test_a_nested_context_does_not_inherit(self) -> None:
        club = self.page("club-notes", "{project.club: all}")
        self.assertEqual(contexts_of(club), ["project.club"])
        self.assertEqual(resolve_interface(club).interface_id, "interface.writer")
        self.assertEqual(actions_for(club), [])

    def test_the_list_form_links_the_whole_page(self) -> None:
        demo = self.page("demo-list", "[project.demo]")
        self.assertEqual(resolve_interface(demo).interface_id, "interface.outline")
        self.assertEqual([a["id"] for a in actions_for(demo)], ["workflow.demo.expand_page"])

    def test_an_interface_linked_to_club_applies_there_only(self) -> None:
        folder = self.principal_root / "setup" / "interfaces" / "agenda"
        folder.mkdir()
        (folder / "instance.yaml").write_text(
            "id: interface.agenda\ntype: interface\nin: [project.club]\nname: Agenda\nshows: [type.page]\n"
            "renderer: reader\nstatus: active\n", encoding="utf-8")
        self.assertEqual(resolve_interface(self.page("club-notes", "[project.club]")).interface_id, "interface.agenda")
        self.assertEqual(resolve_interface(self.at("notes")).interface_id, "interface.outline")
        self.assertNotIn("interface.agenda", [i["id"] for i in list_interfaces(self.at("issue"))])

    def test_applies_to_narrows_a_personal_interface(self) -> None:
        folder = self.principal_root / "setup" / "interfaces" / "plain"
        folder.mkdir()
        (folder / "instance.yaml").write_text(
            "id: interface.plain\ntype: interface\nname: Plain\nshows: [type.page]\napplies_to: [project.club]\n"
            "renderer: reader\nstatus: active\n", encoding="utf-8")
        self.assertEqual(resolve_interface(self.at("issue")).interface_id, "interface.writer")
        self.assertEqual(resolve_interface(self.page("club-notes", "[project.club]")).interface_id, "interface.plain")


if __name__ == "__main__":
    unittest.main()
