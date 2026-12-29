"""Exercise real SQLite projections with disposable metadata and no T3 account."""
import json
import runpy
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
metrics = runpy.run_path(str(ROOT / "dot_local/bin/executable_agent-metrics"))
NOW = metrics["instant"]("2026-12-19T15:00:00Z")
START = "2026-12-12T02:00:00Z"
LINK = "2026-12-12T02:45:00Z"
MERGE = "2026-12-12T03:00:00Z"
V2 = "orchestration_v2_projection_"


def pr(number=7, source="created", branch="fix/test", merged=MERGE):
    return {"host": "github.com", "repository": "Pickforge/example", "number": number,
            "linkedAt": LINK, "source": source, "snapshot": {
                "author": {"login": "ElbertePlinio"}, "mergedAt": merged, "headBranch": branch}}


class MetricsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.path = self.home / ".t3/userdata/statev2.sqlite"
        self.path.parent.mkdir(parents=True)
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.executescript(f"""
          PRAGMA journal_mode=WAL;
          CREATE TABLE projection_projects(project_id, workspace_root);
          CREATE TABLE {V2}threads(thread_id, project_id, created_at, payload_json);
          CREATE TABLE {V2}runs(run_id, thread_id, requested_at, provider_instance_id, ordinal);
          CREATE TABLE {V2}nodes(node_id, run_id);
          CREATE TABLE {V2}runtime_requests(runtime_request_id, thread_id, node_id, kind, status,
                                          resolved_at, payload_json);
        """)
        self.db.executemany("INSERT INTO projection_projects VALUES (?,?)", [
            (1, str(self.home / "Projects/Personal/test")), (2, str(self.home / "Projects/PersonalElse"))])

    def thread(self, key, provider, prs, project=1, parent=None, created=START):
        payload = {"lineage": {"rootThreadId": parent or key,
                               "relationshipToParent": "subagent" if parent else None},
                   "pullRequests": prs}
        self.db.execute(f"INSERT INTO {V2}threads VALUES (?,?,?,?)", (key, project, created, json.dumps(payload)))
        self.db.execute(f"INSERT INTO {V2}runs VALUES (?,?,?,?,1)", (key, key, created, provider))
        self.db.execute(f"INSERT INTO {V2}nodes VALUES (?,?)", (key, key))

    def result(self):
        return metrics["collect"](self.home, NOW)

    def test_ownership_and_elapsed_time_at_week_boundary(self):
        self.thread("lead", "claudeAgent", [])
        self.thread("worker", "claudeAgent", [pr()], parent="lead")
        self.thread("duplicate", "antigravity", [pr(source="agent")])
        self.thread("inherited", "codex", [pr(8)], parent="lead", created=MERGE)
        self.db.execute(f"INSERT INTO {V2}runs VALUES ('lead2','lead','2026-12-12T02:00:00.500Z','codex',2)")
        self.db.execute(f"INSERT INTO {V2}runs VALUES ('later','lead',?,'antigravity',3)", (MERGE,))
        result = self.result()
        self.assertEqual(result["current"]["accepted"], {"OpenAI": 1, "Anthropic": 0, "Google": 0})
        self.assertEqual(result["current"]["lead_to_merge"], {"n": 1, "median_seconds": 3600})
        self.assertEqual(result["current"]["link_to_merge"]["median_seconds"], 900)
        self.assertEqual(result["previous"]["lead_to_merge"], {"n": 0, "median_seconds": None})

    def test_no_fallback_across_accounts_or_workspaces(self):
        self.thread("team", "claudeAgent_custom", [pr()])
        self.thread("outside", "codex", [pr(9)], project=2)
        self.thread("other", "codex", [pr(source="agent"), pr(9, "agent"), pr(10, branch="release/app-v2")])
        self.assertEqual(sum(self.result()["current"]["accepted"].values()), 0)

    def test_linked_workspace_and_incomplete_history(self):
        (self.home / "Projects").symlink_to(self.home / "actual", target_is_directory=True)
        self.db.execute("INSERT INTO projection_projects VALUES (3,'Projects/Personal/relative')")
        self.thread("relative", "codex", [pr(8)], project=3)
        self.thread("valid", "antigravity", [pr()])
        self.thread("uncertain", "codex", [pr(9)])
        self.db.execute(f"INSERT INTO {V2}runs VALUES ('bad','uncertain',NULL,'claudeAgent_other',2)")
        self.assertEqual(self.result()["current"]["accepted"], {"OpenAI": 0, "Anthropic": 0, "Google": 1})

    def test_multiple_deliveries_and_incomplete_day(self):
        self.thread("multi", "antigravity", [pr(), pr(8, merged="2026-12-12T02:59:59Z"),
                                            pr(9, merged="2026-12-19T03:00:00Z")])
        result = self.result()
        for window in ("current", "previous"):
            self.assertEqual(result[window]["accepted"]["Google"], 1)
            self.assertIsNone(result[window]["lead_to_merge"]["median_seconds"])

    def test_review_observations_are_private_and_deduplicated(self):
        self.thread("owner", "codex", [pr()])
        record = metrics["record_review"]
        sha = "a" * 40
        row = dict(tier="T2", current_tier="T1", proposed_tier="T2", merged_at=MERGE, rounds=2, seconds=25, notes="private",
                   confirmed={"antigravity": [1, 1, 2], "claudeAgent": [2, 3]})
        record(self.home, sha, row)
        self.assertEqual(self.result()["current"]["reviews"]["T2"]["observed"], 0)
        record(self.home, sha, regression=True)
        record(self.home, sha, dict(row, merged_at="2026-12-12T00:00:00-03:00"))
        sample = self.result()["current"]["reviews"]["T2"]
        self.assertEqual((sample["deliveries"], sample["confirmed"], sample["extra_rounds"]), (1, 3, 1))
        self.assertEqual((sample["observed"], sample["regressions"]), (1, 1))
        self.assertEqual(sample["exclusive"], {"Anthropic": 1, "OpenAI": 0, "Google": 1})
        self.assertEqual(sample["time"]["median_seconds"], 25)
        self.assertEqual(sample["comparison"], {"T1->T2": 1})
        self.assertNotIn("private", next((self.home / ".local/state/agent-metrics").glob("review-*")).read_text())
        with self.assertRaises(ValueError):
            record(self.home, sha, dict(row, seconds=10))
        with self.assertRaises(ValueError):
            record(self.home, sha, regression=False)

    def test_resolved_questions_and_private_output(self):
        self.thread("open", "claudeAgent", [])
        self.thread("custom", "claudeAgent_other", [])
        cases = [("open", "user_input", "resolved"), ("open", "command", "resolved"),
                 ("open", "user_input", "cancelled"), ("custom", "user_input", "resolved")]
        for i, (key, kind, status) in enumerate(cases):
            self.db.execute(f"INSERT INTO {V2}runtime_requests VALUES (?,?,?,?,?,?,?)",
                            (i, key, key, kind, status, MERGE, '{"answers":{"x":"private","y":"private"}}'))
        result = self.result()
        self.assertEqual(result["current"]["answered"], 1)
        metrics["save"](self.home, result)
        state = self.home / ".local/state/agent-metrics"
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)
        for path in state.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("private", path.read_text())
        self.db.execute(f"DROP TABLE {V2}nodes")
        with self.assertRaises(sqlite3.OperationalError):
            metrics["save"](self.home, self.result())
        self.assertEqual(json.loads((state / "2026-12-19.json").read_text()), result)


if __name__ == "__main__":
    unittest.main()
