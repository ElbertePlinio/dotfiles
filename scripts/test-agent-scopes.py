"""Exercise scoped writes with real chezmoi and a disposable home."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ScopeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.src = self.home / ".local/share/chezmoi"
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"],
                    "CHEZMOI_SOURCE_DIR": str(self.src)}
        self.output = self.home / ".local/bin/agent-route"
        self.source = self.src / "dot_local/bin/executable_agent-route"
        for name in ("scripts/check/scopes.py", "scripts/apply-guard.sh",
                     "dot_config/agent-config-sync/doctor.json"):
            dst = self.src / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dst)
        self.source.parent.mkdir(parents=True)
        self.source.write_text("first\n")
        self.check = self.src / "scripts/check-agent-config-sync.sh"
        self.check.write_text("exit 0\n")
        (self.src / ".chezmoiignore").write_text("scripts\n")

    def cli(self, *args, ok=True):
        result = subprocess.run(["bash", ROOT / "dot_local/bin/executable_agent-config-sync", *args],
                                env=self.env, text=True, capture_output=True, umask=0o022)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        self.assertNotIn("private-edit", result.stdout + result.stderr)
        return json.loads(result.stdout) if ok and "--json" in args else result

    def plan(self):
        return self.cli("plan", "--scope", "routing", "--json")["plan"]

    def apply(self, key, ok=True):
        return self.cli("apply", "--scope", "routing", "--plan", key, "--json", ok=ok)

    def test_restore_and_drift(self):
        created = self.apply(self.plan())
        self.assertEqual(self.output.read_text(), "first\n")
        self.assertEqual(self.apply(self.plan())["applied"], [])
        old = self.plan()
        self.source.write_text("second\n")
        self.apply(old, ok=False)
        self.assertEqual(self.output.read_text(), "first\n")
        saved = self.apply(self.plan())["backup"]
        self.assertEqual(self.output.read_text(), "second\n")
        self.output.write_text("private-edit\n")
        self.cli("restore", saved, ok=False)
        self.assertEqual(self.output.read_text(), "private-edit\n")
        self.output.write_text("second\n")
        self.cli("restore", saved)
        self.assertEqual(self.output.read_text(), "first\n")
        self.cli("restore", created["backup"])
        self.assertFalse(self.output.exists())

    def test_existing_normal_apply_is_stable(self):
        self.output.parent.mkdir(parents=True)
        subprocess.run(["chezmoi", "--source", self.src, "apply", "--", self.output],
                       env=self.env, check=True, umask=0o022)
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o755)
        self.assertEqual(self.apply(self.plan())["applied"], [])

    def test_guard_during_validation(self):
        self.apply(self.plan())
        self.source.write_text("new\n")
        key = self.plan()
        self.check.write_text('echo private-edit > "$HOME/.local/bin/agent-route"\n')
        self.apply(key, ok=False)
        self.assertEqual(self.output.read_text(), "private-edit\n")
        self.cli("plan", "--scope", "routing", "--json", ok=False)
        self.cli("restore", "../change-foo", ok=False)
        self.cli("plan", "--scope", "skill:../x", ok=False)
        self.output.rename(self.home / "local")
        self.output.symlink_to(self.home / "local")
        self.cli("plan", "--scope", "routing", ok=False)
        self.assertEqual((self.home / "local").read_text(), "private-edit\n")


if __name__ == "__main__":
    unittest.main()
