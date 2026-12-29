"""Unit tests for devloop-release green() billing-block fallback on private Personal repos."""
import json
import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

REL_PATH = Path(__file__).parents[1] / "dot_local/bin/executable_devloop-release"


def load_release_module():
    fake_prepare = types.ModuleType("prepare")
    fake_prepare.APPS = ["panteao", "pickforge"]
    fake_prepare.WORKFLOWS = {}
    fake_prepare.ORIGINAL = {"pickforge"}
    fake_prepare.Candidate = object
    fake_prepare.require = lambda ok, msg: (_ for _ in ()).throw(ValueError(msg)) if not ok else None
    fake_prepare.run = Mock()
    with patch.dict(sys.modules, {"prepare": fake_prepare}):
        return runpy.run_path(str(REL_PATH))


class DevloopReleaseGreenTests(unittest.TestCase):
    def test_github_route_omits_trailing_slash_when_path_is_empty(self):
        rel = load_release_module()
        mod = rel["github"].__globals__
        seen = []

        def fake_run(*args, **kw):
            seen.append(args)
            return json.dumps({"private": True})

        with patch.dict(mod, run=fake_run):
            rel["github"]("ElbertePlinio/pickdeck", "")
        self.assertEqual(seen[0], ("gh", "api", "repos/ElbertePlinio/pickdeck"))

    def test_fallback_requires_private_repo_zero_steps_and_billing_annotation(self):
        rel = load_release_module()
        mod = rel["green"].__globals__
        sha = "a" * 40
        failed_checks = {
            "total_count": 1,
            "check_runs": [{"id": 99, "app": {"slug": "github-actions"}, "head_sha": sha,
                            "status": "completed", "conclusion": "failure"}],
        }
        billing_ann = [{"message": "The job was not started because recent account payments have failed or your spending limit needs to be increased."}]
        other_ann = [{"message": "Invalid workflow file: syntax error on line 4"}]

        def fake_gh(private=True, steps=None, anns=billing_ann, checks=failed_checks):
            def _gh(slug, path, data=None):
                if path == "":
                    return {"private": private}
                if path.startswith("commits/"):
                    return checks
                if path == "actions/jobs/99":
                    return {"steps": steps or []}
                if path == "check-runs/99/annotations":
                    return anns
                raise AssertionError(f"unexpected path {path}")
            return _gh

        # 1. Private Personal repo + 0-step Actions refusal + positive billing annotation + local gate -> allowed on allow_empty=True
        with patch.dict(mod, github=fake_gh(private=True, steps=[], anns=billing_ann), local_green_verified=lambda s, h: True):
            self.assertTrue(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=True))
            # finish() passes allow_empty=False -> stays STRICT!
            self.assertFalse(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=False))
            # Org repo -> NEVER uses personal fallback
            self.assertFalse(rel["green"]("pickforge/brontes", sha, allow_empty=True))

        # 2. Ambiguous 0-step failure WITHOUT billing annotation (e.g. YAML syntax error) -> MUST fail closed!
        with patch.dict(mod, github=fake_gh(private=True, steps=[], anns=other_ann), local_green_verified=lambda s, h: True):
            self.assertFalse(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=True))

        # 3. Public Personal repo -> MUST NOT use fallback!
        with patch.dict(mod, github=fake_gh(private=False, steps=[], anns=billing_ann), local_green_verified=lambda s, h: True):
            self.assertFalse(rel["green"]("ElbertePlinio/dotfiles", sha, allow_empty=True))

        # 4. Real test failure (steps executed!) -> MUST NOT override!
        with patch.dict(mod, github=fake_gh(private=True, steps=[{"name": "test", "conclusion": "failure"}], anns=billing_ann),
                        local_green_verified=lambda s, h: True):
            self.assertFalse(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=True))


if __name__ == "__main__":
    unittest.main()
