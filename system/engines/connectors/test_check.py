"""check-connectors on both fixtures: the route map in the declared connectors store (switch-plan §1.4, S5)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from fixtures import PRINCIPAL, RootTestCase

from connectors.check import check, connectors_dir, routes_file

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def _restore(key: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = value


class ConnectorsOnBothLayouts:
    """Shared tests; each subclass names its fixture and where the connectors store sits."""

    store: str  # from the principal root

    def setUp(self) -> None:
        super().setUp()
        home = tempfile.mkdtemp(prefix="jah-home-")
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(_restore, "HOME", os.environ.get("HOME"))
        os.environ["HOME"] = home  # the user's own ~/.cursor/mcp.json stays out of the test

    def p(self, rel: str) -> Path:
        return self.principal_root / rel

    def run_check(self) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(CLI), "check-connectors"], capture_output=True, text=True,
                              env=dict(os.environ), timeout=120)

    def add_service(self, name: str, readme: str) -> None:
        path = routes_file(PRINCIPAL)
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["services"][name] = {"readme": readme, "routes": [
            {"id": f"{name}-browser", "kind": "browser", "hosts": ["any-shell"], "status": "active"}]}
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    def test_a_codex_server_is_read_from_its_toml(self) -> None:
        path = routes_file(PRINCIPAL)
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["services"]["jah"] = {"readme": "system/interface/mcp_server/README.md", "routes": [
            {"id": "codex", "kind": "mcp-repo", "config": ".codex/config.toml#jah", "hosts": ["codex"], "status": "active"}]}
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        missing = "jah/codex: active route but 'jah' not in .codex/config.toml"
        self.assertIn(missing, check(PRINCIPAL)[0])
        config = self.root / ".codex" / "config.toml"
        config.parent.mkdir()
        config.write_text('[mcp_servers.jah]\ncommand = "python3"\n\n[mcp_servers.other]\ncommand = "x"\n', encoding="utf-8")
        errors, warnings, _ = check(PRINCIPAL)
        self.assertNotIn(missing, errors)
        self.assertIn("unregistered MCP server 'other' in .codex/config.toml", warnings)

    def test_store_and_route_map(self) -> None:
        self.assertEqual(connectors_dir(PRINCIPAL), self.p(self.store))
        self.assertEqual(routes_file(PRINCIPAL), self.p(f"{self.store}/routes.yaml"))
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("- example/example-cli: native-cli [active]", result.stdout)
        self.assertIn("0 error(s), 0 warning(s).", result.stdout)

    def test_folder_without_a_route_entry(self) -> None:
        (self.p(f"{self.store}/stray")).mkdir()
        errors, warnings, _ = check(PRINCIPAL)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [f"connector folder without a route-map entry: {self.store}/stray/"])

    def test_readme_covers_its_folder(self) -> None:
        folder = self.p(f"{self.store}/tool-a")
        folder.mkdir()
        (folder / "README.md").write_text("# Tool A\n", encoding="utf-8")
        self.add_service("toola", f"users/{PRINCIPAL}/{self.store}/tool-a/README.md")
        self.assertEqual(check(PRINCIPAL)[:2], ([], []))

    def test_missing_readme_and_route_map(self) -> None:
        self.add_service("toolb", f"users/{PRINCIPAL}/{self.store}/tool-b/README.md")
        self.assertIn(f"toolb: readme not found: users/{PRINCIPAL}/{self.store}/tool-b/README.md", check(PRINCIPAL)[1])
        routes_file(PRINCIPAL).unlink()
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"ERROR: missing route map: users/{PRINCIPAL}/{self.store}/routes.yaml", result.stdout)


class ConnectorsOldLayoutTest(ConnectorsOnBothLayouts, RootTestCase):
    layout = "v0"
    store = "connectors"


class ConnectorsNewLayoutTest(ConnectorsOnBothLayouts, RootTestCase):
    layout = "v1"
    store = "setup/connectors"

    def test_old_readme_path_follows_moved_yaml(self) -> None:
        folder = self.p(f"{self.store}/tool-c")
        folder.mkdir()
        (folder / "README.md").write_text("# Tool C\n", encoding="utf-8")
        self.add_service("toolc", f"users/{PRINCIPAL}/connectors/tool-c/README.md")  # written before the move
        self.assertEqual(check(PRINCIPAL)[:2], ([], []))
