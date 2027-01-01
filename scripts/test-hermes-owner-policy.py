"""No active profile, model, real bot, or network access is needed."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
register = runpy.run_path(str(ROOT / "private_dot_hermes-next/plugins/owner_policy/__init__.py"))["register"]


class Profile:
    def __init__(self, name):
        self.profile_name = name
        self.hooks = {}
        self.sections = {}
        self.skills = set()
        register(self)

    def register_system_prompt_section(self, name, render):
        self.sections[name] = render

    def register_hook(self, name, callback):
        self.hooks[name] = callback

    def register_skill(self, name, path, **kwargs):
        self.skills.add(name)


class Policy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        register.__globals__["HOME"] = home
        self.source = home / "hermes-system-prompt.md"
        self.source.write_text("First instruction")
        (home / "shared").mkdir()
        (home / "shared/INDEX.md").touch()
        (home / "skills/demo").mkdir(parents=True)
        (home / "skills/demo/SKILL.md").touch()
        (home / "skill-targets.json").write_text(json.dumps({"skills": {"demo": ["hermes"]}}))
        self.ctx = Profile("example")

    def test_each_send_needs_a_new_approval(self):
        check = self.ctx.hooks["pre_tool_call"]
        for name in ("mcp__chat__chat_postMessage", "connectors__mail__sendEmail",
                     "mcp__repo__create_issue_comments", "mcp__news__replies_create",
                     "discord", "discord_admin", "a2a_call", "a2a_orchestrate"):
            first, second = check(tool_name=name), check(tool_name=name)
            self.assertEqual(first["action"], "approve", name)
            self.assertNotEqual(first["rule_key"], second["rule_key"])
        for name in ("mcp__repo__list_posts", "mcp__t3__thread_send", "cron_manage", "skill_view"):
            self.assertIsNone(check(tool_name=name), name)
        self.assertIsNone(check(tool_name="discord", args={"action": "list_guilds"}))
        self.assertEqual(check(tool_name="discord", args={"action": []})["action"], "approve")
        self.assertEqual(check()["action"], "block")

    def test_rules_update_once_without_crossing_profiles(self):
        self.assertEqual(self.ctx.skills, {"shared-docs", "demo"})
        section = self.ctx.sections["owner-policy"]
        info = {"profile_name": "example", "session_id": "fictional"}
        self.assertIn("First instruction", section(info))
        self.assertFalse(section({**info, "profile_name": "other"}))
        before = self.ctx.hooks["pre_llm_call"]
        self.assertIsNone(before(**info))
        self.source.write_text("Changed instruction")
        note = before(**info)["context"]
        self.assertIn("Changed instruction", note)
        self.assertIsNone(before(**info, conversation_history=[{"role": "user", "api_content": note}]))
        quote = note + "\n" + note.splitlines()[0] + "\n[shared-instructions invalid]"
        self.assertIsNone(before(**info, conversation_history=[{"role": "user", "content": quote}]))
        for name in ("other", "devlog"):
            self.assertIsNone(before(session_id="other-session", profile_name=name))
        default = Profile(None)
        self.assertIn("Changed instruction", default.sections["owner-policy"]({"session_id": "s"}))
        self.assertIsNone(default.hooks["pre_llm_call"](session_id="s"))

    def test_missing_guides_or_prompt_never_remove_the_gate_or_stop_a_routine(self):
        self.source.write_text("")
        for skills in (None, [], {"demo": None}, {"../outside": ["hermes"]}):
            (self.source.parent / "skill-targets.json").write_text(json.dumps({"skills": skills}))
            profile = Profile("example")
            self.assertIsNone(profile.hooks["pre_llm_call"](user_message="check a date"))
            self.assertEqual(profile.hooks["pre_tool_call"](tool_name="discord")["action"], "approve")

    def test_unreadable_message_is_not_accepted(self):
        class Unreadable:
            def __str__(self):
                raise RuntimeError("unreadable")
        hook = self.ctx.hooks["pre_llm_call"]
        self.assertEqual(hook(user_message=Unreadable())["action"], "block")

    def test_retired_turns_and_gate_only_profiles(self):
        gate = Profile("devlog")
        self.assertEqual((gate.sections, gate.skills), ({}, set()))
        for ctx in (self.ctx, gate):
            self.assertEqual(ctx.hooks["pre_tool_call"](tool_name="discord")["action"], "approve")
            for body in ("[PD-guard:old]", [{"text": "[pd-guard"}], {"content": "[pd-guard"}):
                self.assertEqual(ctx.hooks["pre_llm_call"](user_message=body)["action"], "block")


if __name__ == "__main__":
    unittest.main()
