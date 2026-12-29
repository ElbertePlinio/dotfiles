"""Unit tests for devloop-perf-demon (ABBA interleaved bench + diff-only mutation ratchet)."""
import os
import runpy
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

PERF_PATH = Path(__file__).parents[1] / "dot_local/bin/executable_devloop-perf-demon"
perf = runpy.run_path(str(PERF_PATH))


def git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@example.com",
           "GIT_CONFIG_NOSYSTEM": "1"}
    sp.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True)


class PerfDemonTests(unittest.TestCase):
    def test_abba_detects_regression_and_ignores_linear_drift(self):
        # Linear drift across iterations should cancel under ABBA (A,B,B,A)!
        tick = {"t": 0.0}
        def drifting_equal(cmd):
            tick["t"] += 0.01
            return dict(wall_s=1.0 + tick["t"], rss_kb=1000)

        res_eq = perf["run_abba"]("base", "cand", rounds=3, threshold_pct=5.0, runner=drifting_equal)
        self.assertFalse(res_eq["regressed"])

        # True 25% regression in candidate must be flagged
        def regressed(cmd):
            return dict(wall_s=1.25 if cmd == "cand" else 1.0, rss_kb=1000)

        res_bad = perf["run_abba"]("base", "cand", rounds=3, threshold_pct=5.0, runner=regressed)
        self.assertTrue(res_bad["regressed"])
        self.assertAlmostEqual(res_bad["delta_pct"], 25.0, places=1)

    def test_diff_mutation_ratchet_catches_weak_tests_and_passes_strong_tests(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "r"
            repo.mkdir()
            git(repo, "init", "-b", "main")
            (repo / "calc.py").write_text("def is_adult(age):\n    return False\n")
            (repo / "test_calc.py").write_text("import calc\nassert calc.is_adult(10) is False\n")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "init")

            # Change calc.py with a weak test that misses boundary >= vs >
            (repo / "calc.py").write_text("def is_adult(age):\n    return age >= 18\n")
            (repo / "test_calc.py").write_text("import calc\nassert calc.is_adult(25) is True\nassert calc.is_adult(10) is False\n")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "feat: adult check")

            weak = perf["run_diff_mutations"](str(repo), "HEAD~1", "python3 test_calc.py")
            self.assertEqual(weak["status"], "mutants_survived")
            self.assertEqual(len(weak["survived"]), 1)

            # Strengthen test with boundary assertion age == 18 -> kills mutant!
            (repo / "test_calc.py").write_text("import calc\nassert calc.is_adult(18) is True\nassert calc.is_adult(17) is False\n")
            git(repo, "add", "test_calc.py")
            git(repo, "commit", "--amend", "--no-edit")

            strong = perf["run_diff_mutations"](str(repo), "HEAD~1", "python3 test_calc.py")
            self.assertEqual(strong["status"], "pass")
            self.assertEqual(strong["killed"], 1)
            self.assertEqual(strong["survived"], [])

            # Dirty working-tree edits MUST NOT leak into HEAD mutation run!
            (repo / "calc.py").write_text("SYNTAX ERROR UNCOMMITTED\n")
            clean_head = perf["run_diff_mutations"](str(repo), "HEAD~1", "python3 test_calc.py")
            self.assertEqual(clean_head["status"], "pass")


if __name__ == "__main__":
    unittest.main()
