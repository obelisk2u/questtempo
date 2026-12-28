"""Synthetic Lua 5.1 client tests, including the Python recorder boundary."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from optimizer.forecast import expanded_cards
from optimizer.recording import literal, read_recording
from tools.build_addon import SOURCE, compile_route, stage

try:
    from lupa.lua51 import LuaRuntime
except ImportError:
    LuaRuntime = None


def replay_example() -> tuple[list, dict]:
    """A tiny in-memory protocol test. Never install these fabricated instructions."""
    contact = dict(name="Test contact", id=42, kind="npc")
    goal = dict(kind="drop", index=1, mob=705, item=750, name="Test counter", count=8)
    quest = dict(
        title="Example", min=1, requires=[], start=contact, end=contact, objectives=[goal]
    )
    catalog = {"quests": {"179": quest, "183": quest}}

    def step(n, kind, **fields):
        return dict(decision=n, level=1, pos=[1426, 25, 75], text="Test", kind=kind, **fields)

    return [
        step(1, "accept", quest=179),
        step(2, "accept", quest=183),
        step(3, "travel"),
        step(3, "objective", goals=[[179, 1, 3], [183, 1, 8]]),
        step(4, "service"),
        step(5, "objective", goals=[[179, 1, 8]]),
        step(6, "turnin", quest=179),
        step(7, "turnin", quest=183),
        step(8, "grind", until=30),
    ], catalog


class AddonBuilderTests(unittest.TestCase):
    def test_manifest_and_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = stage(Path(directory))
            names = {p.name for p in dest.iterdir()}
            source_files = {p.name for p in SOURCE.iterdir() if not p.name.startswith(".")}
            self.assertEqual(names, source_files)
            credit = (dest / "Credits.txt").read_text(encoding="utf-8")
            self.assertIn((SOURCE.parents[1]/"LICENSE.md").read_text(encoding="utf-8"), credit)
            self.assertIn("Data from Efficient Games", credit)
            self.assertIn("Data from the Forever guide's players", credit)
            self.assertEqual((dest / "Route.lua").read_bytes(), (SOURCE / "Route.lua").read_bytes())
            with self.assertRaises(FileExistsError):
                stage(Path(directory))

    def test_rejects_bad_route(self):
        steps, catalog = replay_example()
        for options in (
            (steps, dict(catalog, synthetic=True), 30),
            (dict(steps=steps, synthetic=True), catalog, 30),
            ([steps[i] for i in (2, 4, 8)], catalog, 30),
            (dict(steps=steps[:-1], target=20), catalog, 30),
            (steps, catalog, 20),
            ([dict(steps[0], pos=[1426, 10, 101])] + steps[1:], catalog, 30),
            ([dict(steps[3], goals=[[179, 1, 9]])] + steps[4:], catalog, 30),
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                compile_route(*options)

    def test_rejects_invalid_forecast_id_even_on_filtered_rows(self):
        steps, catalog = replay_example()
        raw = [steps[2], steps[0], steps[-1]]
        cards = expanded_cards(raw, catalog, 30, {"1426": "Test"})
        for card, step in zip(cards, raw, strict=True):
            card["pos"] = step["pos"]
        cards[0]["id"] = "opt-3-99"
        with self.assertRaises(ValueError):
            compile_route({"cards": cards}, catalog, 30)

    def test_unsafe_work_excluded_from_raw_replays(self):
        steps, catalog = replay_example()
        catalog["quests"]["433"] = dict(catalog["quests"]["179"], level=11)
        for bad in (
            dict(steps[0], quest=433),
            dict(steps[3], goals=[[433, 1, 8]]),
            dict(steps[-1], metadata={"mob": 1117}),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compile_route([steps[1], bad, steps[-1]], catalog, 30)
        catalog["quests"]["179"]["objectives"][0]["mob"] = 1117
        with self.assertRaises(ValueError):
            compile_route(steps, catalog, 30)


def load_client(folder=SOURCE):
    lua = LuaRuntime(register_eval=False, register_builtins=False)
    ns = lua.table()
    mock = Path(__file__).parent / "addon" / "mock.lua"
    client = lua.execute(mock.read_text(encoding="utf-8"), name="mock.lua")
    for name in (folder / "QuestTempo.toc").read_text(encoding="utf-8").splitlines():
        if name.endswith(".lua"):
            lua.execute((folder / name).read_text(encoding="utf-8"), "QuestTempo", ns, name=name)
    return lua, ns, client


@unittest.skipUnless(LuaRuntime, "Optional dependency: lupa==2.9")
class AddonClientTests(unittest.TestCase):
    def generated(self, steps, catalog, target=30):
        with tempfile.TemporaryDirectory() as folder:
            return load_client(stage(Path(folder), compile_route(steps, catalog, target)))

    def test_quest_only_input_requires_no_terminal_hunt(self):
        steps, catalog = replay_example()
        _, ns, c = self.generated([steps[0], steps[5], steps[6]], catalog)
        c.start()
        self.assertEqual(len(ns.route), 3)
        self.assertEqual(ns.current.kind, "accept")
        c.accept(179)
        self.assertEqual(ns.current.kind, "objective")
        c.fact(179).count = 8
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.kind, "turnin")
        c.finish(179)
        self.assertIsNone(ns.current)

    def test_solo_threshold_in_both_inputs(self):
        steps, catalog = replay_example()
        catalog["quests"]["179"].update(min=6, level=11)
        raw = [steps[2], steps[0], steps[-1]]
        expanded = expanded_cards(raw, catalog, 30, {"1426": "Test"})
        for card, step in zip(expanded, raw, strict=True):
            card["pos"] = step["pos"]
        # A stale forecast cannot weaken the current catalog guard.
        expanded[1].update(safeLevel=6, questLevel=8)
        for data in (raw, {"cards": expanded}):
            with self.subTest(expanded=isinstance(data, dict)):
                _, ns, c = self.generated(data, catalog)
                c.start()
                c.command("start")
                c.level(8)
                self.assertEqual(len(ns.route), 1)
                self.assertEqual(ns.route[1].level, 6)
                self.assertEqual(ns.route[1].safeLevel, 9)
                self.assertEqual(ns.route[1].questLevel, 11)
                self.assertIsNone(ns.current)
                self.assertIsNone(ns.next)
                self.assertEqual(c.visiblePins(), 0)
                self.assertFalse(c.contains("Hunt lower-level"))
                c.command("skip")
                c.command("done")
                self.assertIsNone(ns.current)
                c.level(9)
                self.assertEqual(ns.current.kind, "accept")
                self.assertEqual(ns.current.quest, 179)
                self.assertFalse(ns.db.playtest.faults)

    def test_late_native_difficulty_rechecked_at_quest_page(self):
        steps, catalog = replay_example()
        catalog["quests"]["179"].update(min=8, level=9)
        _, ns, c = self.generated(steps, catalog)
        c.start()
        c.command("quests on")
        self.assertIsNone(ns.current)
        c.level(8)
        self.assertEqual(ns.current.quest, 179)
        c.fact(179).difficulty = 11
        c.detail(179, 42)
        self.assertEqual(c.requests, 0)
        self.assertEqual(ns.current.quest, 183)
        c.level(9)
        self.assertEqual(ns.current.quest, 179)
        c.detail(179, 42)
        self.assertEqual(c.requests, 1)

    def test_live_log_raises_floor_on_shared_hunt_and_ready_turnin_passes(self):
        steps, catalog = replay_example()
        catalog["quests"]["179"].update(level=8)
        catalog["quests"]["183"] = dict(catalog["quests"]["179"], title="Hard")
        _, ns, c = self.generated([steps[i] for i in (2, 3, 7, 8)], catalog)
        c.fact(179).active = c.fact(183).active = True
        c.fact(183).difficultyLevel = 11
        c.start()
        c.level(8)
        self.assertEqual(ns.current.quest, 179)
        self.assertEqual([s.quest for s in ns.objectiveGroup.values()], [179])
        self.assertFalse(c.contains("Hard"))
        self.assertEqual(c.visiblePins(), 0)
        c.fact(179).ready = c.fact(183).ready = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.kind, "turnin")
        self.assertEqual(ns.current.quest, 183)

    def test_excluded_quest_only_when_ready_to_turn_in(self):
        steps, catalog = replay_example()
        catalog["quests"]["433"] = dict(catalog["quests"]["179"], level=11, eligible=False)
        _, ns, c = self.generated([dict(steps[6], quest=433), steps[-1]], catalog)
        c.fact(433).active = True
        c.start()
        c.level(8)
        self.assertIsNone(ns.current)
        c.fact(433).ready = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.kind, "turnin")
        self.assertEqual(ns.current.quest, 433)

    def test_legacy_missing_nominal_warns_and_stays_manual(self):
        steps, catalog = replay_example()
        _, ns, c = self.generated(steps, catalog)
        c.start()
        c.command("quests on")
        self.assertTrue(c.contains("Quest level unknown"))
        c.detail(179, 42)
        self.assertEqual(c.requests, 0)

    def test_native_restriction_falls_back_to_stricter_forecast(self):
        steps, catalog = replay_example()
        catalog["quests"]["179"].update(level=10)
        cards = expanded_cards([steps[0], steps[-1]], catalog, 30, {"1426": "Test"})
        for card in cards:
            card["pos"] = steps[0]["pos"]
        cards[0]["safeLevel"] = 10
        _, ns, c = self.generated({"cards": cards}, catalog)
        c.start()
        c.secret(True)
        c.level(9)
        self.assertIsNone(ns.current)
        c.level(10)
        self.assertEqual(ns.current.kind, "accept")

    def test_dangerous_objective_waits_while_other_quests_are_available(self):
        steps, catalog = replay_example()
        catalog["mobs"] = {"705": {"level": 11}}
        grind = dict(steps[-1], metadata={"mob": 705}, text="High camp")
        _, ns, c = self.generated([steps[4], steps[2], steps[5], steps[1], grind], catalog)
        c.fact(179).active = True
        c.start()
        c.level(8)
        self.assertEqual(ns.current.quest, 183)
        self.assertEqual(ns.current.kind, "accept")
        self.assertIsNone(ns.next)
        self.assertFalse(c.contains("High camp"))
        c.level(9)
        self.assertEqual(ns.current.kind, "objective")
        self.assertEqual(ns.current.quest, 179)
        self.assertEqual(ns.current.mob, 705)
        self.assertEqual(ns.current.safeLevel, 9)

    def test_intro_and_quest_log(self):
        lua, ns, c = load_client()
        c.start()
        self.assertEqual(lua.globals().SLASH_QUESTTEMPO1, "/qt")
        self.assertEqual(ns.current.quest, 179)
        self.assertIsNone(ns.db.playtest)
        c.command("plan")
        c.command("plan")
        c.command("mode quests")
        c.command("map focus")
        c.command("skip")
        self.assertEqual(ns.current.quest, 183)
        c.command("undo")
        c.accept(179)
        self.assertEqual(ns.current.kind, "objective")
        c.secret(True)
        c.secret(False)
        c.fact(179).count = 6
        c.emit("QUEST_LOG_UPDATE")
        self.assertTrue(c.contains("6/8"))
        c.combat(True)
        c.fact(179).ready = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.kind, "objective")
        c.combat(False)
        self.assertEqual(ns.current.kind, "turnin")
        self.assertEqual(ns.sameContactSteps()[1].quest, 233)
        c.command("back")
        self.assertIsNotNone(ns.review)
        c.command("resume")
        c.command("mode full")
        c.finish(179)
        c.level(2)
        c.accept(233)
        c.finish(233)
        c.accept(234)
        c.accept(183)
        c.finish(183)
        c.finish(234)
        c.accept(182)
        self.assertIsNone(ns.current)
        c.level(3)
        self.assertEqual(ns.current.quest, 182)
        self.assertEqual(ns.current.kind, "objective")
        c.finish(182)
        self.assertIsNone(ns.current)
        c.level(4)
        self.assertTrue(ns.finished)
        self.assertIsNone(ns.current)
        self.assertIsNone(ns.db.playtest)

    def test_mismatched_recording_is_read_only(self):
        _, ns, c = load_client()
        c.start()
        c.command("start")
        c.emit("PLAYER_LOGOUT")
        previous = ns.db.playtest
        previous.key = "different-program"
        before = previous.seq
        ns.play.db = None
        ns.play.login(True)
        self.assertIsNone(ns.play.db)
        self.assertTrue(ns.play.error)
        self.assertEqual(ns.db.playtest.seq, before)
        self.assertEqual(ns.db.playtest.key, "different-program")

    def test_ineligible_character(self):
        _, ns, c = load_client()
        c.start(True)
        c.command("start")
        self.assertTrue(ns.ineligible)
        self.assertIsNone(ns.current)
        self.assertIsNone(ns.db.playtest)

    def test_helper_requires_opt_in_and_exact_contact(self):
        _, ns, c = load_client()
        c.start()
        c.detail(179, 658)
        self.assertEqual(c.requests, 0)
        c.command("quests on")
        c.detail(179, 658, True)
        c.detail(179, 714)
        c.detail(233, 658)
        self.assertEqual(c.requests, 0)
        c.detail(179, 658)
        self.assertEqual(c.requests, 1)
        self.assertEqual(ns.current.kind, "accept")
        self.assertIsNone(ns.db.playtest)

    def test_reward_consent_and_revalidation(self):
        _, ns, c = load_client()
        c.start()
        c.command("quests on")
        c.accept(179)
        c.fact(179).ready = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.kind, "turnin")
        c.rewardPage()
        c.tick(1)
        self.assertIsNone(c.reward)
        c.command("rewards on")
        c.rewardPage()
        c.command("hide")
        c.tick(1)
        self.assertIsNone(c.reward)
        c.command("show")
        c.rewardPage()
        self.assertIsNone(c.reward)
        c.tick(1)
        self.assertEqual(c.reward, 1)
        self.assertEqual(ns.current.kind, "turnin")

    def test_loot_denominator(self):
        for item, ambiguous, readable, expected in (
            (750, False, True, True),
            (1, False, True, False),
            (1, True, True, None),
            (1, False, False, None),
        ):
            with self.subTest(item=item, ambiguous=ambiguous, readable=readable):
                _, ns, c = load_client()
                c.start()
                c.command("start")
                c.accept(179)
                c.mob, c.drop, c.ambiguous = 705, item, ambiguous
                c.logInCombat = readable
                c.combat(True)
                c.tick(3)
                c.dead = True
                c.tick(1)
                c.combat(False)
                c.emit("LOOT_READY")
                c.emit("LOOT_READY")
                c.emit("LOOT_CLOSED")
                windows = [
                    e for e in ns.db.playtest.events.values()
                    if not isinstance(e, str) and e.kind == "loot"
                ]
                self.assertEqual(len(windows), 1)
                outcome = windows[0].results
                self.assertIs(None if outcome is None else outcome["179.1"], expected)

    def test_forecast_package(self):
        steps, catalog = replay_example()
        cards = expanded_cards(steps, catalog, 30, {"1426": "Test"})
        for card in cards:
            card["pos"] = steps[card["group"] - 1]["pos"]
            if card["kind"] == "objective":
                card["need"] = card.get("partial") or 8
        route = {"steps": steps, "cards": cards, "target": 30}
        with tempfile.TemporaryDirectory() as folder:
            _, ns, c = load_client(stage(Path(folder), compile_route(route, catalog, 30)))
        # A completed hunt leads straight to its hand-in despite legacy service stops.
        for q in (179, 183):
            c.fact(q).active = c.fact(q).ready = True
        c.start()
        self.assertEqual(ns.current.kind, "turnin")
        self.assertEqual(ns.current.quest, 179)
        self.assertEqual(ns.current.area, "Test")
        c.command("start")
        c.level(30)
        c.tick(2)
        self.assertTrue(ns.finished)
        self.assertEqual(ns.db.playtest.status, "complete")
        self.assertFalse(ns.db.playtest.faults)
        count = ns.db.playtest.seq
        c.tick(1)
        self.assertEqual(ns.db.playtest.seq, count)

    def test_generated_route(self):
        steps, catalog = replay_example()
        # Malformed text must remain data, including Lua delimiters and WoW escapes.
        steps[0]["text"] = '"}; touched = true -- |Tignored|t'
        steps[0]["metadata"] = {"quest": 777, "unrelated": "discard"}
        compiled = compile_route(steps, catalog, 30)
        self.assertNotIn("discard", compiled)
        with tempfile.TemporaryDirectory() as directory:
            lua, ns, c = load_client(stage(Path(directory), compiled))
        c.start()
        self.assertIsNone(lua.globals().touched)
        self.assertIn("||T", ns.current.text)
        self.assertEqual(ns.current.quest, 179)
        forecast = expanded_cards(steps, catalog, 30, {"1426": "Test"})
        retained = [s for s in forecast if s["kind"] in {"accept", "objective", "turnin"}]
        self.assertEqual(len(ns.route), len(retained))
        for i, card in enumerate(retained, 1):
            self.assertEqual(ns.route[i].kind, card["kind"])
            self.assertEqual(ns.route[i].id, card["id"])
            self.assertEqual(ns.route[i].group, card["group"])
        c.accept(179)
        c.accept(183)
        self.assertEqual(ns.current.kind, "objective")
        self.assertEqual(ns.current.partial, 3)
        self.assertCountEqual([s.quest for s in ns.objectiveGroup.values()], [179, 183])
        c.fact(179).count = 3
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.quest, 183)
        c.fact(183).ready = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.kind, "objective")
        self.assertEqual(ns.current.quest, 179)
        self.assertEqual(ns.current.index, 1)
        self.assertIsNone(ns.current.partial)
        c.finish(179)
        c.finish(183)
        self.assertIsNone(ns.current)
        self.assertIsNone(ns.next)

    def test_record_reload_and_decode(self):
        _, ns, c = load_client()
        c.start()
        c.command("start")
        c.command("preflight")
        c.accept(179)
        c.mob = 705
        c.combat(True)
        c.tick(3)
        c.dead = True
        c.tick(2)
        c.combat(False)
        c.command("flag obstacle")
        c.command("flag guide unwanted-text")
        c.command("pause")
        c.tick(90)
        c.command("resume")
        c.level(2)
        c.tick(2)
        c.emit("PLAYER_LOGOUT")
        prior = ns.db.playtest.seq
        # Transfer primitive values between isolated VMs, without evaluating a save file.
        source = literal(c.save())
        lua, ns, c = load_client()

        def table(obj):
            if isinstance(obj, dict):
                return lua.table_from({
                    int(k) if k.isdecimal() else k: table(v) for k, v in obj.items()
                })
            return obj

        lua.globals().QuestTempoDB = table(source)
        c.start()
        self.assertEqual(ns.db.playtest.session, 2)
        self.assertGreater(ns.db.playtest.seq, prior)
        c.tick(1)
        c.command("end")
        end = ns.db.playtest.seq
        c.tick(1)
        self.assertEqual(ns.db.playtest.seq, end)
        self.assertEqual(ns.db.playtest.status, "ended")
        self.assertFalse(ns.db.playtest.faults, ns.db.playtest.lastFault)
        text = c.save()
        for marker in ("Creature-", "unwanted-text", "Live 179"):
            self.assertNotIn(marker, text)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "QuestTempo.lua"
            path.write_text(text, encoding="utf-8")
            report = read_recording(path, experiment="QT")
        self.assertFalse(report["errors"], report["errors"])
        kinds = {r["kind"] for r in report["events"]}
        self.assertTrue({"state", "position", "kill", "flag", "checkpoint", "step"} <= kinds)


if __name__ == "__main__":
    unittest.main()
