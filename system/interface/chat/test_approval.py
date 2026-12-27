from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from chat import approval


class ApprovalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="jah-approval-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "my jah"
        self.own = self.root / "users/x/sessions/one"
        for folder in (self.own, self.root / "system/engines", self.root / "users/x/pages", self.tmp / "outside"):
            folder.mkdir(parents=True)
        (self.root / "system/engines/cli.py").write_text("")
        os.symlink(self.tmp / "outside", self.own / "link")

    def ahead(self, tool: str, **given) -> bool:
        return approval.goes_ahead(tool, given, self.root, self.own)

    def test_reading_in_the_root(self) -> None:
        self.assertTrue(self.ahead("Read", file_path=str(self.root / "jah.yaml")))
        self.assertTrue(self.ahead("Grep", pattern="x"))  # no path: the root
        self.assertTrue(self.ahead("Glob", pattern="*.md", path="users"))
        for path in (str(self.tmp / "outside/a"), "../outside/a", "~/.ssh/id", str(self.own / "link/a"), "/etc/hosts", str(self.root) + "-other/a"):
            with self.subTest(path):
                self.assertFalse(self.ahead("Read", file_path=path))
        self.assertFalse(self.ahead("Read", file_path=["a"]))

    def test_writing_only_in_the_sessions_folder(self) -> None:
        self.assertTrue(self.ahead("Write", file_path=str(self.own / "trace.md"), content="x"))
        self.assertTrue(self.ahead("Edit", file_path=str(self.own / "new/deep.md"), old_string="a", new_string="b"))
        self.assertTrue(self.ahead("NotebookEdit", notebook_path=str(self.own / "a.ipynb"), new_source="x"))
        for path in ("users/x/pages/a.md", str(self.own / "../two/trace.md"), str(self.own / "link/a.md"), str(self.own) + "-2/a.md", "", None):
            with self.subTest(path):
                self.assertFalse(self.ahead("Write", file_path=path, content="x"))
        self.assertFalse(approval.goes_ahead("Write", {"file_path": str(self.own / "a.md")}, self.root, None))  # no folder known

    def test_other_tools(self) -> None:
        for tool in ("Skill", "TodoWrite", "ToolSearch", "mcp__jah__jah_act", "mcp__jah__jah_activity", "mcp__jah__jah_list_items", "Agent", "Task"):
            with self.subTest(tool):
                self.assertTrue(self.ahead(tool))
        for tool in ("WebFetch", "WebSearch", "mcp__notion__search", "mcp__jah__new_tool", "mcp__jahx__jah_act", "CronCreate", "EnterWorktree", "Monitor", "Workflow", "SomethingNew"):
            with self.subTest(tool):
                self.assertFalse(self.ahead(tool))
        self.assertFalse(self.ahead("Agent", isolation="remote"))
        self.assertFalse(self.ahead("Task", mode="bypassPermissions"))

    def test_commands_that_only_read(self) -> None:
        for command in (
            "ls", "ls -la users", "cat jah.yaml | head -20", "cd users/x && ls; pwd", "ls users ;", 'grep -rn "two words" users 2>/dev/null',
            "find users -name '*.md' | wc -l", "echo 'a; rm b'", "ls nothere 2>&1 || echo none", f"cat '{self.root}/jah.yaml'",
            "python3 system/engines/cli.py resolve-rules users/x --trigger pre_write --target users/x/a.md",
            f"cd users && python3 '{self.root}/system/engines/cli.py' list-types",
        ):
            with self.subTest(command):
                self.assertTrue(self.ahead("Bash", command=command))
        self.assertFalse(self.ahead("Bash", command="ls", dangerouslyDisableSandbox=True))

    def test_commands_that_may_do_more(self) -> None:
        for command in (
            None, "", "   ", ";", "rm a", "echo hi > a", "echo hi >> a", "echo hi 2>a", "ls &", "ls & rm a", "ls && rm a", "ls | sh", "ls; rm a",
            "; rm a ;", "ls ;; rm a ;", "ls || ; rm a ;", "ls\nrm a", "echo $(rm a)", "echo `rm a`", "echo $HOME", "cat <(rm a)", "(rm a)",
            "cat {/etc/hosts,a}", "cat .*/a", "cat .?/a", "cat .[.]/a", "FOO=1 ls", "/bin/ls", "./ls", "ls 'unclosed",
            "cat /etc/hosts", "cat ../outside/a", "cat ~/.ssh/id", "cat users/../../outside/a", "cd ..", "cd", "cd - ", "cd /tmp && cat a",
            "grep -f/etc/hosts x", "grep --file=/etc/hosts x", "grep --file=~/x y", "cat users/x/sessions/one/link/a",
            "find . -delete", "find . -exec rm x ;", "find . -fprint a", "sed -i s/a/b/ a", "git status", "env rm a", "xargs rm",
            "python3 -c 'print(1)'", "python3 other.py list-types", "python3 system/engines/cli.py", "python3 system/engines/cli.py new-session a",
            "python3 system/engines/cli.py activity --advance", "python3 -m x system/engines/cli.py list-types",
            "cd users/x && python3 system/engines/cli.py list-types", "python3 system/engines/cli.py list-items /etc",
        ):
            with self.subTest(command):
                self.assertFalse(self.ahead("Bash", command=command))

    def test_who_else_asked(self) -> None:
        ours = {"decision_reason_type": "rule", "decision_reason_rule_source": "flagSettings"}
        star = {"source": "flagSettings", "tool_name": "*"}
        for request in ({}, ours, {"matched_ask_rule": star}, {**ours, "hook_asked": False}):
            with self.subTest(request):
                self.assertFalse(approval.also_asked(request))
        for request in ({**ours, "hook_asked": True}, {**ours, "decision_reason_rule_source": "projectSettings", "matched_ask_rule": star},
                        {**ours, "matched_ask_rule": {"source": "userSettings"}}, {"decision_reason_type": "other", "matched_ask_rule": star}):
            with self.subTest(request):
                self.assertTrue(approval.also_asked(request))

    def test_what_the_principal_reads(self) -> None:
        def data(tool: str, **given) -> dict:
            return approval.request_data("r1", tool, given, str(self.root))

        self.assertEqual(data("Bash", command="npm test", description="Run the tests"), {
            "request_id": "r1", "tool": "Bash", "kind": "command", "description": "Run `npm test`", "command": "npm test",
            "cwd": str(self.root), "reason": "Run the tests"})
        path = str(self.root / "users/x/pages/a.md")
        self.assertEqual(data("Edit", file_path=path, old_string="a\nb", new_string="c", replace_all=True), {
            "request_id": "r1", "tool": "Edit", "kind": "fileChange", "description": "Change users/x/pages/a.md", "paths": [path],
            "detail": "- a\n- b\n+ c\n(everywhere in the file)"})
        self.assertEqual(data("Write", file_path="/etc/x", content="hi")["description"], "Write /etc/x")
        self.assertEqual(data("Read", file_path="/etc/hosts"), {"request_id": "r1", "tool": "Read", "description": "Read /etc/hosts"})
        self.assertEqual(data("Grep", pattern="key", path="/etc")["description"], "Look for key in /etc")
        self.assertEqual(data("WebFetch", url="https://example.com/a", prompt="p")["description"], "Fetch https://example.com/a")
        sent = data("mcp__notion__create_page", title="T")
        self.assertEqual((sent["description"], sent["detail"]), ("Use create_page of notion", '{\n  "title": "T"\n}'))
        long = data("Write", file_path=path, content="x" * (approval.DETAIL_MAX + 1500))["detail"]
        self.assertTrue(long.endswith("… 1,500 more characters are not shown"))


if __name__ == "__main__":
    unittest.main()
