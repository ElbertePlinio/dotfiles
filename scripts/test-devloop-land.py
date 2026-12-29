"""Deterministic simulation + real bare-Git CAS/revert/recovery tests for devloop-land."""
import json
import os
import runpy
import subprocess as sp
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Args

LAND_PATH = Path(__file__).parents[1] / "dot_local/bin/executable_devloop-land"
land = runpy.run_path(str(LAND_PATH))


def git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@example.com",
           "GIT_CONFIG_NOSYSTEM": "1"}
    proc = sp.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


class DevloopLandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        self.bare = self.root / "remote.git"
        self.work = self.root / "work"
        self.bare.mkdir()
        git(self.bare, "init", "--bare", "-b", "main")
        git(self.root, "clone", str(self.bare), str(self.work))
        (self.work / "README.md").write_text("init\n")
        git(self.work, "add", "README.md")
        git(self.work, "commit", "-m", "chore: init")
        git(self.work, "push", "origin", "main")

    def make_commit(self, branch, rel_path, content, msg):
        git(self.work, "checkout", "-B", branch, "origin/main")
        full = self.work / rel_path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content)
        git(self.work, "add", rel_path)
        git(self.work, "commit", "-m", msg)
        sha = git(self.work, "rev-parse", "HEAD")
        git(self.work, "checkout", "main")
        return sha

    def test_deterministic_simulation_1000_seeds(self):
        stats = land["run_deterministic_simulation"](1000)
        self.assertEqual(stats["invariant_violations"], 0)
        self.assertGreater(stats["landed"], 500)
        self.assertGreater(stats["bounced"], 50)
        self.assertGreater(stats["auto_reverts"], 10)
        self.assertGreater(stats["lane_freezes"], 5)

    def test_path_classifier_never_downgrades_and_detects_gates(self):
        c1 = land["classify_diff"](["docs/a.md", "app/l10n/en.arb"], requested_tier="T0")
        self.assertEqual((c1["tier"], c1["core_solo"]), ("T0", False))
        # Escalation allowed
        c2 = land["classify_diff"](["docs/a.md"], requested_tier="T2")
        self.assertEqual((c2["tier"], c2["core_solo"]), ("T2", True))
        # Downgrade refused
        c3 = land["classify_diff"](["supabase/migrations/0010_init.sql"], requested_tier="T0")
        self.assertEqual((c3["tier"], c3["core_solo"], c3["touches_state"]), ("T2", True, True))
        # Loosened gate detected (dot-prefixed root files must not be stripped!)
        for gate_file in (".pickcheck.json", ".github/workflows/ci.yml", ".gitleaks.toml", "design-system.json"):
            cg = land["classify_diff"]([gate_file], requested_tier="T0")
            self.assertTrue(cg["loosened_gate"] and cg["core_solo"], f"missed gate file: {gate_file}")
        # macOS path flagged
        c5 = land["classify_diff"](["macos/Runner/AppDelegate.swift"])
        self.assertTrue(c5["requires_macos"])

    def test_crash_recovery_after_push_is_idempotent(self):
        s1 = self.make_commit("rec1", "pkg/r.py", "r = 1\n", "feat: recover")
        # Push directly to remote main as if crash happened right after CAS push
        git(self.work, "push", "origin", f"{s1}:refs/heads/main")
        conn = land["connect_db"](self.state)
        self.addCleanup(conn.close)
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, target_base, target_sha, created_at, updated_at)
               VALUES ('rec-1', 'ElbertePlinio/demo', 'main', 'direct-cas', ?, 'refs/land/rec-1', 'feat: recover', 'T1', 0, 0, 0, 0, '["pkg/r.py"]', '{}', 10, 'publishing', '0000000000000000000000000000000000000000', ?, 1.0, 1.0)""",
            (s1, s1),
        )
        conn.commit()
        count = land["recover_publishing"](conn, "ElbertePlinio/demo", "main", str(self.work), "origin", state_dir=self.state)
        self.assertEqual(count, 1)
        row = conn.execute("SELECT status, landed_sha FROM items WHERE id = 'rec-1'").fetchone()
        self.assertEqual((row["status"], row["landed_sha"]), ("landed", s1))

    def test_real_git_speculative_partial_land_and_cas_collision(self):
        s1 = self.make_commit("f1", "pkg1/a.py", "a = 1\n", "feat: add a")
        s2 = self.make_commit("f2", "pkg2/b.py", "b = 2\n", "feat: add b")
        s3 = self.make_commit("f3", "pkg3/c.py", "BROKEN\n", "feat: add c")

        conn = land["connect_db"](self.state)
        self.addCleanup(conn.close)
        # Seed rolling failure rate into speculative band (15% = 3 fails / 20)
        for i in range(20):
            conn.execute(
                "INSERT INTO outcomes (repo, item_id, outcome, strategy, duration_s, recorded_at) VALUES (?, ?, ?, 'batch', 1.0, 1.0)",
                ("ElbertePlinio/demo", f"old-{i}", "bounced" if i < 3 else "landed"),
            )
        for idx, (sha, path, msg) in enumerate([(s1, "pkg1/a.py", "feat: add a"),
                                                (s2, "pkg2/b.py", "feat: add b"),
                                                (s3, "pkg3/c.py", "feat: add c")]):
            conn.execute(
                """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
                   loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, created_at, updated_at)
                   VALUES (?, 'ElbertePlinio/demo', 'main', 'direct-cas', ?, ?, ?, 'T1', 0, 0, 0, 0, ?, ?, 10, 'queued', ?, ?)""",
                (f"it-{idx}", sha, f"refs/land/it-{idx}", msg, json.dumps([path]),
                 json.dumps({"verdict": "approve", "families": 1}), 100.0 + idx, 100.0 + idx),
            )
        conn.commit()

        policy = dict(mode="direct-cas", base="main", remote="origin", checkout=str(self.work),
                      tier1_workflows=["check.yml"], tier2_workflows=[], t0_review="single",
                      max_batch=3, direct_t2=False, auto_revert_tier2=True)

        def verifier(base_sha, subset, chain):
            if any(it["id"] == "it-2" for it in subset):
                return False, "unit test failed in pkg3/c.py", False
            return True, "", False

        res = land["drain_direct_cas"](conn, "ElbertePlinio/demo", policy, verifier, state_dir=self.state)
        self.assertEqual(res["strategy"], "speculative")
        self.assertEqual(res["landed"], ["it-0", "it-1"])
        self.assertEqual(res["bounced"], ["it-2"])

        # Verify remote main has linear history (no merge commits) with a.py and b.py, NOT c.py.
        git(self.work, "fetch", "origin", "main")
        files = set(git(self.work, "ls-tree", "-r", "--name-only", "origin/main").splitlines())
        self.assertIn("pkg1/a.py", files)
        self.assertIn("pkg2/b.py", files)
        self.assertNotIn("pkg3/c.py", files)
        parents = git(self.work, "rev-list", "--parents", "-n", "1", "origin/main").split()
        self.assertEqual(len(parents), 2)  # strictly linear, 1 parent

        # Verify hash-chained ledger integrity
        entries = land["verify_ledger"](self.state)
        self.assertEqual(entries, 3)  # 1 bounced + 2 landed

        # Now inject concurrent external writer moving main during verification -> CAS rejects cleanly!
        s4 = self.make_commit("f4", "pkg4/d.py", "d = 4\n", "feat: add d")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, created_at, updated_at)
               VALUES ('it-4', 'ElbertePlinio/demo', 'main', 'direct-cas', ?, 'refs/land/it-4', 'feat: add d', 'T1', 0, 0, 0, 0, ?, ?, 10, 'queued', 200.0, 200.0)""",
            (s4, json.dumps(["pkg4/d.py"]), json.dumps({"verdict": "approve", "families": 1})),
        )
        conn.commit()

        def racing_verifier(base_sha, subset, chain):
            # External writer pushes a commit while CI runs!
            other = self.root / "other"
            git(self.root, "clone", str(self.bare), str(other))
            (other / "external.txt").write_text("hi\n")
            git(other, "add", "external.txt")
            git(other, "commit", "-m", "chore: external push")
            git(other, "push", "origin", "main")
            return True, "", False

        res_race = land["drain_direct_cas"](conn, "ElbertePlinio/demo", policy, racing_verifier, state_dir=self.state)
        self.assertEqual(res_race["action"], "cas_retry")
        row4 = conn.execute("SELECT status FROM items WHERE id = 'it-4'").fetchone()
        self.assertEqual(row4["status"], "queued")

    def test_duplicate_migration_and_tier2_auto_revert_vs_t2_freeze(self):
        # 1. Duplicate migration caught mechanically on composition
        m1 = self.make_commit("m1", "supabase/migrations/0370_a.sql", "select 1;\n", "feat: mig a")
        m2 = self.make_commit("m2", "supabase/migrations/0370_b.sql", "select 2;\n", "feat: mig b")
        base_sha = git(self.work, "rev-parse", "origin/main")
        with self.assertRaisesRegex(ValueError, "duplicate migration sequence"):
            land["compose_linear_chain"](
                self.work, base_sha,
                [dict(id="m1", head_sha=m1, intent="mig a"), dict(id="m2", head_sha=m2, intent="mig b")],
            )

        # 2. Tier-2 failure on safe T1 queues auto-revert; on T2/state freezes lane
        conn = land["connect_db"](self.state)
        self.addCleanup(conn.close)
        s_t1 = self.make_commit("t1", "src/x.py", "x = 1\n", "feat: x")
        git(self.work, "push", "origin", f"{s_t1}:refs/heads/main")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, landed_sha, created_at, updated_at)
               VALUES ('t1-item', 'ElbertePlinio/demo', 'main', 'direct-cas', ?, 'refs/land/t1', 'feat: x', 'T1', 0, 0, 0, 0, '["src/x.py"]', '{}', 10, 'landed', ?, 1.0, 1.0)""",
            (s_t1, s_t1),
        )
        conn.commit()
        policy = dict(mode="direct-cas", base="main", remote="origin", checkout=str(self.work),
                      tier1_workflows=["check.yml"], tier2_workflows=["app.yml"], auto_revert_tier2=True)
        out = land["handle_tier2_result"](conn, "ElbertePlinio/demo", "main", s_t1, [], [], False, policy, state_dir=self.state)
        self.assertEqual(out["action"], "auto_revert_queued")

        # T2 state commit freezes lane instead of reverting
        s_t2 = self.make_commit("t2", "supabase/migrations/0371_ok.sql", "select 1;\n", "feat: mig")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, landed_sha, created_at, updated_at)
               VALUES ('t2-item', 'ElbertePlinio/demo', 'main', 'direct-cas', ?, 'refs/land/t2', 'feat: mig', 'T2', 1, 0, 1, 0, '["supabase/migrations/0371_ok.sql"]', '{}', 10, 'landed', ?, 2.0, 2.0)""",
            (s_t2, s_t2),
        )
        conn.commit()
        out2 = land["handle_tier2_result"](conn, "ElbertePlinio/demo", "main", s_t2, [], [], False, policy, state_dir=self.state)
        self.assertEqual(out2["action"], "frozen")
        lane = conn.execute("SELECT paused FROM lanes WHERE repo = 'ElbertePlinio/demo'").fetchone()
        self.assertEqual(lane["paused"], 1)


if __name__ == "__main__":
    unittest.main()
