#!/usr/bin/env python3
"""Memory stays explicit while terminal state and coding safeguards stay available."""
import json
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


def render(source, memory="", herdr=""):
    tools = {"agentTools": {"aiMemory": memory, "herdr": herdr}}
    rendered = subprocess.run(
        ["chezmoi", "--source", str(ROOT), "execute-template",
         "--override-data", json.dumps(tools), "--file", str(ROOT / source)],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(rendered)


class LaneHookConfigurationTests(unittest.TestCase):
    def test_coding_hooks_are_independent_of_memory_installation(self):
        for memory in ("", "/bin/ai-memory"):
            for herdr in ("", "/bin/herdr"):
                with self.subTest(memory=memory, herdr=herdr):
                    codex = render("dot_codex/hooks.json.tmpl", memory, herdr)
                    claude = render("dot_claude/settings.json.tmpl", memory, herdr)
                    for config in (codex, claude):
                        hooks = config["hooks"]
                        self.assertNotIn("pickforge-lanes", json.dumps(hooks))
                        self.assertNotIn("ai-memory", json.dumps(hooks))
                        commands = [hook["command"] for group in hooks.get("SessionStart", [])
                                    for hook in group["hooks"]]
                        self.assertEqual(sum("herdr-agent-state.sh" in cmd for cmd in commands),
                                         int(bool(herdr)))
                    self.assertIs(claude["autoMemoryEnabled"], False)
                    self.assertIn("ai-memory", claude["mcpServers"])
                    self.assertIn("agentmemory-vault", claude["mcpServers"])
                    self.assertIn("codegraph prompt-hook", json.dumps(claude["hooks"]["UserPromptSubmit"]))
                    pre_tool = json.dumps(claude["hooks"]["PreToolUse"])
                    self.assertIn("ai-attribution-gate.sh", pre_tool)
                    self.assertIn("foreground-wait-guard.sh", pre_tool)


if __name__ == "__main__":
    unittest.main()
