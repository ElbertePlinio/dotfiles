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
        audit = next(key for key, job in ci["JOBS"].items() if job[1] == ci["AUDIT"])
        self.job = dict(repo="pickforge/test", workflow="ci.yml", workflow_id=7, repo_id=1,
                        sha=self.sha, blob=audit, branch="main", state="active")
        self.live = {"state": "active", "path": ".github/workflows/ci.yml"}
        self.writes = []
        self.pages = Mock(return_value=[])
        env = patch.dict(module, STATE=self.root, lease_boat=Mock(), boat_can_run=lambda: True, has_rules=lambda _: False, fingerprint=lambda _: "worker", HOME=self.root, api=self.api, pages=self.pages,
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
        def run(argv, stdin, stdout, **kwargs):
            self.assertEqual(argv[:3], ["prlimit", "--fsize=33554432", "--"])
            stdout.write(bytes.fromhex("1f8b") + bytes(30))
            return Mock(returncode=1)

        with patch("subprocess.run", side_effect=run), self.assertRaisesRegex(ValueError, "worker failed"):
            ci["collect_coverage"](["ssh"], None, self.sha)
        report = self.root / f"coverage-{self.sha}.tar.gz"
        self.assertEqual(report.stat().st_mode & 0o077, 0)
        with patch("subprocess.run", return_value=Mock(returncode=0)), self.assertRaisesRegex(ValueError, "missing"):
            ci["collect_coverage"](["ssh"], None, self.sha)
        self.assertEqual(report.stat().st_size, 32)

    def test_coverage_uses_live_develop_base_without_changing_main(self):
        record = dict(self.job, blob=ci["COVERAGE"], mode="local", results={})
        pr = dict(number=2, user={"login": "ElbertePlinio"}, base={"ref": "develop"},
                  head={"sha": "b"*40, "repo": {"id": 1}})
        verify = Mock(return_value="c"*40)
        api = Mock(side_effect=[{"object": {"sha": value*40}} for value in "dde"])
        with patch.dict(module, api=api, report=Mock(), verify=verify):
            for _ in range(3):
                record["results"]["2"] = ci["attempt"](record, pr, False)
            self.assertEqual([item.args[0]["sha"] for item in verify.call_args_list], ["d"*40, "e"*40])
            self.assertEqual(record["sha"], self.sha)
            self.assertFalse(ci["eligible"](self.job, pr))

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

    def test_mac_runs_the_app_and_only_an_unavailable_mac_falls_back(self):
        blob, boat = ci["PICKDECK_APP"], Mock()
        for code, outcome in ((0, "done"), (255, "boat"), (1, "failed")):
            boat.reset_mock()
            with patch.dict(module, mac_target=lambda: "user@mac", ensure_boat=boat, run_container=Mock(),
                            platform_image=lambda profile: profile), \
                    patch("subprocess.run", return_value=Mock(returncode=code)):
                if outcome == "failed":
                    with self.assertRaisesRegex(ValueError, "Mac failed"):
                        ci["execute"](tempfile.TemporaryFile(), blob, self.sha)
                else:
                    ci["execute"](tempfile.TemporaryFile(), blob, self.sha)
            self.assertEqual(boat.called, outcome == "boat")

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
                ci["execute"](tempfile.TemporaryFile(), ci["PICKDECK_APP"], self.sha)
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
            output.assert_called_once_with("Boat is unavailable, 2 check(s) wait for a later poll")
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
            with patch.dict(module, ensure_boat=Mock(), run_mac=lambda _: False,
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
