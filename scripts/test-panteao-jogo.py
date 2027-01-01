"""Game sessions must not start an idle thread or answer a question."""
import asyncio
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch

BIN = Path(__file__).resolve().parents[1] / "dot_local/bin"


class GameMode(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.dict(os.environ, XDG_RUNTIME_DIR=tmp.name):
            self.mode = runpy.run_path(str(BIN / "executable_panteao-jogo"))
            self.steer = runpy.run_path(str(BIN / "executable_panteao-steer"))["steer"]

    def test_manual_toggle_updates_the_widget_without_a_watcher(self):
        flag, state = self.mode["FLAG"], self.mode["STATE"]
        state.write_text("on\n")
        self.mode["init"]()
        self.assertEqual(state.read_text(), "off\n")
        with patch("subprocess.run"):
            flag.touch()
            self.mode["choose"](True)
            self.assertEqual(state.read_text(), "on\n")
            flag.unlink()
            self.mode["choose"](False)
            self.assertEqual(state.read_text(), "off\n")

    def test_restore_only_the_limit_we_own(self):
        for old, after, expected in [("infinity", "2s", ["200%", ""]),
                                     ("1s", "1s", []), ("infinity", "1s", ["200%"])]:
            applied = []
            enable = self.mode["enable"]
            with patch.dict(enable.__globals__, quota=Mock(side_effect=[old, after]), set_quota=applied.append):
                self.mode["FLAG"].touch()
                enable()
                self.assertTrue(self.mode["FLAG"].exists())
                self.mode["restore"]()
                self.assertTrue(self.mode["FLAG"].exists())
                self.assertEqual(applied, expected)

    def test_only_steer_once_per_running_turn(self):
        row = dict(threadId="t", status="running", latestRunId="r")
        ignored = [dict(row, **fields) for fields in (dict(status="idle"), dict(status="waiting"), dict(interactionMode="plan"),
                   dict(readOnly=True), dict(waitingForInput=True), dict(parentThreadId="parent"),
                   dict(blockedOnThreadWait=True), dict(settled=True), dict(snoozed=True))]
        sent = []

        async def call(tool, args):
            if tool == "t3_thread_list":
                if args["cursor"] == 0:
                    return {"threads": ignored, "nextCursor": 8}
                return {"threads": [row]}
            self.assertEqual((tool, args["mode"]), ("t3_thread_send", "steer"))
            sent.append(args["clientRequestId"])
            return {"delivery": "steered"}

        seen = {}
        for run in ("r", "r", "new"):
            row["latestRunId"] = run
            asyncio.run(self.steer(call, seen, lambda: True, 123))
        seen[("t", "new")] = False
        self.assertTrue(asyncio.run(self.steer(call, seen, lambda: True, 123)))
        self.assertEqual(sent, ["game-123-r", "game-123-new"])


if __name__ == "__main__":
    unittest.main()
