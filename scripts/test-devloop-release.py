"""Unit tests for devloop-release green() fallback on private Personal repos."""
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
    def test_private_personal_repo_uses_verified_local_gate_when_actions_blocked(self):
        rel = load_release_module()
        mod = rel["green"].__globals__
        sha = "a" * 40
        failed_actions = {
            "total_count": 1,
            "check_runs": [{"app": {"slug": "github-actions"}, "head_sha": sha, "status": "completed", "conclusion": "failure"}],
        }
        with patch.dict(mod, github=lambda *_: failed_actions, local_green_verified=lambda s, h: True):
            # Private personal repo (allow_empty=True) can use verified devloop-land/devloop-ci receipt.
            self.assertTrue(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=True))
            # Public/org repo (allow_empty=False) MUST NOT bypass GitHub Actions!
            self.assertFalse(rel["green"]("pickforge/brontes", sha, allow_empty=False))
            self.assertFalse(rel["green"]("pickforge/brontes", sha, allow_empty=True))

        with patch.dict(mod, github=lambda *_: failed_actions, local_green_verified=lambda s, h: False):
            self.assertFalse(rel["green"]("ElbertePlinio/pickdeck", sha, allow_empty=True))


if __name__ == "__main__":
    unittest.main()
