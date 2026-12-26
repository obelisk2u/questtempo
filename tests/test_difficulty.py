"""Solo difficulty applies to proposed work, old plans and live checkpoints."""

from copy import deepcopy
from unittest import TestCase

from optimizer.forecast import expanded_cards
from optimizer.inputs import profile, world
from optimizer.model import Action, Infeasible, World, quest_floor, read
from optimizer.replay import replay, requirement
from optimizer.search import offers, ranked_grinds


def fixture(*, synthetic=True):
    cfg = profile() | {"maxQuestDelta": 3, "synthetic": synthetic}
    data = read(cfg["catalogFile"])
    data["synthetic"] = synthetic
    # In this fictional map, one extra encounter uses the same identifiers as
    # the excluded game encounter. Fixture numbers alone must not trigger a ban.
    data["mobs"]["1117"] = data["mobs"]["705"].copy()
    quest = deepcopy(data["quests"]["1"])
    quest["objectives"][0]["mob"] = 1117
    data["quests"]["433"] = quest
    data["quests"]["1"]["level"] = 4
    return World(data, cfg, world().travel)


def hold(s, quest, count=0):
    s.active |= {quest}
    s.progress[quest, 1] = count


class DifficultyTests(TestCase):
    def test_nominal_and_offer_levels_are_distinct(self):
        for nominal, minimum, expected in (
            (10, 6, 8),
            (11, 6, 9),
            (12, 6, 10),
            (13, 6, 11),
            (10, 10, 10),
        ):
            self.assertEqual(quest_floor({"level": nominal, "min": minimum}, 3), expected)
        self.assertEqual(quest_floor({"level": 10, "min": 1}, 1), 9)
        with self.assertRaises(ValueError):
            quest_floor({"level": 11, "min": 6}, -1)

    def test_search_and_direct_accept_agree(self):
        w = fixture()
        s = w.start()
        self.assertNotIn(1, offers(w, s))
        with self.assertRaises(Infeasible):
            w.act(s, Action("accept", 1))
        w.gain(s, 400)
        self.assertIn(1, offers(w, s))
        w.act(s, Action("accept", 1))
        self.assertIn(1, s.active)

    def test_replay_delays_pickup_even_with_legacy_profile(self):
        w = fixture()
        policy = (Action("accept", 1), Action("work", 1, 1), Action("turnin", 1))
        end, trace, issues = replay(w, policy, guide=True, strict=True)
        self.assertFalse(issues)
        self.assertGreaterEqual(trace[0]["level"], 2)
        self.assertEqual(end.steps[0]["kind"], "grind")
        self.assertEqual(end.steps[0]["until"], 2)
        self.assertTrue(any(r["kind"] == "accept" for r in end.steps))
        self.assertEqual(end.level, w.target)

    def test_held_quest_does_not_extend_a_safe_hunt(self):
        w = fixture()
        s = w.start(report=True, guide=True)
        hold(s, 1)
        with self.assertRaises(Infeasible):
            w.act(s, Action("work", 1, 1))
        self.assertEqual(requirement(w, Action("turnin", 1), s), 2)
        # The pelt quest needs one more success. The harder quest still needs
        # twelve kills. Let it receive incidental credit without adding a target.
        hold(s, 2, 7)
        w.act(s, Action("work", 2, 1))
        self.assertEqual(s.pulls, 2)
        self.assertEqual(s.progress[1, 1], 2)
        self.assertEqual(s.steps[-1]["goals"], [[2, 1, 8]])
        s.progress[1, 1] = 12
        self.assertEqual(requirement(w, Action("turnin", 1), s), 1)
        w.act(s, Action("turnin", 1))
        self.assertIn(1, s.done)

    def test_excluded_encounter_is_never_a_fallback(self):
        w = fixture(synthetic=False)
        s = w.start()
        self.assertNotIn(433, offers(w, s))
        self.assertNotIn(1117, w.grinds)
        self.assertNotIn(1117, {a.key for a in ranked_grinds(w, s)})
        with self.assertRaises(Infeasible):
            w.act(s, Action("grind", 1117, 2))
        hold(s, 433)
        with self.assertRaises(Infeasible):
            w.act(s, Action("work", 433, 1))
        with self.assertRaises(Infeasible):
            requirement(w, Action("turnin", 433), s)
        s.progress[433, 1] = 12
        w.act(s, Action("turnin", 433))
        self.assertIn(433, s.done)
        sim = fixture()
        self.assertIn(1117, sim.grinds)
        self.assertTrue(sim.available(sim.start(), 433))

    def test_high_end_of_spawn_range_limits_fallbacks(self):
        cfg = profile()
        data = read(cfg["catalogFile"])
        data["mobs"]["705"]["levels"] = [1, 4]
        w = World(data, cfg, world().travel)
        s = w.start()
        self.assertNotIn(705, {a.key for a in ranked_grinds(w, s)})
        self.assertNotIn(2, offers(w, s))
        with self.assertRaises(Infeasible):
            w.act(s, Action("grind", 705, 2))
        w.gain(s, 400)
        self.assertIn(705, {a.key for a in ranked_grinds(w, s)})
        self.assertIn(2, offers(w, s))

    def test_cards_keep_the_three_level_fields_separate(self):
        cfg = profile()
        data = read(cfg["catalogFile"])
        data["quests"]["1"]["level"] = 4

        def step(kind, **fields):
            return dict(kind=kind, level=3, decision=1, pos=[1, 32, 45], text="Example", **fields)

        cards = expanded_cards(
            [
                step("accept", quest=1),
                step("objective", goals=[[1, 1, 12]]),
                step("turnin", quest=1),
                step("grind", until=4),
            ],
            data,
            4,
            {"1": "Valley"},
        )
        for row in cards[:2]:
            self.assertEqual((row["level"], row["questLevel"], row["safeLevel"]), (1, 4, 2))
        self.assertNotIn("safeLevel", cards[2])
