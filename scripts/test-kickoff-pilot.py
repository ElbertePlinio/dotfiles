"""Exercise delivery gates with synthetic identifiers and a disposable clock."""
from pathlib import Path
from runpy import run_path
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "dot_agents/skills/kickoff/scripts"
pilot = run_path(str(SCRIPTS / "pilot.py"))
size = run_path(str(SCRIPTS / "wave.py"))["size"]


class Delivery(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.action("init")

    def action(self, name, arg="", now=0, thread="parent"):
        return pilot["change"](self.state, name, now, thread, "repo", arg)

    def test_repair_blocks_wake_even_before_wait_and_requires_one_replay(self):
        nonce = self.action("arm")["nonce"]
        self.action("brontes", "12")
        self.assertRaises(ValueError, self.action, "resume", nonce, pilot["DELAY"])
        self.action("abort", "0012")
        self.assertRaises(ValueError, self.action, "complete")
        self.assertRaises(ValueError, self.action, "brontes", "12", pilot["DAY"], "other")
        self.action("replayed")
        self.assertRaises(ValueError, self.action, "replayed")
        self.action("complete")
        self.assertEqual(self.action("status")["repair_replays"], 0)

    def test_only_distinct_attempts_count_and_escalation_fires_once(self):
        self.action("arm")
        attempts = ("lab:one", "lab:one", "lab:two", "lab:three")
        self.assertEqual([self.action("failure", a)["decision"] for a in attempts],
                         ["change-approach", "ignore", "escalate", "escalated"])
        self.assertEqual(self.action("audit")["duplicate_events"], 1)
        self.assertRaises(ValueError, self.action, "brontes", "12")

    def test_refusal_can_be_recorded_after_capacity_changes(self):
        evidence = dict(owner=True, main=True, launch_refused=True, no_thread=True,
                        budget=False, queued=True)
        pilot["verify"](evidence, "abort")
        for field in ("owner", "main", "launch_refused", "no_thread"):
            self.assertRaises(ValueError, pilot["verify"], {**evidence, field: False}, "abort")
        self.assertRaises(ValueError, pilot["verify"], evidence, "brontes")

    def test_received_wake_is_never_reported_as_lost(self):
        nonce = self.action("arm")["nonce"]
        self.action("resume", nonce, pilot["DELAY"])
        deadline = 3 * pilot["DELAY"]
        self.assertEqual(self.action("audit", now=deadline - 1)["stalled"], 0)
        audit = self.action("audit", now=deadline)
        self.assertEqual((audit["overdue"], audit["stalled"], len(audit["review"])), (0, 1, 1))
        self.action("waiting", now=deadline)
        self.assertEqual(self.action("audit", now=deadline)["stalled"], 0)

    def test_three_unrelated_failures_also_stop(self):
        self.action("arm")
        for attempt in ("ci:one", "lab:two", "build:three"):
            result = self.action("failure", attempt)
        self.assertEqual(result["decision"], "escalate")

    def test_only_claims_spend_wake_budget(self):
        for thread in ("done", "a", "b", "c"):
            self.action("arm", thread=thread)
            if thread == "done":
                self.action("complete", thread=thread)
        for thread in ("a", "b", "c"):
            nonce = self.state["threads"][thread]["wake"]
            args = ("resume", nonce, pilot["DELAY"], thread)
            if thread != "c":
                self.assertTrue(self.action(*args)["claimed"])
            self.assertRaises(ValueError, self.action, *args)
        self.assertEqual(len(self.state["budget"]["wake"]), 2)

    def test_unknown_short_window_cannot_fund_optional_work(self):
        week = dict(used=0, cap=0.8, remainingHours=72)
        result = size(dict(weekly=week, session=None), (8, 8, 8), 2, (0.001, 0), (0.01, 0))
        self.assertEqual(result["parallelItems"], 0)


if __name__ == "__main__":
    unittest.main()
