"""Deterministic simulation + real bare-Git CAS/bisect/interaction/revert/recovery tests for devloop-land."""
import json
import os
import runpy
import sqlite3
import subprocess as sp
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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

    def test_deterministic_simulation_1000_seeds_with_interactions(self):
        stats = land["run_deterministic_simulation"](1000)
        self.assertEqual(stats["invariant_violations"], 0)
        self.assertGreater(stats["landed"], 500)
        self.assertGreater(stats["bounced"], 50)
        self.assertGreater(stats["interaction_catches"], 10)
        self.assertGreater(stats["lane_freezes"], 1)

    def test_path_classifier_gates_goals_principles_renames_and_macos(self):
        c1 = land["classify_diff"](["docs/notes.md", "app/l10n/en.arb"], requested_tier="T0")
        self.assertEqual((c1["tier"], c1["core_solo"], c1["loosened_gate"]), ("T0", False, False))
        # Goals, principles, AGENTS.md, gates ALWAYS override T0 allowlist!
        for gate_file in (".pickcheck.json", ".github/workflows/ci.yml", ".gitleaks.toml",
                          "design-system.json", "docs/goals.md", "docs/principles.md", "AGENTS.md", "RELEASING.md"):
            cg = land["classify_diff"]([gate_file], requested_tier="T0")
            self.assertEqual(cg["tier"], "T2", f"failed T2 on {gate_file}")
            self.assertTrue(cg["loosened_gate"] and cg["core_solo"], f"missed gate file: {gate_file}")
        # Rename of workflow to docs/ must preserve source path via --no-renames!
        git(self.work, "checkout", "-B", "ren-test", "origin/main")
        (self.work / ".github/workflows").mkdir(parents=True, exist_ok=True)
        (self.work / ".github/workflows/check.yml").write_text("name: c\n")
        git(self.work, "add", ".github/workflows/check.yml")
        git(self.work, "commit", "-m", "chore: add wf")
        base_wf = git(self.work, "rev-parse", "HEAD")
        (self.work / "docs").mkdir(exist_ok=True)
        git(self.work, "mv", ".github/workflows/check.yml", "docs/moved.yml")
        git(self.work, "commit", "-m", "chore: move wf")
        head_wf = git(self.work, "rev-parse", "HEAD")
        paths = land["diff_paths_no_renames"](self.work, base_wf, head_wf)
        self.assertIn(".github/workflows/check.yml", paths)
        self.assertTrue(land["classify_diff"](paths, requested_tier="T0")["loosened_gate"])
        git(self.work, "checkout", "main")

        # macOS receipt guard rejects Linux-only receipt even when mac_fallback=False!
        with self.assertRaisesRegex(ValueError, "native macOS"):
            land["check_receipt_invariants"](
                [{"workflow": "check.yml", "state": "success", "platform": "linux", "mac_fallback": False}],
                ["check.yml"], requires_macos=True,
            )

    def test_bisect_verifies_combined_ac_and_rejects_untested_interaction(self):
        # ABC fails, A passes, BC fails on B, C passes, AND A+C fails due to interaction!
        items = [{"id": "A"}, {"id": "B"}, {"id": "C"}]
        tested = []

        def verifier(subset):
            ids = tuple(x["id"] for x in subset)
            tested.append(ids)
            if "B" in ids or ("A" in ids and "C" in ids):
                return False, "fail", False, [], []
            return True, "", False, [(x["id"], "a" * 40, "b" * 40) for x in subset], [{"workflow": "check.yml", "state": "success"}]

        # Verify bisect_group handles 6-tuple and rejects untested A+C interaction
        clean, vchain, _, bounced, infra_f, deferred = land["bisect_group"](items, verifier)
        self.assertEqual([x["id"] for x in clean], ["A"])
        self.assertEqual([x["id"] for x, _ in bounced], ["B"])
        self.assertEqual([x["id"] for x in deferred], ["C"])
        self.assertEqual(infra_f, [])
        self.assertIn(("A", "C"), tested)

        # Verify mandatory author_family on review receipt!
        rec_path = self.root / "bad-receipt.json"
        rec_path.write_text(json.dumps({"head_sha": "a" * 40, "verdict": "approve", "reviewers": [{"family": "openai", "verdict": "approve"}]}))
        with self.assertRaisesRegex(ValueError, "author_family"):
            land["load_review_receipt"](str(rec_path), "a" * 40)

    def test_review_floor_and_lesson_observation(self):
        plan = land["review_plan"]
        policy = {"review_policy": "evidence", "t0_review": "mechanical-only"}
        paths = ["lib/search/controller.dart", ".agents/lessons/core.md"]
        comparison = plan(paths, None, {})
        self.assertEqual((comparison["tier"], comparison["proposed_tier"]), ("T2", "T1"))
        live = plan(paths, None, policy)
        self.assertEqual((live["tier"], live["reviewers"], live["owner_required"]), ("T1", 1, True))
        for path in [".agents/lessons/checks.json", ".agents/lessons/AGENTS.md",
                     "server/db/queries.go", "src/auth.ts", "src/authorization.ts", "src/payments.ts", "api/openapi.yaml", "lib/storage/cache.dart"]:
            self.assertEqual(plan([*paths, path], "T0", policy)["tier"], "T2", path)
        self.assertEqual(plan(paths, "T2", policy)["reviewers"], 2)
        self.assertEqual(plan(["lib/theme/controller.dart"], None, policy)["reviewers"], 1)
        for doc in ("README.md", "docs/auth.md", "docs/stripe-setup.md"):
            self.assertEqual(plan([doc], None, policy)["reviewers"], 0)

        item = dict(tier="T0", review={"families": 0})
        with self.assertRaisesRegex(ValueError, "independent"):
            land["recheck_item"](["README.md"], item, {"t0_review": "single"})
        with self.assertRaisesRegex(ValueError, "src/auth.ts"):
            land["recheck_item"](["src/auth.ts"], dict(tier="T1", review={}), {"direct_t2": True})

    def test_plan_and_proof_only_dry_run(self):
        head = self.make_commit("doc", "docs/info.md", "help", "docs: add help")
        git(self.work, "checkout", "doc")
        git(self.work, "remote", "set-url", "origin", "https://github.com/ElbertePlinio/example.git")
        args = SimpleNamespace(cwd=self.work, repo=None, remote="origin", base=None,
                               tier=None, review_receipt=None, dry_run=True, intent="docs")
        policy = land["repo_policy"]("ElbertePlinio/example", {"repos": {}})
        policy["t0_review"] = "mechanical-only"
        with patch.dict(land["cmd_submit"].__globals__, repo_policy=lambda repo: policy):
            plan, _ = land["planned_submission"](args)
            self.assertEqual((plan["reviewers"], plan["proof_steps"]), (0, 0))
            with self.assertRaisesRegex(ValueError, "proof_commands"):
                land["cmd_submit"](args, self.state)
            policy["proof_commands"] = [["git", "ls-files", "--error-unmatch", "docs/info.md"]]
            result = land["cmd_submit"](args, self.state)
            self.assertEqual((result["action"], result["proof"]["head_sha"]), ("dry-run", head))
            self.assertFalse(self.state.exists())

    def test_bound_review_and_proof(self):
        head = git(self.work, "rev-parse", "HEAD")
        marker = land["review_marker"]("owner/demo", "b" * 40, head, "T2")
        database = self.root / "state.sqlite"
        db = sqlite3.connect(database, isolation_level=None)
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE orchestration_v2_projection_runs(run_id, thread_id, status, provider_instance_id, payload_json, ordinal);
            CREATE TABLE orchestration_v2_projection_messages(run_id, thread_id, role, created_at, payload_json);
        """)
        for provider in ("claudeAgent", "antigravity"):
            model = "claude-opus-5-6" if provider == "claudeAgent" else "gemini-4-neon"
            db.execute("INSERT INTO orchestration_v2_projection_runs VALUES (?,1,'completed',?,?,1)",
                       (provider, provider, json.dumps({"modelSelection": {"model": model}})))
            db.execute("INSERT INTO orchestration_v2_projection_messages VALUES (?,1,'assistant',1,?)",
                       (provider, json.dumps({"text": "private\n" + marker + " APPROVE"})))
        path = self.root / "receipt.json"
        def read(authors, runs, end=marker):
            path.write_text(json.dumps(dict(head_sha=head, author_families=authors, review_runs=runs)))
            return land["load_review_receipt"](path, head, marker=end, database=database)
        runs = ["claudeAgent", "antigravity"]
        receipt = read(["openai"], runs)
        self.assertNotIn("private", json.dumps(receipt))
        land["check_admission"]({"tier": "T2", "reviewers": 2}, receipt)
        with self.assertRaises(ValueError):
            land["check_admission"]({"tier": "T2", "reviewers": 2}, read(["openai"], runs[:1]))
        for authors, ids, end in [(["openai", "google"], runs, marker), (["openai"], runs * 2, marker),
                                  (["openai"], runs, marker[:-1] + "1"), (["openai"], ["absent"], marker)]:
            with self.assertRaises(ValueError):
                read(authors, ids, end)
        db.execute("INSERT INTO orchestration_v2_projection_messages VALUES ('claudeAgent',1,'assistant',2,?)",
                   (json.dumps({"text": marker + " CHANGES"}),))
        with self.assertRaises(ValueError):
            read(["openai"], runs)
        db.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('follow',1,'running','antigravity','{}',2)")
        with self.assertRaisesRegex(ValueError, "missing completed review"):
            read(["openai"], ["antigravity"])
        db.execute("UPDATE orchestration_v2_projection_runs SET status='completed' WHERE run_id='follow'")
        db.execute("INSERT INTO orchestration_v2_projection_messages VALUES ('follow',1,'assistant',3,?)",
                   (json.dumps({"text": marker + " CHANGES"}),))
        with self.assertRaisesRegex(ValueError, "missing completed review"):
            read(["openai"], ["antigravity"])
        prove = land["prove_revision"]
        commands = [["git", "diff", "--exit-code", "HEAD"]]
        self.assertEqual(prove(self.work, head, "b" * 40, {"proof_commands": commands})["passed"], 1)
        for failed in [[], [["false"]], [["touch", "unexpected"]]]:
            with self.assertRaises(ValueError):
                prove(self.work, head, "b" * 40, {"proof_commands": failed})

    def test_mode_isolation_observe_pause_depends_on_and_infra_park(self):
        s_t2 = self.make_commit("t2m", "supabase/migrations/0001_a.sql", "select 1;\n", "feat: mig")
        s_a = self.make_commit("dep-a", "pkg/a.py", "a=1\n", "feat: a")
        s_b = self.make_commit("dep-b", "pkg/b.py", "b=2\n", "feat: b")

        conn = land["connect_db"](self.state)
        self.addCleanup(conn.close)
        # Insert a T2 item stored as envelope-mq inside a direct-cas repo -> direct-cas MUST ignore it!
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, created_at, updated_at)
               VALUES ('t2-pr', 'ElbertePlinio/demo', 'main', 'envelope-mq', ?, 'refs/land/t2', 'feat: mig', 'T2', 1, 0, 1, 0, '["supabase/migrations/0001_a.sql"]', '{}', 10, 'queued', 1.0, 1.0)""",
            (s_t2,),
        )
        # Insert A (will OOM 3 times -> parked!) and B depending on A (-> auto-bounced!)
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, created_at, updated_at)
               VALUES ('dep-a', 'ElbertePlinio/demo', 'main', 'direct-cas', ?, 'refs/land/a', 'feat: a', 'T1', 0, 0, 0, 0, '["pkg/a.py"]', '{"verdict":"approve","families":1}', 10, 'queued', 2.0, 2.0)""",
            (s_a,),
        )
        # Push real published refs for dep-a and dep-b so S21 remote validation succeeds
        git(self.work, "push", "-q", "origin", f"{s_a}:refs/land/a", f"{s_b}:refs/land/b")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, depends_on, priority, status, created_at, updated_at)
               VALUES ('dep-b', 'ElbertePlinio/demo', 'main', 'direct-cas', ?, 'refs/land/b', 'feat: b', 'T1', 0, 0, 0, 0, '["pkg/b.py"]', '{}', 'dep-a', 10, 'queued', 3.0, 3.0)""",
            (s_b,),
        )
        conn.commit()
        policy = dict(mode="direct-cas", base="main", remote="origin", checkout=str(self.work),
                      tier1_workflows=["check.yml"], tier2_workflows=[], t0_review="single",
                      max_batch=3, direct_t2=False, auto_revert_tier2=True)

        # Observe on envelope-mq does zero side effects; read-only observe on direct-cas does NOT mutate DB!
        obs = land["drain_envelope_mq"](conn, "ElbertePlinio/demo", policy, state_dir=self.state, observe=True)
        self.assertEqual(obs["action"], "observe_mq")
        self.assertEqual(obs["queued"], ["t2-pr"])

        # Drain direct-cas with persistent OOM: t2-pr untouched; dep-a parks on 3rd try; dep-b then bounces!
        oom = lambda b, sub, ch, w=None: (False, "exit 137 OOM", True, [])
        mod = land["drain_direct_cas"].__globals__
        with patch.dict(mod, verify_repo_private=lambda r: {"private": True},
                        verify_checkout_remote=lambda *a, **kw: "ElbertePlinio/demo",
                        INFRA_BACKOFF_BASE_S=0.0):
            for _ in range(3):
                res = land["drain_direct_cas"](conn, "ElbertePlinio/demo", policy, oom, state_dir=self.state)
            self.assertEqual(res["parked"], ["dep-a"])
            # Observe mode MUST NOT bounce dep-b even though dep-a is parked!
            land["drain_direct_cas"](conn, "ElbertePlinio/demo", policy, oom, state_dir=self.state, observe=True)
            self.assertEqual(conn.execute("SELECT status FROM items WHERE id = 'dep-b'").fetchone()["status"], "queued")
            # Real drain bounces dep-b because dep-a is parked, and still leaves t2-pr as envelope-mq queued!
            land["drain_direct_cas"](conn, "ElbertePlinio/demo", policy, oom, state_dir=self.state)
        statuses = {r["id"]: r["status"] for r in conn.execute("SELECT id, status FROM items").fetchall()}
        self.assertEqual(statuses, {"t2-pr": "queued", "dep-a": "parked", "dep-b": "bounced"})

    def test_real_git_speculative_exact_sha_tier2_promote_and_cas_collision(self):
        s1 = self.make_commit("f1", "pkg1/a.py", "a = 1\n", "feat: add a")
        s2 = self.make_commit("f2", "pkg2/b.py", "b = 2\n", "feat: add b")
        s3 = self.make_commit("f3", "pkg3/c.py", "BROKEN\n", "feat: add c")

        conn = land["connect_db"](self.state)
        self.addCleanup(conn.close)
        for i in range(20):
            conn.execute(
                "INSERT INTO outcomes (repo, item_id, outcome, strategy, duration_s, recorded_at) VALUES (?, ?, ?, 'batch', 1.0, 1.0)",
                ("ElbertePlinio/demo", f"old-{i}", "bounced" if i < 3 else "landed"),
            )
        for idx, (sha, path, msg) in enumerate([(s1, "pkg1/a.py", "feat: add a"),
                                                (s2, "pkg2/b.py", "feat: add b"),
                                                (s3, "pkg3/c.py", "feat: add c")]):
            git(self.work, "push", "-q", "origin", f"{sha}:refs/land/it-{idx}")
            conn.execute(
                """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
                   loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, created_at, updated_at)
                   VALUES (?, 'ElbertePlinio/demo', 'main', 'direct-cas', ?, ?, ?, 'T1', 0, 0, 0, 0, ?, ?, 10, 'queued', ?, ?)""",
                (f"it-{idx}", sha, f"refs/land/it-{idx}", msg, json.dumps([path]),
                 json.dumps({"verdict": "approve", "families": 1}), 100.0 + idx, 100.0 + idx),
            )
        conn.commit()

        policy = dict(mode="direct-cas", base="main", remote="origin", checkout=str(self.work),
                      tier1_workflows=["check.yml"], tier2_workflows=["app.yml"], t0_review="single",
                      max_batch=3, direct_t2=False, auto_revert_tier2=True)

        seen_workers = []
        verified_shas = {}

        def verifier(base_sha, subset, chain, worker=None):
            seen_workers.append(worker)
            if any(it["id"] == "it-2" for it in subset):
                return False, "unit test failed in pkg3/c.py", False, []
            verified_shas[tuple(it["id"] for it in subset)] = chain[-1][1]
            return True, "", False, [{"workflow": "check.yml", "state": "success", "platform": "linux"}]

        mod = land["drain_direct_cas"].__globals__
        with patch.dict(mod, verify_repo_private=lambda r: {"private": True},
                        verify_checkout_remote=lambda *a, **kw: "ElbertePlinio/demo"):
            res = land["drain_direct_cas"](conn, "ElbertePlinio/demo", policy, verifier,
                                           state_dir=self.state, workers=["boat", "boat-2", "boat-3"])
        self.assertEqual(res["strategy"], "speculative")
        self.assertEqual(res["landed"], ["it-0", "it-1"])
        self.assertEqual(res["bounced"], ["it-2"])
        self.assertEqual(set(seen_workers), {"boat", "boat-2", "boat-3"})
        # Intermediate batch commit it-0 is landed_batched (no solo receipts), tip it-1 is landed!
        st0 = conn.execute("SELECT status, tier1_receipts_json FROM items WHERE id = 'it-0'").fetchone()
        st1 = conn.execute("SELECT status, tier1_receipts_json FROM items WHERE id = 'it-1'").fetchone()
        self.assertEqual((st0["status"], st0["tier1_receipts_json"]), ("landed_batched", "[]"))
        self.assertEqual(st1["status"], "landed")

        # Exact verified commit SHA landed (NEVER re-minted after verification!)
        git(self.work, "fetch", "origin", "main")
        live_main = git(self.work, "rev-parse", "origin/main")
        self.assertEqual(live_main, verified_shas[("it-0", "it-1")])

        # Run production drain_tier2 -> promotes green receipt and promotes BOTH it-0 and it-1!
        t2_ver = lambda r, sha, wfs: (True, False, [{"workflow": "app.yml", "state": "success", "platform": "macos"}])
        t2_res = land["drain_tier2"](conn, "ElbertePlinio/demo", policy, t2_ver, state_dir=self.state)
        self.assertEqual(t2_res["action"], "tier2_checked")
        self.assertEqual(land["check_green_receipt"]("ElbertePlinio/demo", live_main, state_dir=self.state)["sha"], live_main)
        self.assertEqual(conn.execute("SELECT status FROM items WHERE id = 'it-0'").fetchone()["status"], "promoted")
        self.assertGreaterEqual(land["verify_ledger"](self.state), 4)

        # No-op duplicate commit already on main -> resolves cleanly as noop without jamming the lane!
        git(self.work, "push", "-q", "origin", f"{s1}:refs/land/noop")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, created_at, updated_at)
               VALUES ('it-noop', 'ElbertePlinio/demo', 'main', 'direct-cas', ?, 'refs/land/noop', 'dup', 'T1', 0, 0, 0, 0, '["pkg1/a.py"]', '{}', 10, 'queued', 190.0, 190.0)""",
            (s1,),
        )
        conn.commit()
        with patch.dict(mod, verify_repo_private=lambda r: {"private": True},
                        verify_checkout_remote=lambda *a, **kw: "ElbertePlinio/demo"):
            land["drain_direct_cas"](conn, "ElbertePlinio/demo", policy, verifier, state_dir=self.state)
        self.assertEqual(conn.execute("SELECT status FROM items WHERE id = 'it-noop'").fetchone()["status"], "noop")

        # Push transport error after remote accepted push -> recovers idempotently without duplicate commit!
        s4 = self.make_commit("f4", "pkg4/d.py", "d = 4\n", "feat: add d")
        git(self.work, "push", "-q", "origin", f"{s4}:refs/land/it-4")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, status, created_at, updated_at)
               VALUES ('it-4', 'ElbertePlinio/demo', 'main', 'direct-cas', ?, 'refs/land/it-4', 'feat: add d', 'T1', 0, 0, 0, 0, ?, ?, 10, 'queued', 200.0, 200.0)""",
            (s4, json.dumps(["pkg4/d.py"]), json.dumps({"verdict": "approve", "families": 1})),
        )
        conn.commit()
        real_push = land["cas_push"]

        def drop_after_accept(repo_dir, remote, base, exp, new_sha):
            real_push(repo_dir, remote, base, exp, new_sha)
            raise ValueError("ssh connection reset after remote accepted push")

        with patch.dict(mod, cas_push=drop_after_accept, verify_repo_private=lambda r: {"private": True},
                        verify_checkout_remote=lambda *a, **kw: "ElbertePlinio/demo"):
            res_drop = land["drain_direct_cas"](conn, "ElbertePlinio/demo", policy, verifier, state_dir=self.state)
        self.assertEqual(res_drop["action"], "recovered_after_push_error")
        self.assertEqual(conn.execute("SELECT status FROM items WHERE id = 'it-4'").fetchone()["status"], "landed")

    def test_r3_regressions_batch_revert_no_flipflop_immutable_order_and_no_empty_green(self):
        conn = land["connect_db"](self.state)
        self.addCleanup(conn.close)
        # 1. O-S28: repo with NO configured workflows resolves to landed_unverified and NEVER writes a green receipt!
        s_u = self.make_commit("unv", "pkg/u.py", "u = 1\n", "feat: u")
        git(self.work, "push", "origin", f"{s_u}:refs/heads/main")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, status, landed_sha, landed_at, created_at, updated_at)
               VALUES ('u-1', 'ElbertePlinio/nowf', 'main', 'envelope-mq', ?, 'refs/land/u', 'u', 'T1', 0, 0, 0, 0, '["pkg/u.py"]', '{}', 'landed', ?, 10.0, 10.0, 10.0)""",
            (s_u, s_u),
        )
        conn.commit()
        empty_pol = dict(mode="envelope-mq", base="main", remote="origin", checkout=str(self.work),
                         tier1_workflows=[], tier2_workflows=[], auto_revert_tier2=True)
        res_u = land["drain_tier2"](conn, "ElbertePlinio/nowf", empty_pol, lambda *a: (True, False, []), state_dir=self.state)
        self.assertEqual(res_u["results"][0]["action"], "landed_unverified")
        with self.assertRaisesRegex(ValueError, "no verified green receipt"):
            land["check_green_receipt"]("ElbertePlinio/nowf", s_u, state_dir=self.state)

        # 2. O-S11 / A-S6: Fetching Tier-1 receipts for A MUST NOT promote B when B later hits infra fault!
        s_a = self.make_commit("ord-a", "pkg/oa.py", "oa=1\n", "feat: oa")
        s_b = self.make_commit("ord-b", "pkg/ob.py", "ob=1\n", "feat: ob")
        for iid, sha, lt in (("ord-a", s_a, 100.0), ("ord-b", s_b, 200.0)):
            conn.execute(
                """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
                   loosened_gate, touches_state, requires_macos, files_json, review_json, status, landed_sha, landed_at, created_at, updated_at)
                   VALUES (?, 'ElbertePlinio/ord', 'main', 'envelope-mq', ?, 'refs/land/x', 'x', 'T1', 0, 0, 0, 0, '["pkg/x.py"]', '{}', 'landed', ?, ?, ?, ?)""",
                (iid, sha, sha, lt, lt, lt),
            )
        conn.commit()
        ord_pol = dict(mode="envelope-mq", base="main", remote="origin", checkout=str(self.work),
                       tier1_workflows=["check.yml"], tier2_workflows=["app.yml"], auto_revert_tier2=True)

        def ord_ver(repo, sha, wfs):
            if sha == s_b:
                return False, True, []  # B hits transient infra error
            return True, False, [{"workflow": w, "state": "success", "platform": "linux"} for w in wfs]

        land["drain_tier2"](conn, "ElbertePlinio/ord", ord_pol, ord_ver, state_dir=self.state)
        st_ord = {r["id"]: r["status"] for r in conn.execute("SELECT id, status FROM items WHERE repo = 'ElbertePlinio/ord'").fetchall()}
        self.assertEqual(st_ord, {"ord-a": "promoted", "ord-b": "landed"})

        # 3. O-S11b / A-S27: Batch [bad, good] reverts ENTIRE batch back to batch_base_sha, AND failing auto-revert freezes lane!
        base_before = git(self.work, "rev-parse", "origin/main")
        s_bad = self.make_commit("b-bad", "pkg/bad.py", "bad=1\n", "feat: bad")
        s_good = self.make_commit("b-good", "pkg/good.py", "good=1\n", "feat: good")
        chain = land["compose_linear_chain"](self.work, base_before, [
            dict(id="b1", head_sha=s_bad, intent="feat: bad"),
            dict(id="b2", head_sha=s_good, intent="feat: good"),
        ])
        git(self.work, "push", "origin", f"{chain[-1][1]}:refs/heads/main")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, batch_id, batch_base_sha, is_batch_tip, status, landed_sha, landed_at, created_at, updated_at)
               VALUES ('b1', 'ElbertePlinio/bat', 'main', 'direct-cas', ?, 'refs/local/b1', 'bad', 'T1', 0, 0, 0, 0, '["pkg/bad.py"]', '{}', 'batch-1', ?, 0, 'landed_batched', ?, 10.0, 10.0, 10.0)""",
            (s_bad, base_before, chain[0][1]),
        )
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, batch_id, batch_base_sha, is_batch_tip, status, landed_sha, landed_at, created_at, updated_at)
               VALUES ('b2', 'ElbertePlinio/bat', 'main', 'direct-cas', ?, 'refs/local/b2', 'good', 'T1', 0, 0, 0, 0, '["pkg/good.py"]', '{}', 'batch-1', ?, 1, 'landed', ?, 11.0, 11.0, 11.0)""",
            (s_good, base_before, chain[1][1]),
        )
        conn.commit()
        bat_pol = dict(mode="direct-cas", base="main", remote="origin", checkout=str(self.work),
                       tier1_workflows=["check.yml"], tier2_workflows=["app.yml"], auto_revert_tier2=True)
        rev_out = land["handle_tier2_result"](conn, "ElbertePlinio/bat", "main", chain[1][1], [], [], False, bat_pol, state_dir=self.state)
        self.assertEqual(rev_out["action"], "auto_revert_queued")
        # Verify BOTH bad.py AND good.py are removed in the revert commit!
        rev_files = set(git(self.work, "ls-tree", "-r", "--name-only", rev_out["revert_sha"]).splitlines())
        self.assertNotIn("pkg/bad.py", rev_files)
        self.assertNotIn("pkg/good.py", rev_files)
        # Verify if the auto-revert commit ITSELF fails Tier-2, it FREEZES the lane instead of flipping back!
        conn.execute("UPDATE items SET status = 'landed', landed_sha = ? WHERE id = ?", (rev_out["revert_sha"], rev_out["revert_id"]))
        conn.commit()
        freeze_out = land["handle_tier2_result"](conn, "ElbertePlinio/bat", "main", rev_out["revert_sha"], [], [], False, bat_pol, state_dir=self.state)
        self.assertEqual(freeze_out["action"], "frozen")

    def test_r4_regressions_n1_n2_n3_n4_s2_s21(self):
        conn = land["connect_db"](self.state)
        self.addCleanup(conn.close)
        # 1. N1: Failing or parked auto-revert in Tier-1 MUST freeze the lane in the same transaction!
        s_rev = self.make_commit("rev-fail", "pkg/rf.py", "rf=1\n", "revert: bad")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, local_only, is_auto_revert, status, created_at, updated_at)
               VALUES ('rev-n1', 'ElbertePlinio/n1', 'main', 'direct-cas', ?, 'refs/local/rev-n1', 'revert', 'T1', 1, 0, 0, 0, '["pkg/rf.py"]', '{}', 0, 1, 1, 'queued', 1.0, 1.0)""",
            (s_rev,),
        )
        conn.commit()
        pol_n1 = dict(mode="direct-cas", base="main", remote="origin", checkout=str(self.work),
                      tier1_workflows=["check.yml"], tier2_workflows=[], max_batch=3, direct_t2=False, auto_revert_tier2=True)
        with patch.dict(land["drain_direct_cas"].__globals__, verify_repo_private=lambda r: {"private": True},
                        verify_checkout_remote=lambda *a, **kw: "ElbertePlinio/n1"):
            land["drain_direct_cas"](conn, "ElbertePlinio/n1", pol_n1, lambda *a: (False, "tier1 broke", False, []), state_dir=self.state)
        lane_n1 = conn.execute("SELECT paused, paused_reason FROM lanes WHERE repo = 'ElbertePlinio/n1'").fetchone()
        self.assertEqual(lane_n1["paused"], 1)
        self.assertIn("auto-revert", lane_n1["paused_reason"])

        # 2. N3 / Astra-New: landed_unverified satisfies depends_on!
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, status, created_at, updated_at)
               VALUES ('dep-u', 'ElbertePlinio/n3', 'main', 'envelope-mq', ?, 'refs/local/u', 'u', 'T1', 0, 0, 0, 0, '["a"]', '{}', 'landed_unverified', 1.0, 1.0)""",
            (s_rev,),
        )
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, depends_on, status, created_at, updated_at)
               VALUES ('child-u', 'ElbertePlinio/n3', 'main', 'envelope-mq', ?, 'refs/local/c', 'c', 'T1', 0, 0, 0, 0, '["b"]', '{}', 'dep-u', 'queued', 2.0, 2.0)""",
            (s_rev,),
        )
        conn.commit()
        rows_n3 = conn.execute("SELECT * FROM items WHERE id = 'child-u'").fetchall()
        self.assertEqual([r["id"] for r in land["filter_ready_dependencies"](conn, rows_n3, self.state)], ["child-u"])

        # 3. S21: Deleted published remote ref MUST bounce even when the commit object exists locally!
        item_pub = dict(id="pub-1", head_sha=s_rev, land_ref="refs/land/deleted-remote", local_only=False)
        ready_p, bounced_p, _ = land["ensure_candidate_objects_per_item"](self.work, "origin", [item_pub])
        self.assertEqual(ready_p, [])
        self.assertEqual(len(bounced_p), 1)
        self.assertIn("missing published remote ref", bounced_p[0][1])

        # 4. N2: Git ancestry orders ancestor BEFORE descendant even when descendant has an earlier landed_at!
        s_anc = self.make_commit("n2-anc", "pkg/n2a.py", "a=1\n", "feat: anc")
        git(self.work, "checkout", "-q", s_anc)
        (self.work / "pkg/n2b.py").write_text("b=1\n")
        git(self.work, "add", "pkg/n2b.py")
        git(self.work, "commit", "-q", "-m", "feat: desc")
        s_desc = git(self.work, "rev-parse", "HEAD")
        git(self.work, "checkout", "-q", "main")
        sorted_rows = land["sort_rows_by_ancestry"](
            [dict(id="desc", landed_sha=s_desc, landed_at=50.0), dict(id="anc", landed_sha=s_anc, landed_at=999.0)],
            self.work,
        )
        self.assertEqual([r["id"] for r in sorted_rows], ["anc", "desc"])

        # 5. S2 / N6: awaiting_owner reconciliation on unprotected PR MUST disable re-enabled auto-merge and verify result!
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, pr_number, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, status, created_at, updated_at)
               VALUES ('mq-unp', 'pickforge/demo', 'main', 'envelope-mq', ?, 'refs/local/m', 42, 'x', 'T1', 0, 0, 0, 0, '["a"]', '{}', 'awaiting_owner', 1.0, 1.0)""",
            (s_rev,),
        )
        conn.commit()
        pol_mq = dict(mode="envelope-mq", base="main", remote="origin", checkout=str(self.work),
                      tier1_workflows=[], tier2_workflows=[], auto_revert_tier2=True)
        disabled_calls = []

        def fake_run_cmd(*argv, **kw):
            if argv[:3] == ("gh", "pr", "view"):
                return json.dumps({
                    "number": 42, "state": "OPEN", "mergedAt": None, "mergeCommit": None,
                    "autoMergeRequest": None if disabled_calls else {"enabledAt": "2026-01-01T00:00:00Z"},
                    "headRefOid": s_rev, "headRefName": "land/mq-unp", "baseRefName": "main",
                    "isCrossRepository": False, "author": {"login": "ElbertePlinio"},
                })
            raise AssertionError(f"unexpected cmd: {argv}")

        def fake_sp_run(argv, **kw):
            if "--disable-auto" in argv:
                disabled_calls.append(argv)
                return sp.CompletedProcess(argv, 0, "", "")
            raise AssertionError(f"unexpected sp.run: {argv}")

        with patch.dict(land["drain_envelope_mq"].__globals__, run_cmd=fake_run_cmd), \
             patch.object(sp, "run", side_effect=fake_sp_run):
            res_mq = land["drain_envelope_mq"](conn, "pickforge/demo", pol_mq, state_dir=self.state)
        self.assertEqual(len(disabled_calls), 1)
        self.assertEqual(res_mq["results"][0]["status"], "awaiting_owner")

    def test_r5_revert_backoff_and_transient_matcher(self):
        conn = land["connect_db"](self.state)
        self.addCleanup(conn.close)
        # R5-2 / Astra N4: shared transient classifier covers gh/git/connect/EOF/deadline/429 and ignores PR #1500!
        for sample in (
            "Post https://api.github.com: TLS handshake timeout",
            "gh pr view failed (1): HTTP 429 API rate limit exceeded",
            "git push failed (128): The requested URL returned error: 502",
            "git push failed (128): The requested URL returned error: 429",
            "error connecting to api.github.com\ncheck your internet connection",
            "Failed to connect to github.com port 443: Couldn't connect to server",
            'Post "https://api.github.com/graphql": EOF',
            "context deadline exceeded",
            "No route to host",
        ):
            self.assertTrue(land["is_transient_error"](sample), f"expected transient: {sample}")
        self.assertFalse(land["is_transient_error"]("PR #1500 head moved"))

        # R5-1: Queued auto-revert in non-zero backoff MUST block regular queued work from jumping ahead!
        s_rev = self.make_commit("rev-bk-c", "pkg/rbk.py", "rbk=1\n", "revert: bad")
        s_inn = self.make_commit("innocent-r5", "pkg/inn.py", "inn=1\n", "feat: innocent")
        git(self.work, "push", "-q", "origin", f"{s_inn}:refs/land/inn-r5")
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, local_only, is_auto_revert, status, created_at, updated_at)
               VALUES ('rev-bk', 'ElbertePlinio/bk', 'main', 'direct-cas', ?, 'refs/local/rev-bk', 'revert', 'T1', 1, 0, 0, 0, '["pkg/rbk.py"]', '{}', 0, 1, 1, 'queued', 1.0, 1.0)""",
            (s_rev,),
        )
        conn.execute(
            """INSERT INTO items (id, repo, base, mode, head_sha, land_ref, intent, tier, core_solo,
               loosened_gate, touches_state, requires_macos, files_json, review_json, priority, local_only, is_auto_revert, status, created_at, updated_at)
               VALUES ('inn-bk', 'ElbertePlinio/bk', 'main', 'direct-cas', ?, 'refs/land/inn-r5', 'inn', 'T1', 0, 0, 0, 0, '["pkg/inn.py"]', '{}', 10, 0, 0, 'queued', 2.0, 2.0)""",
            (s_inn,),
        )
        conn.commit()
        pol_bk = dict(mode="direct-cas", base="main", remote="origin", checkout=str(self.work),
                      tier1_workflows=["check.yml"], tier2_workflows=[], max_batch=3, direct_t2=False, auto_revert_tier2=True)
        with patch.dict(land["drain_direct_cas"].__globals__, verify_repo_private=lambda r: {"private": True},
                        verify_checkout_remote=lambda *a, **kw: "ElbertePlinio/bk",
                        INFRA_BACKOFF_BASE_S=60.0):
            land["drain_direct_cas"](conn, "ElbertePlinio/bk", pol_bk, lambda *a: (False, "oom", True, []), state_dir=self.state)
            res_bk2 = land["drain_direct_cas"](conn, "ElbertePlinio/bk", pol_bk, lambda *a: (True, "", False, [{"workflow": "check.yml", "state": "success"}]), state_dir=self.state)
        self.assertEqual(res_bk2["action"], "revert_backoff")
        self.assertEqual(conn.execute("SELECT status FROM items WHERE id = 'inn-bk'").fetchone()["status"], "queued")


if __name__ == "__main__":
    unittest.main()
