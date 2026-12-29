"""Unit tests for devloop-release green() billing-block fallback on private Personal repos."""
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
    def test_fallback_requires_private_owner_repo_and_zero_step_billing_block(self):
        rel = load_release_module()
        mod = rel["green"].__globals__
        sha = "a" * 40
        failed_checks = {
            "total_count": 1,
            "check_runs": [{"id": 99, "app": {"slug": "github-actions"}, "head_sha": sha,
                            "status": "completed", "conclusion": "failure"}],
        }

        def fake_gh(private=True, steps=None, checks=failed_checks):
            def _gh(slug, path, data=None):
                if path == "":
                    return {"private": private}
                if path.startswith("commits/"):
                    return checks
                if path == "actions/jobs/99":
                    return {"steps": steps or []}
                raise AssertionError(f"unexpected path {path}")
            return _gh

        # 1. Private Personal repo + 0-step Actions refusal + verified local gate -> allowed on allow_empty=True
        with patch.dict(mod, github=fake_gh(private=True, steps=[]), local_green_verified=lambda s, h: True):
            self.assertTrue(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=True))
            # finish() passes allow_empty=False -> stays STRICT!
            self.assertFalse(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=False))
            # Org repo -> NEVER uses personal fallback
            self.assertFalse(rel["green"]("pickforge/brontes", sha, allow_empty=True))

        # 2. Public Personal repo -> MUST NOT use fallback even with 0 steps!
        with patch.dict(mod, github=fake_gh(private=False, steps=[]), local_green_verified=lambda s, h: True):
            self.assertFalse(rel["green"]("ElbertePlinio/dotfiles", sha, allow_empty=True))

        # 3. Real test failure (steps executed!) -> MUST NOT override!
        with patch.dict(mod, github=fake_gh(private=True, steps=[{"name": "test", "conclusion": "failure"}]),
                        local_green_verified=lambda s, h: True):
            self.assertFalse(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=True))

        # 4. Empty checks with allow_empty=False (finish()) -> MUST stay False!
        empty = {"total_count": 0, "check_runs": []}
        with patch.dict(mod, github=fake_gh(private=True, checks=empty), local_green_verified=lambda s, h: True):
            self.assertFalse(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=False))


if __name__ == "__main__":
    unittest.main()
