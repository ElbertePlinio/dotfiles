"""Exercise the actual queue on disk, isolated from the operator and the forge."""
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as Args
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "dot_agents/skills/kickoff/scripts"
sys.path.insert(0, str(SCRIPTS))
import merge_window as q


class Windows(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.enterContext(patch.object(q, "ROOT", self.home / ".local/state/merge-windows"))
        with q.transaction(init=True):
            pass
        self.ctx = dict(repo="pickforge/example", remote="origin", source=q.fingerprint("feat/a"), actor="lead")
        self.args = Args(base="main", issue=7, pr=None)
        self.head = "a" * 40
        self.base = "b" * 40

    def enter(self):
        self.ticket = q.reserve(self.ctx, self.args)["ticket"]

    def change(self, action, **kw):
        return q.change(self.ctx, Args(action=action, ticket=self.ticket, **kw))

    def current(self):
        with q.transaction() as (state, _):
            return state

    def test_panel_uses_real_snapshot_and_leaves_closed_cards_alone(self):
        import merge_panel as panel
        from unittest.mock import Mock
        self.enter()
        with q.transaction() as (state, now):
            state["queue"][0]["advance"] = 40
        tools = Mock()
        tools.make_templates.return_value.return_value = dict(ok=True, layout=None)
        create = tools.make_card_create.return_value
        create.return_value = dict(ok=True, card_id="one", deduped=False)
        update = tools.make_card_update.return_value
        update.return_value = dict(ok=False, error=dict(code="C_VALUE", path="card_id"))
        with patch.object(panel, "plugin", return_value=tools):
            self.assertEqual(panel.main(), "updated")
            raw = json.dumps(create.call_args.args[0])
            self.assertIn("40 s", raw)
            self.assertNotIn(self.ticket, raw)
            self.assertEqual(panel.main(), "unchanged")
            self.change("release")
            tomorrow = int(time.time()) + 86400
            with patch.object(q.time, "time", return_value=tomorrow):
                self.assertEqual(panel.main(), "closed")
                self.enter()
                self.assertEqual(panel.main(), "paused")
            self.assertEqual((create.call_count, update.call_count), (1, 1))

    def test_panel_failure_stops_retries_without_holding_the_queue(self):
        import merge_panel as panel
        self.enter()
        with patch.object(panel, "plugin", side_effect=ValueError("unavailable")) as plugin:
            day = int(time.time()) + 86400
            noon = int(time.mktime(time.localtime(day)[:3] + (12, 0, 0, 0, 0, -1)))
            with patch.object(q.time, "time", return_value=noon) as timer:
                for _ in range(2):
                    with self.assertRaises(ValueError):
                        panel.refresh([dict(owner="a", repo="org/repo", item="#7", base="main", joined=noon,
                                            start=0, until=noon+600)], [], int(timer.return_value))
                    self.assertEqual(panel.refresh([], [], int(timer.return_value)), "paused")
                    timer.return_value += 301
                self.assertEqual(panel.refresh([], [], int(timer.return_value)), "paused")
                self.assertEqual(plugin.call_count, 2)
                with self.assertRaises(ValueError):
                    panel.refresh([], [], noon+86400)
                self.assertEqual(plugin.call_count, 3)
        self.change("release")
        self.assertFalse(self.current()["queue"])

    def test_reservation_survives_ci_and_does_not_bypass_mergeability(self):
        self.fake_forge()
        self.validate()
        self.pr["mergeable"] = "UNKNOWN"
        receipt = self.change("ci", pr=12)
        self.assertEqual(receipt["until"], self.current()["queue"][0]["start"] + q.HARD_STOP)
        with self.assertRaises(ValueError):
            self.change("check", pr=12)
        fallback = dict(base=dict(sha=self.base), head=dict(sha=self.head), mergeable=True, state="open", draft=False)
        with patch.object(q, "run", side_effect=[json.dumps(self.pr), json.dumps(fallback)]):
            self.assertEqual(self.change("check", pr=12)["action"], "check")

    def test_validation_renews_then_stops_the_group_before_the_cap(self):
        self.fake_forge()
        clock = int(time.time())
        calls = []
        def tick(timeout):
            calls.append(timeout)
            timer.return_value += timeout
            raise subprocess.TimeoutExpired("gate", timeout)
        with patch.object(q.time, "time", return_value=clock) as timer, \
                patch.object(q.subprocess, "Popen") as launch, patch.object(q, "stop_group") as stop:
            launch.return_value.wait.side_effect = tick
            with self.assertRaisesRegex(ValueError, "released"):
                self.validate()
            self.assertGreater(sum(calls), q.LEASE)
            self.assertLess(sum(calls), q.HARD_STOP)
            stop.assert_called_once_with(launch.return_value)
        self.assertFalse(self.current()["queue"])

    def test_force_killing_client_group_frees_running_turn(self):
        self.fake_forge()
        marker = self.home / "started"
        command = [sys.executable, "-I", "-c",
                   "import os,sys,time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(15)", str(marker)]
        client = os.fork()
        if not client:
            try:
                os.setsid()
                q.validation_client(self.ctx, Args(ticket=self.ticket, command=command))
            finally:
                os._exit(1)
        deadline = time.monotonic() + 15
        try:
            while not marker.exists() or not marker.stat().st_size:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.02)
            os.killpg(client, signal.SIGKILL)
        finally:
            os.waitpid(client, 0)
        while self.current()["queue"]:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(marker.read_text()), 0)
        self.assertEqual(self.current()["history"][-1]["outcome"], "release")

    def test_waiter_reconnect_or_grace_expiry(self):
        self.enter()
        other = self.ctx | dict(actor="second", source="other")
        first = q.reserve(other, self.args)
        self.assertEqual(first["action"], "queued")
        with patch.object(q.time, "time", return_value=first["until"]):
            with self.assertRaises(ValueError):
                q.wait_turn(other, first["ticket"])
            disk = json.loads((q.ROOT / "state.json").read_text())
            self.assertEqual(disk["history"][-1]["outcome"], "abandoned")
        self.change("release")

    def test_cli_command_separator(self):
        for command in (["echo", "ok"], []):
            with patch.object(sys, "argv", ["M", "validate", "ticket", "--", *command]):
                self.assertEqual(q.arguments().command, command)

    def test_scope(self):
        for url in ["git@github.com:Pickforge/Example.git", "https://github.com/pickforge/example/",
                    "ssh://git@github.com/pickforge/Example.git"]:
            self.assertEqual(q.repository(url), self.ctx["repo"])
        for url in ["https://github.com/other/example", "git@github.com.evil:pickforge/example",
                    "https://github.com:pickforge/example", "https://github.com/pickforge/.."]:
            with self.assertRaises(ValueError):
                q.repository(url)
        for name in ["release/tool-v1.2.3-a00bf123", "devloop-release/macos", "-x", "bad..ref"]:
            with self.assertRaises(ValueError):
                q.branch(name, source=True)
        with patch.object(q.socket, "gethostname", return_value="other-host"), self.assertRaises(ValueError):
            self.current()

    def test_exclusion_and_deadlines(self):
        start = int(time.time())
        with patch.object(q.time, "time", return_value=start) as clock:
            self.enter()
            with self.assertRaises(ValueError):
                self.enter()
            with self.assertRaises(ValueError):
                q.change(self.ctx | dict(actor="other"), Args(action="release", ticket=self.ticket))
            clock.return_value += q.LEASE - 1
            self.change("renew")
            clock.return_value += q.LEASE - 1
            self.assertEqual(self.change("renew")["until"], start + q.HARD_STOP)
            clock.return_value = start + q.HARD_STOP
            prior = self.ticket
            self.enter()
            with self.assertRaises(ValueError):
                q.change(self.ctx, Args(action="release", ticket=prior))
            state = self.current()
            self.assertEqual(state["history"][0]["outcome"], "expired")
            self.assertEqual(state["queue"][0]["id"], self.ticket)
            self.assertNotIn(self.ticket, json.dumps(q.snapshot(state)))

    def fake_forge(self):
        self.pr = dict(number=12, headRefName="feat/a", baseRefName="main", isCrossRepository=False,
                       baseRefOid=self.base, headRefOid=self.head, state="OPEN", mergeable="MERGEABLE",
                       isDraft=False, mergeCommit=None)
        self.enterContext(patch.object(q, "run", side_effect=lambda *a: json.dumps(self.pr)))
        self.enterContext(patch.object(q, "context", return_value=self.ctx))
        self.rev = self.enterContext(patch.object(q, "revision", return_value=dict(head=self.head, revision=self.base)))
        self.enter()
        self.change("pin")

    def validate(self, code=0):
        q.validate(self.ctx, Args(ticket=self.ticket, remote="origin",
                                  command=[sys.executable, "-I", "-c", f"raise SystemExit({code})"]))

    def test_validation_failure_and_stale_base_free_the_next_turn(self):
        for exit_code in (1, 0):
            self.fake_forge()
            self.rev.return_value = dict(head=self.head, revision="c"*40)
            with self.assertRaisesRegex(ValueError, "released"):
                self.validate(exit_code)
            self.assertFalse(self.current()["queue"])

    def test_changed_inputs_wrong_merge_and_repeat(self):
        self.fake_forge()
        with self.assertRaisesRegex(ValueError, "validation"):
            self.change("check", pr=12)
        self.validate()
        for changes in [dict(headRefOid="x"), dict(headRefName="other"), dict(baseRefOid="x"), dict(isDraft=True),
                        dict(isCrossRepository=True), dict(mergeable="UNKNOWN"), dict(baseRefName="beta")]:
            with patch.dict(self.pr, changes), self.assertRaises(ValueError):
                self.change("check", pr=12)
        self.change("check", pr=12)
        self.pr.update(state="MERGED", mergeCommit={"oid":"c"*40})
        with self.assertRaises(ValueError):
            self.change("merged", pr=12, sha=self.head)
        self.change("merged", pr=12, sha="c"*40)
        with self.assertRaises(ValueError):
            self.change("merged", pr=12, sha="c"*40)
        self.enter()
        self.assertEqual(self.current()["queue"][0]["advance"], 0)

    def test_fifo_cross_worktree_interruption_and_independent_targets(self):
        env = dict(os.environ, HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1")
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            env.pop(key, None)

        def launch(idx, *cmd):
            where = self.home / str(idx)
            if not where.exists():
                repo = "other" if idx == 5 else "example"
                for args in (["init", "-q", "-b", f"topic{idx}", str(where)],
                             ["-C", str(where), "remote", "add", "origin", f"git@github.com:Pickforge/{repo}.git"]):
                    subprocess.run(["git", *args], env=env, check=True)
            handle = subprocess.Popen([sys.executable, "-IB", q.__file__, *cmd], cwd=where, env=env,
                                      text=True, stdout=subprocess.PIPE)
            self.addCleanup(lambda: (handle.kill(), handle.communicate()) if handle.poll() is None else None)
            return handle

        def done(p, code=0):
            raw = p.communicate(timeout=25)[0]
            self.assertEqual(p.returncode, code, raw)
            return json.loads(raw)

        def queued(n):
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if len(self.current()["queue"]) == n:
                    return
                time.sleep(0.02)
            self.fail("wrong number of reservations")

        one = done(launch(1, "enter", "main", "--pr", "11"))
        done(launch(6, "enter", "main", "--pr", "11"), 1)
        tickets = [done(launch(i, "enter", "main"))["ticket"] for i in (2, 3, 4)]
        dead = launch(2, "wait", tickets[0])
        third = launch(3, "wait", tickets[1])
        fourth = launch(4, "wait", tickets[2])
        queued(4)
        for i, base in [(5, "main"), (6, "beta")]:
            other = done(launch(i, "enter", base))
            done(launch(i, "release", other["ticket"]))
        dead.kill()
        dead.communicate()
        queued(4)
        restarted = launch(2, "wait", tickets[0])
        self.assertIsNone(third.poll())
        self.assertIsNone(fourth.poll())
        done(launch(1, "release", one["ticket"]))
        self.assertEqual(done(restarted)["ticket"], tickets[0])
        done(launch(2, "release", tickets[0]))
        next_up = done(third)
        self.assertIsNone(fourth.poll())
        with q.transaction() as (state, now):
            q.close(state, state["queue"][0], now, "merged")
        last = done(fourth)
        self.assertGreater(self.current()["queue"][0]["advance"], 0)
        done(launch(3, "release", next_up["ticket"]), 1)
        done(launch(4, "release", last["ticket"]))
        self.assertFalse(self.current()["queue"])
        self.assertEqual(list(q.ROOT.glob("wait-*")), [])


if __name__ == "__main__":
    unittest.main()
