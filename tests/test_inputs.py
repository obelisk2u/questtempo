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

    def test_sparse_tables_preserve_indices_and_false_values(self):
        data = literal(
            'QuestTempoDB = {missing=nil, nested={nil, false, nil, 0, "", [12]=nil, {nil}}}'
        )
        self.assertEqual(data, {"nested": {"2": False, "4": 0, "5": "", "6": {}}})
        self.assertIs(data["nested"]["2"], False)
        self.assertIs(type(data["nested"]["4"]), int)

    def test_nil_cannot_hide_duplicate_keys(self):
        for fields in (
            "name=nil, name=true",
            "name=true, name=nil",
            "nil, [1]=2",
            "[1]=nil, nil",
            '[2]=nil, ["2"]=nil',
        ):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "Duplicate"):
                literal("QuestTempoDB={nested={" + fields + "}}")

    def test_sparse_gear_and_snapshot_keep_the_event_sequence(self):
        save = self.out / "sparse.lua"
        fixture = """QuestTempoDB = {playtest = {
            schema=3, id="test", run="example", route="test", synthetic=true, seq=3,
            events={
                {seq=1, session=1, at=0, kind="session", route="test"},
                {seq=2, session=1, at=1, kind="gear", route="test", equipped={nil,7}},
                {seq=3, session=1, at=2, kind="state", route="test",
                 equipped={nil,7,nil,9}, condition={nil,{current=0,max=5}}}
            }
        }}"""
        save.write_text(fixture, encoding="utf-8")
        recording = read_recording(save)
        self.assertEqual(recording["errors"], [])
        self.assertEqual(recording["warnings"], [])
        events = recording["events"]
        self.assertEqual([e["seq"] for e in events], [1, 2, 3])
        self.assertEqual(events[1]["data"]["equipped"], {"2": 7})
        self.assertEqual(events[2]["data"]["equipped"], {"2": 7, "4": 9})
        self.assertEqual(events[2]["data"]["condition"], {"2": {"current": 0, "max": 5}})

        # Malformed non-nil items must still fail and surface the resulting gap.
        save.write_text(fixture.replace("{nil,7}", "{nil,false}"), encoding="utf-8")
        damaged = read_recording(save)
        self.assertTrue(any("Invalid equipped entry" in error for error in damaged["errors"]))
        self.assertTrue(any(w.startswith("Sequence:") for w in damaged["warnings"]))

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
