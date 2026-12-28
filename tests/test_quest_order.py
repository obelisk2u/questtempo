"""Synthetic checks of quest-only priorities, independent of XP assumptions."""

from graphlib import CycleError
from unittest import TestCase

from optimizer.quest_order import plan
from tests.test_optimizer import delivery

START = (1, 1, 1)


def errand(*spawns, **changes):
    q = delivery("Botany", 1, 0)
    q["objectives"] = [
        {
            "kind": "gather",
            "name": "Flowers",
            "index": i,
            "count": 3,
            "pos": (1, x, 1),
        }
        for i, x in enumerate(spawns, 1)
    ]
    return q | changes


def bundle(*quests):
    return {"synthetic": True, "quests": {str(i): q for i, q in enumerate(quests, 1)}}


def summary(steps):
    return [(s["kind"], s["quest"]) for s in steps]


class QuestOrder(TestCase):
    def test_cluster_contacts_and_sort_counters_across_quests(self):
        data = bundle(errand(50, 30), errand(31))
        steps = plan(data, START, maps={"1": "Valley"})
        self.assertEqual(
            summary(steps),
            [
                ("accept", 1),
                ("accept", 2),
                ("objective", 1),
                ("objective", 2),
                ("objective", 1),
                ("turnin", 1),
                ("turnin", 2),
            ],
        )
        self.assertEqual([s["goals"] for s in steps[2:5]], [[[1, 2, 3]], [[2, 1, 3]], [[1, 1, 3]]])
        self.assertEqual([s["pos"][1] for s in steps], [1, 1, 30, 31, 50, 1, 1])
        self.assertTrue(all(s["area"] == "Valley" for s in steps))
        self.assertIn("Pickup", steps[0]["text"])
        self.assertIn("Return", steps[-1]["text"])
        self.assertEqual([s["decision"] for s in steps], list(range(1, 8)))
        data["quests"] = dict(reversed(data["quests"].items()))
        self.assertEqual(plan(data, START, maps={1: "Valley"}), steps)

    def test_subset_pulls_parents_before_children_even_without_xp(self):
        data = bundle(errand(requires=[2]), errand(requires=[3]), errand(), errand())
        steps = plan(data, START, subset=[1])
        self.assertEqual([s["quest"] for s in steps], [3, 3, 2, 2, 1, 1])
        self.assertEqual(plan(data, START, subset=[]), [])
        with self.assertRaises(ValueError):
            plan(data, START, subset=[5])
        data["quests"]["3"]["requires"] = [1]
        with self.assertRaises(CycleError):
            plan(data, START)

    def test_skip_unsafe_work_and_dependents(self):
        data = bundle(
            errand(repeatable=True),
            errand(unsafe=True),
            errand(group=3),
            errand(risk=3),
            errand(requires=[4]),
            errand(eligible=False),
            errand(requires=[999]),
            errand(risk=2, group=None),
            errand(20),
        )
        data["quests"]["8"]["class"] = None
        data["quests"]["9"]["objectives"][0].update(kind="kill", mob=100)
        data["mobs"] = {"100": {"level": 1, "risk": 3}}
        self.assertEqual(summary(plan(data, START)), [("accept", 8), ("turnin", 8)])

    def test_offer_floor_and_highest_spawn_level_are_separate(self):
        data = bundle(errand(20, min=4, level=8), errand(min=3), errand(25, min=1))
        for i, mob in ((1, 101), (3, 102)):
            data["quests"][str(i)]["objectives"][0].update(kind="kill", mob=mob)
        data["mobs"] = {"101": {"level": 8, "levels": [8, 10]}, "102": {"levels": [11]}}
        steps = plan(data, START, target=9)
        self.assertEqual([s["quest"] for s in steps], [2, 2, 1, 1, 1])
        self.assertEqual([steps[i]["metadata"]["safeLevel"] for i in (0, 2, 3)], [3, 6, 8])
        self.assertNotIn("metadata", steps[4])

    def test_active_slots_and_urgent_work(self):
        for fields in ({"timeLimit": 90}, {"immediate": True}, {}):
            with self.subTest(fields=fields):
                data = bundle(errand(20, **fields), errand(20))
                steps = plan(data, START, capacity=2 if fields else 1)
                self.assertEqual([s["quest"] for s in steps], [1, 1, 1, 2, 2, 2])

    def test_directed_cost_controls_order_and_preserves_reviewed_positions(self):
        data = bundle(errand(15, 40))
        travel = {(1, 15): 700, (1, 40): 300, (40, 15): 200, (15, 1): 120}
        steps = plan(data, START, distance=lambda a, b: travel[a[1], b[1]])
        self.assertEqual([s["pos"][1] for s in steps], [1, 40, 15, 1])
        with self.assertRaises(ValueError):
            plan(data, START, distance=lambda a, b: -1)

    def test_full_catalog_uses_bounded_number_of_distance_queries(self):
        count, calls = 400, 0
        data = bundle(*(errand(20 + i / count) for i in range(count)))

        def yards(a, b):
            nonlocal calls
            calls += 1
            return abs(a[1] - b[1]) * 50

        steps = plan(data, START, distance=yards)
        self.assertEqual(len(steps), 3 * count)
        self.assertLess(calls, count * 3 * 21)
