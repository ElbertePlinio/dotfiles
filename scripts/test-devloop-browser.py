"""Exercise the browser runner without a live worker or GitHub writes."""
import io
import json
from pathlib import Path
import runpy
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

app = runpy.run_path(str(Path(__file__).parents[1] / "dot_local/bin/executable_devloop-browser"))
g = app["main"].__globals__
REPO = "ElbertePlinio/example"
INFO = dict(repo=REPO, sha="a" * 40, blob=app["BLOB"], workflow="e2e.yml", state="active")
IMAGE = "sha256:" + "b" * 64
TESTS = [dict(file=f"tests/{name}.e2e.ts", id="a" * 20 + "-" + str(n) * 20)
         for n, name in enumerate(("a11y-scan", "second"))]


def archive(file, rows, scans=True):
    with tarfile.open(file, "w:gz") as t:
        def add(name, content):
            data = json.dumps(content).encode()
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            t.addfile(entry, io.BytesIO(data))
        add("batch.json", dict(errors=0, tests=rows))
        if scans:
            add("test-results/accessibility/axe-1.json", dict(executedRuleCount=1, violations=[]))


class Nightly(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        overrides = dict(ROOT=root, CONTROL=root / "schedule", revision=Mock(return_value=INFO),
                         gaming=Mock(return_value=False), preflight=Mock(), api=Mock(),
                         identity=Mock(return_value=("repos/" + REPO, "disabled_manually")))
        setup = patch.dict(g, overrides)
        setup.start()
        self.addCleanup(setup.stop)
        self.requests = []
        self.interrupt = None
        def transfer(run, names, tmp, path):
            run.image = IMAGE
            self.requests.append(names)
            if names == self.interrupt:
                return 255
            rows = [dict(x, status="expected", outcome="passed") for x in TESTS if x["file"] in names]
            archive(path, rows if names else TESTS)
            return 0
        worker = patch.object(g["Run"], "transfer", transfer)
        worker.start()
        self.addCleanup(worker.stop)

    def cli(self, *args):
        with patch.object(sys, "argv", ["devloop-browser", *args]):
            g["main"]()

    def test_interrupted_transfer_resumes_only_missing_batch(self):
        self.interrupt = [TESTS[1]["file"]]
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.cli("switch", REPO, "--apply")
        g["api"].assert_not_called()
        self.requests.clear()
        self.interrupt = None
        self.cli("switch", REPO, "--apply")
        self.assertEqual(self.requests, [[TESTS[1]["file"]]])
        g["api"].assert_called_once_with("repos/" + REPO + "/actions/workflows/382475669/disable", method="PUT")
        g["revision"].return_value = dict(INFO, state="disabled_manually")
        self.cli("scheduled")
        self.assertEqual(len(self.requests), 1)
        g["identity"].side_effect = [("repos/" + REPO, "disabled_manually"), ("repos/" + REPO, "active")]
        self.cli("rollback", "--apply")
        self.assertTrue(g["api"].call_args.args[0].endswith("/382475669/enable"))
        self.cli("scheduled")
        self.assertEqual(len(self.requests), 1)

    def test_no_switch_on_changed_revision_or_damaged_archive(self):
        self.cli("test", REPO)
        g["revision"].side_effect = [INFO, dict(INFO, sha="b" * 40)]
        with self.assertRaisesRegex(ValueError, "main or workflow"):
            self.cli("switch", REPO, "--apply")
        g["revision"].side_effect = None
        next(g["ROOT"].rglob("batch-01.tar.gz")).write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "corrupt checkpoint"):
            self.cli("switch", REPO, "--apply")
        g["api"].assert_not_called()

    def test_trial_respects_game_and_revision_pin(self):
        g["schedule"](REPO, "armed", sha=INFO["sha"], key=g["Run"](INFO).key)
        g["gaming"].return_value = True
        self.cli("trial")
        g["revision"].assert_not_called()
        g["gaming"].return_value = False
        g["revision"].return_value = dict(INFO, sha="c" * 40)
        with self.assertRaisesRegex(ValueError, "changed since arming"):
            self.cli("trial")
        self.cli("rollback", "--apply")
        self.assertFalse(self.requests)
        g["api"].assert_not_called()

    def test_keep_rejected_archive_without_marking_batch_complete(self):
        with patch.dict(g, verify=Mock(side_effect=ValueError("flaky"))):
            with self.assertRaisesRegex(ValueError, "flaky"):
                self.cli("switch", REPO, "--apply")
        self.assertEqual(len(list(g["ROOT"].rglob("batch-01-rejected-*.tar.gz"))), 1)
        self.assertFalse(list(g["ROOT"].rglob("batch-01.json")))
        g["api"].assert_not_called()

    def test_pause_then_resume_scheduled_and_trial_after_game(self):
        g["schedule"](REPO, "armed", sha=INFO["sha"], key=g["Run"](INFO).key)
        with patch.object(g["Run"], "check", side_effect=g["GameDeferred"]("pause")):
            self.cli("trial")
        self.assertEqual(json.loads(g["CONTROL"].read_text())["mode"], "armed")
        g["api"].assert_not_called()
        self.cli("trial")
        self.assertEqual(json.loads(g["CONTROL"].read_text())["mode"], "local")
        g["gaming"].return_value = True
        self.cli("scheduled")
        self.assertTrue(json.loads(g["CONTROL"].read_text())["deferred"])
        g["gaming"].return_value = False
        g["revision"].return_value = dict(INFO, state="disabled_manually")
        with patch.object(g["Run"], "check") as verify:
            self.cli("trial")
            self.cli("trial")
            verify.assert_called_once()

    def test_dropped_ssh_retries_once_without_replaying_finished_batches(self):
        g["schedule"](REPO, "armed", sha=INFO["sha"], key=g["Run"](INFO).key)
        self.interrupt = [TESTS[1]["file"]]
        with patch.object(g["time"], "time", return_value=10):
            self.cli("trial")
            self.cli("trial")
        self.assertEqual(len(self.requests), 3)
        with patch.object(g["time"], "time", return_value=1300), self.assertRaises(g["TransferInterrupted"]):
            self.cli("trial")
        self.cli("trial")
        self.assertEqual(len(self.requests), 4)
        g["api"].assert_not_called()

    def test_unexpected_logout_recovers_once_and_never_replays_a_github_write(self):
        key = g["Run"](INFO).key
        g["schedule"](REPO, "armed", sha=INFO["sha"], key=key)
        with patch.object(g["Run"], "check", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.cli("trial")
        with patch.object(g["time"], "time", return_value=10):
            self.cli("trial")
            self.cli("trial")
        record = json.loads(g["CONTROL"].read_text())
        self.assertEqual((record["mode"], record["sha"], record["key"]), ("armed", INFO["sha"], key))
        g["api"].assert_not_called()
        g["api"].side_effect = ValueError("gh api failed (1)")
        with patch.object(g["time"], "time", return_value=1300), self.assertRaises(ValueError):
            self.cli("trial")
        self.assertEqual(json.loads(g["CONTROL"].read_text())["mode"], "disabling")
        self.cli("trial")
        self.assertEqual(g["api"].call_count, 1)

    def test_worker_rebuild_restarts_cleanly_only_once(self):
        run = g["Run"](INFO)
        with patch.object(run, "check_generation", side_effect=[g["ImageChanged"](), None]) as check:
            run.check()
            self.assertEqual([c.args[0] for c in check.call_args_list], [False, True])

    def test_missing_duplicate_skipped_and_failed_cases(self):
        files, groups = g["group_tests"](TESTS)
        case = dict(TESTS[0], status="skipped", outcome="skipped")
        self.assertEqual(g["verify"]([case], 1, files, groups[0]), {"skipped": 1})
        for rows, scans in [([], 1), ([case, case], 1), ([case], 0), ([dict(case, outcome="failed")], 1)]:
            with self.assertRaises(ValueError):
                g["verify"](rows, scans, files, groups[0])


if __name__ == "__main__":
    unittest.main()
