"""Quest cards must not steer the player or advance on physical contact."""

import tempfile
import unittest
from pathlib import Path

from tests.test_addon import LuaRuntime, load_client, replay_example
from tools.build_addon import compile_route, stage


@unittest.skipUnless(LuaRuntime, "Optional dependency: lupa==2.9")
class QuestOnlyTests(unittest.TestCase):
    def test_intro_never_draws_an_arrow_or_reads_facing_for_guidance(self):
        lua, ns, c = load_client()
        lua.execute("""
            local c = ...
            -- The pickup marker draws a ring when the world map is open.
            WorldMapFrame:Hide()
            c.facingReads = 0
            function GetPlayerFacing() c.facingReads = c.facingReads + 1 return 0 end
        """, c)
        c.start()
        for view in ("full", "quests"):
            c.command("mode " + view)
            c.move(.2, .65)
            c.move(ns.current.x, ns.current.y)
            c.tick(1)
            self.assertEqual(ns.current.quest, 179)
            self.assertEqual(ns.current.kind, "accept")
            self.assertFalse(any(frame.kind == "line" for frame in c.frames.values()))
        self.assertEqual(c.facingReads, 0)
        self.assertIsNone(ns.navigate)
        self.assertIsNone(ns.direction)
        self.assertEqual({s.kind for s in ns.route.values()}, {"accept", "objective", "turnin"})

    def test_legacy_transit_flight_and_hunt_cards_never_reappear(self):
        steps, catalog = replay_example()
        flight = dict(steps[4], metadata=dict(mode="flight", flightNode=41))
        raw = [steps[2], steps[0], flight, steps[2], steps[5], steps[6], steps[-1]]
        with tempfile.TemporaryDirectory() as root:
            _, ns, c = load_client(stage(Path(root), compile_route(raw, catalog, 30)))
        c.start()
        self.assertEqual([ns.route[i].kind for i in range(1, 4)], ["accept", "objective", "turnin"])
        self.assertEqual(len(ns.route), 3)
        self.assertEqual(ns.current.id, "opt-1-2")
        c.move(.25, .75)
        c.command("done")
        self.assertEqual(ns.current.kind, "accept")
        c.accept(179)
        self.assertEqual(ns.current.id, "opt-5-5")
        c.move(.25, .75)
        c.combat(True)
        c.tick(1)
        c.combat(False)
        self.assertEqual(ns.current.kind, "objective")
        c.fact(179).ready = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(ns.current.kind, "turnin")
        c.finish(179)
        self.assertIsNone(ns.current)
        self.assertIsNone(ns.next)
