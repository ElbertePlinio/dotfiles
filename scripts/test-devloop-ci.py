"""A GitHub substitute checks the transitions. No network, tokens or Docker."""
import json
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ci = runpy.run_path(str(Path(__file__).parents[1] / "dot_local/bin/executable_devloop-ci"))
module = ci["change"].__globals__


class Routing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / "job.json"
        self.sha = "a" * 40
        self.job = dict(repo="pickforge/test", workflow="ci.yml", workflow_id=7, repo_id=1,
                        sha=self.sha, blob=next(iter(ci["JOBS"])), branch="main", state="active")
        self.live = {"state": "active", "path": ".github/workflows/ci.yml"}
        self.writes = []
        self.pages = Mock(return_value=[])
        env = patch.dict(module, STATE=self.root, has_rules=lambda _: False, fingerprint=lambda _: "worker", HOME=self.root, api=self.api, pages=self.pages,
                         owned=lambda repo: {"id": 1}, describe=lambda *_: self.job.copy(),
                         call=lambda *args: "active" if "is-active" in args else "enabled",
                         filename=lambda *_: self.path)
        env.start()
        self.addCleanup(env.stop)

    def api(self, path, method="GET"):
        if path.endswith("per_page=100"):
            return {"total_count": 1, "workflows": [{"id": 7}]}
        if method == "PUT":
            self.writes.append(json.loads(self.path.read_text())["mode"])
            self.live["state"] = "active" if path.endswith("/enable") else "disabled_manually"
        return self.live

    def test_only_switch_after_real_result_and_restore_only_this_target(self):
        with patch.dict(module, verify=Mock(side_effect=ValueError("failed"))):
            with self.assertRaises(ValueError):
                ci["enroll"]("pickforge/test", "ci.yml", True)
        self.assertEqual([], self.writes)
        with patch.dict(module, verify=Mock(return_value=self.sha)):
            ci["enroll"]("pickforge/test", "ci.yml", False)
            self.assertEqual([], self.writes)
            ci["enroll"]("pickforge/test", "ci.yml", True)
        self.assertEqual(["disabling"], self.writes)
        record = json.loads(self.path.read_text())
        self.job["state"] = "disabled_manually"
        ci["green"]("pickforge/test", self.sha)
        with self.assertRaises(ValueError):
            ci["green"]("pickforge/test", "b" * 40)
        for field, value in [("state", "disabled_inactivity"), ("path", ".github/workflows/new.yml")]:
            with patch.dict(self.live, {field: value}), self.assertRaises(ValueError):
                ci["rollback"](self.path, record, True)
        ci["rollback"](self.path, record, True)
        self.assertEqual(["disabling", "enabling"], self.writes)
        self.assertEqual("restored", json.loads(self.path.read_text())["mode"])

    def test_protected_branch_foreign_pr_and_head_race(self):
        self.pages.return_value = [{"name": "production"}]
        with self.assertRaises(ValueError):
            ci["can_switch"](self.job)
        self.assertFalse(ci["eligible"](self.job, {"user": {"login": "other"}}))
        self.pages.return_value = []
        with patch.dict(module, describe=Mock(side_effect=[self.job, dict(self.job, sha="c"*40)]),
                        verify=Mock(return_value=self.sha)), self.assertRaises(ValueError):
            ci["enroll"]("pickforge/test", "ci.yml", True)
        self.assertEqual([], self.writes)

    def test_changed_yaml_and_non_owned_repositories(self):
        for repo in ("thirdparty/test", "pickforge/test/other"):
            with self.assertRaises(ValueError):
                ci["owned"](repo)
        with self.assertRaises(ValueError):
            ci["same_job"](self.job, dict(self.job, blob="e"*40))

    def test_failed_pr_cannot_starve_main_or_loop_forever(self):
        pr = dict(number=17, user={"login": "ElbertePlinio"}, base={"ref": "main", "sha": "d" * 40},
                  head={"sha": "b" * 40, "repo": {"id": 1}})
        self.job["state"] = "disabled_manually"
        record = dict(self.job, mode="local", results={}, runner="worker")
        verify = Mock(side_effect=[self.sha, ValueError("conflict"), "f" * 40])
        status = Mock()
        with patch.dict(module, pulls=lambda _: [pr], verify=verify, report=status):
            for _ in range(2):
                with self.assertRaises(ValueError):
                    ci["refresh"](self.path, record)
            self.assertEqual(verify.call_count, 2)
            ci["green"]("pickforge/test", self.sha)
            self.assertEqual(status.call_args.args[-1], "failure")
            ci["refresh"](self.path, record, True)
            self.assertEqual(status.call_args.args[-1], "success")
            self.assertEqual(verify.call_count, 3)
            with patch.dict(module, has_rules=lambda _: True), self.assertRaises(ValueError):
                ci["green"]("pickforge/test", self.sha)

    def test_boat_recovers_once_without_touching_another_worker(self):
        for name in ("audit-image", "rust-image"):
            (self.root / name).write_text("sha256:" + "a" * 64)
        call = Mock(side_effect=[ValueError("offline"), "", "", "missing"])
        prepare = Mock()
        with patch.dict(module, remote=lambda: ["ssh", "t3-boat-vm"], boat_ready=None,
                        call=call, prepare=prepare):
            with patch.dict(module, remote=lambda: ["ssh", "mini-pc"]):
                ci["ensure_boat"]()
                call.assert_not_called()
            ci["ensure_boat"]()
            ci["ensure_boat"]()
            self.assertEqual(call.call_args_list[1].args, ("t3-workers", "start", "boat"))
            self.assertEqual(call.call_count, 4)
            prepare.assert_called_once_with()

    def test_refused_start_blocks_other_jobs_in_the_same_poll(self):
        call = Mock(side_effect=ValueError("not available"))
        with patch.dict(module, remote=lambda: ["ssh", "t3-boat-vm"], boat_ready=None, call=call):
            for _ in range(2):
                with self.assertRaises(ValueError):
                    ci["ensure_boat"]()
            self.assertEqual(call.call_count, 2)

    def test_new_image_belongs_to_the_revision_that_actually_ran(self):
        worker = Mock(return_value="old")
        record = dict(self.job, results={}, mode="shadow")
        pr = dict(number=17, user={"login": "ElbertePlinio"}, base={"ref": "main"},
                  head={"sha": "b" * 40, "repo": {"id": 1}})

        def cold_start(info, pull):
            worker.return_value = "new"
            return self.sha

        with patch.dict(module, fingerprint=worker, verify=Mock(side_effect=cold_start)):
            record["results"]["main"] = dict(sha=self.sha, allowed=True, state="success", reported=True, runner="old")
            record["results"]["17"] = ci["attempt"](record, pr, False)
            self.assertEqual(record["results"]["main"]["runner"], "old")
            record["results"]["main"] = ci["attempt"](record, None, False)
            ci["attempt"](record, pr, False)
            ci["attempt"](record, None, False)
            self.assertEqual(module["verify"].call_count, 2)

    def test_both_images_are_published_as_one_manifest(self):
        self.assertIsNone(ci["prepared_images"]())
        images = dict(audit="sha256:" + "b"*64, rust="sha256:" + "c"*64)
        ci["save"](self.root / "images", images)
        self.assertEqual(ci["prepared_images"](), (images["audit"], images["rust"]))
