"""Move scheduled work across a level gate only if the entire policy improves."""

from unittest import TestCase

from optimizer.model import Action, World
from optimizer.refine import before_grind, refine
from optimizer.replay import replay
from tests.test_optimizer import TestMap, delivery, trial

GATE = Action("grind", 705, 2)
ERRAND = (Action("accept", 1), Action("turnin", 1))
FOLLOWUP = (Action("accept", 2), Action("turnin", 2))
PLAN = (GATE,) + ERRAND + FOLLOWUP


def fixture(**fields):
    data, cfg = trial()
    cfg.update(target=3, walkDelay=0)
    data["mobs"] = {"705": dict(data["mobs"]["705"], pos=[1, 25, 1])}
    data["quests"] = {
        "1": delivery("Errand", 1, 200) | fields,
        "2": delivery("Dispatch", 26, 850, [1], start=25) | {"min": 2},
    }
    return World(data, cfg, TestMap())


class EarlyQuests(TestCase):
    def test_move_a_complete_job_before_grinding(self):
        # The errand alone cannot unlock Dispatch. Dropping the grind or
        # swapping a single pickup with it cannot recover this route in one pass.
        w = fixture()
        previous = replay(w, PLAN, strict=True)[0]
        selected, history = refine(w, PLAN, 1)
        self.assertEqual(selected, ERRAND + (GATE,) + FOLLOWUP)
        end = replay(w, selected, strict=True)[0]
        self.assertEqual(end.done, {1, 2})
        self.assertEqual(end.weapon, previous.weapon)
        self.assertEqual((previous.filler, end.filler), (8, 4))
        self.assertLess(end.sec, previous.sec)
        self.assertLess(history[0]["after"], history[0]["before"])

    def test_keep_work_in_place_if_extra_travel_costs_more_than_the_saved_kills(self):
        w = fixture(
            start={"name": "Courier", "pos": [1, 97, 1]},
            end={"name": "Recipient", "pos": [1, 98, 1]},
            xp=50,
        )
        w.q[2]["start"]["pos"] = w.q[2]["end"]["pos"] = [1, 98, 1]
        w.rewards.clear()
        (early,) = before_grind(w, w.start(), PLAN, 0)
        self.assertGreater(
            replay(w, early, strict=True)[0].sec, replay(w, PLAN, strict=True)[0].sec
        )
        self.assertNotEqual(refine(w, PLAN, 1)[0], early)

    def test_grind_pays_for_the_hand_in(self):
        # The player starts with no copper. Loot funds this otherwise cheap move.
        w = fixture(cost=1)
        self.assertEqual(refine(w, PLAN, 1)[0], PLAN)

    def test_no_early_offer_across_restrictions(self):
        for fields in (
            {"timeLimit": 120},
            {"immediate": True},
            {"min": 2},
            {"start": {"name": "Courier", "pos": [2, 1, 1]}},
        ):
            with self.subTest(fields=fields):
                w = fixture(**fields)
                self.assertFalse(list(before_grind(w, w.start(), PLAN, 0)))
        w = fixture()
        route = (GATE, Action("bind", "Station")) + ERRAND
        self.assertFalse(list(before_grind(w, w.start(), route, 0)))
        w.weapons[2]["level"] = 2
        self.assertFalse(list(before_grind(w, w.start(), PLAN, 0)))

    def test_keep_existing_pickup_and_exact_remaining_targets(self):
        w = fixture(
            objectives=[
                {
                    "kind": "gather",
                    "index": 1,
                    "name": "Flowers",
                    "count": 3,
                    "mob": None,
                    "pos": [1, 2, 1],
                    "spots": [],
                }
            ]
        )
        s = w.start()
        w.act(s, ERRAND[0])
        s.progress[1, 1] = 1
        work = (Action("work", 1, 1, 2, (1, 2, 1)), Action("work", 1, 1), ERRAND[1])
        plan = ERRAND[:1] + (GATE,) + work + FOLLOWUP
        (early,) = before_grind(w, s, plan, 1)
        self.assertEqual(early, ERRAND[:1] + work + (GATE,) + FOLLOWUP)
        self.assertEqual(s.progress[1, 1], 1)
        self.assertEqual(s.active, {1})
