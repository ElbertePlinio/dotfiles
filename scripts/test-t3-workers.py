"""Exercise t3-workers on stub t3, boat, ssh, rsync and boat-dev commands. No network or account.

The ssh and rsync stubs run "remote" commands here, with HOME pointing at a fake worker home.
"""
import json
import os
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "dot_local/bin/executable_t3-workers"
BOAT_DEV_SCRIPT = Path(__file__).resolve().parents[1] / "dot_local/bin/executable_boat-dev"
BOAT_ID, MINI_ID = "env-boat", "env-mini"
PERIOD_END_TS = 1_800_000_000
PERIOD_END = "2027-01-15T08:00:00Z"  # Same instant as PERIOD_END_TS.
NOW = PERIOD_END_TS - 23 * 86400  # Fixed clock, 23 days before the plan ends.
DAILY = int(500 * 3600 * 0.9 / 23)  # The pace for 500 included hours over 23 days.

STUBS = {
    "t3": 'if [ -e "$STUB/t3-step-file" ]; then '
          'n=$(cat "$STUB/t3-step-file"); n=$((n+1)); echo "$n" >"$STUB/t3-step-file"; '
          'if [ -e "$STUB/links-step-$n.json" ]; then cat "$STUB/links-step-$n.json"; exit 0; fi; fi; '
          'cat "$STUB/links.json"',
    # With limits-late.json present, the third and later limits reads return it instead.
    "boat": 'case "$1" in info) cat "$STUB/boat-info.json";; limits) echo x >>"$STUB/limit-reads"; '
            'if [ -e "$STUB/limits-late.json" ] && [ "$(wc -l <"$STUB/limit-reads")" -ge 3 ]; '
            'then cat "$STUB/limits-late.json"; else cat "$STUB/boat-limits.json"; fi;; '
            'exec) cat "$STUB/boat-exec.json";; extend) echo "$*" >>"$STUB/extended"; '
            'if [ -e "$STUB/extend-fails" ]; then exit 1; fi;; '
            'stop) echo "$*" >>"$STUB/stopped"; '
            'if [ -e "$STUB/stop-stopping" ]; then sed -i s/running/stopping/ "$STUB/boat-info.json"; exit 1; fi; '
            'if [ -e "$STUB/stop-uncertain" ]; then printf "{}" >"$STUB/boat-info.json"; exit 1; fi; '
            'if [ -e "$STUB/stop-fails" ]; then exit 1; fi; '
            'sed -i s/running/stopped/ "$STUB/boat-info.json"; '
            'sed -i s/reachable/unreachable/ "$STUB/links.json";; '
            'resume) echo "$*" >>"$STUB/resume-calls"; touch "$STUB/resumed"; '
            'sed -i s/stopped/running/ "$STUB/boat-info.json"; '
            '[ -e "$STUB/resume-keeps-link-down" ] || sed -i s/unreachable/reachable/ "$STUB/links.json";; esac',
    "ssh": 'if [ "$1" = -G ]; then printf "hostname vm.example\\nport 22\\n"; exit; fi; '
           'while [ "$1" = -o ]; do echo "$2" >>"$STUB/ssh-opts"; shift 2; done; host=$1; shift; '
           '[ -e "$STUB/down" ] && { echo "ssh: connect to host $host: timed out" >&2; exit 255; }; '
           'case "$*" in nproc*) if [ -e "$STUB/probe.out" ]; then cat "$STUB/probe.out"; '
           'else printf "8\\n0.5\\n8000000\\n90000000\\n"; fi; exit;; esac; '
           'case "$*" in *"t3 thread list"*) cat "$STUB/threads.out"; exit;; esac; '
           'case "$*" in *T3W-*) [ -e "$STUB/down-run" ] && { echo "ssh: lost $host" >&2; exit 255; };; esac; '
           'case "$*" in *"tail -n +1"*) echo "$host" >>"$STUB/hosts"; '
           'if [ -e "$STUB/drop-run" ]; then rm "$STUB/drop-run"; '
           'HOME="$STUB/remote" setsid bash -c "$*" >/dev/null 2>&1 & sleep 0.3; exit 255; fi;; esac; '
           'PATH="$STUB/fakebin:$PATH" HOME="$STUB/remote" bash -c "$*"',
    "rsync": 'for a; do src=$dest; dest=$a; done; path=${dest#*:}; '
             'mkdir -p "$STUB/remote/$path" && cp -a "$src". "$STUB/remote/$path"',
    "ssh-keyscan": 'cat "$STUB/keyscan.out"',
    "boat-dev": 'echo "$*" >>"$STUB/boat-dev-calls"; while [ "$1" != -- ]; do '
                '[ "$1" = --dir ] && dir=$2; shift; done; shift; '
                'echo ephemeral >>"$STUB/hosts"; ls -A "$dir" >"$STUB/ephemeral-files"; cd "$dir" && bash -c "$1"',
}


class Workers(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.stub, self.run_dir = self.tmp / "stub", self.tmp / "run"
        for d in (self.stub / "bin", self.stub / "fakebin", self.stub / "remote", self.run_dir):
            d.mkdir(parents=True)
        for name, body in STUBS.items():
            path = self.stub / "bin" / name
            path.write_text("#!/usr/bin/env bash\n" + body + "\n")
            path.chmod(0o755)
        self.config = {
            "workers": [
                {"name": "minipc", "environmentId": MINI_ID, "sshHost": "minipc", "provider": {"kind": "always-on"}},
                {"name": "boat", "environmentId": BOAT_ID, "sshHost": "boat-worker",
                 "provider": {"kind": "boat", "sandbox": "bx_test", "minIncludedHours": 20}}],
            # The host running the test must never count as busy.
            "local": {"maxLoadPerCpu": 1000, "minMemGb": 0}}
        self.links(boat="unreachable", mini=None)
        self.boat(state="stopped")
        self.keys("KEY1", "KEY1")
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.git("init", "-q")
        (self.project / "a.txt").write_text("one\n")
        self.git("add", ".")
        self.git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.project), *args], check=True)

    def links(self, boat, mini, boat_urls=None):
        link = {"access": "full-access", "expiresAt": "2027-02-01T00:00:00Z"}
        boat_row = dict(link, environmentId=BOAT_ID, status=boat)
        if boat_urls is not None:
            boat_row["urls"] = boat_urls
        rows = [boat_row]
        if mini:
            rows.append(dict(link, environmentId=MINI_ID, status=mini))
        (self.stub / "links.json").write_text(json.dumps(rows))

    def boat(self, state, **plan):
        """Write Boat's info and limits. Plan keys: hours, next_start, extra, used, end, ttl, stops_in, hydrated_at."""
        now_ts = plan.get("now_ts", NOW)
        p = {**dict(hours=500, next_start=0, extra=False, used=36_000, end=PERIOD_END, ttl=3600, stops_in=3000,
                    hydrated_at="2026-12-23T08:00:00Z"), **plan}
        hours, next_start, extra, used, end, ttl = (p[k] for k in ("hours", "next_start", "extra", "used", "end", "ttl"))
        stops = datetime.fromtimestamp(now_ts + p["stops_in"], timezone.utc).isoformat()
        (self.stub / "boat-info.json").write_text(json.dumps(
            {"sandbox": {"state": state, "health": "ok", "vcpu": 8, "memoryGB": 16, "ttlSeconds": ttl,
                         "billingMultiplier": 2, "archiveAfter": stops, "hydratedAt": p["hydrated_at"]}}))
        (self.stub / "boat-limits.json").write_text(json.dumps(
            {"planIncluded": {"vmHoursRemaining": hours}, "wallet": {"balanceDollars": 0},
             "subscriptionRemainingSeconds": int(hours * 3600), "subscriptionCurrentPeriodEnd": end,
             "last24hUsageSeconds": used, "liveUsageSeconds": 0,
             "nextStartDollars": next_start, "keepGoing": {"enabled": extra}}))

    def keys(self, inside, served):
        (self.stub / "boat-exec.json").write_text(json.dumps({"stdout": f"ssh-ed25519 {inside} root@box\n"}))
        (self.stub / "keyscan.out").write_text(f"# vm.example:22 SSH-2.0-OpenSSH_9.6\nvm.example ssh-ed25519 {served}\n")

    def game(self, on=True):
        flag = self.run_dir / "modo-jogo"
        flag.write_text("test game\n") if on else flag.unlink(missing_ok=True)

    def cfg(self, auto=False, pin=False, **extra):
        cfg = json.loads(json.dumps(self.config))
        cfg["workers"][1]["provider"].update(autoStart=auto, pinHostKey=pin)
        cfg.update(extra)
        return cfg

    def cli(self, *args, config=None, now_ts=None, extra_env=None):
        (self.tmp / "config.json").write_text(json.dumps(config or self.config))
        env = self.env()
        if now_ts is not None:
            env["T3_WORKERS_NOW"] = str(now_ts)
        if extra_env:
            env.update(extra_env)
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              env=env, cwd=self.project)

    def env(self):
        bins = self.stub / "bin"
        return dict(os.environ, STUB=str(self.stub), XDG_RUNTIME_DIR=str(self.run_dir),
                   T3_WORKERS_CONFIG=str(self.tmp / "config.json"), T3_WORKERS_NOW=str(NOW),
                   T3_WORKERS_LINK_WAIT="1", T3_WORKERS_STATE=str(self.tmp / "state"), T3_WORKERS_NOTIFY="0",
                   T3_WORKERS_T3=str(bins / "t3"), T3_WORKERS_BOAT=str(bins / "boat"),
                   T3_WORKERS_SSH=str(bins / "ssh"), T3_WORKERS_RSYNC=str(bins / "rsync"),
                   T3_WORKERS_KEYSCAN=str(bins / "ssh-keyscan"), T3_WORKERS_BOAT_DEV=str(bins / "boat-dev"))

    def route(self, *extra, config=None):
        res = self.cli("route", *extra, config=config)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def add(self, command, key=None, ephemeral=False):
        args = ["queue", "add", "--dir", str(self.project)] + (["--key", key] if key else [])
        res = self.cli(*args, *(["--ephemeral"] if ephemeral else []), "--", command)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def snap(self, key):
        return Path(self.jobs()[key]["snapshot"])

    def jobs(self):
        return {j["key"]: j for j in json.loads(self.cli("queue", "list", "--json").stdout)}

    def read(self, name):
        path = self.stub / name if not str(name).startswith("/") else Path(name)
        return path.read_text() if path.exists() else ""

    def kill_runner(self, key):
        path = self.tmp / f"state/queue/{key}.json"
        job = json.loads(path.read_text())
        job.update(state="running", runner={"host": os.uname().nodename, "pid": 999_999_999})
        path.write_text(json.dumps(job))

    # State and routing

    def test_stopped_boat_is_visible_and_never_chosen(self):
        boat = json.loads(self.cli("status", "--json").stdout)["workers"][1]
        self.assertFalse(boat["eligible"])
        self.assertIn("T3 link is unreachable", boat["reasons"])
        self.assertTrue(any("stopped" in r for r in boat["reasons"]))
        self.assertIn("not ready", self.cli("status").stdout)

    def test_route_stays_local_until_busy(self):
        self.assertEqual(self.route()["decision"], "local")
        self.game()
        busy = self.route()
        self.assertEqual(busy["decision"], "queue")
        self.assertIn("game mode: test game", busy["local"]["reasons"])

    def test_prefer_remote_leaves_a_free_pc_and_falls_back_to_it(self):
        cfg = self.cfg(prefer="remote")
        self.assertEqual(self.route(config=cfg)["decision"], "local")  # Nothing else can run.
        self.links(boat="reachable", mini="reachable")
        self.boat(state="running")
        cfg["workers"][0]["slots"] = cfg["workers"][1]["slots"] = 2
        self.assertEqual(self.route(config=cfg)["worker"]["name"], "minipc")
        self.assertEqual(self.cli("acquire", "minipc", "--work-id", "w1", "--json", config=cfg).returncode, 0)
        self.assertEqual(self.route(config=cfg)["worker"]["name"], "boat")
        self.add("true", key="away-1")
        self.assertEqual(self.cli("queue", "run", config=cfg).returncode, 0)
        self.assertEqual(self.jobs()["away-1"]["worker"], "boat")  # The lease on minipc counts here too.

    def test_prefer_remote_queue_wakes_a_worker_when_the_running_one_is_full(self):
        cfg = self.cfg(prefer="remote")
        cfg["workers"][0]["slots"] = 1
        cfg["workers"][1]["provider"]["autoStart"] = True
        self.links(boat="unreachable", mini="reachable")
        self.assertEqual(self.cli("acquire", "minipc", "--work-id", "w1", "--json", config=cfg).returncode, 0)
        picked = self.route(config=cfg)
        self.assertEqual((picked["decision"], picked["worker"]["name"]), ("start", "boat"))
        self.add("true", key="full-1")
        res = self.cli("queue", "run", config=cfg)
        self.assertNotEqual(self.jobs()["full-1"].get("worker"), "minipc", res.stderr)
        self.assertIn("resume", self.read("resume-calls"))

    def test_prefer_remote_reports_a_stopped_worker_it_may_start(self):
        cfg = self.cfg(prefer="remote")
        cfg["workers"][1]["provider"]["autoStart"] = True
        picked = self.route(config=cfg)
        self.assertEqual((picked["decision"], picked["worker"]["name"]), ("start", "boat"))
        cfg["allowStarts"] = False
        self.assertEqual(self.route(config=cfg)["decision"], "local")

    def test_running_boat_needs_plan_checks_but_not_pace(self):
        self.game()
        self.links(boat="reachable", mini=None)
        self.boat(state="running", used=10_000_000)  # Pace spent: a running sandbox costs the same idle.
        self.assertEqual(self.route()["worker"]["name"], "boat")
        for kwargs in ({"next_start": 0.03}, {"extra": True}, {"hours": 5}):
            self.boat(state="running", **kwargs)
            self.assertEqual(self.route()["decision"], "queue", kwargs)

    def test_expired_or_partial_links_and_low_capacity_are_not_ready(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        links = json.loads(self.read("links.json"))
        for change in ({"expiresAt": "2026-01-01T00:00:00Z"}, {"access": "read-only"}, {"expiresAt": None}):
            (self.stub / "links.json").write_text(json.dumps([dict(r, **change) for r in links]))
            self.assertEqual(self.route()["decision"], "queue", change)
        self.links(boat="unreachable", mini="reachable")
        cfg = self.cfg()
        del cfg["workers"][0]["sshHost"]
        self.assertEqual(self.route(config=cfg)["decision"], "queue")
        (self.stub / "probe.out").write_text("8\n0.5\n8000000\n100\n")  # 100 kB of disk.
        self.assertEqual(self.route("--probe")["decision"], "queue")
        (self.stub / "probe.out").write_text("8\n0.5\n1006632\n2055208\n")  # 0.96 GiB RAM, 1.96 GiB disk.
        self.assertEqual(self.route("--probe")["decision"], "queue")

    def test_mini_pc_replaces_boat_by_config_only(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        picked = self.route("--probe")
        self.assertEqual((picked["decision"], picked["worker"]["name"]), ("remote", "minipc"))
        self.assertEqual(picked["worker"]["capacity"]["cpus"], 8)
        (self.stub / "down").touch()
        self.assertEqual(self.route("--probe")["decision"], "queue")

    # Queue, revision and once-only execution

    def test_queue_waits_then_runs_once(self):
        self.game()
        count = self.tmp / "count"
        first = self.add(f"echo ran >>{count}")
        self.assertTrue(self.add(f"echo ran >>{count}")["duplicate"])
        self.assertEqual(self.cli("queue", "run").returncode, 75)
        self.assertEqual(self.jobs()[first["key"]]["state"], "queued")
        self.links(boat="unreachable", mini="reachable")
        done = self.cli("queue", "run")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.jobs()[first["key"]]["state"], "done")
        self.assertEqual(self.cli("queue", "run").returncode, 0)
        self.assertEqual((self.read("hosts"), self.read(count)), ("minipc\n", "ran\n"))

    def test_queued_snapshot_runs_not_the_live_tree(self):
        (self.project / "new.txt").write_text("queued\n")
        out = self.tmp / "out"
        self.add(f"cat a.txt new.txt >{out}", key="snap-1")
        (self.project / "a.txt").write_text("edited later\n")
        (self.project / "new.txt").write_text("edited later\n")
        self.assertEqual(self.cli("queue", "run").returncode, 0)  # Local run, PC is free.
        self.assertEqual(self.read(out), "one\nqueued\n")
        self.assertEqual(self.jobs()["snap-1"]["state"], "done")

    def test_removed_key_reused_runs_the_new_command(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        self.add(f"echo first >>{self.tmp}/out", key="build")
        self.assertEqual(self.cli("queue", "run").returncode, 0)
        self.cli("queue", "remove", "build")
        (self.project / "a.txt").write_text("two\n")
        self.add(f"echo second >>{self.tmp}/out", key="build")
        self.assertEqual(self.cli("queue", "run").returncode, 0)
        self.assertEqual(self.read(self.tmp / "out"), "first\nsecond\n")

    def test_local_runs_one_job_at_a_time(self):
        for i in range(3):
            self.add("true", key=f"loc-{i}")
        self.assertEqual(self.cli("queue", "run", "--parallel", "4").returncode, 0)
        self.assertEqual({j["state"] for j in self.jobs().values()}, {"done"})
        self.assertFalse((self.tmp / "state/logs").exists())  # Only waves of two or more write logs.

    def test_tampered_snapshot_never_runs(self):
        self.add(f"touch {self.tmp}/ran", key="tamper-1")
        (self.snap("tamper-1") / "a.txt").write_text("changed\n")
        self.cli("queue", "run")
        self.assertEqual(self.jobs()["tamper-1"]["state"], "stale")
        self.assertFalse((self.tmp / "ran").exists())

    def test_ignored_and_secret_files_never_leave(self):
        (self.project / ".gitignore").write_text("private.txt\n")
        (self.project / "private.txt").write_text("ignored\n")
        (self.project / ".env").write_text("TOKEN=x\n")
        (self.project / "config").mkdir()
        (self.project / "config/credentials.json").write_text("{}\n")
        (self.project / "keep.txt").write_text("ok\n")
        self.git("add", ".gitignore", ".env", "config/credentials.json")
        self.game()
        self.add("true", key="eph-files", ephemeral=True)
        res = self.cli("queue", "run", config=self.cfg(ephemeral={"timeoutSeconds": 1800}))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(sorted(self.read("ephemeral-files").split()), [".gitignore", "a.txt", "keep.txt"])

    def test_common_credential_stores_never_leave(self):
        names = [".npmrc", ".netrc", "auth.json", "release.keystore", ".ENV", "deploy/Service-Account-1.json",
                 "android/key.properties", "infra/prod.tfstate", "API_TOKEN.txt", ".docker/config.json",
                 "ops/.kube/config", ".aws/credentials", "home/.ssh/known_hosts"]
        for name in names:
            (self.project / name).parent.mkdir(parents=True, exist_ok=True)
            (self.project / name).write_text("x\n")
        self.add("true", key="creds")
        src = self.snap("creds")
        kept = sorted(str(p.relative_to(src)) for p in src.rglob("*") if p.is_file())
        self.assertEqual(kept, ["a.txt"])

    def test_lost_runner_resumes_on_the_same_worker_without_rerunning(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        count = self.tmp / "count"
        key = self.add(f"echo ran >>{count}", key="lost-1")["key"]
        self.assertEqual(self.cli("queue", "run").returncode, 0)
        self.kill_runner(key)  # It died after the worker finished, before it saved the result.
        self.game(False)  # The PC is free now. The job must still settle on its worker.
        resumed = self.cli("queue", "run")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("already ran on this worker", resumed.stdout)
        self.assertEqual((self.read(count), self.read("hosts")), ("ran\n", "minipc\nminipc\n"))
        self.assertEqual(self.jobs()[key]["state"], "done")
        self.cli("queue", "retry", key)  # A retry runs it again on purpose.
        self.cli("queue", "run")
        self.assertEqual(self.read(count), "ran\nran\n")

    def test_dropped_link_mid_run_settles_without_a_second_run(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        count = self.tmp / "count"
        key = self.add(f"sleep 1; echo ran >>{count}", key="drop-1")["key"]
        (self.stub / "drop-run").touch()
        self.assertEqual(self.cli("queue", "run").returncode, 75)
        job = self.jobs()[key]
        self.assertEqual((job["state"], job["pin"]), ("queued", "minipc"))
        done = self.stub / f"remote/.t3-workers/jobs/{job['runId']}-0.done"
        lock = done.with_suffix(".lock")
        for _ in range(100):  # The worker keeps running after the link drops, then lets go of its lock.
            if done.exists() and subprocess.run(["flock", "-n", str(lock), "true"]).returncode == 0:
                break
            time.sleep(0.1)
        self.assertEqual(self.cli("queue", "run").returncode, 0)
        self.assertEqual((self.jobs()[key]["state"], self.read(count)), ("done", "ran\n"))
        self.assertEqual(list((self.stub / "remote/.t3-workers/work").iterdir()), [])

    def test_changed_worker_identity_stops_recovery(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        key = self.add(f"echo ran >>{self.tmp}/count", key="ident-1")["key"]
        (self.stub / "down-run").touch()
        self.cli("queue", "run")  # The link fails, so the job stays pinned to minipc.
        (self.stub / "down-run").unlink()
        cfg = self.cfg()
        cfg["workers"][0]["sshHost"] = "another-minipc"
        self.cli("queue", "run", config=cfg)
        job = self.jobs()[key]
        self.assertEqual(job["state"], "interrupted")
        self.assertIn("changed", job["note"])
        self.assertEqual(self.read(self.tmp / "count"), "")

    def test_worker_stopped_mid_run_is_never_rerun_blind(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        key = self.add(f"echo ran >>{self.tmp}/count", key="reboot-1")["key"]
        jobs = self.stub / "remote/.t3-workers/jobs"
        jobs.mkdir(parents=True)
        (jobs / f"{self.jobs()[key]['runId']}-0.started").touch()  # Started, then the worker rebooted.
        self.cli("queue", "run")
        job = self.jobs()[key]
        self.assertEqual(job["state"], "interrupted")
        self.assertIn("stopped mid-run", job["note"])
        self.assertEqual(self.read(self.tmp / "count"), "")

    def test_unsaved_start_marker_never_runs(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        failing = self.stub / "fakebin/sync"
        failing.write_text("#!/bin/sh\nexit 1\n")
        failing.chmod(0o755)
        key = self.add(f"echo ran >>{self.tmp}/count", key="nosync-1")["key"]
        self.cli("queue", "run")
        self.assertEqual(self.jobs()[key]["state"], "interrupted")
        self.assertEqual(self.read(self.tmp / "count"), "")

    def test_runner_never_overwrites_a_replaced_job(self):
        os.environ["T3_WORKERS_STATE"] = str(self.tmp / "state")
        try:
            tool = runpy.run_path(str(SCRIPT), run_name="t3_workers")
        finally:
            del os.environ["T3_WORKERS_STATE"]
        self.add("true", key="swap")
        mine = self.jobs()["swap"]
        self.cli("queue", "remove", "swap")
        self.add("echo other", key="swap")  # Same key, new run id.
        mine["state"] = "running"
        self.assertFalse(tool["save_if_current"](mine))
        self.assertEqual(self.jobs()["swap"]["state"], "queued")
        self.assertNotEqual(self.jobs()["swap"]["runId"], mine["runId"])

    def test_job_removed_during_a_run_never_stalls_the_queue(self):
        self.add("sleep 2", key="a-long")
        self.add(f"touch {self.tmp}/b-ran", key="b-gone")
        runner = subprocess.Popen([sys.executable, str(SCRIPT), "queue", "run", "--parallel", "1"],
                                  env=self.env(), cwd=self.project, stdout=subprocess.PIPE, text=True)
        time.sleep(1)
        self.assertEqual(self.cli("queue", "remove", "b-gone").returncode, 0)
        out, _ = runner.communicate(timeout=30)  # Finishes instead of spinning.
        self.assertEqual(json.loads(out)["ran"], 1)
        self.assertFalse((self.tmp / "b-ran").exists())

    def test_interrupted_pinned_job_starts_nothing(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        key = self.add("true", key="pin-only")["key"]
        (self.stub / "down-run").touch()
        self.cli("queue", "run")
        cfg = self.cfg(auto=True)
        cfg["workers"][0]["sshHost"] = "replaced"
        self.links(boat="unreachable", mini=None)
        self.cli("queue", "run", config=cfg)
        self.assertEqual(self.jobs()[key]["state"], "interrupted")
        self.assertFalse((self.stub / "resumed").exists())

    def test_job_still_running_on_the_worker_stays_queued(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        key = self.add("true", key="busy-1")["key"]
        jobs = self.stub / "remote/.t3-workers/jobs"
        jobs.mkdir(parents=True)
        run_id = self.jobs()[key]["runId"]
        holder = subprocess.Popen(["flock", str(jobs / f"{run_id}-0.lock"), "sleep", "5"])
        try:
            time.sleep(0.3)
            self.assertEqual(self.cli("queue", "run").returncode, 75)
            job = self.jobs()[key]
            self.assertEqual((job["state"], job["attempts"], job["pin"]), ("queued", 0, "minipc"))
        finally:
            holder.kill()
            holder.wait()

    def test_concurrent_attempts_run_one_generation_once(self):
        template = remote_template("REMOTE_RUN")
        count = self.tmp / "count"
        script = template.format(key="race-1-0", nonce="n", cmd=shlex.quote(f"echo ran >>{count}; sleep 0.5"))
        home = self.stub / "remote"
        (home / ".t3-workers/jobs").mkdir(parents=True)
        (home / ".t3-workers/work/race-1-0/src").mkdir(parents=True)
        env = dict(os.environ, HOME=str(home))
        runs = [subprocess.Popen(["bash", "-c", script], env=env, stdout=subprocess.PIPE, text=True) for _ in range(4)]
        outs = [r.communicate()[0] for r in runs]
        again = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True).stdout
        self.assertEqual(self.read(count), "ran\n")
        self.assertEqual(sum("T3W-n result 0" in o for o in outs), 1)
        self.assertIn("already ran on this worker", again)

    def test_link_failures_end_interrupted_not_failed(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        (self.stub / "down-run").touch()  # The probe passes, then every run loses its link.
        key = self.add("true", key="down-1")["key"]
        for _ in range(3):
            self.cli("queue", "run")
        job = self.jobs()[key]
        self.assertEqual((job["state"], job["generation"]), ("interrupted", 0))

    def test_command_exit_75_is_a_result(self):
        self.add("exit 75", key="code-75")
        self.assertEqual(self.cli("queue", "run").returncode, 0)
        self.assertEqual((self.jobs()["code-75"]["state"], self.jobs()["code-75"]["exitCode"]), ("failed", 75))

    def test_lost_local_or_ephemeral_run_waits_for_a_person(self):
        for key, target in (("loc-1", "local"), ("eph-1", "ephemeral")):
            self.add("true", key=key)
            path = self.tmp / f"state/queue/{key}.json"
            job = json.loads(path.read_text())
            job.update(target=target)
            path.write_text(json.dumps(job))
            self.kill_runner(key)
        self.cli("queue", "run", config=self.cfg(ephemeral={}))
        self.assertEqual({j["state"] for j in self.jobs().values()}, {"interrupted"})
        self.assertEqual(self.read("hosts"), "")

    def test_parallel_jobs_get_separate_work_dirs(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        cfg = self.cfg()
        cfg["workers"][0]["slots"] = 2
        for i in range(3):
            self.add(f"pwd >>{self.tmp}/dirs", key=f"par-{i}")
        res = self.cli("queue", "run", "--parallel", "3", config=cfg)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual({j["state"] for j in self.jobs().values()}, {"done"})
        self.assertEqual(len(set(self.read(self.tmp / "dirs").split())), 3)
        self.assertEqual(self.read("hosts"), "minipc\n" * 3)

    def test_one_runner_at_a_time(self):
        state = self.tmp / "state/queue"
        state.mkdir(parents=True)
        holder = subprocess.Popen(["flock", str(state / ".lock"), "sleep", "5"])
        try:
            time.sleep(0.3)
            res = self.cli("queue", "run")
            self.assertEqual(res.returncode, 75)
            self.assertIn("another queue runner", res.stderr)
        finally:
            holder.kill()
            holder.wait()

    # Plan pace and starts

    def test_pace_spreads_the_plan_until_it_ends(self):
        pace = json.loads(self.cli("status", "--json", config=self.cfg(auto=True)).stdout)["workers"][1]["boat"]
        self.assertEqual(pace["budget"]["daysLeft"], 23)
        self.assertAlmostEqual(pace["budget"]["dailyCreditSeconds"], DAILY, delta=2)
        self.assertTrue(pace["startable"])
        self.boat(state="stopped", end="2026-01-01T00:00:00Z")  # The period already ended.
        ended = json.loads(self.cli("status", "--json", config=self.cfg(auto=True)).stdout)["workers"][1]["boat"]
        self.assertFalse(ended["startable"])
        self.boat(state="stopped")
        limits = json.loads(self.read("boat-limits.json"))
        for field in ("last24hUsageSeconds", "liveUsageSeconds"):  # Unknown usage is not zero usage.
            (self.stub / "boat-limits.json").write_text(json.dumps({k: v for k, v in limits.items() if k != field}))
            row = json.loads(self.cli("status", "--json", config=self.cfg(auto=True)).stdout)["workers"][1]["boat"]
            self.assertFalse(row["startable"], field)
        self.boat(state="stopped", ttl=None)
        row = json.loads(self.cli("status", "--json", config=self.cfg(auto=True)).stdout)["workers"][1]["boat"]
        self.assertFalse(row["startable"])

    def test_queue_starts_boat_inside_the_pace(self):
        self.game()
        key = self.add("echo built", key="auto-1")["key"]
        res = self.cli("queue", "run", config=self.cfg(auto=True))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.stub / "resumed").exists())
        self.assertEqual((self.jobs()[key]["state"], self.read("hosts")), ("done", "boat-worker\n"))

    def test_no_start_when_pace_is_spent_could_bill_or_is_off(self):
        self.game()
        self.add("true", key="wait-1")
        cases = [({"used": DAILY - 7000}, {}), ({"next_start": 0.03}, {}), ({"extra": True}, {}),
                 ({"hours": 5}, {}), ({"end": "2026-01-01T00:00:00Z"}, {}), ({}, {"allowStarts": False})]
        for boat_kwargs, cfg_extra in cases:
            self.boat(state="stopped", **boat_kwargs)
            self.assertEqual(self.cli("queue", "run", config=self.cfg(auto=True, **cfg_extra)).returncode, 75)
            self.assertFalse((self.stub / "resumed").exists(), (boat_kwargs, cfg_extra))
        self.boat(state="stopped")
        self.assertEqual(self.cli("queue", "run", config=self.cfg(auto=False)).returncode, 75)
        self.assertFalse((self.stub / "resumed").exists())

    def test_starts_share_one_reservation(self):
        self.game()
        (self.stub / "resume-keeps-link-down").touch()
        self.boat(state="stopped", used=DAILY - 10_000)  # Room for 10,000 credit seconds today.
        for i in range(2):
            self.add("true", key=f"share-{i}", ephemeral=True)
        eph = {"maxSandboxes": 4, "multiplier": 2, "timeoutSeconds": 1800}  # 3,600 each.
        self.cli("queue", "run", "--parallel", "2", config=self.cfg(auto=True, ephemeral=eph))
        self.assertTrue((self.stub / "resumed").exists())  # The resume took 7,200.
        self.assertEqual(self.read("boat-dev-calls"), "")  # 2,800 left pays for no sandbox.
        (self.stub / "resumed").unlink()
        self.boat(state="stopped", used=DAILY - 10_000)
        # The next run still sees the resumed sandbox's remaining lifetime as held.
        self.cli("queue", "run", "--parallel", "4", config=self.cfg(auto=False, ephemeral=eph))
        self.assertEqual(self.read("boat-dev-calls"), "")
        (self.tmp / "state/reservations.json").unlink()  # Once that lifetime is over, two fit.
        self.cli("queue", "run", "--parallel", "4", config=self.cfg(auto=False, ephemeral=eph))
        self.assertEqual(len(self.read("boat-dev-calls").splitlines()), 2)  # 7,200 of 10,000.
        # Both stay reserved for their whole lifetime, in case boat-dev failed to delete them.
        self.assertEqual(len(json.loads(self.read(self.tmp / "state/reservations.json"))), 2)

    def test_zero_rate_or_late_lifetime_never_starts(self):
        self.game()
        self.add("true", key="z-1", ephemeral=True)
        # A large sandbox priced at zero still costs its type's rate: 7,200 does not fit in 4,000.
        self.boat(state="stopped", used=DAILY - 4000)
        self.cli("queue", "run", config=self.cfg(ephemeral={"multiplier": 0, "timeoutSeconds": 3600}))
        self.assertEqual(self.read("boat-dev-calls"), "")
        self.cli("queue", "run", config=self.cfg(ephemeral={"type": "huge", "timeoutSeconds": 60}))
        self.assertEqual(self.read("boat-dev-calls"), "")  # Unknown machine type.
        for eph, kwargs in (({"multiplier": 0, "timeoutSeconds": 1800}, {"next_start": 0.05}),
                            ({"multiplier": 0, "timeoutSeconds": 1800}, {"end": "2026-01-01T00:00:00Z"}),
                            ({"timeoutSeconds": 0}, {})):
            self.boat(state="stopped", **kwargs)
            self.cli("queue", "run", config=self.cfg(ephemeral=eph))
            self.assertEqual(self.read("boat-dev-calls"), "", (eph, kwargs))
        # One minute of plan left cannot hold a one-hour sandbox or a one-hour resume.
        self.boat(state="stopped", end="2026-12-23T08:01:00Z")
        self.cli("queue", "run", config=self.cfg(auto=True, ephemeral={"timeoutSeconds": 3600}))
        self.assertEqual(self.read("boat-dev-calls"), "")
        self.assertFalse((self.stub / "resumed").exists())

    def test_resume_needs_a_valid_link_even_while_down(self):
        self.game()
        self.add("true", key="r-1")
        links = json.loads(self.read("links.json"))
        for change in ({"expiresAt": "2026-01-01T00:00:00Z"}, {"access": "read-only"}):
            (self.stub / "links.json").write_text(json.dumps([dict(r, **change) for r in links]))
            self.assertEqual(self.cli("queue", "run", config=self.cfg(auto=True)).returncode, 75)
            self.assertFalse((self.stub / "resumed").exists(), change)

    def test_start_rechecks_the_balance_right_before_it_runs(self):
        self.game()
        self.add("true", key="late-1", ephemeral=True)
        late = json.loads(self.read("boat-limits.json"))
        late.update(subscriptionRemainingSeconds=0)  # Spent elsewhere after the plan was made.
        (self.stub / "limits-late.json").write_text(json.dumps(late))
        res = self.cli("queue", "run", config=self.cfg(ephemeral={"timeoutSeconds": 1800}))
        self.assertEqual(res.returncode, 75, res.stderr)
        self.assertEqual(self.read("boat-dev-calls"), "")
        self.assertEqual(self.jobs()["late-1"]["state"], "queued")
        self.assertEqual(json.loads(self.read(self.tmp / "state/reservations.json")), [])

    def test_pinned_job_alone_never_brings_back_another_worker(self):
        self.game()
        self.links(boat="unreachable", mini="reachable")
        (self.stub / "down-run").touch()
        self.add("true", key="pinned-1")
        self.cli("queue", "run")  # Lost link: pinned to minipc.
        (self.stub / "down-run").unlink()
        self.links(boat="unreachable", mini=None)  # minipc gone for now.
        self.game(False)  # The PC is free, so new work runs here.
        self.add(f"echo here >>{self.tmp}/out", key="free-1")
        self.cli("queue", "run", config=self.cfg(auto=True))
        self.assertEqual(self.jobs()["free-1"]["state"], "done")
        self.assertEqual(self.jobs()["pinned-1"]["state"], "queued")
        self.assertFalse((self.stub / "resumed").exists())

    def test_ephemeral_sandboxes_only_for_marked_jobs(self):
        self.game()
        self.add("echo e", key="eph-1", ephemeral=True)
        self.add("echo private", key="tail-1")
        cfg = self.cfg(ephemeral={"timeoutSeconds": 1800})
        self.assertEqual(self.cli("queue", "run", "--parallel", "2", config=cfg).returncode, 75)
        self.assertEqual((self.jobs()["eph-1"]["state"], self.jobs()["tail-1"]["state"]), ("done", "queued"))
        self.assertIn("--allow-direct-egress", self.read("boat-dev-calls"))
        self.boat(state="stopped", next_start=0.05)
        self.cli("queue", "retry", "eph-1")
        self.cli("queue", "run", config=cfg)
        self.assertEqual(self.read("hosts"), "ephemeral\n")

    # Autonomy: start on demand, stay on while busy

    def guard_cfg(self, **extra):
        cfg = self.cfg(auto=True, **extra)
        cfg["workers"][1]["projects"] = ["/p/one", "/p/two"]
        return cfg

    def threads(self, *statuses):
        rows = [{"status": st, "title": f"t{i}"} for i, st in enumerate(statuses)]
        (self.stub / "threads.out").write_text(json.dumps(rows) + "\n" + json.dumps([]) + "\n")

    def test_guard_keeps_a_busy_boat_on_inside_the_pace(self):
        self.links(boat="reachable", mini=None)
        self.boat(state="running", stops_in=600)
        self.threads("running", "completed")
        res = self.cli("guard", config=self.guard_cfg())
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("--ttl 3600", self.read("extended"))
        self.assertIn("kept boat on", res.stdout)

    def test_guard_lets_an_idle_or_far_boat_stop(self):
        self.links(boat="reachable", mini=None)
        self.threads("completed", "failed")
        self.boat(state="running", stops_in=600)
        self.cli("guard", config=self.guard_cfg())
        self.threads("running")
        self.boat(state="running", stops_in=3000)  # Not close to its stop yet.
        self.cli("guard", config=self.guard_cfg())
        self.assertEqual(self.read("extended"), "")

    def test_guard_warns_when_the_pace_cannot_keep_work_alive(self):
        self.links(boat="reachable", mini=None)
        self.threads("running")
        for kwargs, extra in (({"used": DAILY}, {}), ({"next_start": 0.03}, {}), ({}, {"allowStarts": False})):
            self.boat(state="running", stops_in=600, **kwargs)
            res = self.cli("guard", config=self.guard_cfg(**extra))
            self.assertIn("bring its work back", res.stderr, (kwargs, extra))
        self.assertEqual(self.read("extended"), "")
        self.assertIn("bring its work back", self.read(self.tmp / "state/guard.log"))

    def test_guard_keeps_the_reservation_when_extend_is_unclear(self):
        self.links(boat="reachable", mini=None)
        self.boat(state="running", stops_in=600)
        self.threads("running")
        (self.stub / "extend-fails").touch()  # Boat may have extended it anyway.
        self.cli("guard", config=self.guard_cfg())
        held = json.loads(self.read(self.tmp / "state/reservations.json"))
        self.assertEqual(len(held), 1)
        # A later tick that is refused at the final check keeps the first unclear hold.
        late = json.loads(self.read("boat-limits.json"))
        late.update(nextStartDollars=0.03)
        (self.stub / "limits-late.json").write_text(json.dumps(late))
        (self.stub / "limit-reads").write_text("x\n")  # Guard plans on read two, checks on read three.
        self.cli("guard", config=self.guard_cfg())
        self.assertEqual(json.loads(self.read(self.tmp / "state/reservations.json")), held)

    def test_guard_counts_jobs_pinned_after_a_lost_link(self):
        self.links(boat="reachable", mini=None)
        self.boat(state="running", stops_in=600)
        self.threads("completed")
        self.add("true", key="pinned-boat")
        path = self.tmp / "state/queue/pinned-boat.json"
        job = json.loads(path.read_text())
        job.update(pin="boat", worker="boat")
        path.write_text(json.dumps(job))
        self.cli("guard", config=self.guard_cfg())
        self.assertIn("--ttl 3600", self.read("extended"))
        (self.stub / "extended").unlink()
        job.update(state="interrupted")  # Given up: it no longer keeps the worker on.
        path.write_text(json.dumps(job))
        self.cli("guard", config=self.guard_cfg())
        self.assertEqual(self.read("extended"), "")

    def test_guard_warns_on_unreadable_state(self):
        self.links(boat="reachable", mini=None)
        self.boat(state="running", stops_in=600)
        (self.stub / "threads.out").write_text(json.dumps([{"status": "completed"}]) + "\n")  # One of two projects.
        res = self.cli("guard", config=self.guard_cfg())
        self.assertIn("could not be read", res.stderr)
        self.assertEqual(self.read("extended"), "")
        (self.stub / "boat-info.json").write_text("{}")
        self.assertIn("cannot read the state", self.cli("guard", config=self.guard_cfg()).stderr)
        info = {"sandbox": {"state": "running", "ttlSeconds": 3600, "billingMultiplier": 2}}
        (self.stub / "boat-info.json").write_text(json.dumps(info))
        self.assertIn("no stop time", self.cli("guard", config=self.guard_cfg()).stderr)

    def test_guard_respects_the_included_hours_floor(self):
        self.links(boat="reachable", mini=None)
        self.threads("running")
        self.boat(state="running", stops_in=600, hours=10, used=0)
        res = self.cli("guard", config=self.guard_cfg())
        self.assertEqual(self.read("extended"), "")
        self.assertIn("bring its work back", res.stderr)

    def test_start_reports_ready_only_with_a_matching_host_key(self):
        self.links(boat="reachable", mini=None)
        self.boat(state="running")
        self.keys("NEWKEY", "EVILKEY")
        res = self.cli("start", "boat", config=self.cfg(auto=True, pin=True))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("does not match", res.stderr)

    def test_fetch_brings_uncommitted_work_back_without_touching_the_worker(self):
        remote = self.tmp / "remote-repo"
        subprocess.run(["git", "init", "-q", str(remote)], check=True)
        (remote / "base.txt").write_text("base\n")
        subprocess.run(["git", "-C", str(remote), "add", "."], check=True)
        subprocess.run(["git", "-C", str(remote), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "b"],
                       check=True)
        (remote / "base.txt").write_text("base\nedit-on-boat\n")
        (remote / "new.txt").write_text("untracked\n")
        before = subprocess.run(["git", "-C", str(remote), "status", "--porcelain"], capture_output=True, text=True).stdout
        res = self.cli("fetch", "minipc", str(remote), "--into", str(self.project))
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        show = lambda f: subprocess.run(["git", "-C", str(self.project), "show", f"{out['branch']}:{f}"],
                                        capture_output=True, text=True).stdout
        self.assertEqual((show("base.txt"), show("new.txt")), ("base\nedit-on-boat\n", "untracked\n"))
        after = subprocess.run(["git", "-C", str(remote), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(after, before)  # The worker's own index and files are untouched.
        refs = subprocess.run(["git", "-C", str(remote), "for-each-ref", "refs/t3-workers"], capture_output=True, text=True)
        self.assertEqual(refs.stdout, "")  # The per-attempt ref is gone after the fetch.
        spaced = self.tmp / "my app"
        remote.rename(spaced)
        res = self.cli("fetch", "minipc", str(spaced), "--into", str(self.project))
        self.assertEqual(res.returncode, 0, res.stderr)
        branch = json.loads(res.stdout)["branch"]
        self.assertRegex(branch, r"^boat/minipc/my-app-[0-9a-f]{6}$")  # Never the plain my-app branch.

    def test_agents_start_boat_on_demand(self):
        res = self.cli("start", "boat", config=self.cfg(auto=True, pin=True))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["state"], "started")
        self.assertTrue((self.stub / "resumed").exists())
        self.assertEqual(json.loads(self.cli("start", "boat", config=self.cfg(auto=True)).stdout)["state"], "ready")
        self.boat(state="stopped")
        (self.stub / "resumed").unlink()
        res = self.cli("start", "boat", config=self.cfg(auto=True, allowStarts=False))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("automatic starts are off", res.stderr)
        self.assertFalse((self.stub / "resumed").exists())

    # Host keys

    def test_new_host_key_pinned_only_when_boat_agrees(self):
        user_known = Path.home() / ".ssh/known_hosts"
        before = user_known.read_bytes() if user_known.exists() else None
        self.links(boat="reachable", mini=None)
        self.boat(state="running")
        self.keys("NEWKEY", "NEWKEY")
        res = self.cli("pin-host-key", "boat", config=self.cfg(pin=True))
        self.assertEqual(res.returncode, 0, res.stderr)
        known = (self.tmp / "state/known_hosts").read_text()
        self.assertEqual(known, "t3w-boat ssh-ed25519 NEWKEY\n")
        self.keys("NEWKEY", "EVILKEY")
        res = self.cli("pin-host-key", "boat", config=self.cfg(pin=True))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("does not match", res.stderr)
        self.assertEqual((self.tmp / "state/known_hosts").read_text(), known)
        self.assertNotEqual(self.cli("pin-host-key", "boat").returncode, 0)  # pinHostKey off
        self.assertEqual(user_known.read_bytes() if user_known.exists() else None, before)

    def test_queue_pins_before_probing_and_stops_on_mismatch(self):
        self.game()
        self.keys("NEWKEY", "EVILKEY")
        self.add("echo x", key="key-1")
        res = self.cli("queue", "run", config=self.cfg(auto=True, pin=True))
        self.assertEqual(res.returncode, 75)
        self.assertIn("does not match", res.stderr)
        self.assertEqual(self.read("hosts"), "")
        self.keys("NEWKEY", "NEWKEY")
        res = self.cli("queue", "run", config=self.cfg(auto=True, pin=True))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.jobs()["key-1"]["state"], "done")
        self.assertIn("HostKeyAlias=t3w-boat", self.read("ssh-opts"))
        self.assertIn("StrictHostKeyChecking=yes", self.read("ssh-opts"))

    # On-demand lifecycle, concurrency, identity backoff, ceiling and safe auto-pause

    def ondemand_cfg(self, **guard_extra):
        cfg = self.cfg(auto=True, pin=True)
        cfg["workers"][1]["projects"] = ["/p/one", "/p/two"]
        cfg["workers"][1]["expectedUrl"] = "https://t3-boat-vm.example"
        cfg["guard"] = {
            "extendBelowSeconds": 900,
            "maxSessionSeconds": 7200,
            "warnBeforeCeilingSeconds": 1800,
            "graceSeconds": 600,
            "autoStop": True,
            "leaseTtlSeconds": 900,
            "readyBackoffInitialSeconds": 2,
            "readyBackoffMaxSeconds": 15,
            "readyMaxWaitSeconds": 60,
            **guard_extra,
        }
        return cfg

    def test_running_before_t3_ready_uses_bounded_backoff_and_verifies_identity(self):
        cfg = self.ondemand_cfg(readyBackoffInitialSeconds=2, readyBackoffMaxSeconds=8, readyMaxWaitSeconds=30)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        (self.stub / "resume-keeps-link-down").touch()
        # Step 1 & 2 (pre-check & first poll): unreachable; step 3 & 4: still unreachable; step 5: reachable!
        (self.stub / "t3-step-file").write_text("0")
        unreach = [{"environmentId": BOAT_ID, "status": "unreachable", "access": "full-access",
                    "expiresAt": "2027-02-01T00:00:00Z", "urls": ["https://t3-boat-vm.example"]}]
        reach = [{"environmentId": BOAT_ID, "status": "reachable", "access": "full-access",
                  "expiresAt": "2027-02-01T00:00:00Z", "urls": ["https://t3-boat-vm.example"]}]
        for step in (1, 2, 3, 4):
            (self.stub / f"links-step-{step}.json").write_text(json.dumps(unreach))
        (self.stub / "links-step-5.json").write_text(json.dumps(reach))
        sleep_log = self.tmp / "sleeps.txt"
        res = self.cli("acquire", "boat", "--purpose", "build", "--work-id", "w-backoff", "--json",
                       config=cfg, extra_env={"T3_WORKERS_FAST_CLOCK": "1", "T3_WORKERS_LINK_WAIT": "30",
                                              "T3_WORKERS_SLEEP_LOG": str(sleep_log)})
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["outcome"], "ready")
        self.assertEqual(data["ownership"], "controller")
        self.assertEqual(data["environmentId"], BOAT_ID)
        sleeps = [float(x) for x in sleep_log.read_text().splitlines() if x.strip()]
        self.assertEqual(sleeps, [2.0, 4.0, 8.0])

    def test_running_without_t3_or_identity_mismatch_returns_blocked_not_success(self):
        cfg = self.ondemand_cfg(readyBackoffInitialSeconds=2, readyBackoffMaxSeconds=8, readyMaxWaitSeconds=10)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        (self.stub / "resume-keeps-link-down").touch()
        res = self.cli("acquire", "boat", "--purpose", "build", "--work-id", "w-timeout", "--json",
                       config=cfg, extra_env={"T3_WORKERS_FAST_CLOCK": "1", "T3_WORKERS_LINK_WAIT": "10"})
        self.assertNotEqual(res.returncode, 0)
        data = json.loads(res.stdout)
        self.assertEqual(data["outcome"], "blocked")
        self.assertIn("T3", data["reason"])
        # Identity mismatch (wrong URL even when reachable) must also return blocked!
        self.boat(state="running")
        self.links(boat="reachable", mini=None, boat_urls=["https://wrong-host.example"])
        res2 = self.cli("acquire", "boat", "--purpose", "build", "--work-id", "w-wrong-url", "--json",
                        config=cfg, extra_env={"T3_WORKERS_FAST_CLOCK": "1", "T3_WORKERS_LINK_WAIT": "10"})
        self.assertNotEqual(res2.returncode, 0)
        data2 = json.loads(res2.stdout)
        self.assertEqual(data2["outcome"], "blocked")
        self.assertIn("identity", data2["reason"].lower())
        # Configured expectedUrl must also fail closed when urls is absent or empty.
        for missing_urls, wid in ((None, "w-no-urls"), ([], "w-empty-urls")):
            self.links(boat="reachable", mini=None, boat_urls=missing_urls)
            res_m = self.cli("acquire", "boat", "--purpose", "build", "--work-id", wid, "--json",
                             config=cfg, extra_env={"T3_WORKERS_FAST_CLOCK": "1", "T3_WORKERS_LINK_WAIT": "10"})
            self.assertNotEqual(res_m.returncode, 0)
            self.assertEqual(json.loads(res_m.stdout)["outcome"], "blocked")
            self.assertIn("identity", json.loads(res_m.stdout)["reason"].lower())
        # Verify blocked results are persisted locally and never labeled success.
        results = json.loads(self.cli("results", "--worker", "boat", "--json", config=cfg).stdout)
        self.assertTrue(any(r["workId"] == "w-timeout" and r["outcome"] == "blocked" for r in results))
        self.assertTrue(any(r["workId"] == "w-wrong-url" and r["outcome"] == "blocked" for r in results))
        self.assertTrue(any(r["workId"] == "w-no-urls" and r["outcome"] == "blocked" for r in results))

    def test_concurrent_consumers_share_single_resume_and_deduplicate_work_id(self):
        cfg = self.ondemand_cfg()
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        env = self.env()
        env["T3_WORKERS_FAST_CLOCK"] = "1"
        (self.tmp / "config.json").write_text(json.dumps(cfg))
        p1 = subprocess.Popen([sys.executable, str(SCRIPT), "acquire", "boat", "--purpose", "job1",
                               "--work-id", "w-c1", "--pid", str(os.getpid()), "--json"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.project)
        p2 = subprocess.Popen([sys.executable, str(SCRIPT), "acquire", "boat", "--purpose", "job2",
                               "--work-id", "w-c2", "--pid", str(os.getpid()), "--json"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.project)
        out1, err1 = p1.communicate(timeout=20)
        out2, err2 = p2.communicate(timeout=20)
        self.assertEqual(p1.returncode, 0, err1)
        self.assertEqual(p2.returncode, 0, err2)
        d1, d2 = json.loads(out1), json.loads(out2)
        self.assertEqual((d1["outcome"], d2["outcome"]), ("ready", "ready"))
        self.assertEqual(len(self.read("resume-calls").splitlines()), 1)
        # Duplicate active work-id must be blocked without starting duplicate work.
        dup = self.cli("acquire", "boat", "--purpose", "dup", "--work-id", "w-c1", "--pid", str(os.getpid()),
                       "--json", config=cfg)
        self.assertNotEqual(dup.returncode, 0)
        self.assertEqual(json.loads(dup.stdout)["outcome"], "blocked")
        # Release consumer 1 -> consumer 2 still holds a lease, so guard MUST NOT stop the VM.
        ev1 = self.tmp / "ev1.log"
        ev1.write_text("job1 ok\n")
        rel1 = self.cli("release", "boat", "--lease", d1["leaseId"], "--status", "success",
                        "--evidence", str(ev1), "--collected", "--json", config=cfg, now_ts=NOW + 10)
        self.assertEqual(rel1.returncode, 0, rel1.stderr)
        self.threads("completed")
        self.cli("guard", config=cfg, now_ts=NOW + 1000)
        self.assertEqual(self.read("stopped"), "")
        # Concurrent `t3-workers start` calls must also share one resume (no duplicate resume).
        self.boat(state="stopped", now_ts=NOW + 2000)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        (self.stub / "resume-calls").unlink()
        s1 = subprocess.Popen([sys.executable, str(SCRIPT), "start", "boat", "--clear-manual-stop"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.project)
        s2 = subprocess.Popen([sys.executable, str(SCRIPT), "start", "boat", "--clear-manual-stop"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.project)
        so1, se1 = s1.communicate(timeout=20)
        so2, se2 = s2.communicate(timeout=20)
        self.assertEqual(s1.returncode, 0, se1)
        self.assertEqual(s2.returncode, 0, se2)
        self.assertEqual(len(self.read("resume-calls").splitlines()), 1)
        self.assertEqual({json.loads(so1)["state"], json.loads(so2)["state"]}, {"started", "ready"})

    def test_crashed_lease_reaped_blocks_premature_pause_and_prevents_duplication(self):
        cfg = self.ondemand_cfg()
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq = self.cli("acquire", "boat", "--purpose", "crash-job", "--work-id", "w-crash",
                       "--pid", "999999999", "--json", config=cfg, now_ts=NOW)
        self.assertEqual(acq.returncode, 0, acq.stderr)
        self.threads("completed")
        # Guard detects dead PID lease -> reaps it as interrupted/uncollected -> blocks auto-pause!
        g1 = self.cli("guard", config=cfg, now_ts=NOW + 100)
        self.assertIn("collection", g1.stderr.lower())
        g2 = self.cli("guard", config=cfg, now_ts=NOW + 1000)
        self.assertEqual(self.read("stopped"), "")
        # Retrying same work-id without explicit override is blocked to prevent duplicate execution.
        dup = self.cli("acquire", "boat", "--purpose", "crash-job", "--work-id", "w-crash",
                       "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW + 1010)
        self.assertNotEqual(dup.returncode, 0)
        self.assertEqual(json.loads(dup.stdout)["outcome"], "blocked")
        results = json.loads(self.cli("results", "--worker", "boat", "--json", config=cfg).stdout)
        self.assertTrue(any(r["workId"] == "w-crash" and r["outcome"] == "interrupted" and not r["collected"]
                            for r in results))

    def test_finite_ceiling_warns_early_and_refuses_extension_at_limit(self):
        cfg = self.ondemand_cfg(maxSessionSeconds=7200, warnBeforeCeilingSeconds=1800,
                                extendBelowSeconds=900, leaseTtlSeconds=3600)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq = self.cli("acquire", "boat", "--purpose", "long-job", "--pid", str(os.getpid()), "--json",
                       config=cfg, now_ts=NOW)
        self.assertEqual(acq.returncode, 0, acq.stderr)
        lease_id = json.loads(acq.stdout)["leaseId"]
        self.threads("running")
        # At t=+3000s (stops in 600s, ceiling in 4200s): extends cleanly within ceiling!
        self.boat(state="running", now_ts=NOW + 3000, stops_in=600)
        hb1 = self.cli("heartbeat", "boat", "--lease", lease_id, "--json", config=cfg, now_ts=NOW + 3000)
        self.assertEqual(hb1.returncode, 0, hb1.stderr)
        g1 = self.cli("guard", config=cfg, now_ts=NOW + 3000)
        self.assertEqual(g1.returncode, 0, g1.stderr)
        self.assertIn("--ttl 3600", self.read("extended"))
        # At t=+5600s (1600s before 7200s ceiling -> inside 1800s warn window): emits pre-limit warning!
        self.boat(state="running", now_ts=NOW + 5600, stops_in=1500)
        hb2 = self.cli("heartbeat", "boat", "--lease", lease_id, "--json", config=cfg, now_ts=NOW + 5600)
        self.assertEqual(hb2.returncode, 0, hb2.stderr)
        g2 = self.cli("guard", config=cfg, now_ts=NOW + 5600)
        self.assertIn("ceiling", g2.stderr.lower())
        # At t=+6700s (ceiling_left=500s, stops_in=800s): extending to 500s would SHORTEN remaining 800s -> skip!
        (self.stub / "extended").unlink()
        self.boat(state="running", now_ts=NOW + 6700, stops_in=800)
        hb3 = self.cli("heartbeat", "boat", "--lease", lease_id, "--json", config=cfg, now_ts=NOW + 6700)
        self.assertEqual(hb3.returncode, 0, hb3.stderr)
        g_short = self.cli("guard", config=cfg, now_ts=NOW + 6700)
        self.assertEqual(self.read("extended"), "")
        self.assertIn("ceiling", g_short.stderr.lower())
        # At t=+7200s (at ceiling, stops in 300s): REFUSES extension even though active!
        self.boat(state="running", now_ts=NOW + 7200, stops_in=300)
        hb4 = self.cli("heartbeat", "boat", "--lease", lease_id, "--json", config=cfg, now_ts=NOW + 7200)
        self.assertEqual(hb4.returncode, 0, hb4.stderr)
        g3 = self.cli("guard", config=cfg, now_ts=NOW + 7200)
        self.assertEqual(self.read("extended"), "")
        self.assertIn("ceiling", g3.stderr.lower())

    def test_auto_pause_requires_controller_ownership_grace_global_idle_and_verified_collection(self):
        cfg = self.ondemand_cfg(graceSeconds=600, autoStop=True)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq = self.cli("acquire", "boat", "--purpose", "build", "--work-id", "w-ok",
                       "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW)
        self.assertEqual(acq.returncode, 0, acq.stderr)
        lease_id = json.loads(acq.stdout)["leaseId"]
        ev = self.tmp / "build.log"
        ev.write_text("all tests passed\n")
        rel = self.cli("release", "boat", "--lease", lease_id, "--status", "success",
                       "--summary", "tests green", "--evidence", str(ev), "--collected", "--json",
                       config=cfg, now_ts=NOW + 60)
        self.assertEqual(rel.returncode, 0, rel.stderr)
        # Active T3 thread keeps VM up.
        self.threads("running")
        self.boat(state="running", now_ts=NOW + 100, stops_in=3000)
        self.cli("guard", config=cfg, now_ts=NOW + 100)
        self.assertEqual(self.read("stopped"), "")
        # Now globally idle: t=+200 starts grace timer (does not pause yet).
        self.threads("completed")
        self.boat(state="running", now_ts=NOW + 200, stops_in=2900)
        self.cli("guard", config=cfg, now_ts=NOW + 200)
        self.assertEqual(self.read("stopped"), "")
        # t=+700 (500s < 600s grace): still does not pause.
        self.boat(state="running", now_ts=NOW + 700, stops_in=2400)
        self.cli("guard", config=cfg, now_ts=NOW + 700)
        self.assertEqual(self.read("stopped"), "")
        # t=+850 (650s >= 600s grace): pauses cleanly via boat stop!
        self.boat(state="running", now_ts=NOW + 850, stops_in=2250)
        self.cli("guard", config=cfg, now_ts=NOW + 850)
        self.assertIn("bx_test", self.read("stopped"))
        self.assertNotIn("--force", self.read("stopped"))
        # Local results & evidence remain readable while VM is stopped & offline!
        results = json.loads(self.cli("results", "--worker", "boat", "--json", config=cfg, now_ts=NOW + 900).stdout)
        rec = next(r for r in results if r["workId"] == "w-ok")
        self.assertEqual(rec["outcome"], "success")
        self.assertTrue(rec["collected"])
        self.assertTrue(Path(rec["evidencePath"]).is_file())
        self.assertIn("all tests passed", Path(rec["evidencePath"]).read_text())

    def test_collection_failure_blocks_auto_pause(self):
        cfg = self.ondemand_cfg(graceSeconds=600, autoStop=True)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq = self.cli("acquire", "boat", "--purpose", "build", "--work-id", "w-colfail",
                       "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW)
        lease_id = json.loads(acq.stdout)["leaseId"]
        rel = self.cli("release", "boat", "--lease", lease_id, "--status", "success",
                       "--collection-failed", "--collection-error", "rsync artifact fetch failed",
                       "--json", config=cfg, now_ts=NOW + 60)
        self.assertEqual(rel.returncode, 0, rel.stderr)
        self.assertFalse(json.loads(rel.stdout)["collected"])
        self.threads("completed")
        self.boat(state="running", now_ts=NOW + 100, stops_in=3000)
        self.cli("guard", config=cfg, now_ts=NOW + 100)
        self.boat(state="running", now_ts=NOW + 900, stops_in=2200)
        g = self.cli("guard", config=cfg, now_ts=NOW + 900)
        self.assertEqual(self.read("stopped"), "")
        self.assertIn("collection", g.stderr.lower())
        # Unknown lease release is rejected and must never clear the collection failure.
        bad_rel = self.cli("release", "boat", "--lease", "l-nonexistent", "--status", "success",
                           "--summary", "fake", "--collected", "--json", config=cfg, now_ts=NOW + 910)
        self.assertEqual(bad_rel.returncode, 75)
        self.assertEqual(json.loads(bad_rel.stdout)["outcome"], "blocked")
        # A later successful job MUST preserve the earlier collection failure (guard still refuses pause!).
        acq2 = self.cli("acquire", "boat", "--purpose", "later-job", "--work-id", "w-later-ok",
                        "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW + 920)
        self.assertEqual(acq2.returncode, 0, acq2.stderr)
        ev2 = self.tmp / "later.log"
        ev2.write_text("later job ok\n")
        rel2 = self.cli("release", "boat", "--lease", json.loads(acq2.stdout)["leaseId"], "--status", "success",
                        "--evidence", str(ev2), "--collected", "--json", config=cfg, now_ts=NOW + 930)
        self.assertEqual(rel2.returncode, 0, rel2.stderr)
        rec2 = json.loads(rel2.stdout)
        self.assertTrue(rec2["collected"])
        # Private 0600 perms on both evidence log and result json.
        self.assertEqual(Path(rec2["evidencePath"]).stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.tmp / f"state/results/{rec2['runId']}.json").stat().st_mode & 0o777, 0o600)
        self.boat(state="running", now_ts=NOW + 1000, stops_in=2100)
        self.cli("guard", config=cfg, now_ts=NOW + 1000)
        self.boat(state="running", now_ts=NOW + 1800, stops_in=1300)
        g2 = self.cli("guard", config=cfg, now_ts=NOW + 1800)
        self.assertEqual(self.read("stopped"), "")
        self.assertIn("collection", g2.stderr.lower())

    def test_release_requires_evidence_and_supports_devloop_ci_collected_summary(self):
        cfg = self.ondemand_cfg(graceSeconds=60, autoStop=True)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        # 1. devloop-ci explicit --collected + non-empty --summary path works and verifies collection!
        acq_ci = self.cli("acquire", "boat", "--purpose", "devloop-ci", "--work-id", "w-ci-1",
                          "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW)
        self.assertEqual(acq_ci.returncode, 0, acq_ci.stderr)
        rel_ci = self.cli("release", "boat", "--lease", json.loads(acq_ci.stdout)["leaseId"],
                          "--status", "success", "--summary", "devloop-ci finished, results are on this PC",
                          "--collected", "--json", config=cfg, now_ts=NOW + 10)
        self.assertEqual(rel_ci.returncode, 0, rel_ci.stderr)
        rec_ci = json.loads(rel_ci.stdout)
        self.assertTrue(rec_ci["collected"])
        self.assertEqual(Path(rec_ci["evidencePath"]).stat().st_mode & 0o777, 0o600)
        # 2. Missing evidence without explicit --collected+summary (or --collected with blank summary) fails collection!
        for extra, wid in (([], "w-no-ev"), (["--summary", "only summary"], "w-sum-only"),
                           (["--collected"], "w-col-only")):
            acq = self.cli("acquire", "boat", "--purpose", "build", "--work-id", wid,
                           "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW + 20)
            self.assertEqual(acq.returncode, 0, acq.stderr)
            rel = self.cli("release", "boat", "--lease", json.loads(acq.stdout)["leaseId"],
                           "--status", "success", *extra, "--json", config=cfg, now_ts=NOW + 25)
            self.assertEqual(rel.returncode, 0, rel.stderr)
            rec = json.loads(rel.stdout)
            self.assertFalse(rec["collected"], extra)
            self.assertIn("evidence", (rec.get("collectionError") or "").lower())

    def test_respects_manual_session_manual_stop_and_uncertain_state(self):
        cfg = self.ondemand_cfg(graceSeconds=600, autoStop=True)
        # 1. Manual session: VM was already running before controller arrived -> NEVER auto-stopped.
        self.boat(state="running", now_ts=NOW, stops_in=3000)
        self.links(boat="reachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq = self.cli("acquire", "boat", "--purpose", "manual-use", "--pid", str(os.getpid()),
                       "--json", config=cfg, now_ts=NOW)
        self.assertEqual(acq.returncode, 0, acq.stderr)
        d = json.loads(acq.stdout)
        self.assertEqual(d["ownership"], "manual")
        ev = self.tmp / "m.log"
        ev.write_text("ok\n")
        self.cli("release", "boat", "--lease", d["leaseId"], "--status", "success",
                 "--evidence", str(ev), "--collected", "--json", config=cfg, now_ts=NOW + 30)
        self.threads("completed")
        self.cli("guard", config=cfg, now_ts=NOW + 100)
        self.cli("guard", config=cfg, now_ts=NOW + 1200)
        self.assertEqual(self.read("stopped"), "")
        # 2. Manual stop: controller starts VM, then user stops it early -> controller respects it and refuses auto-wake!
        self.boat(state="stopped", now_ts=NOW + 2000)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq2 = self.cli("acquire", "boat", "--purpose", "ctrl-job", "--pid", str(os.getpid()),
                        "--json", config=cfg, now_ts=NOW + 2000)
        self.assertEqual(acq2.returncode, 0, acq2.stderr)
        self.assertEqual(json.loads(acq2.stdout)["ownership"], "controller")
        # User stops VM manually at t=+2100 (well before expectedStopAt at +5600).
        self.boat(state="stopped", now_ts=NOW + 2100)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        # Even BEFORE guard runs, status reports manual stop as a startBlocker!
        st_before_guard = json.loads(self.cli("status", "--json", config=cfg, now_ts=NOW + 2100).stdout)["workers"][1]
        self.assertFalse(st_before_guard["boat"]["startable"])
        self.assertTrue(st_before_guard["lifecycle"]["manualStopBlocked"])
        self.assertTrue(any("manual stop" in b.lower() for b in st_before_guard["boat"]["startBlockers"]))
        g_stop = self.cli("guard", config=cfg, now_ts=NOW + 2100)
        self.assertIn("manual stop", g_stop.stderr.lower())
        # Next automatic acquire must be blocked instead of fighting the user!
        blocked = self.cli("acquire", "boat", "--purpose", "fight-user", "--pid", str(os.getpid()),
                           "--json", config=cfg, now_ts=NOW + 2150)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertEqual(json.loads(blocked.stdout)["outcome"], "blocked")
        self.assertIn("manual stop", json.loads(blocked.stdout)["reason"].lower())
        # Explicit --clear-manual-stop works via `start` AND `acquire` when authorized.
        start_ok = self.cli("start", "boat", "--clear-manual-stop", config=cfg, now_ts=NOW + 2180)
        self.assertEqual(start_ok.returncode, 0, start_ok.stderr)
        self.assertEqual(json.loads(start_ok.stdout)["state"], "started")
        # Stop manually again: even BEFORE guard runs, `start` refuses without --clear-manual-stop!
        self.boat(state="stopped", now_ts=NOW + 2190)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        start_blocked = self.cli("start", "boat", config=cfg, now_ts=NOW + 2190)
        self.assertNotEqual(start_blocked.returncode, 0)
        self.assertIn("manual stop", start_blocked.stderr.lower())
        resumed = self.cli("acquire", "boat", "--purpose", "authorized-again", "--clear-manual-stop",
                           "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW + 2200)
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        # 3. Uncertain state: threads unreadable -> NEVER pauses even past grace!
        ev2 = self.tmp / "m2.log"
        ev2.write_text("ok2\n")
        self.cli("release", "boat", "--lease", json.loads(resumed.stdout)["leaseId"], "--status", "success",
                 "--evidence", str(ev2), "--collected", "--json", config=cfg, now_ts=NOW + 2210)
        (self.stub / "threads.out").write_text("not json\n")
        self.boat(state="running", now_ts=NOW + 2300, stops_in=3000)
        self.cli("guard", config=cfg, now_ts=NOW + 2300)
        self.boat(state="running", now_ts=NOW + 3200, stops_in=2100)
        self.cli("guard", config=cfg, now_ts=NOW + 3200)
        self.assertEqual(self.read("stopped"), "")
        # 4. Changed or missing hydration -> NEVER auto-pauses!
        self.threads("completed")
        self.boat(state="running", now_ts=NOW + 3300, stops_in=2000, hydrated_at=None)
        self.cli("guard", config=cfg, now_ts=NOW + 3300)
        self.boat(state="running", now_ts=NOW + 4100, stops_in=1200, hydrated_at=None)
        self.cli("guard", config=cfg, now_ts=NOW + 4100)
        self.assertEqual(self.read("stopped"), "")
        self.boat(state="running", now_ts=NOW + 4200, stops_in=1100, hydrated_at="2026-12-24T09:00:00Z")
        self.cli("guard", config=cfg, now_ts=NOW + 4200)
        self.boat(state="running", now_ts=NOW + 5000, stops_in=800, hydrated_at="2026-12-24T09:00:00Z")
        self.cli("guard", config=cfg, now_ts=NOW + 5000)
        self.assertEqual(self.read("stopped"), "")

    def test_guard_adopts_late_hydration_only_for_its_own_session(self):
        cfg = self.ondemand_cfg(graceSeconds=60, autoStop=True)
        late = "2026-12-23T08:05:00Z"
        # A manual stop and resume moves the stop time. Extending that session must not make it ours.
        for moved, extended, paused in ((2, False, False), (600, True, False), (0, True, True), (0, False, True)):
            with self.subTest(moved=moved, extended=extended):
                (self.stub / "stopped").unlink(missing_ok=True)
                (self.stub / "extended").unlink(missing_ok=True)
                self.boat(state="stopped", now_ts=NOW, stops_in=3600, hydrated_at=None, used=0)
                self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
                start = self.cli("start", "boat", "--clear-manual-stop", config=cfg, now_ts=NOW)
                self.assertEqual(start.returncode, 0, start.stderr)
                stop = 3600 + moved
                if extended:
                    self.threads("running")
                    self.boat(state="running", now_ts=NOW, stops_in=stop, hydrated_at=None, used=0)
                    self.cli("guard", config=cfg, now_ts=NOW + stop - 600)
                self.assertEqual(bool(self.read("extended")), extended)
                self.threads("completed")
                self.boat(state="running", now_ts=NOW, stops_in=stop, hydrated_at=late, used=0)
                for left in (500, 400):
                    self.cli("guard", config=cfg, now_ts=NOW + stop - left)
                self.assertEqual(bool(self.read("stopped")), paused)

    def test_missing_pid_uses_ttl_heartbeat_not_transient_parent(self):
        cfg = self.ondemand_cfg(graceSeconds=60, autoStop=True, leaseTtlSeconds=300)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        (self.tmp / "config.json").write_text(json.dumps(cfg))
        # Run acquire inside a transient shell that exits immediately, omitting --pid.
        acq = subprocess.run(
            ["bash", "-c", f"{shlex.quote(sys.executable)} {shlex.quote(str(SCRIPT))} "
                           "acquire boat --purpose transient --work-id w-nopid --ttl 300 --json"],
            capture_output=True, text=True, env=self.env(), cwd=self.project,
        )
        self.assertEqual(acq.returncode, 0, acq.stderr)
        lease_id = json.loads(acq.stdout)["leaseId"]
        self.threads("completed")
        # Before TTL expires: lease stays alive even though the spawning shell exited!
        self.boat(state="running", now_ts=NOW + 100, stops_in=2900)
        self.cli("guard", config=cfg, now_ts=NOW + 100)
        st = json.loads((self.tmp / "state/lifecycle/boat.json").read_text())
        self.assertIn(lease_id, st["leases"])
        self.assertIsNone(st["leases"][lease_id]["pid"])
        # Heartbeat extends TTL cleanly.
        hb = self.cli("heartbeat", "boat", "--lease", lease_id, "--ttl", "300", "--json", config=cfg, now_ts=NOW + 250)
        self.assertEqual(hb.returncode, 0, hb.stderr)
        self.cli("guard", config=cfg, now_ts=NOW + 400)
        st2 = json.loads((self.tmp / "state/lifecycle/boat.json").read_text())
        self.assertIn(lease_id, st2["leases"])
        # After TTL expires without heartbeat: reaped as lease expired.
        self.cli("guard", config=cfg, now_ts=NOW + 600)
        st3 = json.loads((self.tmp / "state/lifecycle/boat.json").read_text())
        self.assertNotIn(lease_id, st3["leases"])

    def test_guard_pause_coordination_and_stop_intent_persistence(self):
        cfg = self.ondemand_cfg(graceSeconds=60, autoStop=True)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq = self.cli("acquire", "boat", "--purpose", "build", "--work-id", "w-stop-intent",
                       "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW)
        self.assertEqual(acq.returncode, 0, acq.stderr)
        ev = self.tmp / "ok.log"
        ev.write_text("ok\n")
        self.cli("release", "boat", "--lease", json.loads(acq.stdout)["leaseId"], "--status", "success",
                 "--evidence", str(ev), "--collected", "--json", config=cfg, now_ts=NOW + 10)
        self.threads("completed")
        self.boat(state="running", now_ts=NOW + 20, stops_in=3000)
        self.cli("guard", config=cfg, now_ts=NOW + 20)  # Sets idleSince = NOW + 20.
        # 1. If a queue job is claimed while start_lock is held, guard's final pause re-reads jobs and aborts!
        self.add("true", key="race-job")
        job_path = self.tmp / "state/queue/race-job.json"
        job = json.loads(job_path.read_text())
        job.update(state="running", worker="boat")
        job_path.write_text(json.dumps(job))
        self.boat(state="running", now_ts=NOW + 120, stops_in=2900)
        self.cli("guard", config=cfg, now_ts=NOW + 120)
        self.assertEqual(self.read("stopped"), "")
        job.update(state="done")
        job_path.write_text(json.dumps(job))
        # 2. Definitive stop refusal while still running clears pendingStopAt so a later manual stop is respected!
        self.boat(state="running", now_ts=NOW + 200, stops_in=2800)
        self.cli("guard", config=cfg, now_ts=NOW + 200)  # Starts grace again.
        (self.stub / "stop-fails").touch()
        self.boat(state="running", now_ts=NOW + 300, stops_in=2700)
        g_fail = self.cli("guard", config=cfg, now_ts=NOW + 300)
        self.assertIn("failed to pause", g_fail.stderr.lower())
        lc = json.loads((self.tmp / "state/lifecycle/boat.json").read_text())
        self.assertIsNone(lc.get("pendingStopAt"))
        self.assertIsNone(lc.get("pendingStopHydratedAt"))
        # A subsequent manual stop within 600s MUST be detected as manual and block automatic restart!
        self.boat(state="stopped", now_ts=NOW + 350)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        st_manual = json.loads(self.cli("status", "--json", config=cfg, now_ts=NOW + 350).stdout)["workers"][1]
        self.assertTrue(st_manual["lifecycle"]["manualStopBlocked"])
        self.assertFalse(st_manual["boat"]["startable"])
        (self.stub / "stop-fails").unlink()

        # 3. Non-zero stop while sandbox enters 'stopping' (no positive acknowledgment) fails closed even with same hydration!
        acq_s = self.cli("acquire", "boat", "--purpose", "delayed-stop", "--work-id", "w-delayed-stop",
                         "--clear-manual-stop", "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW + 400)
        self.assertEqual(acq_s.returncode, 0, acq_s.stderr)
        self.cli("release", "boat", "--lease", json.loads(acq_s.stdout)["leaseId"], "--status", "success",
                 "--evidence", str(ev), "--collected", "--json", config=cfg, now_ts=NOW + 410)
        self.boat(state="running", now_ts=NOW + 420, stops_in=3000)
        self.cli("guard", config=cfg, now_ts=NOW + 420)  # Starts grace.
        (self.stub / "stop-stopping").touch()
        self.boat(state="running", now_ts=NOW + 500, stops_in=2920)
        g_stopping = self.cli("guard", config=cfg, now_ts=NOW + 500)
        (self.stub / "stop-stopping").unlink()
        self.assertIn("blocking automatic wake", g_stopping.stderr.lower())
        lc_s = json.loads((self.tmp / "state/lifecycle/boat.json").read_text())
        self.assertEqual(lc_s["ownership"], "none")
        self.assertTrue(lc_s["manualStopBlocked"])
        self.assertIsNone(lc_s.get("lastControllerStopAt"))
        self.assertIsNone(lc_s.get("pendingStopAt"))
        self.assertIsNone(lc_s.get("pendingStopHydratedAt"))
        # Even with matching hydration on stopped state, auto-wake stays blocked until explicit override!
        self.boat(state="stopped", now_ts=NOW + 540, hydrated_at="2026-12-23T08:00:00Z")
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        st_delayed = json.loads(self.cli("status", "--json", config=cfg, now_ts=NOW + 540).stdout)["workers"][1]
        self.assertTrue(st_delayed["lifecycle"]["manualStopBlocked"])
        self.assertFalse(st_delayed["boat"]["startable"])
        self.assertNotEqual(self.cli("start", "boat", config=cfg, now_ts=NOW + 540).returncode, 0)

        self._assert_uncertain_stop_blocks_wake(cfg, ev)

    def _assert_uncertain_stop_blocks_wake(self, cfg, ev):
        # 4. Ambiguous post-stop state (non-zero stop + unreadable post-check): blocks status/start/acquire/queue even for same hydration & near expiry!
        acq_u = self.cli("acquire", "boat", "--purpose", "uncertain-stop", "--work-id", "w-unc-stop",
                         "--clear-manual-stop", "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW + 600)
        self.assertEqual(acq_u.returncode, 0, acq_u.stderr)
        self.cli("release", "boat", "--lease", json.loads(acq_u.stdout)["leaseId"], "--status", "success",
                 "--evidence", str(ev), "--collected", "--json", config=cfg, now_ts=NOW + 610)
        self.boat(state="running", now_ts=NOW + 620, stops_in=3000)
        self.cli("guard", config=cfg, now_ts=NOW + 620)
        (self.stub / "stop-uncertain").touch()
        self.boat(state="running", now_ts=NOW + 700, stops_in=2920)
        g_unc = self.cli("guard", config=cfg, now_ts=NOW + 700)
        (self.stub / "stop-uncertain").unlink()
        self.assertIn("uncertain", g_unc.stderr.lower())
        lc_u = json.loads((self.tmp / "state/lifecycle/boat.json").read_text())
        self.assertTrue(lc_u["manualStopBlocked"])
        self.assertIsNone(lc_u.get("lastControllerStopAt"))
        self.assertIsNone(lc_u.get("pendingStopAt"))
        self.assertIsNone(lc_u.get("pendingStopHydratedAt"))
        # Unreadable boat info must NOT allow acquire and status reports blocked.
        unc = self.cli("acquire", "boat", "--purpose", "unc", "--pid", str(os.getpid()),
                       "--json", config=cfg, now_ts=NOW + 710)
        self.assertNotEqual(unc.returncode, 0)
        self.assertIn("uncertain", json.loads(unc.stdout)["reason"].lower())
        # Stopped state (missing, mismatched, OR matching hydration) MUST stay blocked across status/start/acquire/queue!
        self.add("true", key="blocked-auto")
        self.game(True)
        for hyd, ts_check in ((None, NOW + 720), ("2026-12-24T09:00:00Z", NOW + 720),
                              ("2026-12-23T08:00:00Z", NOW + 740), ("2026-12-23T08:00:00Z", NOW + 4200)):
            self.boat(state="stopped", now_ts=ts_check, hydrated_at=hyd)
            self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
            (self.stub / "resumed").unlink(missing_ok=True)
            st_chk = json.loads(self.cli("status", "--json", config=cfg, now_ts=ts_check).stdout)["workers"][1]
            self.assertTrue(st_chk["lifecycle"]["manualStopBlocked"], (hyd, ts_check))
            self.assertFalse(st_chk["boat"]["startable"], (hyd, ts_check))
            self.assertNotEqual(self.cli("start", "boat", config=cfg, now_ts=ts_check).returncode, 0, (hyd, ts_check))
            acq_blk = self.cli("acquire", "boat", "--purpose", "no-override", "--pid", str(os.getpid()),
                               "--json", config=cfg, now_ts=ts_check)
            self.assertNotEqual(acq_blk.returncode, 0, (hyd, ts_check))
            self.assertEqual(json.loads(acq_blk.stdout)["outcome"], "blocked", (hyd, ts_check))
            q_blk = self.cli("queue", "run", config=cfg, now_ts=ts_check)
            self.assertEqual(q_blk.returncode, 75, (hyd, ts_check))
            self.assertFalse((self.stub / "resumed").exists(), (hyd, ts_check))

        self._assert_interrupted_stop_requires_clear(cfg, ev)

    def _assert_interrupted_stop_requires_clear(self, cfg, ev):
        # 5. Interrupted / legacy pendingStopAt state on disk blocks auto-wake even for same hydration and near expiry until explicit clear!
        lc_path = self.tmp / "state/lifecycle/boat.json"
        lc_path.write_text(json.dumps({
            "worker": "boat",
            "sandboxId": "bx_test",
            "environmentId": BOAT_ID,
            "ownership": "controller",
            "startedAt": NOW + 600,
            "expectedStopAt": NOW + 760,  # Near expiry at NOW + 740 (within 60s window).
            "hydratedAt": "2026-12-23T08:00:00Z",
            "manualStopBlocked": False,
            "lastControllerStopAt": None,
            "pendingStopAt": NOW + 700,
            "pendingStopHydratedAt": "2026-12-23T08:00:00Z",
            "leases": {},
            "completedWorkIds": {},
            "collection": {"required": False, "verified": True, "failedRuns": []},
        }))
        self.boat(state="stopped", now_ts=NOW + 740, hydrated_at="2026-12-23T08:00:00Z")
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        (self.stub / "resumed").unlink(missing_ok=True)
        st_leg = json.loads(self.cli("status", "--json", config=cfg, now_ts=NOW + 740).stdout)["workers"][1]
        self.assertTrue(st_leg["lifecycle"]["manualStopBlocked"])
        self.assertFalse(st_leg["boat"]["startable"])
        self.assertEqual(self.cli("queue", "run", config=cfg, now_ts=NOW + 740).returncode, 75)
        self.assertNotEqual(self.cli("start", "boat", config=cfg, now_ts=NOW + 740).returncode, 0)
        acq_leg = self.cli("acquire", "boat", "--purpose", "legacy-no-override", "--pid", str(os.getpid()),
                           "--json", config=cfg, now_ts=NOW + 740)
        self.assertNotEqual(acq_leg.returncode, 0)
        self.assertEqual(json.loads(acq_leg.stdout)["outcome"], "blocked")
        self.assertFalse((self.stub / "resumed").exists())
        self.game(False)
        self.cli("queue", "remove", "blocked-auto")

        # 6. Explicit --clear-manual-stop overrides the block, and a subsequent confirmed clean stop allows auto-wake!
        acq_clr = self.cli("acquire", "boat", "--purpose", "explicit-clear", "--work-id", "w-exp-clear",
                           "--clear-manual-stop", "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW + 800)
        self.assertEqual(acq_clr.returncode, 0, acq_clr.stderr)
        self.cli("release", "boat", "--lease", json.loads(acq_clr.stdout)["leaseId"], "--status", "success",
                 "--evidence", str(ev), "--collected", "--json", config=cfg, now_ts=NOW + 810)
        self.boat(state="running", now_ts=NOW + 820, stops_in=3000)
        self.cli("guard", config=cfg, now_ts=NOW + 820)
        self.boat(state="running", now_ts=NOW + 900, stops_in=2920)
        g_clean = self.cli("guard", config=cfg, now_ts=NOW + 900)
        self.assertIn("paused idle controller-started worker", g_clean.stdout.lower())
        st_clean = json.loads(self.cli("status", "--json", config=cfg, now_ts=NOW + 920).stdout)["workers"][1]
        self.assertFalse(st_clean["lifecycle"]["manualStopBlocked"])
        self.assertTrue(st_clean["boat"]["startable"])
        start_clean = self.cli("start", "boat", config=cfg, now_ts=NOW + 930)
        self.assertEqual(start_clean.returncode, 0, start_clean.stderr)
        self.assertEqual(json.loads(start_clean.stdout)["state"], "started")

    def test_guard_coordinates_initial_read_under_start_lock(self):
        cfg = self.ondemand_cfg(graceSeconds=60, autoStop=True)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        self.boat(state="stopped", now_ts=NOW)
        (self.tmp / "config.json").write_text(json.dumps(cfg))
        lc_dir = self.tmp / "state/lifecycle"
        lc_dir.mkdir(parents=True, exist_ok=True)
        # Hold boat.start.lock while boat-info is still 'stopped'; start guard -> it must block until lock is released.
        lock_file = lc_dir / "boat.start.lock"
        holder = subprocess.Popen(
            ["flock", str(lock_file), "sleep", "5"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(0.2)
            env = self.env()
            env["T3_WORKERS_NOW"] = str(NOW + 100)
            guard_proc = subprocess.Popen(
                [sys.executable, str(SCRIPT), "guard"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.project,
            )
            time.sleep(0.3)
            # Guard must still be waiting on start_lock (not finished with stale 'stopped').
            self.assertIsNone(guard_proc.poll())
            # While holding start_lock, simulate a concurrent resume completing!
            self.boat(state="running", now_ts=NOW + 100, stops_in=3600, hydrated_at="2026-12-25T10:00:00Z")
            self.links(boat="reachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
            self.threads("running")
            (lc_dir / "boat.json").write_text(json.dumps({
                "worker": "boat",
                "ownership": "controller",
                "startedAt": NOW + 100,
                "expectedStopAt": NOW + 3700,
                "hydratedAt": "2026-12-25T10:00:00Z",
                "manualStopBlocked": False,
                "leases": {},
                "completedWorkIds": {},
                "collection": {"required": False, "verified": True, "failedRuns": []},
            }))
        finally:
            holder.terminate()
            holder.wait(timeout=5)
        _, g_err = guard_proc.communicate(timeout=15)
        self.assertEqual(guard_proc.returncode, 0, g_err)
        lc_after = json.loads((lc_dir / "boat.json").read_text())
        self.assertEqual(lc_after["ownership"], "controller")
        self.assertFalse(lc_after["manualStopBlocked"])

    def test_expired_lease_reaped_before_heartbeat_and_release(self):
        cfg = self.ondemand_cfg(graceSeconds=60, autoStop=True, leaseTtlSeconds=300)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        # 1. Expired lease must NOT be resurrected by heartbeat!
        acq1 = self.cli("acquire", "boat", "--purpose", "exp-hb", "--work-id", "w-exp-hb",
                        "--ttl", "300", "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW)
        self.assertEqual(acq1.returncode, 0, acq1.stderr)
        lid1 = json.loads(acq1.stdout)["leaseId"]
        hb_late = self.cli("heartbeat", "boat", "--lease", lid1, "--ttl", "300", "--json",
                           config=cfg, now_ts=NOW + 350)
        self.assertEqual(hb_late.returncode, 75)
        self.assertEqual(json.loads(hb_late.stdout)["outcome"], "blocked")
        lc1 = json.loads((self.tmp / "state/lifecycle/boat.json").read_text())
        self.assertNotIn(lid1, lc1["leases"])
        self.assertTrue(lc1["collection"]["failedRuns"])
        # 2. Expired lease must NOT be accepted by release!
        acq2 = self.cli("acquire", "boat", "--purpose", "exp-rel", "--work-id", "w-exp-rel",
                        "--ttl", "300", "--pid", str(os.getpid()), "--json", config=cfg, now_ts=NOW + 400)
        self.assertEqual(acq2.returncode, 0, acq2.stderr)
        lid2 = json.loads(acq2.stdout)["leaseId"]
        rel_late = self.cli("release", "boat", "--lease", lid2, "--status", "success",
                            "--summary", "late success", "--collected", "--json",
                            config=cfg, now_ts=NOW + 750)
        self.assertEqual(rel_late.returncode, 75)
        self.assertEqual(json.loads(rel_late.stdout)["outcome"], "blocked")
        lc2 = json.loads((self.tmp / "state/lifecycle/boat.json").read_text())
        self.assertNotIn(lid2, lc2["leases"])
        results = json.loads(self.cli("results", "--worker", "boat", "--limit", "10", "--json", config=cfg).stdout)
        by_wid = {r["workId"]: r for r in results if r.get("workId")}
        self.assertEqual(by_wid["w-exp-hb"]["outcome"], "interrupted")
        self.assertFalse(by_wid["w-exp-hb"]["collected"])
        self.assertEqual(by_wid["w-exp-rel"]["outcome"], "interrupted")
        self.assertFalse(by_wid["w-exp-rel"]["collected"])

    def test_tracked_token_source_files_allowed_and_omissions_notified(self):
        safe_tracked = [
            "board/token.py",
            "tokens.css",
            "auth/token.go",
            "app/routes/[token]/page.tsx",
            "src/tokens/colors.ts",
        ]
        blocked_tracked = [
            ("API_TOKEN.txt", "TOP_SECRET_DO_NOT_LOG_9911\n"),
            ("auth/token.json", "{\"access_token\":\"SECRET_JSON_9922\"}\n"),
            (".tokens/helper.py", "x = 1\n"),
            ("secrets/token.py", "x = 2\n"),
            ("app/routes/[token]/.env", "KEY=SECRET_ENV_9933\n"),
        ]
        for rel in safe_tracked:
            p = self.project / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("// safe source\n")
        for rel, body in blocked_tracked:
            p = self.project / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body)
        self.git("add", *safe_tracked, *(rel for rel, _ in blocked_tracked))
        # Untracked *token* source file must STILL remain excluded.
        untracked = self.project / "scratch/token.py"
        untracked.parent.mkdir(parents=True, exist_ok=True)
        untracked.write_text("TOKEN = 'untracked'\n")

        af = self.cli("allowed-files", str(self.project))
        self.assertEqual(af.returncode, 0, af.stderr)
        listed = af.stdout.splitlines()
        for rel in safe_tracked:
            self.assertIn(rel, listed)
        for rel, _ in blocked_tracked:
            self.assertNotIn(rel, listed)
            self.assertIn(rel, af.stderr)
        self.assertNotIn("scratch/token.py", listed)
        self.assertIn("omitted 5 tracked file(s)", af.stderr)
        for secret_val in ("TOP_SECRET_DO_NOT_LOG_9911", "SECRET_JSON_9922", "SECRET_ENV_9933"):
            self.assertNotIn(secret_val, af.stderr)

        # Queued snapshot keeps tracked safe token source files and passes trusted_snapshot_files validation.
        qres = self.cli("queue", "add", "--dir", str(self.project), "--key", "tok-snap", "--", "true")
        self.assertEqual(qres.returncode, 0, qres.stderr)
        self.assertIn("omitted 5 tracked file(s)", qres.stderr)
        snap_dir = self.snap("tok-snap")
        snap_af = self.cli("allowed-files", str(snap_dir))
        self.assertEqual(snap_af.returncode, 0, snap_af.stderr)
        snap_listed = snap_af.stdout.splitlines()
        for rel in safe_tracked:
            self.assertIn(rel, snap_listed)
        for rel, _ in blocked_tracked:
            self.assertNotIn(rel, snap_listed)

        # boat-dev forwards the tracked omission notice and syncs the safe tracked token source files.
        cfg = self.ondemand_cfg(graceSeconds=600, autoStop=True)
        self.links(boat="reachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        self.boat(state="running", now_ts=NOW, stops_in=3000)
        bd = self._write_boat_dev_stubs()
        env = self._boat_dev_env(cfg, bd)
        synced_out = self.tmp / "tok-synced.txt"
        res_bd = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", str(self.project),
             "--", f"find . -type f | sort > {shlex.quote(str(synced_out))}"],
            capture_output=True, text=True, env=env, cwd=self.project,
        )
        self.assertEqual(res_bd.returncode, 0, res_bd.stderr)
        self.assertIn("omitted 5 tracked file(s)", res_bd.stderr)
        self.assertNotIn("TOP_SECRET_DO_NOT_LOG_9911", res_bd.stderr)
        synced = {line.removeprefix("./") for line in synced_out.read_text().splitlines()}
        for rel in safe_tracked:
            self.assertIn(rel, synced)
        for rel, _ in blocked_tracked:
            self.assertNotIn(rel, synced)
        self.assertNotIn("scratch/token.py", synced)

    def _boat_dev_env(self, cfg, bin_dir, extra_env=None):
        (self.tmp / "config.json").write_text(json.dumps(cfg))
        env = self.env()
        env.update({
            "HOME": str(self.tmp / "home"),
            "TMPDIR": str(self.tmp),
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
            "BOAT_DEV_BACKEND": "ssh",
            "BOAT_DEV_SSH_HOST": "boat-worker",
            "BOAT_DEV_WORKER": "boat",
            "BOAT_DEV_CONTROLLER": "auto",
            "BOAT_DEV_T3_WORKERS": str(bin_dir / "t3-workers"),
            "BOAT_DEV_HEARTBEAT_SECS": "60",
            "T3_WORKERS_FAST_CLOCK": "1",
        })
        (self.tmp / "home").mkdir(exist_ok=True)
        if extra_env:
            env.update(extra_env)
        return env

    def test_boat_dev_follows_the_router_and_spreads_parallel_jobs(self):
        cfg = self.cfg(prefer="remote")
        cfg["workers"][0]["slots"] = cfg["workers"][1]["slots"] = 2
        self.links(boat="reachable", mini="reachable")
        self.boat(state="running")
        env = self._boat_dev_env(cfg, self._write_boat_dev_stubs())
        del env["BOAT_DEV_SSH_HOST"], env["BOAT_DEV_WORKER"]
        run = ["bash", str(BOAT_DEV_SCRIPT), "run", "--dir", "none", "--"]
        jobs = [subprocess.Popen([*run, "sleep 4"], stderr=subprocess.PIPE, text=True, env=env, cwd=self.project)
                for _ in range(2)]
        for job in jobs:
            _, err = job.communicate(timeout=40)
            self.assertEqual(job.returncode, 0, err)
        calls = self.read("bd-ssh-calls")
        self.assertEqual((calls.count("boat-worker bash"), calls.count("minipc bash")), (1, 1), calls)
        # With no usable worker the job must not reach the default host.
        self.links(boat=None, mini=None)
        refused = subprocess.run([*run, "true"], capture_output=True, text=True, env=env, cwd=self.project)
        self.assertEqual(refused.returncode, 75, refused.stderr)
        self.assertEqual(self.read("bd-ssh-calls"), calls)

    def _write_boat_dev_stubs(self):
        bd = self.tmp / "bd-bin"
        bd.mkdir(exist_ok=True)
        # Stub ssh: supports boat-dev's mkdir, remote bash, exit 255, and sleep for signal test.
        (bd / "ssh").write_text(
            "#!/usr/bin/env bash\n"
            "echo \"$*\" >> \"$STUB/bd-ssh-calls\"\n"
            "while [ \"$1\" = -o ]; do shift 2; done\n"
            "host=$1; shift\n"
            "[ -e \"$STUB/bd-ssh-255\" ] && { echo 'ssh: connection lost' >&2; exit 255; }\n"
            "HOME=\"$STUB/remote\" bash -c \"$*\"\n"
        )
        # Stub rsync: parses --files-from and --from0, copies only listed files to fake remote.
        (bd / "rsync").write_text(
            "#!/usr/bin/env python3\n"
            "import os, shutil, sys\n"
            "from pathlib import Path\n"
            "stub = Path(os.environ['STUB'])\n"
            "with open(stub / 'bd-rsync-calls', 'a') as f: f.write(' '.join(sys.argv[1:]) + '\\n')\n"
            "if (stub / 'bd-rsync-fail').exists():\n"
            "    sys.stderr.write('rsync: simulated transfer error\\n'); sys.exit(23)\n"
            "files_from, from0, pos = None, False, []\n"
            "i = 1\n"
            "while i < len(sys.argv):\n"
            "    a = sys.argv[i]\n"
            "    if a.startswith('--files-from='): files_from = a.split('=', 1)[1]\n"
            "    elif a == '--from0': from0 = True\n"
            "    elif a == '-e': i += 1\n"
            "    elif a.startswith('-'): pass\n"
            "    else: pos.append(a)\n"
            "    i += 1\n"
            "src = Path(pos[-2].rstrip('/'))\n"
            "dest_rel = pos[-1].split(':', 1)[1].rstrip('/')\n"
            "dest = stub / 'remote' / dest_rel\n"
            "dest.mkdir(parents=True, exist_ok=True)\n"
            "raw = Path(files_from).read_bytes()\n"
            "items = [x.decode() for x in (raw.split(b'\\0') if from0 else raw.splitlines()) if x]\n"
            "for rel in items:\n"
            "    s, d = src / rel, dest / rel\n"
            "    d.parent.mkdir(parents=True, exist_ok=True)\n"
            "    if s.is_symlink(): d.symlink_to(os.readlink(s))\n"
            "    else: shutil.copy2(s, d)\n"
        )
        # Stub boat for ephemeral backend tests.
        (bd / "boat").write_text(
            "#!/usr/bin/env bash\n"
            "echo \"$*\" >> \"$STUB/bd-boat-calls\"\n"
            "case \"$1\" in\n"
            "  status) echo 'signed in | pro plan';;\n"
            "  snapshots) echo '{\"named\":[{\"name\":\"dev-base\",\"status\":\"ready\"}]}';;\n"
            "  new) echo '{\"sandbox\":{\"id\":\"eph-123\"}}';;\n"
            "  delete) exit 0;;\n"
            "  exec)\n"
            "    shift; cwd=''\n"
            "    while [ $# -gt 0 ] && [ \"$1\" != -- ]; do\n"
            "      if [ \"$1\" = --cwd ]; then cwd=\"$2\"; shift 2; else shift; fi\n"
            "    done; shift\n"
            "    box=\"$STUB/eph-box\"; mkdir -p \"$box/home/user\"\n"
            "    case \"$1\" in\n"
            "      mkdir) mkdir -p \"$box${4}\";;\n"
            "      tar) tar -xf - -C \"$box${5}\";;\n"
            "      bash) cd \"$box${cwd:-/home/user}\" && bash -lc \"$3\";;\n"
            "    esac;;\n"
            "esac\n"
        )
        # Executable wrapper around real executable_t3-workers (git blob is 0644 before chezmoi apply).
        (bd / "t3-workers").write_text(
            f"#!/usr/bin/env bash\nexec {shlex.quote(sys.executable)} {shlex.quote(str(SCRIPT))} \"$@\"\n"
        )
        for p in (bd / "ssh", bd / "rsync", bd / "boat", bd / "t3-workers"):
            p.chmod(0o755)
        return bd

    def test_boat_dev_validates_dirs_filters_files_and_isolates_destinations(self):
        cfg = self.ondemand_cfg(graceSeconds=600, autoStop=True)
        self.links(boat="reachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        self.boat(state="running", now_ts=NOW, stops_in=3000)
        bd = self._write_boat_dev_stubs()
        env = self._boat_dev_env(cfg, bd)
        # 1. Fail closed BEFORE any lease or network for invalid dirs!
        non_dir = self.tmp / "plain.txt"
        non_dir.write_text("hi\n")
        non_git = self.tmp / "not-a-repo"
        non_git.mkdir()
        (non_git / "x.txt").write_text("x\n")
        for bad_dir in (str(self.tmp / "does-not-exist"), "", str(non_dir), "/", str(non_git)):
            res = subprocess.run(["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", bad_dir, "--", "true"],
                                 capture_output=True, text=True, env=env, cwd=self.project)
            self.assertNotEqual(res.returncode, 0, f"should fail closed for {bad_dir!r}")
        # Also fail closed for ephemeral backend BEFORE calling boat!
        res_eph_bad = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "boat", "--allow-direct-egress",
             "--dir", str(self.tmp / "missing"), "--", "true"],
            capture_output=True, text=True, env=env, cwd=self.project,
        )
        self.assertNotEqual(res_eph_bad.returncode, 0)
        self.assertEqual(self.read("bd-ssh-calls"), "")
        self.assertEqual(self.read("bd-rsync-calls"), "")
        self.assertEqual(self.read("bd-boat-calls"), "")
        self.assertFalse((self.tmp / "state/lifecycle/boat.json").exists())
        # 2. Preserve --dir none.
        res_none = subprocess.run(["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", "none", "--", "echo ok-none"],
                                  capture_output=True, text=True, env=env, cwd=self.project)
        self.assertEqual(res_none.returncode, 0, res_none.stderr)
        self.assertIn("ok-none", res_none.stdout)
        # 3. Shared t3-workers allowed_files filters ignored & credential files for BOTH SSH and ephemeral!
        (self.project / ".gitignore").write_text("ignored.txt\n")
        (self.project / "ignored.txt").write_text("secret-ignored\n")
        for secret in (".env", ".npmrc", ".netrc", "release.keystore", ".ssh/id_rsa"):
            (self.project / secret).parent.mkdir(parents=True, exist_ok=True)
            (self.project / secret).write_text("SECRET\n")
        (self.project / "keep.txt").write_text("clean\n")
        ssh_files = self.tmp / "ssh-files.txt"
        res_ssh = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", str(self.project),
             "--", f"find . -type f | sort > {shlex.quote(str(ssh_files))}"],
            capture_output=True, text=True, env=env, cwd=self.project,
        )
        self.assertEqual(res_ssh.returncode, 0, res_ssh.stderr)
        self.assertEqual(sorted(ssh_files.read_text().splitlines()), ["./.gitignore", "./a.txt", "./keep.txt"])
        eph_files = self.tmp / "eph-files.txt"
        res_eph = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "boat", "--allow-direct-egress",
             "--dir", str(self.project), "--", f"find . -type f | sort > {shlex.quote(str(eph_files))}"],
            capture_output=True, text=True, env=env, cwd=self.project,
        )
        self.assertEqual(res_eph.returncode, 0, res_eph.stderr)
        self.assertEqual(sorted(eph_files.read_text().splitlines()), ["./.gitignore", "./a.txt", "./keep.txt"])
        # 4. Trusted queued non-git snapshot is accepted, while tampered snapshot is rejected!
        self.add("true", key="snap-bd", ephemeral=True)
        snap_dir = self.snap("snap-bd")
        snap_out = self.tmp / "snap-out.txt"
        res_snap = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "boat", "--allow-direct-egress",
             "--dir", str(snap_dir), "--", f"find . -type f | sort > {shlex.quote(str(snap_out))}"],
            capture_output=True, text=True, env=env, cwd=self.project,
        )
        self.assertEqual(res_snap.returncode, 0, res_snap.stderr)
        self.assertEqual(sorted(snap_out.read_text().splitlines()), ["./.gitignore", "./a.txt", "./keep.txt"])
        (snap_dir / "a.txt").write_text("tampered\n")
        res_tamp = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "boat", "--allow-direct-egress",
             "--dir", str(snap_dir), "--", "true"],
            capture_output=True, text=True, env=env, cwd=self.project,
        )
        self.assertNotEqual(res_tamp.returncode, 0)
        # 5. Concurrent runs on the SAME directory get isolated distinct remote destinations!
        dirs_log = self.tmp / "conc-dirs.txt"
        cmd_c = f"pwd >> {shlex.quote(str(dirs_log))}; sleep 0.2"
        p1 = subprocess.Popen(["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", str(self.project), "--", cmd_c],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.project)
        p2 = subprocess.Popen(["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", str(self.project), "--", cmd_c],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.project)
        _, e1 = p1.communicate(timeout=20)
        _, e2 = p2.communicate(timeout=20)
        self.assertEqual(p1.returncode, 0, e1)
        self.assertEqual(p2.returncode, 0, e2)
        seen_dirs = dirs_log.read_text().splitlines()
        self.assertEqual(len(seen_dirs), 2)
        self.assertEqual(len(set(seen_dirs)), 2)

    def test_boat_dev_handles_transport_tee_signal_release_failure_and_redacts_secrets(self):
        cfg = self.ondemand_cfg(graceSeconds=600, autoStop=True)
        self.links(boat="reachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        self.boat(state="running", now_ts=NOW, stops_in=3000)
        bd = self._write_boat_dev_stubs()
        env = self._boat_dev_env(cfg, bd)
        # 1. Command secret must NOT leak into persisted result summary/json!
        secret = "SUPER_SECRET_TOKEN_987654"
        res_sec = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", "none",
             "--", f"API_TOKEN={secret} echo clean-out"],
            capture_output=True, text=True, env=env, cwd=self.project,
        )
        self.assertEqual(res_sec.returncode, 0, res_sec.stderr)
        all_results_text = "\n".join(p.read_text() for p in (self.tmp / "state/results").glob("*.json"))
        self.assertNotIn(secret, all_results_text)
        # 2. SSH 255 -> interrupted + collection failed!
        (self.stub / "bd-ssh-255").touch()
        res_255 = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", "none", "--", "echo hi"],
            capture_output=True, text=True, env=dict(env, BOAT_DEV_WORK_ID="w-ssh255"), cwd=self.project,
        )
        (self.stub / "bd-ssh-255").unlink()
        self.assertEqual(res_255.returncode, 255)
        # 3. rsync failure -> interrupted + collection failed!
        (self.stub / "bd-rsync-fail").touch()
        res_rs = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", str(self.project), "--", "echo hi"],
            capture_output=True, text=True, env=dict(env, BOAT_DEV_WORK_ID="w-rsync"), cwd=self.project,
        )
        (self.stub / "bd-rsync-fail").unlink()
        self.assertNotEqual(res_rs.returncode, 0)
        # 4. tee failure -> interrupted + collection failed + non-zero exit!
        tee_bin = self.tmp / "bad-tee-bin"
        tee_bin.mkdir()
        (tee_bin / "tee").write_text("#!/bin/sh\nexit 1\n")
        (tee_bin / "tee").chmod(0o755)
        res_tee = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", "none", "--", "echo hi"],
            capture_output=True, text=True,
            env=dict(env, PATH=f"{tee_bin}:{env['PATH']}", BOAT_DEV_WORK_ID="w-tee"),
            cwd=self.project,
        )
        self.assertNotEqual(res_tee.returncode, 0)
        # 5. SIGTERM mid-run -> interrupted + collection failed!
        sig_marker = self.tmp / "sig-started"
        sig_proc = subprocess.Popen(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", "none",
             "--", f"touch {shlex.quote(str(sig_marker))}; sleep 10"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env=dict(env, BOAT_DEV_WORK_ID="w-sigterm"), cwd=self.project,
        )
        deadline = time.time() + 15
        while not sig_marker.exists() and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(sig_marker.exists(), "remote command never started before SIGTERM")
        sig_proc.terminate()
        sig_proc.communicate(timeout=10)
        self.assertEqual(sig_proc.returncode, 143)
        results = json.loads(self.cli("results", "--worker", "boat", "--limit", "20", "--json", config=cfg).stdout)
        by_wid = {r["workId"]: r for r in results if r.get("workId")}
        for wid in ("w-ssh255", "w-rsync", "w-tee", "w-sigterm"):
            self.assertEqual(by_wid[wid]["outcome"], "interrupted", wid)
            self.assertFalse(by_wid[wid]["collected"], wid)
        self._assert_release_failures_preserve_evidence(env)

    def _assert_release_failures_preserve_evidence(self, env):
        # 6. Release failure preserves local evidence file instead of deleting it and never prints raw output!
        fail_rel = self.tmp / "fail-release-t3w"
        fail_rel.write_text(
            f"#!/usr/bin/env bash\n"
            f"if [ \"$1\" = release ]; then echo 'RAW_RELEASE_ERR_SECRET_111' >&2; echo 'RAW_OUT_SECRET_222'; exit 1; fi\n"
            f"exec {shlex.quote(sys.executable)} {shlex.quote(str(SCRIPT))} \"$@\"\n"
        )
        fail_rel.chmod(0o755)
        res_relfail = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", "none", "--", "echo keep-my-evidence"],
            capture_output=True, text=True,
            env=dict(env, BOAT_DEV_T3_WORKERS=str(fail_rel), BOAT_DEV_WORK_ID="w-relfail"),
            cwd=self.project,
        )
        self.assertNotEqual(res_relfail.returncode, 0)
        self.assertNotIn("RAW_RELEASE_ERR_SECRET_111", res_relfail.stderr)
        self.assertNotIn("RAW_OUT_SECRET_222", res_relfail.stderr)
        m = re.search(r"preserved evidence at (\S+?)(?::|$)", res_relfail.stderr)
        self.assertIsNotNone(m, res_relfail.stderr)
        preserved = Path(m.group(1))
        self.assertTrue(preserved.is_file(), f"expected preserved file at {preserved}")
        self.assertEqual(preserved.stat().st_mode & 0o777, 0o600)
        self.assertIn("keep-my-evidence", preserved.read_text())
        preserved.unlink(missing_ok=True)

        # 7. Release returning 0 with collected:false OR malformed JSON must preserve private temp evidence, fail if cmd succeeded, and never print outputTail!
        for mode, payload, secret_tok, work_id in (
            ("unverified",
             '{"runId":"r1","collected":false,"collectionError":"collection I/O failed: disk full","outputTail":"TAIL_SECRET_333"}',
             "TAIL_SECRET_333", "w-colfalse"),
            ("malformed",
             "NOT_JSON_OUTPUT_SECRET_444",
             "NOT_JSON_OUTPUT_SECRET_444", "w-malformed"),
        ):
            stub_rel = self.tmp / f"rel-{mode}-t3w"
            stub_rel.write_text(
                f"#!/usr/bin/env bash\n"
                f"if [ \"$1\" = release ]; then printf '%s\\n' {shlex.quote(payload)}; exit 0; fi\n"
                f"exec {shlex.quote(sys.executable)} {shlex.quote(str(SCRIPT))} \"$@\"\n"
            )
            stub_rel.chmod(0o755)
            res_u = subprocess.run(
                ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", "none", "--", f"echo ev-{mode}"],
                capture_output=True, text=True,
                env=dict(env, BOAT_DEV_T3_WORKERS=str(stub_rel), BOAT_DEV_WORK_ID=work_id),
                cwd=self.project,
            )
            self.assertEqual(res_u.returncode, 1, f"{mode}: {res_u.stderr}")
            self.assertNotIn(secret_tok, res_u.stderr)
            mu = re.search(r"preserved evidence at (\S+?)(?::|$)", res_u.stderr)
            self.assertIsNotNone(mu, f"{mode}: {res_u.stderr}")
            ev_p = Path(mu.group(1))
            self.assertTrue(ev_p.is_file(), f"{mode}: expected preserved file at {ev_p}")
            self.assertEqual(ev_p.stat().st_mode & 0o777, 0o600)
            self.assertIn(f"ev-{mode}", ev_p.read_text())
            ev_p.unlink(missing_ok=True)

    def test_boat_dev_keeps_isolated_remote_outputs_and_reports_path(self):
        cfg = self.ondemand_cfg(graceSeconds=600, autoStop=True)
        self.links(boat="reachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        self.boat(state="running", now_ts=NOW, stops_in=3000)
        bd = self._write_boat_dev_stubs()
        env = self._boat_dev_env(cfg, bd)
        # 1. Build output (e.g. APK) stays intact in the isolated remote directory and path is reported!
        res_ok = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", str(self.project),
             "--", "mkdir -p build/outputs && echo apk-payload > build/outputs/app-release.apk"],
            capture_output=True, text=True, env=dict(env, BOAT_DEV_WORK_ID="w-apk"), cwd=self.project,
        )
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
        m_ok = re.search(r"boat-dev: remote workspace: boat-worker:~/(\S+)", res_ok.stderr)
        self.assertIsNotNone(m_ok, res_ok.stderr)
        remote_rel = m_ok.group(1)
        apk_path = self.stub / "remote" / remote_rel / "build/outputs/app-release.apk"
        self.assertTrue(apk_path.is_file(), f"expected APK preserved at {apk_path}")
        self.assertEqual(apk_path.read_text(), "apk-payload\n")
        # Offline results summary also records the remote path.
        results = json.loads(self.cli("results", "--worker", "boat", "--limit", "5", "--json", config=cfg).stdout)
        rec_apk = next(r for r in results if r.get("workId") == "w-apk")
        self.assertIn(f"~/{remote_rel}", rec_apk.get("summary") or "")
        # 2. Failed transfer (rsync error) STILL reports the unique remote path for recovery!
        (self.stub / "bd-rsync-fail").touch()
        res_fail = subprocess.run(
            ["bash", str(BOAT_DEV_SCRIPT), "run", "--backend", "ssh", "--dir", str(self.project), "--", "true"],
            capture_output=True, text=True, env=dict(env, BOAT_DEV_WORK_ID="w-rsync-path"), cwd=self.project,
        )
        (self.stub / "bd-rsync-fail").unlink()
        self.assertNotEqual(res_fail.returncode, 0)
        m_fail = re.search(r"boat-dev: remote workspace: boat-worker:~/(\S+)", res_fail.stderr)
        self.assertIsNotNone(m_fail, res_fail.stderr)
        self.assertNotEqual(m_fail.group(1), remote_rel)

    def test_auto_stop_switch_can_be_disabled_reversibly(self):
        cfg = self.ondemand_cfg(graceSeconds=60, autoStop=False)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq = self.cli("acquire", "boat", "--purpose", "build", "--pid", str(os.getpid()),
                       "--json", config=cfg, now_ts=NOW)
        ev = self.tmp / "ok.log"
        ev.write_text("ok\n")
        self.cli("release", "boat", "--lease", json.loads(acq.stdout)["leaseId"], "--status", "success",
                 "--evidence", str(ev), "--collected", "--json", config=cfg, now_ts=NOW + 10)
        self.threads("completed")
        self.boat(state="running", now_ts=NOW + 20, stops_in=3000)
        self.cli("guard", config=cfg, now_ts=NOW + 20)
        self.boat(state="running", now_ts=NOW + 500, stops_in=2500)
        self.cli("guard", config=cfg, now_ts=NOW + 500)
        self.assertEqual(self.read("stopped"), "")

    def test_only_plain_boat_reads_and_resume(self):
        source = SCRIPT.read_text()
        # Only safe Boat lifecycle commands are permitted; never delete, new, --no-auto-stop, or stop --force.
        self.assertEqual(set(re.findall(r'\[BOAT, "([a-z-]+)"', source)),
                         {"info", "limits", "resume", "exec", "extend", "stop"})
        self.assertNotIn("no-auto-stop", source)
        self.assertNotIn('"--force"', source)


def remote_template(name):
    """Read one remote script template from the CLI without running it."""
    source, scope = SCRIPT.read_text(), {}
    start = source.index(f"{name} = (")
    exec(source[start:source.index("\n)\n", start) + 3], scope)
    return scope[name]


if __name__ == "__main__":
    unittest.main()
