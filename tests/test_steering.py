"""Exercise the visible arrow between mocked client position samples."""

import math
import tempfile
import unittest
from pathlib import Path

from tests.test_addon import LuaRuntime, load_client, replay_example
from tools.build_addon import compile_route, stage


@unittest.skipUnless(LuaRuntime, "Optional dependency: lupa==2.9")
class SteeringTests(unittest.TestCase):
    def setUp(self):
        lua, self.ns, c = load_client()
        self.client = c
        c.start()
        self.arrow = lua.execute("""
            local c = ...
            function GetPlayerFacing() return c.facing end
            function C_Map.GetPlayerMapPosition()
                c.reads = c.reads + 1
                if c.x then return {x=c.x, y=c.y} end
            end
            -- Observe the tip of the first stroke on the card's arrow.
            for i, frame in ipairs(c.frames) do
                if frame.parent == QuestTempoCard and frame.scripts.OnUpdate then
                    local line = c.frames[i+1]
                    assert(line.kind == "line")
                    function line:SetEndPoint(_, owner, x, y)
                        assert(owner == frame)
                        frame.x, frame.y = x, y
                    end
                    return frame
                end
            end
            error("Missing arrow")
        """, c)
        c.facing, c.reads = 0, 0
        c.x, c.y = self.ns.current.x, self.ns.current.y + .06
        self.ns.navigate()
        self.assert_tip(0, 1)

    def assert_tip(self, right, forward):
        self.assertTrue(self.arrow.shown)
        self.assertAlmostEqual(self.arrow.x, 14 * right)
        self.assertAlmostEqual(self.arrow.y, 14 * forward)

    def test_turn_without_another_position_read(self):
        c = self.client
        reads = c.reads
        c.facing = math.pi / 2
        c.tick(.02)
        self.assert_tip(1, 0)
        self.assertEqual(c.reads, reads)

    def test_ease_same_pin_in_world_coordinates_and_reverse_immediately(self):
        c = self.client
        c.x -= .03
        self.ns.navigate()
        self.assertTrue(c.contains("75 yd"))
        self.assert_tip(0, 1)
        c.tick(.04)
        self.assert_tip(1 / math.sqrt(10), 3 / math.sqrt(10))
        c.facing = math.pi / 2
        c.tick(.04)
        self.assert_tip(.8, -.6)
        c.x, c.y = self.ns.current.x + .03, self.ns.current.y - .06
        self.ns.navigate()
        self.assert_tip(-.8, .6)

    def test_change_destination_and_clear_stale_direction(self):
        c = self.client
        c.accept(self.ns.current.quest)
        _, x, y = self.ns.direction(self.ns.current)
        self.assertNotEqual(x, 0)
        self.assert_tip(x, y)
        for off, on in (("back", "resume"), ("hide", "show"), ("mode quests", "mode full")):
            c.command(off)
            self.assertFalse(self.arrow.shown)
            c.command(on)
            self.ns.navigate()
            self.assert_tip(x, y)
        c.combat(True)
        self.assertFalse(self.arrow.shown)
        c.combat(False)
        self.assert_tip(x, y)
        c.facing = None
        c.tick(.02)
        self.assertFalse(self.arrow.shown)
        c.facing, c.x = 0, None
        self.ns.navigate()
        self.assertFalse(self.arrow.shown)

    def test_crossings_still_require_a_live_arrival(self):
        steps, catalog = replay_example()
        route = compile_route([steps[2], steps[2], steps[0], steps[-1]], catalog, 30)
        with tempfile.TemporaryDirectory() as root:
            lua, ns, c = load_client(stage(Path(root), route))
        c.start()
        first = ns.current.id
        self.assertEqual(ns.current.kind, "travel")
        lua.execute("function UnitOnTaxi() return true end")
        c.move(ns.current.x, ns.current.y)
        self.assertEqual(ns.current.id, first)
        lua.execute("function UnitOnTaxi() return false end")
        c.tick(.02)
        self.assertEqual(ns.current.id, first)
        c.tick(.125)
        self.assertEqual(ns.current.id, ns.route[2].id)
        c.tick(.125)
        self.assertEqual(ns.current.kind, "accept")
