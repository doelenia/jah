"""The MCP sample configs start the server as their host would, on a fixture copy (nothing is installed)."""

from __future__ import annotations

import json
import tomllib
import unittest
from pathlib import Path

from fixtures import RootTestCase

from mcp_server.fake_daemon import FakeDaemon
from mcp_server.test_server import McpProcess

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]   # the checkout: a host's project folder, where relative paths start


def server_entry(sample: str, name: str) -> list[str]:
    entry = json.loads((HERE / sample).read_text(encoding="utf-8"))["mcpServers"][name]
    return [entry["command"], *entry["args"]]


class ClaudeMcpSampleTest(RootTestCase):
    def test_mcp_json_starts_the_tools(self) -> None:
        proc = McpProcess(argv=server_entry("mcp.sample.json", "jah"), cwd=REPO)
        self.addCleanup(proc.close)
        init = proc.initialize()
        self.assertNotIn("experimental", init["capabilities"])
        tools = {t["name"] for t in proc.request("tools/list")["result"]["tools"]}
        self.assertEqual(tools, {"jah_activity", "jah_act", "jah_list_items"})

    def test_the_channel_config_starts_a_channel(self) -> None:
        daemon = FakeDaemon()
        self.addCleanup(daemon.close)
        daemon.write_daemon_json()
        proc = McpProcess(argv=server_entry("channel.mcp.sample.json", "jah-channel"), cwd=REPO)
        self.addCleanup(proc.close)
        init = proc.initialize()
        self.assertEqual(init["capabilities"]["experimental"], {"claude/channel": {}})
        self.assertTrue(daemon.wait_for_channel(), "".join(proc.stderr))


class CodexMcpSampleTest(RootTestCase):
    def test_config_toml_starts_the_tools_as_codex(self) -> None:
        text = (HERE / "codex-config.sample.toml").read_text(encoding="utf-8").replace("<JAH_ROOT>", str(REPO))
        entry = tomllib.loads(text)["mcp_servers"]["jah"]
        proc = McpProcess(argv=[entry["command"], *entry["args"]], cwd="/")
        self.addCleanup(proc.close)
        proc.initialize()
        opened = proc.call("jah_act", {"fields": {"op": "open", "at": "page.demo-notes", "view": "mac.side"}})
        self.assertEqual(opened["structuredContent"]["act"]["via"], "codex")


if __name__ == "__main__":
    unittest.main()
