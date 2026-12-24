"""Tests for interfaces.lib on the shared fixture."""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

from fixtures import RootTestCase, old_layout_only

from interfaces.lib import actions_for, describe_instance, list_interfaces, project_of, resolve_interface, type_chain


def ids(alternatives: list[dict]) -> list[str]:
    return [a["id"] for a in alternatives]


@old_layout_only
class ResolveTest(RootTestCase):
    def at(self, rel: str) -> Path:
        return self.principal_root / rel

    def test_a_personal_page_opens_in_the_writer(self) -> None:
        resolved = resolve_interface(self.at("personal/pages/issue-0-thoughts.md"))
        self.assertEqual((resolved.interface_id, resolved.renderer, resolved.options), ("interface.writer", "writer", {}))
        self.assertEqual(resolved.path, self.at("types/page/interfaces/writer"))
        self.assertEqual(ids(resolved.alternatives), ["interface.reader", "interface.fields"])
        self.assertEqual(resolved.alternatives[0], {"id": "interface.reader", "renderer": "reader", "name": "Reader"})

    def test_now_opens_in_the_writer(self) -> None:
        self.assertEqual(resolve_interface(self.at("personal/now/2026-12-22.md")).interface_id, "interface.writer")

    def test_demo_notes_open_in_the_outline(self) -> None:
        resolved = resolve_interface(self.at("projects/demo/pages/demo-notes.md"))
        self.assertEqual((resolved.interface_id, resolved.renderer, resolved.options),
                         ("interface.outline", "writer", {"mode": "outline"}))
        self.assertEqual(ids(resolved.alternatives), ["interface.writer", "interface.reader", "interface.fields"])

    def test_a_context_opens_in_the_reader(self) -> None:
        resolved = resolve_interface(self.at("projects/demo/context.md"))
        self.assertEqual((resolved.interface_id, resolved.renderer), ("interface.reader", "reader"))
        self.assertEqual(ids(resolved.alternatives), ["interface.fields"])

    def test_other_instances(self) -> None:
        expected = {
            "projects/demo/sessions/2026-12-22-001": "interface.session",
            "projects/demo/sessions/2026-12-22-001/instance.yaml": "interface.session",
            "personal/now": "interface.collection",
            "personal/profile.md": "interface.reader",
            "personal/documents/insurance.md": "interface.reader",
            "projects/demo/sessions/2026-12-22-001/trace.md": "interface.reader",
            "projects/demo": "interface.fields",
            "projects/demo/interfaces/outline": "interface.fields",
        }
        for rel, interface_id in expected.items():
            with self.subTest(target=rel):
                self.assertEqual(resolve_interface(self.at(rel)).interface_id, interface_id)
        self.assertIsNone(resolve_interface(self.at("nothing/here.md")))

    def test_nearest_scope_wins_a_tie(self) -> None:
        folder = self.at("personal/interfaces/plain")
        folder.mkdir(parents=True)
        (folder / "instance.yaml").write_text(
            "id: interface.plain\ntype: interface\nname: Plain\nshows: [type.page]\nrenderer: reader\nstatus: active\n",
            encoding="utf-8")
        resolved = resolve_interface(self.at("personal/pages/issue-0-thoughts.md"))
        self.assertEqual(resolved.interface_id, "interface.plain")
        self.assertEqual(ids(resolved.alternatives), ["interface.writer", "interface.reader", "interface.fields"])
        # Inside the demo project its own outline is nearer still.
        self.assertEqual(resolve_interface(self.at("projects/demo/pages/demo-notes.md")).interface_id, "interface.outline")

    def test_only_active_interfaces_resolve(self) -> None:
        path = self.at("projects/demo/interfaces/outline/instance.yaml")
        path.write_text(path.read_text(encoding="utf-8").replace("status: active", "status: draft"), encoding="utf-8")
        self.assertEqual(resolve_interface(self.at("projects/demo/pages/demo-notes.md")).interface_id, "interface.writer")
        self.assertNotIn("interface.outline", [i["id"] for i in list_interfaces()])

    def test_a_standalone_interface_opens_as_itself_and_code_renderers_open_in_fields(self) -> None:
        registry = self.at("registry.yaml")
        data = yaml.safe_load(registry.read_text(encoding="utf-8"))
        data["types"]["search-interface"] = {"id": "type.search-interface", "path": "types/search-interface",
                                             "extends": "interface"}
        registry.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        tdir = self.at("types/search-interface")
        tdir.mkdir()
        (tdir / "type.yaml").write_text("id: type.search-interface\nextends: type.interface\n"
                                        "renderer: types/search-interface/build.py\n", encoding="utf-8")
        folder = self.at("personal/interfaces/terms")
        folder.mkdir(parents=True)
        (folder / "instance.yaml").write_text("id: interface.terms\ntype: search-interface\nname: Terms\nstatus: active\n",
                                              encoding="utf-8")
        resolved = resolve_interface(folder)
        self.assertEqual((resolved.interface_id, resolved.renderer, resolved.path, resolved.alternatives),
                         ("interface.terms", "fields", folder, []))
        self.assertEqual(resolved.options, {"code": "types/search-interface/build.py"})


@old_layout_only
class ListAndActionsTest(RootTestCase):
    def at(self, rel: str) -> Path:
        return self.principal_root / rel

    def test_list_interfaces(self) -> None:
        everywhere = [(i["id"], i["scope"]) for i in list_interfaces()]
        self.assertEqual(everywhere[0], ("interface.outline", "project"))
        self.assertEqual({i for i, _ in everywhere}, {"interface.outline", "interface.writer", "interface.reader",
                                                      "interface.fields", "interface.collection", "interface.session"})
        personal = [i["id"] for i in list_interfaces(self.at("personal/pages/issue-0-thoughts.md"))]
        self.assertNotIn("interface.outline", personal)
        self.assertIn("interface.outline", [i["id"] for i in list_interfaces(self.at("projects/demo/pages"))])

    def test_actions(self) -> None:
        self.assertEqual(actions_for(self.at("projects/demo/pages/demo-notes.md")),
                         [{"id": "workflow.demo.expand_page", "name": "Expand page", "inputs": ["target"]}])
        self.assertEqual(actions_for(self.at("personal/pages/issue-0-thoughts.md")), [])
        self.assertEqual(actions_for(self.at("projects/demo/context.md")), [])
        self.assertEqual(actions_for(self.at("nothing/here.md")), [])

    def test_personal_workflows_and_ancestors(self) -> None:
        for name, operates_on, status in (("tidy", "type.base", "active"), ("sort-tasks", "type.task", "active"),
                                          ("old", "type.page", "deprecated")):
            folder = self.at(f"personal/workflows/{name}")
            folder.mkdir(parents=True)
            (folder / "instance.yaml").write_text(
                f"id: workflow.personal.{name.replace('-', '_')}\ntype: workflow\nname: {name}\nscope: personal\n"
                f"operates_on: {operates_on}\nstatus: {status}\n", encoding="utf-8")
        self.assertEqual([a["id"] for a in actions_for(self.at("projects/demo/pages/demo-notes.md"))],
                         ["workflow.demo.expand_page", "workflow.personal.tidy"])
        self.assertEqual([a["id"] for a in actions_for(self.at("personal/pages/issue-0-thoughts.md"))],
                         ["workflow.personal.tidy"])
        self.assertEqual([a["id"] for a in actions_for(self.at("projects/demo/tasks/walk-demo"))],
                         ["workflow.personal.sort_tasks", "workflow.personal.tidy"])
        self.assertNotIn("inputs", actions_for(self.at("projects/demo/context.md"))[0])

    def test_describe_and_project_of(self) -> None:
        page = describe_instance(self.at("projects/demo/pages/demo-notes.md"))
        self.assertEqual((page["id"], page["type"], page["kind"]), ("page.demo-notes", "page", "page"))
        self.assertEqual(page["fields"]["title"], "Demo notes")
        context = describe_instance(self.at("projects/demo/context.md"))
        self.assertEqual((context["id"], context["type"], context["kind"]), ("context.demo", "context", "field"))
        session = describe_instance(self.at("projects/demo/sessions/2026-12-22-001"))
        self.assertEqual((session["id"], session["type"]), ("session.2026-12-22-001", "session"))
        self.assertEqual(project_of(self.at("projects/demo/pages/demo-notes.md")), self.at("projects/demo"))
        self.assertIsNone(project_of(self.at("personal/now/2026-12-22.md")))
        self.assertEqual(type_chain("type.context"), ["context", "document", "base"])
        self.assertEqual(type_chain("page"), ["page", "base"])


if __name__ == "__main__":
    unittest.main()
