"""Taxi observations belong to the opt-in recorder, never the quest plan."""

import unittest

from tests.test_addon import LuaRuntime, load_client


@unittest.skipUnless(LuaRuntime, "Optional dependency: lupa==2.9")
class FlightRecordingTests(unittest.TestCase):
    def setUp(self):
        self.lua, self.ns, self.c = load_client()
        self.lua.execute("""
            local c = ...
            function GetTaxiMapID() return 77 end
            function NumTaxiNodes() return 2 end
            function TaxiNodeGetType(i) return i==1 and c.status or "CURRENT" end
            C_TaxiMap={GetAllTaxiNodes=function(map)
                assert(map==77)
                return {
                    {nodeID=41, slotIndex=1, name="Ridge", state=1},
                    {nodeID=42, slotIndex=2, name="Lake", state=2},
                    {nodeID=43, slotIndex=3, name="Directory only", state=0}
                }
            end}
            Enum={FlightPathState={Current=1, Reachable=2}}
        """, self.c)
        self.c.start()

    def test_only_confirmed_slots_at_an_open_master_count(self):
        c, n = self.c, self.ns
        first = n.current.id
        c.status = "NONE"
        c.emit("TAXIMAP_OPENED")
        self.assertIsNone(n.db.playtest)
        c.command("start")
        c.emit("TAXI_NODE_STATUS_CHANGED")
        self.assertIsNone(n.play.db.verifiedNodes)
        c.emit("TAXIMAP_OPENED")
        self.assertIsNone(n.play.db.verifiedNodes[41])
        self.assertEqual(n.play.db.verifiedNodes[42], "Lake")
        c.status = "REACHABLE"
        c.emit("TAXIMAP_OPENED")
        self.assertEqual(n.play.db.verifiedNodes[41], "Ridge")
        self.assertIsNone(n.play.db.verifiedNodes[43])
        self.assertFalse(n.play.db.faults)
        self.assertEqual(n.current.id, first)
        self.assertIsNone(n.db.learnedFlights)

    def test_client_without_slot_api_uses_explicit_states_at_open(self):
        self.lua.execute("NumTaxiNodes=nil; TaxiNodeGetType=nil")
        self.c.command("start")
        self.c.emit("TAXIMAP_OPENED")
        known = self.ns.play.db.verifiedNodes
        self.assertEqual(dict(known), {41: "Ridge", 42: "Lake"})
