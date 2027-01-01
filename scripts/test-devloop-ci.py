"""A GitHub substitute checks the transitions. No network, tokens or Docker."""
import io
import json
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import ANY, Mock, patch

ci = runpy.run_path(str(Path(__file__).parents[1] / "dot_local/bin/executable_devloop-ci"))
module = ci["change"].__globals__


class Routing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = tempfile.TemporaryFile()
        self.addCleanup(self.source.close)
        self.path = self.root / "job.json"
        self.sha = "a" * 40
        audit = next(key for key, job in ci["JOBS"].items() if job[1] == ci["AUDIT"])
        self.job = dict(repo="pickforge/test", workflow="ci.yml", workflow_id=7, repo_id=1,
                        sha=self.sha, blob=audit, branch="main", state="active")
        self.live = {"state": "active", "path": ".github/workflows/ci.yml"}
        self.writes = []
        self.pages = Mock(return_value=[])
        env = patch.dict(module, STATE=self.root, lease_boat=Mock(), boat_can_run=lambda: True, has_rules=lambda _: False, capacity=lambda: (8, 15900), fingerprint=lambda _: "worker", HOME=self.root, api=self.api, pages=self.pages,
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

    def test_receipts_exclude_unconfirmed_revisions_and_sensitive_fields(self):
        tests = dict(version=1, complete=True, cases={"f" * 64: "passed"})
        job = dict(self.job, mode="shadow", blob=ci["PICKDECK_APP"])
        row = dict(sha="b" * 40, state="success", checked=123, allowed=True, base=self.sha,
                   runner="worker", tests=tests, tree="d" * 40, reason="private")
        ci["save"](self.path, dict(job, results={"main": row, "7": row, "8": dict(row, runner="old"),
            "9": dict(row, base="c" * 40), "10": dict(row, state="waiting"), "11": dict(row, allowed=False)}))
        self.assertEqual(ci["evidence"]("pickforge/other"), [])
        self.assertEqual(ci["evidence"](job["repo"]), [
            dict(repo=job["repo"], number=7, head=row["sha"], state="success", checked=123000,
                 tests=tests, tree=row["tree"], base=self.sha, blob=job["blob"])])
        ci["announce_poll"]()
        self.assertEqual(set(json.loads((self.root / "poll.completed").read_text())), {"at"})

    def test_queue_preserves_hosted_checks_and_rejects_policy_drift(self):
        prefix = "repos/pickforge/pickforge-platform"
        checks = ["check", "Gitleaks", "Dependency audit"]
        branch = dict(name="main", protection=dict(required_status_checks=dict(
            contexts=checks, checks=[dict(context=c) for c in checks])))
        source = dict(id=9, source_type="Repository", source=prefix[6:], target="branch", enforcement="active")
        active = [dict(type="merge_queue", ruleset_id=9, ruleset_source_type="Repository")]
        definition = dict(conditions=dict(ref_name=dict(include=["~DEFAULT_BRANCH"], exclude=[])),
                          rules=[dict(type="merge_queue", parameters=dict(grouping_strategy="ALLGREEN"))])
        self.pages.side_effect = lambda route: ([branch] if "protected=true" in route else
                                                [source] if "rulesets?" in route else active)
        with patch.dict(module, api=lambda path: definition):
            job = dict(self.job, blob=ci["FLUTTER"])
            ci["check_protection"](job, prefix)
            for key, other in [("rules", []), ("bypass_actors", [{}]), ("conditions", {})]:
                with patch.dict(definition, {key: other}), self.assertRaises(ValueError):
                    ci["check_protection"](job, prefix)
            active.append(dict(type="pull_request"))
            with self.assertRaises(ValueError):
                ci["check_protection"](job, prefix)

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

    def test_secondary_boat_sizes_cold_build_and_reuses_warm_images(self):
        host = "test-boat"
        images = dict(audit="sha256:" + "a" * 64, rust="sha256:" + "b" * 64, coverage="sha256:" + "c" * 64)

        def build():
            self.assertEqual(ci["limits"](ci["BUILD_SIZE"]), ["--cpus=2", "--memory=2048m"])
            ci["save"](ci["images_manifest_path"](), images)

        class Guard:
            # A recursive acquisition should fail the test immediately instead of hanging the suite.
            def __enter__(self):
                if not lock.acquire(blocking=False):
                    raise AssertionError("recursive worker lock")

            def __exit__(self, *_):
                lock.release()

        prepare = Mock(side_effect=build)
        workers = [{"name": "boat-2", "sshHost": host}]
        with ci["use_worker"]("boat-2", host), patch.dict(module, configured_boat_workers=lambda: workers,
                boat_can_run=Mock(return_value=True), capacity=ci["capacity"], prepare=prepare):
            for cold in (True, False):
                call = Mock(side_effect=lambda *args, **_: "2 4294967296" if ".NCPU" in args[-1] else "")
                with patch.dict(module, worker_states={}, call=call):
                    state = ci["worker_state"]()
                    lock, state["lock"] = state["lock"], Guard()
                    ci["ensure_boat"]()
                    ci["ensure_boat"]()
                    self.assertIs(ci["boat_slot"](), state["single"])
                    self.assertEqual(sum(".NCPU" in c.args[-1] for c in call.call_args_list), 1)
                    self.assertEqual(any("docker image inspect" in c.args[-1] for c in call.call_args_list), not cold)
                    prepare.assert_called_once_with()

    def test_busy_worker_defers_until_next_poll_without_displacing_the_owner(self):
        record = dict(self.job, mode="shadow", results={})
        worker = Mock(return_value=self.sha)
        slots = ci["cross_process_worker_lock"]
        flock = ci["fcntl"].flock

        def verify(*_):
            with slots("test-boat"):
                return worker()

        def poll():
            result = ci["attempt"](record, None, False)
            record["results"]["main"] = result
            return result["state"]

        def nonblocking(file, operation):
            self.assertTrue(operation & ci["fcntl"].LOCK_NB, "unbounded wait for a worker slot")
            return flock(file, operation)

        with patch.dict(module, verify=verify, boat_waits=[]):
            with slots("test-boat"):
                clock = Mock()
                clock.monotonic.side_effect = [0, 59, 60]
                with patch.dict(module, time=clock), patch.object(ci["fcntl"], "flock", nonblocking):
                    self.assertEqual(poll(), "waiting")
                    clock.sleep.assert_called_once_with(1)
                worker.assert_not_called()
                with slots("test-boat", max_slots=2):
                    self.assertEqual(len(list(self.root.glob("*slot-1.lock"))), 1)
            self.assertEqual(poll(), "success")
            self.assertEqual(poll(), "success")
            worker.assert_called_once_with()

    def test_refused_start_blocks_other_jobs_in_the_same_poll(self):
        call = Mock(side_effect=ValueError("not available"))
        with patch.dict(module, remote=lambda: ["ssh", "t3-boat-vm"], boat_ready=None, call=call):
            for _ in range(2):
                with self.assertRaises(ValueError):
                    ci["ensure_boat"]()
            self.assertEqual(call.call_count, 2)
            # Only a budget that ran out before the start leaves the check waiting.
            for allowed, error in (([True, False], ci["Unavailable"]), ([True, True], ValueError)):
                with patch.dict(module, boat_ready=None, boat_can_run=Mock(side_effect=allowed)):
                    with self.assertRaises(ValueError) as raised:
                        ci["ensure_boat"]()
                    self.assertIs(type(raised.exception), error)

    def test_new_image_belongs_to_the_revision_that_actually_ran(self):
        worker = Mock(return_value="old")
        record = dict(self.job, results={}, mode="shadow")
        pr = dict(number=17, user={"login": "ElbertePlinio"}, base={"ref": "main"},
                  head={"sha": "b" * 40, "repo": {"id": 1}})

        def cold_start(info, pull, receipt):
            worker.return_value = "new"
            return self.sha

        with patch.dict(module, fingerprint=worker, verify=Mock(side_effect=cold_start)):
            record["results"]["main"] = dict(sha=self.sha, base=self.sha, allowed=True, state="success", reported=True, runner="old")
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

    def test_sibling_change_stops_local_checks_and_partial_success_never_unlocks_a_release(self):
        self.job.update(blob=ci["LINT"], workflow="linting.yaml")
        files = [dict(name=k, sha=v) for k, v in ci["LINT_FILES"].items()]
        workflows = [dict(path=".github/workflows/" + f["name"], state="active", id=7+i)
                     for i, f in enumerate(files)]

        def api(path):
            return files if "/contents/" in path else dict(total_count=2, workflows=workflows)

        with patch.dict(module, api=api):
            ci["can_switch"](self.job)
            with patch.dict(workflows[1], state="disabled_manually"), self.assertRaises(ValueError):
                ci["can_switch"](self.job)
            with patch.dict(files[1], sha="f"*40), self.assertRaises(ValueError):
                ci["can_switch"](self.job)
            self.job["state"] = "disabled_manually"
            main = dict(state="success", tree=self.sha, sha=self.sha, runner="worker")
            ci["save"](self.path, dict(self.job, mode="local", results=dict(main=main)))
            self.assertEqual(ci["gate"](self.job["repo"], self.sha), "github")
            with self.assertRaisesRegex(ValueError, "no complete local gate"):
                ci["green"](self.job["repo"], self.sha)
            main["state"] = "failure"
            ci["save"](self.path, dict(self.job, mode="local", results=dict(main=main)))
            with self.assertRaisesRegex(ValueError, "untested revision"):
                ci["gate"](self.job["repo"], self.sha)

    def test_required_checks_cannot_be_added_to_review_only_rules(self):
        self.job.update(blob=ci["COVERAGE"])
        checks = dict(checks=[], contexts=[])
        branches = [dict(name=name, protection=dict(required_status_checks=checks))
                    for name in ("main", "develop")]
        sets = [dict(id=n, source_type="Repository", target="branch", enforcement="active") for n in (1, 2)]
        rules = [dict(type=t) for t in ("deletion", "non_fast_forward", "pull_request")]
        self.pages.side_effect = lambda path: branches if "branches?" in path else sets
        with patch.dict(module, api=lambda path: {"rules": rules}):
            ci["check_protection"](self.job, "repos/test")
            with patch.dict(checks, contexts=["test"]), self.assertRaises(ValueError):
                ci["check_protection"](self.job, "repos/test")
            rules.append(dict(type="required_status_checks"))
            with self.assertRaises(ValueError):
                ci["check_protection"](self.job, "repos/test")

    def test_two_local_jobs_have_distinct_statuses_and_need_managed_siblings(self):
        files = [dict(name=k, sha=v) for k, v in ci["RUST_FILES"].items()]
        workflows = [dict(path=".github/workflows/" + f["name"], state="active", id=7+i)
                     for i, f in enumerate(files)]
        workflows[1]["state"] = "disabled_manually"
        self.job.update(blob=ci["CLI_UI"], workflow="cli-ui.yml")
        post = Mock()
        api = Mock(side_effect=[dict(total_count=len(files), workflows=workflows), files]*2)
        with patch.dict(module, api=api, call=post):
            with self.assertRaisesRegex(ValueError, "sibling not managed"):
                ci["check_workflows"](self.job, "repos/test")
            sibling = dict(self.job, mode="local", workflow_id=8, workflow="ui-tokens.yml", blob=ci["UI_TOKENS"])
            ci["save"](self.path, sibling)
            ci["check_workflows"](self.job, "repos/test")
            for job in [self.job, sibling]:
                ci["report"](job, self.sha, "success")
            contexts = [arg for item in post.call_args_list for arg in item.args if arg.startswith("context=")]
            self.assertEqual(contexts, ["context=devloop-ci/cli-ui.yml", "context=devloop-ci/ui-tokens.yml"])

    def test_coverage_worker_cannot_mask_a_failed_test_or_claim_success_without_a_report(self):
        import io
        import tarfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            data = b"SF:src/a.ts\nLF:10\nLH:9\nend_of_record\n"
            info = tarfile.TarInfo(name="coverage/lcov.info")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        good_archive = buf.getvalue()

        def run(argv, stdin, stdout, **kwargs):
            self.assertEqual(argv[:3], ["prlimit", "--fsize=33554432", "--"])
            stdout.write(good_archive)
            return Mock(returncode=1)

        with patch("subprocess.run", side_effect=run), self.assertRaisesRegex(ValueError, "worker failed"):
            ci["collect_coverage"](["ssh"], None, self.sha)
        report = self.root / f"coverage-{self.sha}.tar.gz"
        self.assertEqual(report.stat().st_mode & 0o077, 0)
        with patch("subprocess.run", return_value=Mock(returncode=0)), self.assertRaisesRegex(ValueError, "missing"):
            ci["collect_coverage"](["ssh"], None, self.sha)
        # Small gzip payload with no lcov.info must be rejected by zero-work guard!
        def run_empty_gz(argv, stdin, stdout, **kwargs):
            stdout.write(bytes.fromhex("1f8b") + bytes(30))
            return Mock(returncode=0)
        with patch("subprocess.run", side_effect=run_empty_gz), self.assertRaisesRegex(ValueError, "zero-work guard"):
            ci["collect_coverage"](["ssh"], None, self.sha)
        self.assertEqual(report.stat().st_size, len(good_archive))

    def test_coverage_uses_live_develop_base_without_changing_main(self):
        record = dict(self.job, blob=ci["COVERAGE"], mode="local", results={})
        pr = dict(number=2, user={"login": "ElbertePlinio"}, base={"ref": "develop"},
                  head={"sha": "b"*40, "repo": {"id": 1}})
        verify = Mock(return_value="c"*40)
        api = Mock(side_effect=[{"object": {"sha": value*40}} for value in "ddee"])
        with patch.dict(module, api=api, report=Mock(), verify=verify):
            for _ in range(3):
                record["results"]["2"] = ci["attempt"](record, pr, False)
            self.assertEqual([item.args[0]["sha"] for item in verify.call_args_list], ["d"*40])
            self.assertEqual(record["results"]["2"]["state"], "base moved")
            record["results"]["2"] = ci["attempt"](record, pr, True, explicit=True)
            self.assertEqual([item.args[0]["sha"] for item in verify.call_args_list], ["d"*40, "e"*40])
            self.assertEqual(record["sha"], self.sha)
            self.assertFalse(ci["eligible"](self.job, pr))

    def pull(self, number=17, head="b", ref="main"):
        return dict(number=number, state="open", user={"login": "ElbertePlinio"}, base={"ref": ref},
                    head={"sha": head*40, "repo": {"id": 1}})

    def test_a_moved_base_retires_a_pass_without_testing_the_same_head_again(self):
        self.job["state"] = "disabled_manually"
        record = dict(self.job, mode="local", results={})
        pr, posted = self.pull(), []
        verify = Mock(return_value=self.sha)

        def main_test(info, target, _):
            # The old pass is already gone, on disk and on GitHub, while main is still running.
            saved = json.loads(self.path.read_text())["results"].get("17", {})
            self.assertNotEqual(saved.get("state"), "success")
            if self.job["sha"] != self.sha and target is None:
                self.assertEqual(posted[-1], "pending")
            return self.job["sha"]

        def poll():
            verify.reset_mock()
            ci["refresh"](self.path, record)
            return [item.args[1] and item.args[1]["number"] for item in verify.call_args_list]

        with patch.dict(module, pulls=lambda _: [pr], report=lambda *args, **_: posted.append(args[-1]), verify=verify):
            verify.side_effect = main_test
            self.assertEqual(poll(), [None, 17])
            self.assertEqual(posted, ["pending", "success"])
            self.job["sha"] = "c"*40
            self.assertEqual(poll(), [None])
            self.assertEqual(posted, ["pending", "success", "pending"])
            self.assertEqual(record["results"]["17"]["state"], "base moved")
            self.assertEqual(record["results"]["17"]["base"], self.sha)
            # Neither another poll nor a general retry tests it or posts again.
            self.assertEqual(poll(), [])
            ci["refresh"](self.path, record, True)
            self.assertEqual((verify.call_count, len(posted)), (0, 3))
            # The old base coming back does not revive the pass. A new head runs.
            self.job["sha"] = self.sha
            self.assertEqual(poll(), [None])
            self.assertEqual(record["results"]["17"]["state"], "base moved")
            pr["head"]["sha"] = "d"*40
            self.assertEqual(poll(), [17])
            self.assertEqual(posted[-1], "success")

    def test_a_retired_pass_survives_a_failed_status_and_a_pr_that_never_ran_still_runs(self):
        self.job["state"] = "disabled_manually"
        old = dict(sha="b"*40, base=self.sha, allowed=True, reported=True, runner="worker")
        record = dict(self.job, mode="local", results={"17": dict(old, state="success"), "18": dict(old, state="waiting"),
                                                       "19": dict(old, state="success")})
        self.job["sha"] = "c"*40
        verify = Mock(return_value=self.sha)
        with patch.dict(module, pulls=Mock(side_effect=ValueError("offline")), verify=verify):
            self.assertRaises(ValueError, ci["refresh"], self.path, record)
            self.assertEqual(json.loads(self.path.read_text())["results"]["17"]["state"], "base moved")
        verify.reset_mock()
        with patch.dict(module, pulls=lambda _: [self.pull(), self.pull(18)], verify=verify,
                        report=Mock(side_effect=ValueError("offline"))):
            self.assertRaises(ValueError, ci["refresh"], self.path, record)
        with patch.dict(module, pulls=lambda _: [self.pull(), self.pull(18)], verify=verify, report=(status := Mock())):
            ci["refresh"](self.path, record)
            self.assertEqual([c.args[-1] for c in status.call_args_list], ["pending", "pending", "success"])
        self.assertEqual([item.args[1]["number"] for item in verify.call_args_list], [18])
        self.assertEqual({k: v["state"] for k, v in record["results"].items()},
                         {"main": "success", "17": "base moved", "18": "success"})  # 19 is closed.

    def test_one_pr_can_be_tested_on_the_current_base(self):
        pr = self.pull()
        old = dict(sha="b"*40, base=self.sha, allowed=True, reported=True, state="success", runner="worker")
        ci["save"](self.path, dict(self.job, mode="shadow", results={"17": old, "18": dict(old)}))
        self.job["sha"] = "c"*40
        verify = Mock(side_effect=lambda info, pull, receipt: receipt.update(tree="e"*40) or "e"*40)
        applies = Mock(return_value=False)
        with patch.dict(module, api=lambda _: pr, verify=verify, applies=applies), patch("builtins.print") as output:
            ci["test_pull"]("pickforge/test", "ci.yml", 17)
            shown = " ".join(str(arg) for item in output.call_args_list for arg in item.args)
            for sha in "bce":
                self.assertIn(sha*40, shown)
            results = json.loads(self.path.read_text())["results"]
            self.assertEqual((results["17"]["state"], results["17"]["base"]), ("success", "c"*40))
            self.assertEqual(results["18"]["state"], "base moved")
            self.assertEqual(verify.call_count, 1)
            ci["test_pull"]("pickforge/test", "ci.yml", 17)  # The same head, base and recipe need no second run.
            self.assertEqual(verify.call_count, 1)
            for change in (dict(state="closed"), dict(user={"login": "other"})):
                with patch.dict(pr, change), self.assertRaisesRegex(ValueError, "unsupported PR"):
                    ci["test_pull"]("pickforge/test", "ci.yml", 17)
            self.job["sha"] = "f"*40
            verify.side_effect = ValueError("worker failed (1)")
            with self.assertRaisesRegex(ValueError, "no pass"):
                ci["test_pull"]("pickforge/test", "ci.yml", 17)

            def push_during_the_test(info, pull, receipt):
                pr["head"] = dict(pr["head"], sha="d"*40)
                return "e"*40

            def retarget_during_the_test(info, pull, receipt):
                pr["base"] = {"ref": "release"}
                return "e"*40

            def review_during_the_test(info, pull, receipt):
                self.job["blob"] = "1"*40
                return "e"*40

            for change in (retarget_during_the_test, push_during_the_test, review_during_the_test):
                pr.update(self.pull())
                self.job["sha"] = {"f": "9", "9": "8", "8": "7"}[self.job["sha"][0]]*40
                verify.side_effect = change
                with self.subTest(change.__name__), self.assertRaisesRegex(ValueError, "moved during"):
                    ci["test_pull"]("pickforge/test", "ci.yml", 17)

    def test_a_pr_outside_the_workflow_paths_is_not_applicable_and_never_a_success(self):
        job = dict(self.job, blob=ci["PICKDECK_APP"], mode="local", results={})
        files = lambda *names: Mock(return_value=dict(files=[dict(filename=n) for n in names]))
        verify = Mock(return_value=self.sha)
        renamed = Mock(return_value=dict(files=[dict(filename="docs/a.md", previous_filename="app/a.md")]))
        cases = [(files("docs/a.md", "apps/x"), "not applicable"), (files("docs/a.md", "app/lib/a.dart"), "success"),
                 (renamed, "success"), (files(), "success"), (files(*["docs/a.md"]*300), "success"),
                 (Mock(side_effect=ValueError("offline")), "success"), (Mock(return_value={}), "success")]
        for api, state in cases:
            verify.reset_mock()
            with patch.dict(module, api=api, verify=verify, report=(status := Mock())):
                result = ci["attempt"](job, self.pull(), False)
                self.assertEqual((result["state"], verify.called, status.called), (state, state == "success", state == "success"))
                self.assertEqual(ci["attempt"](job, None, False)["state"], "success")  # Main has no filter.
        api = files("README.md")
        with patch.dict(module, api=api, verify=verify):
            ci["attempt"](dict(job, blob=ci["PICKDECK_CHECK"]), self.pull(), False)
        api.assert_not_called()

    def test_path_patterns_follow_github(self):
        for glob, name, match in (("**/bun.lock", "bun.lock", True), ("**/bun.lock", "a/b/bun.lock", True),
                                  ("**/bun.lock", "a/xbun.lock", False), ("app/**", "app/a/b.dart", True),
                                  ("app/**", "apps/a", False), ("packages/*/tokens/**", "packages/ui/tokens/a.json", True),
                                  ("packages/*/tokens/**", "packages/a/b/tokens/a.json", False),
                                  ("scripts/check-starters.mjs", "scripts/check-startersXmjs", False)):
            self.assertEqual(bool(ci["re"].fullmatch(ci["path_pattern"](glob), name)), match, (glob, name))
        for blob, paths in ci["PULL_PATHS"].items():
            self.assertIn(blob, ci["JOBS"])
            self.assertFalse([p for p in paths if set(p) & set("!?+[]")])

    def test_limits_fit_the_worker(self):
        for (cpus, memory), job, build, single in (
                ((8, 15900), ["--cpus=4", "--memory=6144m"], ["--cpus=3", "--memory=5120m"], False),
                ((4, 7800), ["--cpus=4", "--memory=5752m"], ["--cpus=3", "--memory=5120m"], True),
                ((2, 3900), ["--cpus=2", "--memory=1852m"], ["--cpus=2", "--memory=1852m"], True),
                ((8, 7800), ["--cpus=4", "--memory=5752m"], ["--cpus=3", "--memory=5120m"], True)):
            call = Mock(return_value=f"{cpus} {memory * 1024**2}")
            with patch.dict(module, call=call, capacity=ci["capacity"], worker_capacity=None):
                self.assertEqual((ci["limits"](ci["JOB_SIZE"]), ci["limits"](ci["BUILD_SIZE"])), (job, build))
                self.assertIs(ci["boat_slot"](), ci["single_slot" if single else "double_slot"])
                call.assert_called_once()
                with patch("subprocess.run", return_value=Mock(returncode=0)) as run:
                    ci["run_container"](self.source, "other", self.sha, "image", "true")
                self.assertTrue(all(flag in run.call_args.args[0][-1] for flag in job))
        for answer in ("", "0 0", "4 1073741824"):
            with patch.dict(module, call=Mock(return_value=answer), capacity=ci["capacity"], worker_capacity=None):
                self.assertRaises(ValueError, ci["limits"], ci["JOB_SIZE"])

    def test_a_small_boat_runs_one_job_while_the_mac_works(self):
        import threading
        for name, blob in (("a", ci["LINT"]), ("b", ci["LINT"]), ("c", ci["PICKDECK_APP"])):
            ci["save"](self.root / f"{name}.json", dict(self.job, blob=blob))
        mac, lock, running, most = threading.Event(), threading.Lock(), [], []

        def worker(*_, **kwargs):
            with lock:
                running.append(1)
                most.append(len(running))
            self.assertTrue(mac.wait(5))  # The Mac job must finish while Boat is busy.
            ci["time"].sleep(0.05)
            with lock:
                running.pop()

        def process(path, _):
            ci["execute"](None, json.loads(path.read_text())["blob"], self.sha)
            return 0

        for size, peak in (((4, 7800), 1), ((8, 15900), 2)):
            mac.clear(), most.clear()
            with patch.dict(module, capacity=lambda: size, process=process, ensure_boat=Mock(), require_boat=Mock(),
                            run_worker=worker, run_mac=lambda *_: mac.set() or True, boat_waits=[]):
                ci["batch"](Mock(command="poll"))
            self.assertEqual((max(most), len(most)), (peak, 2))

    def test_a_job_cut_by_a_stopped_boat_waits_and_runs_only_once_more(self):
        def run(state, code=255):
            boat = Mock(return_value=dict(state=state))
            if state is None:
                boat.side_effect = ValueError("offline")
            with patch.dict(module, boat_ready=True, ensure_boat=Mock(), boat_status=boat, boat_waits=[],
                            remote=lambda: ["ssh", "t3-boat-vm"], job_image=lambda _: "image", verify=verify), \
                    patch("subprocess.run", return_value=Mock(returncode=code)):
                record["results"]["main"] = ci["attempt"](record, None, False)
                return record["results"]["main"]["state"], module["boat_ready"]

        def verify(info, *_):
            ci["execute"](self.source, info["blob"], self.sha)
            return self.sha

        for state, code, outcome in (("idle", 255, "failure"), (None, 255, "failure"), ("stopped", 1, "failure"),
                                     ("stopped", 0, "success")):
            record = dict(self.job, mode="shadow", results={})
            self.assertEqual(run(state, code), (outcome, True))
        record = dict(self.job, mode="shadow", results={})
        self.assertEqual(run("stopped"), ("waiting", False))
        with patch.dict(module, verify=Mock(side_effect=ci["Unavailable"]("off")), boat_waits=[]):
            record["results"]["main"] = ci["attempt"](record, None, False)  # A poll with Boat off keeps the count.
        self.assertEqual(run("stopping")[0], "failure")
        self.assertIn("Boat stopped", record["results"]["main"]["reason"])

    def test_a_source_that_this_pc_cannot_prepare_gives_no_verdict(self):
        broken, conflict = ValueError("git merge-tree failed (128)"), ValueError("git merge-tree failed (1)")
        broken.code, conflict.code = 128, 1
        full = OSError(28, "No space left on device")
        for error, state in ((broken, "waiting"), (full, "waiting"), (conflict, "failure"),
                             (ValueError("workflow changed in tested tree"), "failure")):
            record = dict(self.job, mode="shadow", results={})
            with patch.dict(module, checkout=Mock(side_effect=error), require_boat=Mock(), boat_waits=[]):
                self.assertEqual(ci["attempt"](record, None, False)["state"], state)

    def test_a_source_fault_that_stays_becomes_a_failure(self):
        full, off = OSError(28, "No space left on device"), ci["Unavailable"]("Boat is off")
        tools = ci["tempfile"]
        for name in ("TemporaryDirectory", "TemporaryFile"):
            record = dict(self.job, mode="shadow", results={})

            def poll(boat=None):
                with patch.object(tools, name, side_effect=full), \
                        patch.dict(module, require_boat=Mock(side_effect=boat), boat_waits=[]):
                    result = record["results"]["main"] = ci["attempt"](record, None, False)
                return result["state"], result["reported"]

            # Boat off never counts and never clears the count.
            self.assertEqual([poll(boat) for boat in (None, off, off, off, None)], [("waiting", False)]*5)
            self.assertEqual(poll(), ("failure", True))
            self.assertIn("could not prepare the source", record["results"]["main"]["reason"])

    def test_a_ready_source_clears_the_faults(self):
        record = dict(self.job, mode="shadow", results={})
        steps = iter(["fault", "fault", "ready", "fault", "fault", "fault"])

        def verify(info, pull, receipt):
            if next(steps) == "fault":
                raise ci["Unprepared"]("disk")
            receipt["tree"] = self.sha
            raise ci["Unavailable"]("Boat is off")

        states = []
        with patch.dict(module, verify=verify, boat_waits=[]):
            for _ in range(6):
                record["results"]["main"] = ci["attempt"](record, None, False)
                states.append(record["results"]["main"]["state"])
        self.assertEqual(states, ["waiting"]*5 + ["failure"])

    def test_the_pickdeck_check_gets_the_design_files_of_its_base(self):
        repo = self.root / "app"
        (repo / "app/lib").mkdir(parents=True)

        def git(*args):
            return ci["call"]("git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                              "-c", "commit.gpgsign=false", *args, cwd=repo)

        def commit(text):
            (repo / "app/lib/a.dart").write_text(text)
            (repo / "secret-notes.md").write_text(text)
            git("add", "-A")
            git("commit", "-q", "--no-verify", "-m", "x")
            return git("rev-parse", "HEAD")

        git("init", "-q")
        base, head = commit("old"), commit("new")
        tree = ci["with_base"](repo / ".git", head, head + "^")
        self.assertEqual(git("show", tree + ":app/lib/a.dart"), "new")
        self.assertEqual(git("show", tree + ":.ci-base/app/lib/a.dart"), "old")
        self.assertEqual(git("ls-tree", "-r", "--name-only", tree, ".ci-base"), ".ci-base/app/lib/a.dart")
        self.assertEqual(tree, ci["with_base"](repo / ".git", head, base))

    def test_a_tree_without_the_workflow_fails_at_once(self):
        repo = self.root / "Projects/Pickforge/test"
        (repo / ".github/workflows").mkdir(parents=True)

        def git(*args):
            return ci["call"]("git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                              "-c", "commit.gpgsign=false", *args, cwd=repo)

        def commit():
            git("add", "-A")
            git("commit", "-q", "--no-verify", "--allow-empty", "-m", "x")
            return git("rev-parse", "HEAD")

        git("init", "-q")
        (repo / ".github/workflows/ci.yml").write_text("on: push\n")
        reviewed = commit()
        blob = git("rev-parse", "HEAD:.github/workflows/ci.yml")
        (repo / ".github/workflows/ci.yml").rename(repo / "ci.yml")
        self.job["sha"] = commit()
        with patch.dict(module, call=ci["call"], require_boat=Mock(), boat_waits=[]):
            with tempfile.TemporaryDirectory() as work:
                self.assertEqual(ci["checkout"](work, dict(self.job, sha=reviewed, blob=blob), None), reviewed)
            result = ci["attempt"](dict(self.job, mode="shadow", results={}), None, False)
        self.assertEqual((result["state"], result["reason"]), ("failure", "workflow changed in tested tree"))

    def test_a_stopped_boat_is_marked_before_the_next_job_gets_the_slot(self):
        seen = []

        class Slot:
            def __enter__(self): pass
            def __exit__(self, *_): seen.append(module["boat_ready"])

        lost = ValueError("worker failed (255)")
        lost.code = 255
        with patch.dict(module, boat_ready=True, ensure_boat=Mock(), boat_slot=Slot, boat_stopped=lambda: True,
                        remote=lambda: ["ssh", "t3-boat-vm"], run_worker=Mock(side_effect=lost)):
            self.assertRaises(ci["Lost"], ci["execute"], None, self.job["blob"], self.sha)
        self.assertEqual(seen, [False])

    def test_a_boat_that_stops_during_an_image_build_is_a_lost_worker(self):
        def run(argv, **_):
            return Mock(returncode=255 if argv[0] == "ssh" else 0, stdout=b"")

        def call(*argv, **_):
            if argv[0] == "curl":
                Path(argv[argv.index("--output") + 1]).touch()
            return ""

        def lost(blob):
            with self.assertRaisesRegex(ValueError, "Boat stopped" if stopped else "failed") as raised:
                ci["execute"](self.source, blob, self.sha)
            self.assertEqual(type(raised.exception) is ci["Lost"], stopped)

        digest = Mock(file_digest=lambda *_: Mock(hexdigest=lambda: ANY), sha256=ci["hashlib"].sha256)
        for stopped in (True, False):
            with patch("subprocess.run", side_effect=run), \
                    patch("subprocess.check_output", side_effect=ci["sp"].CalledProcessError(255, "ssh")), \
                    patch.dict(module, remote=lambda: ["ssh", "t3-boat-vm"], boat_stopped=lambda: stopped, call=call,
                               hashlib=digest, failed_profiles=type(ci["failed_profiles"])()):
                # The tool image of a job, then its sibling that waited for the same image.
                with patch.dict(module, boat_ready=True, ensure_boat=Mock(), require_boat=Mock()):
                    lost(ci["GALLERY"])
                    lost(ci["GALLERY"])
                # The shared images of a cold start.
                for step in ("prepare", "coverage_image"):
                    with patch.dict(module, boat_ready=None, prepared_images=lambda: None, prepare=ci[step]):
                        lost(self.job["blob"])

    def test_only_display_code_and_comments_keep_the_results(self):
        source = Path(ci["__file__"]).read_text()
        same = ci["tool_hash"](source)
        self.assertEqual(same, ci["TOOL"])
        self.assertEqual(same, ci["tool_hash"](source.replace('print("coverage", archive)', 'print("report", archive)')))
        self.assertEqual(same, ci["tool_hash"](source + "\n# A comment\n"))
        for old, new in (('"--pids-limit=512"', '"--pids-limit=511"'), ("cargo fmt --check", "cargo fmt"),
                         ("HEADROOM = 2048", "HEADROOM = 1024"), ('"app/**", ', ""), ("def show(", "def show2(")):
            self.assertIn(old, source)
            self.assertNotEqual(same, ci["tool_hash"](source.replace(old, new)), old)
        self.assertEqual(ci["DISPLAY_ONLY"], {"show"})
        self.assertEqual(source.count("show("), 2)  # Its definition and the status command.

    def test_the_log_says_why_the_mac_was_skipped(self):
        error = ValueError("brontes-mac wake failed (1)")
        error.stderr = b"Traceback\nbrontes-mac: \x1b[31mO ambiente do chat mudou.\n\n"
        for cause, code, text in ((error, 0, "brontes-mac: [31mO ambiente do chat mudou."), (ValueError("Mac offline"), 0, "Mac offline"),
                                  (KeyError("private"), 0, "KeyError"), (None, 255, "connection lost")):
            target = Mock(side_effect=cause, return_value="user@mac")
            with patch.dict(module, mac_target=target), patch("subprocess.run", return_value=Mock(returncode=code)), \
                    patch("builtins.print") as output:
                self.assertFalse(ci["run_mac"](self.source, self.sha))
            line = " ".join(output.call_args.args)
            self.assertIn("using Boat: " + text, line)
            self.assertNotIn("private", line)
            self.assertNotIn("\x1b", line)

    def test_failed_coverage_receipt_and_interrupted_transfer(self):
        info = dict(self.job, mode="local", results={}, blob=ci["COVERAGE"])
        rev = "f"*40

        def verify(record, pr, receipt):
            receipt["tree"] = rev
            raise ValueError("worker failed (1)")

        with patch.dict(module, verify=verify):
            result = ci["attempt"](info, None, False)
        self.assertEqual((result["state"], result["tree"]), ("failure", rev))
        path = self.root / f"coverage-{rev}.tar.gz"
        path.write_bytes(b"original")

        def interrupted(argv, stdin, stdout, **kwargs):
            stdout.write(bytes.fromhex("1f8b") + bytes(24))
            return Mock(returncode=255)

        with patch("subprocess.run", side_effect=interrupted), self.assertRaises(ValueError):
            ci["collect_coverage"](["ssh"], None, rev)
        self.assertEqual(path.read_bytes(), b"original")

    def test_legacy_manifest_prepares_coverage_only_once(self):
        a, b, c = ["sha256:" + letter*64 for letter in "abc"]
        ci["save"](self.root / "images", dict(audit=a, rust=b))
        image = Mock(return_value=c)
        with patch.dict(module, boat_ready=None, remote=lambda: ["ssh", "t3-boat-vm"],
                        call=Mock(return_value=""), coverage_image=image):
            ci["ensure_boat"]()
            module["boat_ready"] = None
            ci["ensure_boat"]()
            image.assert_called_once_with()
            self.assertEqual(ci["prepared_images"](), (a, b, c))
            self.assertEqual(ci["job_image"](ci["COVERAGE"]), c)

    def test_starter_failure_prevents_switch_even_after_rust_passes(self):
        self.job.update(blob=ci["STARTERS"], workflow="starters.yml")
        step = Mock(side_effect=[None, None, None, ValueError("widget tests failed")])
        def verify(info, *_):
            ci["execute"](None, info["blob"], self.sha)
            return self.sha
        with patch.dict(module, verify=verify, can_switch=Mock(), ensure_boat=Mock(),
                        platform_image=lambda profile: profile, run_container=step):
            with self.assertRaisesRegex(ValueError, "default branch test failed"):
                ci["enroll"]("pickforge/test", "starters.yml", True)
        self.assertEqual([c.args[3] for c in step.call_args_list], ["gtk", "gtk", "gtk", "flutter"])
        self.assertEqual(self.writes, [])

    def test_boat_lease_lives_until_exit_and_a_refusal_does_not_stop_the_run(self):
        for code, text, held in ((0, '{"leaseId": "l-1"}', True), (75, '{"outcome": "blocked"}', False)):
            run, register = Mock(return_value=Mock(returncode=code, stdout=text)), Mock()
            with patch("subprocess.run", run), patch("atexit.register", register):
                ci["lease_boat"]()
            self.assertEqual(run.call_args.args[0][:3], ["t3-workers", "acquire", "boat"])
            self.assertEqual(register.called, held)
            self.assertEqual(module["boat_lease"], "l-1" if held else None)
            module["boat_lease"] = None

    def flutter_stream(self, result="success", path="/work/app/test/sub/example_test.dart"):
        return [
            dict(type="start", protocolVersion="0.1.1"),
            dict(type="suite", suite=dict(id=0, path=path)),
            dict(type="testStart", test=dict(id=1, name="loading", suiteID=0, groupIDs=[])),
            dict(type="allSuites", count=1),
            [dict(event="test.startedProcess", params={})],
            dict(type="testDone", testID=1, result="success", hidden=True, skipped=False),
            dict(type="group", group=dict(id=2, suiteID=0, parentID=None, testCount=2)),
            dict(type="testStart", test=dict(id=3, name="group café", suiteID=0, groupIDs=[2])),
            dict(type="testStart", test=dict(id=4, name="skip", suiteID=0, groupIDs=[2])),
            dict(type="print", testID=3, message='{"type":"done","success":true}'),
            dict(type="testDone", testID=4, result="success", hidden=False, skipped=True),
            *([dict(type="error", testID=3, isFailure=True)] if result != "success" else []),
            dict(type="testDone", testID=3, result=result, hidden=False, skipped=False),
            dict(type="done", success=result == "success"),
        ]

    def flutter_bytes(self, events):
        return b"".join(json.dumps(event).encode() + b"\n" for event in events)

    def test_flutter_receipts_require_complete_consistent_machine_events(self):
        def read(events, code=0):
            return ci["flutter_receipt"](io.BytesIO(self.flutter_bytes(events)), code)

        passed = ci["hashlib"].sha256("test/sub/example_test.dart\ngroup café".encode()).hexdigest()
        skipped = ci["hashlib"].sha256(b"test/sub/example_test.dart\nskip").hexdigest()
        events = self.flutter_stream()
        good = dict(version=1, complete=True, cases={passed: "passed", skipped: "skipped"})
        self.assertEqual(read(events), good)
        self.assertEqual(read(self.flutter_stream(path="test/sub/example_test.dart")), good)
        failed = self.flutter_stream("failure")
        self.assertEqual(read(failed, 1)["cases"], {passed: "failed", skipped: "skipped"})
        # A visible fixture hook must not consume the only real test's slot.
        hook = self.flutter_stream("error")
        hook[6]["group"]["testCount"] = 1
        hook[7]["test"]["name"] = "(setUpAll)"
        del hook[8:11]
        self.assertFalse(read(hook, 1)["complete"])
        late = events[:-1] + [dict(type="error", testID=3, isFailure=False), dict(type="done", success=False)]
        self.assertEqual(read(late, 1)["cases"][passed], "failed")
        duplicate = self.flutter_stream()
        duplicate[8]["test"]["name"] = "group café"
        self.assertEqual(read(duplicate)["cases"], {passed: "ambiguous"})

        bad = dict(version=1, complete=False, cases={})
        for invalid in (events[1:], events[:-1], events + events, events[:-2] + events[-1:],
                        events[:3] + events[4:], events[:-1] + events[-2:], events[:-1] + late[-2:],
                        self.flutter_stream(path="test/../wrong_test.dart"), [dict(type="done", success=True)],
                        failed, events[:7] + events[8:], events[:-2] + [dict(events[-2], testID=True)] + events[-1:],
                        events[:8] + events[9:10] + events[11:]):
            self.assertEqual(read(invalid), bad)
        for code in (1, 137, 255):
            self.assertEqual(read(events, code), bad)
        for raw in (b"all tests passed", b"{", b"\xff", self.flutter_bytes(events) + b"{}"):
            self.assertEqual(ci["flutter_receipt"](io.BytesIO(raw), 0), bad)
        with patch.dict(module, FLUTTER_REPORT_BYTES=100):
            self.assertEqual(read(events), bad)

    def test_flutter_test_ref_and_poll_keep_the_final_worker_report(self):
        def run(argv, stdout, **kwargs):
            if argv[0] == "git":
                stdout.write(b"archive")
                return Mock(returncode=0)
            self.assertIn("--machine", argv[-1])
            self.assertEqual(kwargs["timeout"], 1200 if argv[0] == "tailscale" else ci["job_budget"](self.job["blob"]) + 120)
            code = next(codes)
            stdout.write(self.flutter_bytes(self.flutter_stream("failure" if code == 1 else "success")))
            return Mock(returncode=code)

        with patch.dict(module, ensure_boat=Mock(), require_boat=Mock(), ensure_worker_cache=lambda **_: ([], None),
                        mac_target=lambda: "user@mac", platform_image=lambda _: "image", checkout=Mock(return_value=self.sha)), \
                patch("subprocess.run", side_effect=run), patch("builtins.print") as output:
            for blob, sequence, platform in ((ci["FLUTTER"], [0], "linux"), (ci["PICKDECK_APP"], [0], "macos"),
                                             (ci["PICKDECK_APP"], [255, 0], "linux")):
                self.job["blob"] = blob
                codes = iter(sequence)
                receipt = ci["test_ref"](self.job["repo"], "ci.yml", self.sha, self.sha, as_json=True)
                self.assertEqual(receipt, json.loads(output.call_args.args[0]))
                self.assertEqual(receipt["platform"], platform)
                self.assertTrue(receipt["tests"]["complete"])
                self.assertIn("passed", receipt["tests"]["cases"].values())
                self.assertNotIn("group caf", json.dumps(receipt))
                codes = iter(sequence[:-1] + [1])
                result = ci["attempt"](dict(self.job, mode="shadow", results={}), None, False)
                self.assertEqual(result["state"], "failure")
                self.assertEqual(result["platform"], platform)
                self.assertIn("worker", result)
                self.assertIn("duration_s", result)
                self.assertIn("failed", result["tests"]["cases"].values())
                self.assertNotIn("passed", result["tests"]["cases"].values())
            self.job["blob"] = ci["FLUTTER"]
            codes = iter([1])
            host = "test-secondary"
            job = dict(self.job, mode="shadow", results={})
            with patch.dict(module, authorized_worker_hosts=lambda: {host},
                            fingerprint=lambda _, host=None: host or ci["remote"]()[-1]):
                with ci["use_worker"]("test", host):
                    row = ci["attempt"](job, None, False)
                self.assertEqual(row["worker"], host)
                self.assertEqual(row["runner"], host)
                ci["save"](self.path, dict(job, results={"3": row}))
                self.assertEqual(ci["evidence"](job["repo"])[0]["state"], "failure")
            with patch.dict(module, run_container=(step := Mock(side_effect=TypeError("bug")))):
                with self.assertRaises(TypeError):
                    ci["verify"](dict(self.job, blob=ci["FLUTTER"]))
                step.assert_called_once()

    def test_flutter_pipes_isolate_setup_and_keep_exit_status_when_oversized(self):
        real = ci["sp"].run

        def here(argv, **kwargs):
            return real(["bash", "-c", argv[-1]], **kwargs)

        def run(data, status=0, setup="setup"):
            self.source.seek(0)
            self.source.truncate()
            self.source.write(data)
            self.source.seek(0)
            steps = ci["flutter_machine"]("flutter() { cat; return " + str(status) + "; }\necho " + setup + "\nflutter test")
            ci["run_logged"]([], ["bash", "-c", steps], self.source, 10, "app", blob=ci["FLUTTER"], receipt=receipt)

        receipt = {}
        events = self.flutter_stream()
        with patch("subprocess.run", side_effect=here):
            run(self.flutter_bytes(events))
            self.assertTrue(receipt["tests"]["complete"])
            run(self.flutter_bytes(events), setup="no tests found")
            receipt.clear()
            events[-2]["skipped"] = True
            with self.assertRaisesRegex(ValueError, "zero-work"):
                run(self.flutter_bytes(events))
            self.assertEqual(set(receipt["tests"]["cases"].values()), {"skipped"})
            receipt.clear()
            with self.assertRaises(ValueError):
                run(b"", 255)
            self.assertNotIn("tests", receipt)
            failed = self.flutter_stream("failure")
            with self.assertRaises(ValueError):
                run(self.flutter_bytes(failed), 1)
            self.assertIn("group caf", (self.root / "logs/app.log").read_text())
            self.assertNotIn("group caf", json.dumps(receipt))
            failed[-3]["error"] = "No space left on device"
            failed[6]["group"]["testCount"] += 300
            for i in range(300):
                failed[-1:-1] = [
                    dict(type="testStart", test=dict(id=5+i, name=f"late {i}", suiteID=0, groupIDs=[2])),
                    dict(type="testDone", testID=5+i, result="success", hidden=False, skipped=False),
                ]
            with self.assertRaises(ci["Lost"]):
                run(self.flutter_bytes(failed), 1, setup="setup; seq 250")
            log = (self.root / "logs/app.log").read_text()
            self.assertIn("group caf", log)
            self.assertIn("No space left on device", log)
            self.assertTrue(receipt["tests"]["complete"])
            self.assertNotIn("group caf", json.dumps(receipt))
            self.assertNotIn("No space left", json.dumps(receipt))
            for extra in (0, 300):
                widget = self.flutter_stream("failure")
                widget[6]["group"]["testCount"] += extra
                widget[-3]["error"] = "Test failed. See exception logs above."
                widget.insert(-3, dict(type="print", testID=3, message="FileSystemException: No space left on device"))
                if extra:
                    widget[-1:-1] = failed[-601:-1]
                with self.assertRaises(ci["Lost"]):
                    run(self.flutter_bytes(widget), 1)
                self.assertTrue(receipt["tests"]["complete"])
                self.assertIn("No space left", (self.root / "logs/app.log").read_text())
                self.assertNotIn("No space left", json.dumps(receipt))
            widget[11]["testID"] = 4  # This message belongs to another test.
            with self.assertRaisesRegex(ValueError, "worker failed"):
                run(self.flutter_bytes(widget), 1)
            with self.assertRaisesRegex(ValueError, "zero-work"):
                run(b"0 tests ran")
            with patch.dict(module, FLUTTER_REPORT_BYTES=200):
                with self.assertRaisesRegex(ValueError, "worker failed .*7"):
                    run(b"private" * 50000, 7)
                self.assertEqual(receipt["tests"], dict(version=1, complete=False, cases={}))
                self.assertEqual((self.root / "logs/app.log").read_text().strip(), "setup")

    def test_mac_runs_the_app_and_only_an_unavailable_mac_falls_back(self):
        blob, boat = ci["PICKDECK_APP"], Mock()
        for code, outcome in ((0, "done"), (255, "boat"), (1, "failed")):
            boat.reset_mock()
            with patch.dict(module, mac_target=lambda: "user@mac", ensure_boat=boat, run_container=Mock(),
                            platform_image=lambda profile: profile), \
                    patch("subprocess.run", return_value=Mock(returncode=code)):
                if outcome == "failed":
                    with self.assertRaisesRegex(ValueError, "Mac failed"):
                        ci["execute"](self.source, blob, self.sha)
                else:
                    ci["execute"](self.source, blob, self.sha)
            self.assertEqual(boat.called, outcome == "boat")

    def test_a_failed_job_names_its_step_and_keeps_a_private_log(self):
        real = ci["sp"].run

        def here(argv, **kwargs):  # The worker's shell, without SSH and Docker.
            kwargs["stdout"].write(b"ssh: a warning\n" * 9)
            kwargs["stdout"].flush()
            return real(["bash", "-c", argv[-1]], **kwargs)

        steps = "echo '\x1b[31mfirst\x1b[0m'\nfalse || true\nprintf 'a\\0' | xargs -0 sh -c 'echo boom; exit 1'"
        with patch.dict(module, STATE=self.root / "s"), patch("subprocess.run", here):
            for script, step in ((steps, "xargs"), ("exit 7", ""), ("seq 200000; false", "false"),
                                 ("echo 'devloop step: forged'; printf partial; false", "false"),
                                 ("echo 'devloop step: for''ged'; exit 3", "")):
                with self.assertRaises(ValueError) as caught:
                    ci["run_logged"]([], ["bash", "-c", "set -eo pipefail\n" + ci["STEP_TRAP"] + script], self.source, 30, "x")
                self.assertRegex(str(caught.exception), r"^worker failed \(\d+\)" + (f" at: {step}" if step else "$"))
                path = self.root / "s/logs/x.log"
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertLessEqual(len(path.read_text().splitlines()), ci["LOG_LINES"])
                if step == "xargs":
                    self.assertEqual(path.read_text().splitlines()[9:11], ["first", "boom"])
            ci["run_logged"]([], ["bash", "-c", "echo fine"], self.source, 30, "y")
            with self.assertRaises(ValueError) as caught:
                ci["run_logged"]([], ["bash", "-c", "exit 255"], self.source, 30, "y")
            self.assertEqual(caught.exception.code, 255)
            self.assertFalse((self.root / "s/logs/y.log").exists())

    def test_mac_must_be_the_enrolled_node(self):
        (self.root / ".local/state/brontes-mac").mkdir(parents=True)
        (self.root / ".local/state/brontes-mac/control.json").write_text('{"current": {"node": "n1", "user": "lume"}}')
        for node, tags, ok in (("n1", ["tag:brontes-mac"], True), ("n2", ["tag:brontes-mac"], False), ("n1", [], False)):
            peer = dict(ID=node, Online=True, Tags=tags, TailscaleIPs=["100.64.0.1"])
            status = Mock(return_value=json.dumps(dict(Peer=dict(a=peer))))
            with patch.dict(module, call=status):
                if ok:
                    self.assertEqual(ci["mac_target"](), "lume@100.64.0.1")
                else:
                    self.assertRaises(ValueError, ci["mac_target"])

    def test_a_mac_timeout_fails_without_boat(self):
        boat = Mock()
        with patch.dict(module, mac_target=lambda: "user@mac", ensure_boat=boat), \
                patch("subprocess.run", side_effect=ci["sp"].TimeoutExpired("ssh", 1)):
            with self.assertRaises(ci["sp"].TimeoutExpired):
                ci["execute"](self.source, ci["PICKDECK_APP"], self.sha)
        boat.assert_not_called()

    def test_a_stopped_poll_releases_the_lease_once(self):
        code = """import runpy, sys, os, time, signal, threading, concurrent.futures as f
g = runpy.run_path(sys.argv[1])["stop"].__globals__
class Fake:
    DEVNULL = None
    run = staticmethod(lambda argv, **_: print("released", argv[4], flush=True))
g["sp"], g["boat_lease"] = Fake, "l-1"
signal.signal(signal.SIGTERM, g["stop"])
threading.Timer(0.3, os.kill, (os.getpid(), signal.SIGTERM)).start()
with f.ThreadPoolExecutor(1) as pool:
    pool.submit(time.sleep, 20).result()
"""
        tool = str(Path(__file__).parents[1] / "dot_local/bin/executable_devloop-ci")
        done = ci["sp"].run([ci["sys"].executable, "-c", code, tool], capture_output=True, text=True, timeout=10)
        self.assertEqual((done.returncode, done.stdout), (143, "released l-1\n"))

    def test_boat_takes_a_lease_only_when_it_can_run(self):
        for state, startable, runs in (("stopped", False, False), ("stopping", True, False), ("stopped", True, True),
                                       ("idle", False, True)):
            status = json.dumps({"workers": [{"name": "boat", "boat": {"state": state, "startable": startable}}]})
            lease = Mock()
            with patch.dict(module, boat_ready=None, boat_can_run=ci["boat_can_run"],
                            remote=lambda: ["ssh", "t3-boat-vm"], lease_boat=lease,
                            prepared_images=lambda: None, prepare=Mock(),
                            call=lambda *argv, **_: status if argv[:2] == ("t3-workers", "status") else ""):
                if runs:
                    ci["ensure_boat"]()
                else:
                    self.assertRaises(ci["Unavailable"], ci["ensure_boat"])
            self.assertEqual(lease.called, runs)

    def test_a_stopped_boat_leaves_one_pending_status_until_a_later_poll_finishes(self):
        off = Mock(side_effect=ci["Unavailable"]("Boat is off"))
        with patch.dict(module, verify=off):
            pr = dict(number=2, user={"login": "ElbertePlinio"}, base={"ref": "main"},
                      head={"sha": "c"*40, "repo": {"id": 1}})
            for mode, target in (("shadow", None), ("shadow", pr), ("local", None), ("local", pr)):
                off.reset_mock()
                record, key = dict(self.job, mode=mode, results={}), "2" if target else "main"
                with patch.dict(module, report=(status := Mock())):
                    for _ in range(2):
                        record["results"][key] = ci["attempt"](record, target, False)
                    self.assertEqual((off.call_count, record["results"][key]["state"]), (2, "waiting"))
                    if not target:
                        ci["save"](self.path, dict(record, mode="local"))
                        self.assertRaisesRegex(ValueError, "untested revision", ci["gate"], record["repo"], self.sha)
                    posted = ["pending"] if (mode, target) == ("local", pr) else []
                    self.assertEqual([c.args[-1] for c in status.call_args_list], posted)
                    with patch.dict(module, verify=Mock(return_value=self.sha)):
                        record["results"][key] = ci["attempt"](record, target, False)
                    self.assertEqual([c.args[-1] for c in status.call_args_list], posted and ["pending", "success"])

    def test_a_stopped_boat_is_asked_once_before_any_checkout(self):
        ask, checkout = Mock(return_value=False), Mock(side_effect=ValueError("conflict"))
        lease, output = Mock(), Mock()
        with patch.dict(module, boat_ready=None, boat_waits=[], boat_can_run=ask, checkout=checkout, lease_boat=lease,
                        remote=lambda: ["ssh", "t3-boat-vm"]), patch("builtins.print", output):
            for name in "ab":
                ci["save"](self.root / f"{name}.json", dict(self.job, mode="shadow", results={}))
            args = Mock(command="poll", repo=None)
            ci["batch"](args)
            ask.assert_called_once_with()
            checkout.assert_not_called()
            output.assert_called_once_with("2 check(s) wait for a later poll")
            # The Mac can take the app, and a conflict must not start an available Boat.
            self.assertRaisesRegex(ValueError, "conflict", ci["verify"], dict(self.job, blob=ci["PICKDECK_APP"]))
            module["boat_ready"] = None
            ask.return_value = True
            self.assertRaisesRegex(ValueError, "conflict", ci["verify"], self.job)
            lease.assert_not_called()

    def test_the_pickdeck_check_goes_first(self):
        ci["save"](self.root / "a.json", self.job)
        ci["save"](self.root / "z.json", dict(self.job, blob=ci["PICKDECK_CHECK"]))
        (self.root / "b.json").write_text("broken")
        seen = []
        with patch.dict(module, boat_waits=[], process=lambda path, _: seen.append(path.name) or 0):
            ci["batch"](Mock(command="retry"))
        self.assertEqual((seen[0], sorted(seen)), ("z.json", ["a.json", "b.json", "z.json"]))

    def test_status_reads_while_a_poll_holds_the_lock(self):
        import fcntl
        self.root.chmod(0o700)
        with (self.root / "lock").open("a") as lock, patch.dict(module, batch=(batch := Mock())), \
                patch("signal.signal"):
            fcntl.flock(lock, fcntl.LOCK_EX)
            with patch.object(ci["sys"], "argv", ["devloop-ci", "status"]):
                ci["main"]()
            batch.assert_called_once()
            with patch.object(ci["sys"], "argv", ["devloop-ci", "poll"]), self.assertRaises(BlockingIOError):
                ci["main"]()

    def test_pickdeck_gate_failure_blocks_and_tracks_its_own_image(self):
        for name in ("PICKDECK_APP", "PICKDECK_CHECK"):
            blob = ci[name]
            self.assertIs(ci["MIXED"][blob], ci["PICKDECK_FILES"])
            step = Mock(side_effect=ValueError("worker failed (1)"))
            with patch.dict(module, ensure_boat=Mock(), run_mac=lambda *_: False,
                            platform_image=lambda profile: profile, run_container=step), self.assertRaisesRegex(ValueError, "worker failed"):
                ci["execute"](None, blob, self.sha)
            self.assertEqual(step.call_args.args[3], "pickdeck")
            with patch.dict(module, remote=lambda: ["ssh", "worker"]):
                ci["save"](ci["platform_file"]("pickdeck"), "sha256:" + "a"*64)
                before = ci["fingerprint"](dict(blob=blob))
                ci["save"](ci["platform_file"]("pickdeck"), "sha256:" + "b"*64)
                self.assertNotEqual(before, ci["fingerprint"](dict(blob=blob)))

    def test_starter_cache_tracks_both_images_and_worker(self):
        a, b = ["sha256:" + letter*64 for letter in "ab"]
        job = dict(blob=ci["STARTERS"])
        with patch.dict(module, remote=lambda: ["ssh", "worker"]):
            for profile in ("gtk", "flutter"):
                ci["save"](ci["platform_file"](profile), a)
            before = ci["fingerprint"](job)
            for profile in ("gtk", "flutter"):
                ci["save"](ci["platform_file"](profile), b)
                self.assertNotEqual(before, ci["fingerprint"](job))
                ci["save"](ci["platform_file"](profile), a)
        with patch.dict(module, remote=lambda: ["ssh", "mini"]):
            self.assertIsNone(ci["platform_id"]("gtk"))
            self.assertNotEqual(before, ci["fingerprint"](job))

    def test_failed_first_run_uses_fingerprint_after_provisioning(self):
        record = dict(self.job, blob=ci["GALLERY"], mode="shadow", results={})
        def cold_start(*args):
            ci["save"](ci["platform_file"]("gtk"), "sha256:" + "a"*64)
            raise ValueError("worker failed (1)")
        verify = Mock(side_effect=cold_start)
        with patch.dict(module, verify=verify, fingerprint=ci["fingerprint"]):
            record["results"]["main"] = ci["attempt"](record, None, False)
            self.assertEqual(ci["attempt"](record, None, False)["state"], "failure")
            self.assertEqual(verify.call_count, 1)
            ci["attempt"](record, None, True)
            self.assertEqual(verify.call_count, 2)

    def test_shared_reads_do_not_cache_writes_or_carry_into_enrollment(self):
        fetch = Mock(side_effect=["old", None, None, "new"])
        read = ci["shared_read"](fetch)
        with patch.dict(module, read_cache={}):
            self.assertEqual(read("workflow"), "old")
            self.assertEqual(read("workflow"), "old")
            read("workflow/disable", "PUT")
            read("workflow/disable", "PUT")
        self.assertEqual(read("workflow"), "new")
        self.assertEqual(fetch.call_count, 4)

    def test_zero_work_guard_blocks_zero_tests_and_allows_passing_suites(self):
        ci["check_zero_work"](b"running 4 tests\ntest result: ok. 4 passed; 0 failed", ci["CLI_UI"])
        ci["check_zero_work"](b"00:02 +12: All tests passed!", ci["PICKDECK_APP"])
        ci["check_zero_work"](b"No tests found", self.job["blob"])  # audit blob is exempt
        for bad in (b"0 tests ran\n", b"No tests found\n", b"Ran 0 tests in 0.001s",
                    b"test result: ok. 0 passed; 0 failed; 0 ignored",
                    b"test result: ok. 0 passed; 0 failed; 3 ignored"):
            with self.assertRaisesRegex(ValueError, "zero-work guard"):
                ci["check_zero_work"](bad, ci["PICKDECK_APP"])
        with self.assertRaisesRegex(ValueError, "zero-work guard"):
            ci["check_zero_work"](b"No tests found", "83849cf54b9d115b0bf9eee3bcd4a42c1287e590")

    def test_oom_137_and_enospc_classify_as_lost_infra_fault(self):
        real = ci["sp"].run

        def here(argv, **kwargs):
            return real(["bash", "-c", argv[-1]], **kwargs)

        with patch.dict(module, STATE=self.root / "s"), patch("subprocess.run", here):
            with self.assertRaises(ci["Lost"]):
                ci["run_logged"]([], ["bash", "-c", "exit 137"], self.source, 30, "oom")
            with self.assertRaises(ci["Lost"]):
                ci["run_logged"]([], ["bash", "-c", "echo 'No space left on device' >&2; exit 1"], self.source, 30, "disk")

    def test_pool_workers_prefers_idle_vms_and_skips_unstartable(self):
        cfg = self.root / ".config"
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "t3-workers.json").write_text(json.dumps({
            "workers": [
                {"name": "boat", "sshHost": "t3-boat-vm", "provider": {"kind": "boat"}},
                {"name": "boat-2", "sshHost": "t3-boat-vm-2", "provider": {"kind": "boat"}},
                {"name": "boat-3", "sshHost": "t3-boat-vm-3", "provider": {"kind": "boat"}},
            ]
        }))
        status = json.dumps({
            "workers": [
                {"name": "boat", "boat": {"state": "stopped", "startable": True}},
                {"name": "boat-2", "boat": {"state": "idle", "startable": False}},
                {"name": "boat-3", "boat": {"state": "stopped", "startable": False}},
            ]
        })
        with patch.dict(module, call=lambda *a, **kw: status):
            workers = ci["pool_workers"]()
        self.assertEqual(workers, [("boat-2", "t3-boat-vm-2"), ("boat", "t3-boat-vm")])

    def test_test_ref_emits_receipt_and_shadow_gate_requires_complete_workflow_set(self):
        base, head, tree = "a" * 40, "b" * 40, "c" * 40
        def fake_verify(info, pull, receipt, local_repo_dir=None, trusted=None, slot_timeout=None):
            self.assertGreaterEqual(slot_timeout * 3, 1320)
            self.assertIs(trusted, False)
            receipt.update(platform="linux", mac_fallback=True, worker="t3-boat-vm-2", duration_s=1.2)
            return tree
        with patch.dict(module, verify=fake_verify, fingerprint=lambda *a, **kw: "fp-1"):
            rec = ci["test_ref"]("pickforge/test", "ci.yml", base, head)
        self.assertEqual((rec["state"], rec["tree"], rec["mac_fallback"], rec["worker"]),
                         ("success", tree, True, "t3-boat-vm-2"))
        # Shadow gate requires EVERY active non-release workflow to be covered and green!
        main = dict(state="success", tree=self.sha, sha=self.sha, runner="worker")
        ci["save"](self.path, dict(self.job, mode="shadow", results=dict(main=main)))
        self.assertEqual(ci["gate"](self.job["repo"], self.sha, allow_shadow=False), "github")
        # Single active workflow covered -> local
        one_wf = {"total_count": 1, "workflows": [{"path": ".github/workflows/ci.yml", "state": "active"}]}
        with patch.dict(module, api=lambda route, *a: one_wf if "actions/workflows" in route else self.api(route, *a)):
            self.assertEqual(ci["gate"](self.job["repo"], self.sha, allow_shadow=True), "local")
        # Second active non-release workflow missing -> fails closed!
        two_wfs = {"total_count": 2, "workflows": [
            {"path": ".github/workflows/ci.yml", "state": "active"},
            {"path": ".github/workflows/app.yml", "state": "active"},
        ]}
        with patch.dict(module, api=lambda route, *a: two_wfs if "actions/workflows" in route else self.api(route, *a)):
            with self.assertRaisesRegex(ValueError, "incomplete shadow coverage"):
                ci["gate"](self.job["repo"], self.sha, allow_shadow=True)
        # Untested shadow SHA fails closed
        with self.assertRaisesRegex(ValueError, "untested shadow"):
            ci["gate"](self.job["repo"], "d" * 40, allow_shadow=True)

    def test_every_job_has_explicit_budget_and_timeout_reports_budget_exceeded(self):
        self.assertEqual(set(ci["JOB_BUDGETS"]), set(ci["JOBS"]))
        self.assertTrue(all(isinstance(v, int) and 30 <= v <= 1080 for v in ci["JOB_BUDGETS"].values()))
        # Timeout exit code 124 reports a clear budget-exceeded failure rather than generic worker failure.
        with self.assertRaisesRegex(ValueError, r"worker time budget exceeded \(120s\) at: cargo test"):
            ci["worker_passed"](124, "worker", "cargo test", budget=120)
        # run_container passes per-job budget to timeout and budget+120 to SSH subprocess timeout.
        with patch.dict(module, ensure_worker_cache=lambda **_: ([], None),
                        limits=lambda _: ["--cpus=2", "--memory=2g"]), \
                patch("subprocess.run", return_value=Mock(returncode=124)) as run:
            with self.assertRaisesRegex(ValueError, r"worker time budget exceeded \(120s\)"):
                ci["run_container"](self.source, ci["CLI_UI"], self.sha, "img", "cargo test")
        self.assertEqual(run.call_args.kwargs["timeout"], 240)
        self.assertIn("/usr/bin/timeout img 120 bash -c", run.call_args.args[0][-1])
        self.assertIn("/tmp/devloop-work/src", run.call_args.args[0][-1])
        # Multi-leg PLATFORM jobs fail fast with code 124 when total workflow budget is exhausted.
        times = iter([1000.0, 1000.0, 2100.0])
        step = Mock()
        with patch.dict(module, platform_image=lambda p: p, run_container=step), \
                patch.object(ci["time"], "monotonic", side_effect=times):
            with self.assertRaisesRegex(ValueError, r"worker time budget exceeded \(1080s\) at: gtk"):
                ci["run_worker"](self.source, ci["GALLERY"], self.sha)
        step.assert_called_once()

    def test_worker_cache_isolates_cargo_target_and_seeds_candidate_one_way(self):
        calls = []
        with patch.dict(module, call=lambda *a, **kw: calls.append(a[-1]) or ""):
            t_args, t_dir = ci["ensure_worker_cache"](repo="pickforge/pickforge-platform", trusted=True, leg="gtk")
            c_args, c_dir = ci["ensure_worker_cache"](repo="pickforge/pickforge-platform", trusted=False, leg="gtk")
        self.assertNotEqual(t_dir, c_dir)
        self.assertIn("CARGO_TARGET_DIR=/cache/target/gtk", t_args)
        self.assertIn("CARGO_TARGET_DIR=/cache/target/gtk", c_args)
        # Trusted build never copies from candidate; candidate one-way seeds from trusted via reflink copy (no hardlinks).
        self.assertNotIn("cp -a --reflink=auto", calls[0])
        self.assertIn("cp -a --reflink=auto", calls[1])
        self.assertIn(f'flock -sn "{t_dir}/.inuse"', calls[1])
        self.assertNotIn("cp -al", calls[1])
        # PUB_CACHE is mounted for FLUTTER and STARTERS, not only PICKDECK.
        for blob in (ci["FLUTTER"], ci["STARTERS"]):
            with patch.dict(module, ensure_worker_cache=lambda **_: (["-v", "/c:/cache:rw"], "/c"),
                            limits=lambda _: ["--cpus=2", "--memory=2g"]), \
                    patch("subprocess.run", return_value=Mock(returncode=0)) as run:
                ci["run_container"](self.source, blob, self.sha, "img", "true", repo="pickforge/x")
            self.assertIn("PUB_CACHE=/cache/pub", run.call_args.args[0][-1])

    def test_execute_separates_queue_wait_from_worker_exec_time(self):
        # Simulate 45s waiting for Boat/slot, followed by 12s actual worker execution.
        ticks = iter([100.0, 145.0, 157.0])
        receipt = {}
        with patch.dict(module, ensure_boat=Mock(), require_boat=Mock(), run_worker=Mock(),
                        boat_slot=lambda: ci["contextlib"].nullcontext(),
                        cross_process_worker_lock=lambda *a, **kw: ci["contextlib"].nullcontext()), \
                patch.object(ci["time"], "monotonic", side_effect=ticks):
            ci["execute"](self.source, ci["CLI_UI"], self.sha, receipt=receipt)
        self.assertEqual((receipt["duration_s"], receipt["queue_s"], receipt["exec_s"], receipt["budget_s"]),
                         (57.0, 45.0, 12.0, 120))
        # Failure before run_worker starts records exec_s=0.0 and attributes wall time to queue_s.
        ticks = iter([200.0, 230.0])
        failed = {}
        with patch.dict(module, ensure_boat=Mock(side_effect=ci["Unavailable"]("offline"))), \
                patch.object(ci["time"], "monotonic", side_effect=ticks):
            with self.assertRaises(ci["Unavailable"]):
                ci["execute"](self.source, ci["CLI_UI"], self.sha, receipt=failed)
        self.assertEqual((failed["duration_s"], failed["queue_s"], failed["exec_s"]), (30.0, 30.0, 0.0))


if __name__ == "__main__":
    unittest.main()
