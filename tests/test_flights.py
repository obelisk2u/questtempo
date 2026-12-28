"""Flight master cards in the staged Lua client, without a running game."""

import tempfile
import unittest
from pathlib import Path

from tests.test_addon import LuaRuntime, load_client, replay_example
from tools.build_addon import compile_route, stage


def itinerary():
    steps, catalog = replay_example()
    catalog["quests"]["179"]["level"] = 1
    service = dict(
        steps[4],
        pos=[1426, 50, 50],
        metadata=dict(mode="flight", flightNode=41),
    )
    return [steps[0], dict(steps[2], pos=[1426, 40, 50]), service, steps[-1]], catalog


class FlightBuilder(unittest.TestCase):
    def test_node_requires_a_valid_flight_service(self):
        steps, catalog = itinerary()
        for fields in (
            {"kind": "travel"},
            {"metadata": {"mode": "shop", "flightNode": 41}},
            {"metadata": {"mode": "flight", "flightNode": False}},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                compile_route([dict(steps[2], **fields), steps[-1]], catalog, 30)


@unittest.skipUnless(LuaRuntime, "Optional dependency: lupa==2.9")
class FlightClient(unittest.TestCase):
    def setUp(self):
        steps, catalog = itinerary()
        with tempfile.TemporaryDirectory() as folder:
            self.lua, self.ns, self.c = load_client(
                stage(Path(folder), compile_route(steps, catalog, 30))
            )
        self.lua.execute("""
            local c = ...
            function GetTaxiMapID() return 77 end
            function NumTaxiNodes() return 2 end
            function TaxiNodeGetType(i) return i==1 and c.status or "CURRENT" end
            function C_QuestLog.GetQuestTimers() if c.timed then return {{}} end end
            C_TaxiMap={GetAllTaxiNodes=function(map)
                assert(map==77)
                return {
                    {nodeID=41, slotIndex=1, name="Ridge", state=1},
                    {nodeID=42, slotIndex=2, name="Lake", state=2},
                    {nodeID=43, slotIndex=3, name="Directory only", state=1}
                }
            end}
            Enum={FlightPathState={Current=1, Reachable=2}}
        """, self.c)
        self.c.start()

    def test_approach_during_walk_preserves_progress_and_requires_confirmation(self):
        c, n = self.c, self.ns
        self.assertEqual(n.current.kind, "accept")
        c.move(.50, .50)
        self.assertEqual(n.current.flightNode, 41)
        self.assertEqual(n.next.quest, 179)
        self.assertTrue(c.contains("No purchase needed"))
        self.assertIsNone(n.progress.arrived[n.current.id])
        c.move(.51, .60)
        self.assertEqual(n.current.flightNode, 41)
        c.command("skip")
        self.assertEqual(n.current.quest, 179)
        c.move(.50, .50)
        self.assertEqual(n.current.quest, 179)
        c.command("undo")
        self.assertEqual(n.current.flightNode, 41)
        c.status = "NONE"
        c.emit("TAXIMAP_OPENED")
        self.assertEqual(n.current.flightNode, 41)
        self.assertIsNone(n.db.learnedFlights)
        c.status = "CURRENT"
        c.emit("TAXIMAP_OPENED")
        self.assertTrue(n.db.learnedFlights[41])
        self.assertIsNone(n.db.learnedFlights[42])
        self.assertIsNone(n.db.playtest)
        self.assertEqual(n.current.quest, 179)
        self.assertEqual(n.next.kind, "level")
        self.assertIsNone(n.progress.arrived[n.route[2].id])
        c.accept(179)
        self.assertEqual(n.current.kind, "level")  # No journey back to the master.

    def test_planned_approach_and_manual_acknowledgement(self):
        c, n = self.c, self.ns
        c.accept(179)
        self.assertEqual(n.current.kind, "travel")
        c.move(.4, .5)
        self.assertEqual(n.current.flightNode, 41)
        c.command("done")
        self.assertIsNone(n.db.learnedFlights)
        self.assertEqual(n.current.kind, "level")

    def test_defer_close_pass_during_timed_work_combat_or_review(self):
        c, n = self.c, self.ns
        c.timed = True
        c.move(.5, .5)
        self.assertEqual(n.current.quest, 179)
        c.combat(True)
        c.timed = False
        c.tick(1)
        self.assertEqual(n.current.quest, 179)
        c.combat(False)
        self.assertEqual(n.current.flightNode, 41)
        c.command("back")
        self.assertTrue(n.review)
        c.emit("PLAYER_XP_UPDATE")
        self.assertTrue(n.review)
        self.assertEqual(n.current.flightNode, 41)
        c.tick(1)
        self.assertTrue(n.review)

    def test_only_positive_slots_at_an_open_master_count_for_recording(self):
        c, n = self.c, self.ns
        c.command("start")
        c.status = "REACHABLE"
        c.emit("TAXI_NODE_STATUS_CHANGED")
        self.assertIsNone(n.play.db.verifiedNodes)
        c.emit("TAXIMAP_OPENED")
        self.assertEqual(n.play.db.verifiedNodes[41], "Ridge")
        self.assertEqual(n.play.db.verifiedNodes[42], "Lake")
        self.assertIsNone(n.play.db.verifiedNodes[43])
        self.assertFalse(n.play.db.faults)
        # The recorder alone can establish a known node in an older save.
        n.db.learnedFlights = None
        c.accept(179)
        self.assertEqual(n.current.kind, "level")

    def test_client_without_slot_api_uses_explicit_states_at_open(self):
        self.lua.execute("NumTaxiNodes=nil; TaxiNodeGetType=nil")
        self.c.emit("TAXIMAP_OPENED")
        self.assertTrue(self.ns.db.learnedFlights[41])
