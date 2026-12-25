"""Exercise boat-render on stub boat, t3-workers and npx commands. No network, account or render."""
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "dot_local/bin/executable_boat-render"
TTL, CI_START = 3600, 7200
STOPS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
STUBS = {
    "boat": '''echo "$*" >>"$STUB/boat-calls"
case "$1" in
  status) if [ -e "$STUB/signed-out" ]; then echo "signed out"; else echo "signed in | plan |"; fi;;
  snapshots) echo '{"named": [{"name": "hf-render-base"}]}';;
  info) cat "$STUB/info.json";;
  new) if [ -e "$STUB/slow-new" ]; then touch "$STUB/creating"; sleep 1; fi
       [ ! -e "$STUB/fail-new" ] || exit 1
       echo "{\\"sandbox\\": {\\"id\\": \\"bx_$$\\"}}";;
  exec) if [[ "$*" == *" render "* ]]; then touch "$STUB/rendering"; [ ! -e "$STUB/hang" ] || exec sleep 60; fi;;
  delete) [ ! -e "$STUB/fail-delete" ];;
esac''',
    "t3-workers": 'echo "$*" >>"$STUB/t3-calls"; [ ! -e "$STUB/t3-fails" ] || exit 1; cat "$STUB/status.json"',
    "npx": 'if [[ "$*" == *--version* ]]; then echo 1.2.3; else echo "$*" >>"$STUB/local-renders"; fi',
    "boat-render": "exit 1",  # Another installed copy. Nothing here may call it.
    "pgrep": "exit 0",  # Resolve is running, so auto mode wants Boat.
    "sleep": 'case "$1" in 60|1) exec /usr/bin/sleep "$1";; esac',
}


class BoatRender(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="boat-render-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin, self.run_dir, self.project = self.tmp / "bin", self.tmp / "run", self.tmp / "project"
        for path in (self.bin, self.run_dir, self.project):
            path.mkdir()
        for name, body in STUBS.items():
            (self.bin / name).write_text(f"#!/usr/bin/env bash\n{body}\n")
            (self.bin / name).chmod(0o755)
        self.state = self.tmp / ".local/state/boat-render/sandboxes.json"
        self.budget(TTL + CI_START)

    def budget(self, headroom, **boat):
        row = dict(budget=dict(headroom=headroom, daysLeft=10), startCost=CI_START, nextStartDollars=0,
                   paidExtraStarts=False)
        row.update(boat)
        (self.tmp / "status.json").write_text(json.dumps({"workers": [{"name": "mini"}, {"name": "boat", "boat": row}]}))

    def flag(self, name):
        (self.tmp / name).touch()

    def popen(self, *args, ignore=(), before="", **env):
        """Start the script with default signals, whatever this process ignores, except those in ignore."""
        def signals():
            for sig in STOPS:
                signal.signal(sig, signal.SIG_IGN if sig in ignore else signal.SIG_DFL)

        clean = {k: v for k, v in os.environ.items() if not k.startswith(("BOAT_", "CANAIS_", "XDG_"))}
        proc = subprocess.Popen(
            ["bash", "-c", before + '\nexec bash "$@"', "bash", str(SCRIPT), *args], text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, preexec_fn=signals,
            env=dict(clean, HOME=str(self.tmp), STUB=str(self.tmp), XDG_RUNTIME_DIR=str(self.run_dir),
                     PATH=f"{self.bin}:{os.environ['PATH']}", **env))
        self.addCleanup(self.kill, proc)
        return proc

    @staticmethod
    def kill(proc):
        """End a process that a failed or timed out test left behind, with its children."""
        if proc.returncode is None:  # Not reaped yet, so the group id is still its own.
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate(timeout=30)

    def finish(self, proc):
        out, err = proc.communicate(timeout=30)
        return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)

    def render(self, *args, **env):
        return self.finish(self.popen("render", str(self.project), str(self.tmp / "out.mp4"), *args, **env))

    def calls(self, verb):
        path = self.tmp / "boat-calls"
        lines = path.read_text().splitlines() if path.exists() else []
        return [line for line in lines if line.split()[:1] == [verb]]

    def rows(self):
        return json.loads(self.state.read_text()) if self.state.exists() else []

    def seed(self, *rows):
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(json.dumps(rows))

    def wait_for(self, name):
        end = time.monotonic() + 20
        while not (self.tmp / name).exists():
            self.assertLess(time.monotonic(), end, f"{name} never appeared")
            time.sleep(0.02)

    def test_starts_a_default_machine_only_when_a_ci_start_still_fits(self):
        res = self.render("--mode", "boat")
        self.assertEqual(res.returncode, 0, res.stderr)
        new, = self.calls("new")
        self.assertIn("--type default ", new)
        self.assertIn(f"--ttl {TTL} ", new)
        self.assertEqual(len(self.calls("delete")), 1)
        self.assertEqual(self.rows(), [])
        self.budget(TTL + CI_START - 1)
        res = self.render("--mode", "boat")
        self.assertEqual(res.returncode, 75)
        self.assertIn("--mode local", res.stderr)
        self.assertEqual(len(self.calls("new")), 1)

    def test_large_and_ttl_are_explicit_and_priced(self):
        self.budget(2 * 1800 + CI_START)
        self.assertEqual(self.render("--mode", "boat", "--type", "large").returncode, 75)
        res = self.render("--mode", "boat", "--type", "large", "--ttl", "1800")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("--type large ", self.calls("new")[0])
        self.assertIn("--ttl 1800 ", self.calls("new")[0])
        self.assertEqual(self.render("--mode", "boat", BOAT_RENDER_TYPE="large", BOAT_RENDER_TTL="1800").returncode, 0)
        for bad in (["--type", "huge"], ["--ttl", "2h"]):
            self.assertNotEqual(self.render("--mode", "boat", *bad).returncode, 0)
        self.assertEqual(len(self.calls("new")), 2)

    def test_unreadable_or_paid_budget_starts_nothing(self):
        for boat in (dict(budget=None), dict(startCost=None), dict(nextStartDollars=1), dict(nextStartDollars=None),
                     dict(paidExtraStarts=True), dict(paidExtraStarts=None),
                     dict(budget=dict(headroom=10 ** 6, daysLeft=0.01))):
            with self.subTest(boat):
                self.budget(10 ** 6, **boat)
                self.assertEqual(self.render("--mode", "boat").returncode, 75)
        for text in ("not json", "{}", '{"workers": []}', '{"workers": [{"name": "mini"}]}'):
            with self.subTest(text):
                (self.tmp / "status.json").write_text(text)
                self.assertEqual(self.render("--mode", "boat").returncode, 75)
        self.budget(10 ** 6)
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text("{broken")
        self.assertEqual(self.render("--mode", "boat").returncode, 75)
        self.state.unlink()
        self.flag("t3-fails")
        self.assertEqual(self.render("--mode", "boat").returncode, 75)
        self.assertNotEqual(self.finish(self.popen("init-snapshot")).returncode, 0)
        self.assertEqual(self.calls("new"), [])

    def test_auto_falls_back_to_local_except_during_a_game(self):
        self.budget(0)
        res = self.render()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len((self.tmp / "local-renders").read_text().splitlines()), 1)
        (self.run_dir / "modo-jogo").touch()
        self.assertEqual(self.render().returncode, 75)
        self.assertEqual(len((self.tmp / "local-renders").read_text().splitlines()), 1)
        self.assertEqual(self.calls("new"), [])

    def test_auto_signed_out_renders_locally_except_during_a_game(self):
        self.flag("signed-out")
        self.assertEqual(self.render().returncode, 0)
        (self.run_dir / "modo-jogo").touch()
        res = self.render()
        self.assertEqual(res.returncode, 75)
        self.assertIn("--mode local", res.stderr)
        self.assertEqual(len((self.tmp / "local-renders").read_text().splitlines()), 1)
        self.assertEqual(self.render("--mode", "local").returncode, 0)

    def test_batch_counts_the_renders_already_running(self):
        self.budget(2 * TTL + CI_START)
        self.flag("hang")
        jobs = self.tmp / "jobs.tsv"
        jobs.write_text("".join(f"{self.project}\t{self.tmp}/{n}.mp4\n" for n in range(4)))
        proc = self.popen("batch", str(jobs))
        end = time.monotonic() + 20
        while len((self.tmp / "t3-calls").read_text().splitlines() if (self.tmp / "t3-calls").exists() else []) < 4 \
                or sum(" render " in c for c in self.calls("exec")) < 2:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)
        self.assertEqual(len(self.calls("new")), 2)
        proc.send_signal(signal.SIGTERM)  # Only the batch process gets it.
        self.assertEqual(self.finish(proc).returncode, 143)
        self.assertEqual(len(self.calls("delete")), 2)
        self.assertEqual(self.rows(), [])

    def test_every_signal_deletes_the_sandbox_at_once(self):
        self.flag("hang")
        for count, (sig, code) in enumerate(((signal.SIGINT, 130), (signal.SIGTERM, 143), (signal.SIGHUP, 129)), 1):
            with self.subTest(sig):
                (self.tmp / "rendering").unlink(missing_ok=True)
                proc = self.popen("render", str(self.project), str(self.tmp / "out.mp4"), "--mode", "boat")
                self.wait_for("rendering")
                began = time.monotonic()
                proc.send_signal(sig)
                self.assertEqual(self.finish(proc).returncode, code)
                self.assertLess(time.monotonic() - began, 15)  # The render itself hangs for 60 s.
                self.assertEqual(len(self.calls("delete")), count)
                self.assertEqual(self.rows(), [])
                self.assertEqual(list((self.tmp / ".cache/boat-render-tmp").iterdir()), [])

    def test_ignored_hangup_keeps_the_render_and_still_deletes(self):
        self.flag("slow-new")
        args = ("render", str(self.project), str(self.tmp / "out.mp4"), "--mode", "boat")
        proc = self.popen(*args, ignore=[signal.SIGHUP])  # As nohup does.
        self.wait_for("creating")
        os.killpg(proc.pid, signal.SIGHUP)
        res = self.finish(proc)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self.calls("delete")), 1)
        self.flag("hang")
        (self.tmp / "rendering").unlink()
        proc = self.popen(*args, ignore=[signal.SIGHUP])
        self.wait_for("rendering")
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(self.finish(proc).returncode, 143)
        self.assertEqual(len(self.calls("delete")), 2)
        self.assertEqual(self.rows(), [])

    def test_signal_while_creating_still_deletes_the_sandbox(self):
        self.flag("slow-new")
        for count, sig in enumerate((signal.SIGINT, signal.SIGTERM, signal.SIGHUP), 1):
            with self.subTest(sig):
                (self.tmp / "creating").unlink(missing_ok=True)
                proc = self.popen("render", str(self.project), str(self.tmp / "out.mp4"), "--mode", "boat")
                self.wait_for("creating")
                os.killpg(proc.pid, sig)  # As Ctrl-C or a closed terminal does.
                self.assertNotEqual(self.finish(proc).returncode, 0)
                self.assertEqual(len(self.calls("delete")), count)
                self.assertEqual(self.rows(), [])

    def test_failed_creation_gives_the_budget_back(self):
        self.flag("fail-new")
        self.assertNotEqual(self.render("--mode", "boat").returncode, 0)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.calls("delete"), [])

    def test_init_snapshot_leaves_the_record_of_an_earlier_run_alone(self):
        # An earlier run had the same PID, and its delete failed.
        stale = '''name=init-hf-render-base-$$; mkdir -p "$HOME"/.cache/boat-render-tmp "$HOME"/.local/state/boat-render
            echo '{"id": "bx_stale"}' >"$HOME/.cache/boat-render-tmp/$name.json"
            printf '[{"name": "%s", "id": "bx_stale", "rate": 1, "until": 9999999999}]' "$name" \\
              >"$HOME/.local/state/boat-render/sandboxes.json"'''
        for headroom, code in ((0, 75), (10 ** 12, 0)):
            with self.subTest(headroom):
                self.budget(headroom)
                res = self.finish(self.popen("init-snapshot", before=stale))
                self.assertEqual(res.returncode, code, res.stderr)
                self.assertFalse([c for c in self.calls("delete") if "bx_stale" in c])
                self.assertEqual([r["id"] for r in self.rows()], ["bx_stale"])

    def test_failed_delete_is_reported_held_and_retried(self):
        self.flag("fail-delete")
        res = self.render("--mode", "boat")
        row, = self.rows()
        self.assertIn(row["id"], res.stderr)
        self.assertEqual(self.render("--mode", "boat").returncode, 75)  # It may still run, so it still counts.
        (self.tmp / "fail-delete").unlink()
        self.assertEqual(self.render("--mode", "boat").returncode, 0)
        self.assertEqual(self.rows(), [])

    def test_sweep_deletes_only_recorded_ids_past_their_life(self):
        now = time.time()
        self.seed(dict(name="render-old", id="bx_old", rate=1, until=now - 5),
                  dict(name="render-live", id="bx_live", rate=1, until=now + 500),
                  dict(name="reused-bx_mine", id=None, rate=1, until=now - 5))
        self.assertEqual(self.render("--mode", "local").returncode, 0)
        self.assertEqual(self.calls("delete"), ["delete --no-update --yes bx_old"])
        self.assertEqual([r["name"] for r in self.rows()], ["render-live"])

    def test_reused_sandbox_is_budgeted_and_never_deleted(self):
        (self.tmp / "info.json").write_text(json.dumps({"sandbox": {"state": "stopped", "billingMultiplier": 2}}))
        args = ("--mode", "boat", "--snapshot", "", "--boat-id", "bx_mine")
        self.assertEqual(self.render(*args).returncode, 75)
        self.assertEqual(self.calls("resume"), [])
        self.budget(2 * TTL + CI_START)
        for _ in range(2):  # The second render extends the same sandbox, so it is not counted twice.
            res = self.render(*args)
            self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.calls("delete"), [])
        self.assertEqual([(r["name"], r["id"]) for r in self.rows()], [("reused-bx_mine", None)])

    def test_reused_sandbox_price_is_read_from_both_info_shapes(self):
        for wrap in (lambda box: {"sandbox": box}, lambda box: box):
            for price in (1, 4):
                with self.subTest(price=price, info=wrap({})):
                    (self.tmp / "info.json").write_text(
                        json.dumps(wrap({"state": "stopped", "billingMultiplier": price})))
                    for spare, code in ((-1, 75), (0, 0)):
                        self.state.unlink(missing_ok=True)
                        self.budget(price * TTL + CI_START + spare)
                        res = self.render("--mode", "boat", "--snapshot", "", "--boat-id", "bx_mine")
                        self.assertEqual(res.returncode, code, res.stderr)


if __name__ == "__main__":
    unittest.main()
