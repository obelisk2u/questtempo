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
            (steps[:-1], catalog, 30),
            (steps, catalog, 20),
            ([dict(steps[0], pos=[1426, 10, 101])] + steps[1:], catalog, 30),
            ([dict(steps[3], goals=[[179, 1, 9]])] + steps[4:], catalog, 30),
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                compile_route(*options)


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
    def test_intro_and_quest_log(self):
        lua, ns, c = load_client()
        c.start()
        self.assertEqual(lua.globals().SLASH_QUESTTEMPO1, "/qt")
        self.assertEqual(ns.current.quest, 179)
        self.assertIsNone(ns.db.playtest)
        c.command("plan")
        c.command("plan stops")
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
        self.assertEqual(ns.current.level, 3)
        c.level(3)
        self.assertEqual(ns.current.quest, 182)
        c.finish(182)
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
        # If both counters are already complete, skip their preceding travel too.
        for q in (179, 183):
            c.fact(q).active = c.fact(q).ready = True
        c.start()
        self.assertEqual(ns.current.kind, "service")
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
        self.assertEqual(len(ns.route), len(forecast))
        for i, card in enumerate(forecast, 1):
            self.assertEqual(ns.route[i].id, card["id"])
            self.assertEqual(ns.route[i].group, card["group"])
        c.accept(179)
        c.accept(183)
        self.assertEqual(ns.current.kind, "travel")
        c.move(.25, .75)
        self.assertEqual(ns.current.partial, 3)
        self.assertIn("Also", ns.note)
        c.fact(179).count = 3
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.quest, 183)
        c.fact(183).ready = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.kind, "service")
        c.command("done")
        self.assertEqual(ns.current.index, 1)
        self.assertIsNone(ns.current.partial)
        c.finish(179)
        c.finish(183)
        self.assertEqual(ns.current.level, 30)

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
