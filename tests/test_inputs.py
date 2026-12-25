"""Reject ambiguous calibration and invalid data without consulting a game client."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from optimizer.__main__ import EXAMPLE, calibrate
from optimizer.inputs import DEFAULT, profile
from optimizer.model import read
from optimizer.recording import literal, merge_recordings, read_recording
from tools import coldridge


class InputTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)

    def test_saved_variables_are_literals(self):
        for content in (
            "QuestTempoDB = getData()",
            "QuestTempoDB = {x=1, x=2}",
            "QuestTempoDB = {}\nother = 1",
            "QuestTempoDB = {a=1e500}",
            "QuestTempoDB = {open={}",
        ):
            with self.subTest(content=content), self.assertRaises(ValueError):
                literal(content)

    def test_snapshots_do_not_multiply_trials(self):
        recording = read_recording(EXAMPLE)
        merged = merge_recordings([recording, read_recording(EXAMPLE)])
        self.assertEqual(len(merged["events"]), 19)
        self.assertEqual(merged["seconds"], 32)
        with self.assertRaises(ValueError):
            merge_recordings([recording, recording | {"run": "other"}])

    def test_wrong_source_or_truncated_save_cannot_produce_a_fit(self):
        cfg = profile()
        invalid = self.out / "invalid.lua"
        invalid.write_text(EXAMPLE.read_text().replace("seq=19,", "seq=20,", 1))
        with self.assertRaisesRegex(ValueError, "integrity"):
            calibrate(cfg, invalid, self.out)
        with self.assertRaisesRegex(ValueError, "provenance"):
            calibrate(cfg | {"synthetic": False}, EXAMPLE, self.out)
        self.assertFalse((self.out / "fit.json").exists())

    def test_missing_or_changed_snapshot_writes_nothing(self):
        with self.assertRaisesRegex(ValueError, "snapshot"):
            coldridge.build(b"{}", self.out / "game")
        self.assertFalse((self.out / "game").exists())

    def test_reject_unusable_graph_or_mixed_sources(self):
        folder = shutil.copytree(DEFAULT.parent, self.out / "bundle")
        nav = folder / "navigation.json"
        doc = read(nav)
        doc["edges"][0][2] = -1
        nav.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            profile(folder / DEFAULT.name)
        shutil.copyfile(DEFAULT.parent / nav.name, nav)
        hero = folder / "warrior.json"
        hero.write_text(json.dumps(read(hero) | {"synthetic": False}))
        with self.assertRaisesRegex(ValueError, "provenance"):
            profile(folder / DEFAULT.name)
