#!/usr/bin/env python3
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SOURCE = Path(__file__).resolve().parents[1] / "run_onchange_after_configure_codex_lanes_mcp.py"
spec = importlib.util.spec_from_file_location("codex_lanes", SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
HEADER = b"[mcp_servers.pickforge-lanes]\n"
ENTRY = HEADER + b'command = "pickforge-lanes-mcp"\nargs = ["--origin", "codex"]\n'


class CodexLanesConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "config.toml"
        self.env = patch.dict(os.environ, {"CODEX_HOME": self.temp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_absent_configuration_stays_absent(self):
        self.assertEqual(module.configure(), 0)
        self.assertFalse(self.config.exists())

    def test_only_adds_disable_flag_once(self):
        for newline in (b"\n", b"\r\n"):
            raw = b"# local settings\nmodel = 'example'\n" + ENTRY + b"[mcp_servers.other]\ncommand = 'other'\n"
            self.config.write_bytes(raw.replace(b"\n", newline))
            self.assertEqual(module.configure(), 0)
            after = raw.replace(HEADER, HEADER + b"enabled = false\n").replace(b"\n", newline)
            self.assertEqual(self.config.read_bytes(), after)
            self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
            self.assertEqual(module.configure(), 0)
            self.assertEqual(self.config.read_bytes(), after)

    def test_custom_and_explicit_entries_are_preserved(self):
        for raw in (b"model='example'\n", HEADER + b"command='custom'\n",
                    ENTRY + b"enabled = true\n", ENTRY + b"env = {}\n",
                    ENTRY.replace(b"codex", b"another-origin")):
            self.config.write_bytes(raw)
            self.assertEqual(module.configure(), 0)
            self.assertEqual(self.config.read_bytes(), raw)

    def test_symlink_stays_intact(self):
        other = self.config.with_suffix(".other")
        other.write_bytes(ENTRY)
        self.config.symlink_to(other)
        self.assertEqual(module.configure(), 0)
        self.assertTrue(self.config.is_symlink())
        self.assertEqual(other.read_bytes(), ENTRY)

    def test_invalid_input_does_not_leak_content(self):
        raw = b"incomplete = 'private-probe"
        self.config.write_bytes(raw)
        result = subprocess.run([sys.executable, str(SOURCE)], capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(b"private-probe", result.stdout + result.stderr)
        self.assertEqual(self.config.read_bytes(), raw)

    def test_concurrent_edit_is_not_replaced(self):
        self.config.write_bytes(ENTRY)
        read = self.config.read_bytes

        def simulate_edit():
            raw = read()
            self.config.write_bytes(b"# external change\n")
            return raw

        with patch.object(Path, "read_bytes", side_effect=simulate_edit):
            with self.assertRaises(ValueError):
                module.configure()
        self.assertEqual(read(), b"# external change\n")


if __name__ == "__main__":
    unittest.main()
