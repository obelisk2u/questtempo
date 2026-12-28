"""Checkpoint and departure evidence in a synthetic Bell Valley session."""

import tempfile
import unittest
from pathlib import Path

from optimizer.inputs import profile
from optimizer.observations import read_recording, reconstruct


SAVE = """QuestTempoDB = {playtest={
    schema=3, id="QT", synthetic=true, run="valley", route="sample", seq=8,
    checkpoints={{seq=3, session=1, level=2, state=4, settled=true}},
    events={
        {seq=1, session=1, route="sample", at=0, kind="session"},
        {seq=2, session=1, route="sample", at=4, kind="pause"},
        {seq=3, session=1, route="sample", at=5, kind="checkpoint", level=2, manual=true},
        {seq=4, session=1, route="sample", at=6, kind="state", reason="settled", trigger=3,
         level=2, xp=15, weapon=1, equipped={nil,7,[16]=1}, active={}, completed={}, money=3,
         map=1, x=0.25, y=0.5},
        {seq=5, session=1, route="sample", at=9, kind="position", map=1, x=0.75, y=0.5},
        {seq=6, session=1, route="sample", at=10, kind="xp", level=2, xp=30},
        {seq=7, session=1, route="sample", at=11, kind="flag", step="offer", issue="quest"},
        {seq=8, session=1, route="sample", at=13, kind="state", reason="logout",
         level=1, xp=0, maxXP=0}
    }
}}"""


class Checkpoints(unittest.TestCase):
    def analyze(self, save):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "save.lua"
            path.write_text(save, encoding="utf-8")
            recording = read_recording(path, experiment="QT")
        steps = {"sample": [{"id": "offer", "quest": 2, "kind": "accept"}]}
        return reconstruct(recording, steps, cfg=profile())

    def test_paused_tail_preserves_the_checkpoint_and_full_run_errors(self):
        analysis = self.analyze(SAVE)
        self.assertIn("Character moved after last complete snapshot", analysis["errors"])
        self.assertIn("Latest XP differs from last complete snapshot", analysis["errors"])
        self.assertEqual(analysis["state"]["unavailable"], [2])
        cut = analysis["settledCheckpoint"]
        self.assertTrue(cut["valid"], cut["errors"])
        self.assertTrue(cut["manual"] and cut["paused"])
        self.assertEqual((cut["checkpoint"], cut["through"], cut["seconds"]), (3, 4, 4))
        self.assertEqual(cut["state"]["unavailable"], [])
        self.assertEqual(cut["state"]["equipment"], {"2": 7, "16": 1})
        self.assertEqual(cut["state"]["pos"], [1, 25, 50])
        self.assertEqual(cut["state"]["totalXP"], 415)
        self.assertEqual(
            cut["after"],
            {
                "events": 4,
                "elapsed": 7,
                "seconds": 0,
                "latestXP": {"seq": 6, "level": 2, "xp": 30, "totalXP": 430},
                "latestPosition": {"seq": 5, "pos": [1, 75, 50]},
            },
        )

    def test_unlinked_or_unsettled_snapshots_are_not_checkpoints(self):
        for original, replacement in (
            ("trigger=3", "trigger=1"),
            ('reason="settled"', 'reason="checkpoint"'),
            ('kind="checkpoint"', 'kind="level"'),
        ):
            with self.subTest(replacement=replacement):
                analysis = self.analyze(SAVE.replace(original, replacement))
                self.assertIsNone(analysis["settledCheckpoint"])

    def test_reject_conflicting_ledger_incomplete_prefix_and_invalid_state(self):
        for original, replacement in (
            ("state=4", "state=5"),
            ("session=1, level=2, state=4", "session=true, level=2, state=4"),
            ("settled=true", "settled=false"),
            ('kind="checkpoint", level=2', 'kind="checkpoint", level=1'),
            ('{seq=1, session=1, route="sample", at=0, kind="session"},', ""),
            ("xp=15", "xp=850"),
        ):
            with self.subTest(replacement=replacement):
                cut = self.analyze(SAVE.replace(original, replacement))["settledCheckpoint"]
                self.assertFalse(cut["valid"])
                self.assertTrue(cut["errors"])

    def test_later_settled_state_is_separate_from_the_linked_cut(self):
        later = SAVE.replace('reason="logout",', 'reason="settled", trigger=6,').replace(
            "level=1, xp=0, maxXP=0", "level=2, xp=30, weapon=1, money=3, "
            "map=1, x=0.75, y=0.5, active={}, completed={}"
        )
        analysis = self.analyze(later)
        self.assertFalse(analysis["errors"])
        self.assertEqual(analysis["state"]["totalXP"], 430)
        cut = analysis["settledCheckpoint"]
        self.assertTrue(cut["valid"])
        self.assertEqual(cut["state"]["totalXP"], 415)
        self.assertEqual(cut["after"]["latestXP"]["seq"], 8)
