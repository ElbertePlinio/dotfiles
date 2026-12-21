"""Exercise routing on local fixtures without a provider or an account."""
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "dot_local/bin/executable_agent-route"
route = runpy.run_path(str(SCRIPT))
rank, usage = route["rank"], route["usage"]


class Routes(unittest.TestCase):
    def test_cli_scope_and_contracts(self):
        with tempfile.TemporaryDirectory() as tmp:
            # macOS exposes its temporary directory through a symlink.
            tmp = str(Path(tmp).resolve())

            def invoke(*args, cwd=tmp):
                return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd,
                                      capture_output=True, env={"HOME": tmp})
            denied = invoke("code")
            self.assertNotEqual(denied.returncode, 0)
            self.assertFalse(denied.stdout)
            repo = Path(tmp)/"Projects"/"Personal"/"app"
            repo.mkdir(parents=True)
            (repo/"link").symlink_to(tmp)
            self.assertNotEqual(invoke("code", "--project", str(repo/"link")).returncode, 0)
            self.assertEqual(json.loads(invoke("code", "--budget", "google").stdout),
                             {"weekly": None, "session": None})
            self.assertEqual(json.loads(invoke("bounded", cwd=repo).stdout),
                             {"instanceId":"claudeAgent","model":"claude-sonnet-5-5","options":{"effort":"low"}})
            child = invoke("triage", "--child", "--lead", "openai", "--project", str(repo))
            self.assertEqual(json.loads(child.stdout),
                             {"providerInstanceId":"codex","model":"gpt-6-luna","options":{"reasoningEffort":"low"}})
            self.assertIn(b"unknown",child.stderr)
            self.assertEqual({j:e for j,(e,_) in route["JOBS"].items()}, {
                "code":"medium","triage":"low","bounded":"low","visual":"medium","research":"medium",
                "diagnose":"high","critical":"high","review":"medium","visual-review":"medium"})

    def test_release_and_balance(self):
        caps = route["budget"]("code","openai",{168:(0.81,1-12/168),5:(0.71,0.9)})
        self.assertAlmostEqual(caps["weekly"]["cap"],0.9)
        self.assertAlmostEqual(caps["session"]["cap"],0.775)
        self.assertAlmostEqual(caps["session"]["remainingHours"],0.5)
        self.assertNotIn("astra",rank("code",{"openai":{168:(0.81,0.3)}}))
        self.assertEqual(rank("code",{"openai":{168:(0.27,0.2)}})[0],"astra")
        self.assertEqual(rank("code",{"openai":{168:(0.78,0.86)},"anthropic":{168:(0.05,0.8)}})[0],"opus")
        self.assertEqual({rank("code",{},rotation=i)[0] for i in range(3)},{"astra","opus","neon"})

    def test_child_affinity_only_with_capacity_and_fit(self):
        for family, worker in [("google", "helium"), ("anthropic", "haiku"), ("openai", "luna")]:
            self.assertEqual(rank("triage", {}, lead=family)[0], worker)
            self.assertNotIn(worker, rank("triage", {family: {168: (0.9, 0.2)}}, lead=family))
        self.assertNotIn("luna", rank("triage", {}))
        self.assertEqual(rank("bounded", {}, lead="anthropic")[0], "sonnet")
        self.assertEqual(rank("triage", {}, skip=["luna"], lead="openai")[0], "haiku")
        self.assertEqual(rank("review", {}, ["openai"], lead="anthropic"), ["neon", "opus"])
        self.assertEqual(rank("code", {"openai": {168: (0.58, 0.1)}}, lead="openai")[0], "opus")

    def test_meter_quality_then_affinity_then_fit(self):
        live = {"openai": {168: (0.28, 0.5)}, "anthropic": {168: (0.31, 0.5)},
                "google": {168: (0.092, 0.5)}}
        for job, expected in (("bounded", "sonnet"), ("triage", "haiku"), ("research", "neon"),
                              ("visual", "neon"), ("critical", "astra"), ("diagnose", "astra")):
            self.assertEqual(rank(job, live)[0], expected)
        self.assertEqual({rank("code", live, rotation=i)[0] for i in range(3)},
                         {"astra", "opus", "neon"})
        self.assertEqual(rank("triage", live, lead="openai")[0], "luna")
        del live["openai"]
        self.assertNotEqual(rank("triage", live, lead="openai")[0], "luna")

    def test_independence(self):
        with self.assertRaises(ValueError):
            rank("review", {})
        self.assertEqual(rank("review", {}, ["openai"])[0], "neon")
        self.assertEqual(rank("visual-review", {}, ["google"])[0], "astra")
        self.assertEqual(rank("review", {}, ["openai", "anthropic"]), ["neon"])
        self.assertFalse(rank("review", {}, list(route["PROVIDERS"])))
        self.assertFalse(rank("review", {}, ["openai", "google"], ["opus"]))

    def test_capacity(self):
        self.assertEqual(rank("code", {"openai": {168: (0.68, 0.2)}})[0], "opus")
        self.assertEqual(rank("code", {"openai": {168: (0.68, 0.8)}})[0], "astra")
        self.assertNotIn("astra", rank("code", {"openai": {5: (0.7, 0.9)}}))
        self.assertNotIn("haiku", rank("triage", {"anthropic": {168: (0.8, 0.7)}}))
        self.assertIn("opus", rank("critical", {"anthropic": {168: (0.8, 0.7)}}))
        self.assertFalse(rank("critical", {k: {5: (1, 0.2)} for k in route["PROVIDERS"]}))

    def test_private_stale_ambiguous_or_malformed_samples(self):
        # Use an exact millisecond so a float round trip cannot put the sample in the future.
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        limits = [{"label": "Weekly (7-day)", "percent": 0.25,
                   "resetsAt": (now + timedelta(days=3.5)).isoformat()}]
        sample = {"schemaVersion":1, "id":"agy", "ready":True, "limitsStale":False,
                  "limitsFetchedAt":now.timestamp()*1000, "limits":limits}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            f = folder / "agy.json"
            f.write_text(json.dumps(sample))
            self.assertEqual(usage(folder, "agy", now), {168: (0.25, 0.5)})
            self.assertFalse(usage(folder, "agy", now + timedelta(minutes=16)))
            self.assertFalse(usage(folder, "agy", now - timedelta(seconds=1)))
            for value in (True, 1.01, None, -0.1, "0.5"):
                limits[0]["percent"] = value
                f.write_text(json.dumps(sample))
                self.assertFalse(usage(folder, "agy", now))
            limits[0]["percent"] = 0.6
            # Another fresh account cannot replace an expired default reading.
            (folder / "agy-limits-other.json").write_text(json.dumps(sample))
            for override in ({"accounts":[{},{}]}, {"limitsFetchedAt":1}, {"limitsStale":True},
                             {"ready":False}, {"id":"other"}, {"schemaVersion":2}):
                f.write_text(json.dumps({**sample, **override}))
                self.assertFalse(usage(folder, "agy", now))
            f.write_text("{")
            self.assertFalse(usage(folder, "agy", now))
            limits[0]["resetsAt"] = now.isoformat()
            f.write_text(json.dumps(sample))
            self.assertFalse(usage(folder, "agy", now))

            limits[0].update(label="Session (5-hour)",resetsAt=(now+timedelta(hours=5,seconds=30)).isoformat())
            f.write_text(json.dumps(sample))
            self.assertEqual(usage(folder,"agy",now),{5:(0.6,0.0)})


if __name__ == "__main__":
    unittest.main()
