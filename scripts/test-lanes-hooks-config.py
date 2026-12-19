#!/usr/bin/env python3
"""Retiring Lanes must keep memory and terminal state hooks independent."""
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
    def test_codex_only_registers_available_integrations(self):
        for memory in ("", "/bin/ai-memory"):
            for herdr in ("", "/bin/herdr"):
                with self.subTest(memory=memory, herdr=herdr):
                    self.check_hooks(memory, herdr)

    def check_hooks(self, memory, herdr):
        events = {
            "PreToolUse": "pre-tool-use", "PostToolUse": "post-tool-use",
            "SessionStart": "session-start", "Stop": "stop",
            "UserPromptSubmit": "user-prompt-submit",
            "PreCompact": "pre-compact", "SessionEnd": "session-end",
        }
        hooks = render("dot_codex/hooks.json.tmpl", memory, herdr)["hooks"]
        self.assertNotIn("pickforge-lanes", json.dumps(hooks))
        for event, name in events.items():
            commands = [hook["command"] for group in hooks[event] for hook in group["hooks"]]
            self.assertEqual(sum(f"--event {name} --agent codex" in cmd for cmd in commands),
                             int(bool(memory)))
            self.assertEqual(sum("herdr-agent-state.sh" in cmd for cmd in commands),
                             int(bool(herdr) and event == "SessionStart"))


if __name__ == "__main__":
    unittest.main()
