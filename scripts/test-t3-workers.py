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
        # Verify blocked results are persisted locally and never labeled success.
        results = json.loads(self.cli("results", "--worker", "boat", "--json", config=cfg).stdout)
        self.assertTrue(any(r["workId"] == "w-timeout" and r["outcome"] == "blocked" for r in results))
        self.assertTrue(any(r["workId"] == "w-wrong-url" and r["outcome"] == "blocked" for r in results))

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
        cfg = self.ondemand_cfg(maxSessionSeconds=7200, warnBeforeCeilingSeconds=1800, extendBelowSeconds=900)
        self.links(boat="unreachable", mini=None, boat_urls=["https://t3-boat-vm.example"])
        acq = self.cli("acquire", "boat", "--purpose", "long-job", "--pid", str(os.getpid()), "--json",
                       config=cfg, now_ts=NOW)
        self.assertEqual(acq.returncode, 0, acq.stderr)
        lease_id = json.loads(acq.stdout)["leaseId"]
        self.threads("running")
        # At t=+3000s (stops in 600s, ceiling in 4200s): extends cleanly within ceiling!
        self.boat(state="running", now_ts=NOW + 3000, stops_in=600)
        self.cli("heartbeat", "boat", "--lease", lease_id, "--json", config=cfg, now_ts=NOW + 3000)
        g1 = self.cli("guard", config=cfg, now_ts=NOW + 3000)
        self.assertEqual(g1.returncode, 0, g1.stderr)
        self.assertIn("--ttl 3600", self.read("extended"))
        # At t=+5600s (1600s before 7200s ceiling -> inside 1800s warn window): emits pre-limit warning!
        self.boat(state="running", now_ts=NOW + 5600, stops_in=1500)
        self.cli("heartbeat", "boat", "--lease", lease_id, "--json", config=cfg, now_ts=NOW + 5600)
        g2 = self.cli("guard", config=cfg, now_ts=NOW + 5600)
        self.assertIn("ceiling", g2.stderr.lower())
        # At t=+7200s (at ceiling, stops in 300s): REFUSES extension even though active!
        (self.stub / "extended").unlink()
        self.boat(state="running", now_ts=NOW + 7200, stops_in=300)
        self.cli("heartbeat", "boat", "--lease", lease_id, "--json", config=cfg, now_ts=NOW + 7200)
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
        g_stop = self.cli("guard", config=cfg, now_ts=NOW + 2100)
        self.assertIn("manual stop", g_stop.stderr.lower())
        # Next automatic acquire must be blocked instead of fighting the user!
        blocked = self.cli("acquire", "boat", "--purpose", "fight-user", "--pid", str(os.getpid()),
                           "--json", config=cfg, now_ts=NOW + 2150)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertEqual(json.loads(blocked.stdout)["outcome"], "blocked")
        self.assertIn("manual stop", json.loads(blocked.stdout)["reason"].lower())
        # Explicit --clear-manual-stop resumes cleanly when authorized.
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
