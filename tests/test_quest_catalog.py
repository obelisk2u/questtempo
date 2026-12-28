"""Exercise live choices on the actual catalog-to-card path using invented quests."""

import tempfile
import unittest
from pathlib import Path

from tests.test_addon import LuaRuntime, load_client
from tools.build_addon import compile_catalog, stage


def task(name, pickup, *objectives, zone=1, **overrides):
    person = dict(id=77, name="Lamplighter", pos=[zone, pickup, 50])
    return dict(
        title=name, eligible=True, min=1, level=1, requires=[],
        start=person, end=person,
        objectives=[
            dict(index=i, name=title, pos=[zone, x, 50], kind="drop", count=3, mob=81, item=82)
            for i, (title, x) in enumerate(objectives, 1)
        ],
    ) | overrides


def fixture(*quests):
    return dict(
        quests={str(i): q for i, q in enumerate(quests, 1)},
        mobs={"81": dict(name="Hill moth", level=1)},
    )


@unittest.skipUnless(LuaRuntime, "Optional dependency: lupa==2.9")
class LiveOrder(unittest.TestCase):
    def client(self, *quests):
        route = compile_catalog(fixture(*quests), 10, [1, 10, 50])
        with tempfile.TemporaryDirectory() as root:
            lua, ns, c = load_client(stage(Path(root), route))
        lua.execute("""
            local c = ...
            function C_Map.GetBestMapForUnit() return 1 end
            function C_Map.GetMapWorldSize() return 5000, 3000 end
            function WorldMapFrame:GetMapID() return 1 end
            function C_QuestLog.GetQuestObjectives(id)
                local f=c.fact(id)
                local rows={}
                for i=1,3 do
                    rows[i]={numFulfilled=f[i] or 0,numRequired=3,finished=f[i]==3}
                end
                return rows
            end
            function C_QuestLog.GetMaxNumQuestsCanAccept() return c.capacity or 20 end
            -- The companion owns its pins and settings.
            Questie=setmetatable({}, {__index=error,__newindex=error})
        """, c)
        return ns, c

    def test_batch_pickups_then_four_independent_counters(self):
        n, c = self.client(
            task("Lanterns", 10, ("Silk", 20), ("Wax", 22), ("Oil", 19)),
            task("A letter", 11, ("Ink", 23)),
        )
        c.move(.10, .50)
        c.start()
        self.assertEqual(n.current.quest, 1)
        self.assertEqual(c.visiblePins(), 1)
        c.accept(1)
        self.assertEqual((n.current.kind, n.current.quest), ("accept", 2))
        self.assertEqual(c.visiblePins(), 1)
        c.accept(2)
        c.move(.20, .50)
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(c.visiblePins(), 0)

        def counters():
            return {(s.quest, s.index) for s in n.objectiveGroup.values()}

        self.assertEqual(counters(), {(1, 1), (1, 2), (1, 3), (2, 1)})
        self.assertTrue(c.contains("Hill moth"))
        self.assertTrue(c.contains("Any order"))
        # Progress on a secondary quest need not follow the selected row.
        c.fact(2)[1], c.fact(1)[3] = 2, 3
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(counters(), {(1, 1), (1, 2), (2, 1)})
        self.assertTrue(c.contains("2/3"))
        c.fact(1)[1], c.fact(1)[2] = 3, 3
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(counters(), {(2, 1)})
        c.fact(2).ready = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertEqual(n.current.kind, "turnin")
        self.assertIsNone(n.objectiveGroup)

    def test_active_objectives_must_be_near_the_anchor_and_safe(self):
        n, c = self.client(
            task("Garden", 10, ("Rose", 10)),
            task("Wood", 12, ("Fern", 14)),
            task("Rock", 14, ("Moss", 18)),
            task("Field", 10, ("Leaf", 10), zone=2),
            task("Cave", 10, ("Root", 10), level=6),
        )
        for i in range(1, 6):
            c.fact(i).active = True
        c.move(.10, .50)
        c.start()
        self.assertEqual({s.quest for s in n.objectiveGroup.values()}, {1, 2})
        c.command("skip")
        self.assertNotIn(1, {s.quest for s in n.objectiveGroup.values()})
        c.command("undo")
        self.assertIn(1, {s.quest for s in n.objectiveGroup.values()})

    def test_overlapping_spawn_areas_count_even_with_distant_primary_pins(self):
        a = task("West", 10, ("Blue", 10))
        b = task("East", 30, ("Red", 30))
        a["objectives"][0]["spots"] = [[1, 19, 60]]
        b["objectives"][0]["spots"] = [[1, 20, 60]]
        n, c = self.client(a, b)
        c.fact(1).active = c.fact(2).active = True
        c.start()
        self.assertEqual(len(n.objectiveGroup), 2)

    def test_undo_reconsiders_the_closest_pickup(self):
        n, c = self.client(task("Front desk", 10), task("Back desk", 11))
        c.move(.10, .50)
        c.start()
        self.assertEqual(n.current.quest, 1)
        c.command("skip")
        self.assertEqual(n.current.quest, 2)
        c.command("undo")
        self.assertEqual(n.current.quest, 1)

    def test_local_availability_and_capacity_override_compiled_order(self):
        n, c = self.client(
            task("Distant", 10), task("Nearest", 60), task("Followup", 60, requires=[2]),
            task("Conflicting", 60, exclusive=[2]),
        )
        c.move(.60, .50)
        c.start()
        self.assertEqual(n.current.quest, 2)
        c.capacity = 1
        c.accept(2)
        self.assertEqual(n.current.kind, "turnin")
        self.assertEqual(n.next.quest, 3)
        c.finish(2)
        self.assertEqual(n.current.quest, 3)
        c.capacity = 0
        c.emit("QUEST_LOG_UPDATE")
        self.assertFalse(c.contains("grind"))
        c.capacity = 1
        c.fact(99).active = True
        c.emit("QUEST_LOG_UPDATE")
        self.assertIsNone(n.current)
        self.assertTrue(c.contains("Quest log full"))
        self.assertEqual(c.visiblePins(), 0)
