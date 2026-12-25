"""Microinstances exercise the same state transitions as the campaign."""

import math
import random
import statistics
import unittest

from optimizer import drops
from optimizer.exact import discrete, shortest
from optimizer.inputs import profile
from optimizer.model import Action, Infeasible, World, read
from optimizer.search import Label, attempt, beam, combine, focus
from optimizer.travel import Leg


class TestMap:
    inns, unlocks = {}, {}

    def path(self, a, b, unlocked, money):
        # A small obstacle-free test field, one second per coordinate.
        return (Leg(tuple(b), self.rough(a, b)),)

    def rough(self, a, b):
        return abs(a[1] - b[1]) + abs(a[2] - b[2])


def trial():
    data = read(profile()["catalogFile"])
    config = profile() | {"target": 2, "start": [1, 1, 1]}
    return data, config


def delivery(name, x, xp, deps=(), start=1):
    return dict(
        title=name,
        eligible=True,
        min=1,
        level=1,
        money=0,
        xp=xp,
        wait=0,
        requires=list(deps),
        objectives=[],
        items=[],
        start=dict(name="Pickup", pos=[1, start, 1]),
        end=dict(name="Return", pos=[1, x, 1]),
    )


def exhaustive(world, s):
    if s.level >= world.target:
        return s.sec
    best = math.inf
    for a in discrete(world, s):
        child = s.fork()
        world.act(child, a)
        best = min(best, exhaustive(world, child))
    return best


class ModelTests(unittest.TestCase):
    def test_distribution_and_joint_stopping(self):
        self.assertEqual(drops.expected(0, ((10, 0.25),)), 40)
        mean = drops.expected(12, ((8, 0.5),))
        self.assertTrue(16 < mean < 17)
        self.assertAlmostEqual(drops.expected(0, ((1, 0.5), (1, 0.5))), 8 / 3, places=6)
        rng = random.Random(29)
        sample = [drops.sample(12, ((8, 0.5),), rng) for _ in range(20000)]
        self.assertAlmostEqual(statistics.mean(sample), mean, delta=0.1)
        self.assertGreater(max(sample), 30)
        with self.assertRaises(ValueError):
            drops.expected(1, ((1, 0),))

    def test_lookahead(self):
        data, c = trial()
        data["quests"] = {
            "1": delivery("slow unlock", 10, 1),
            "2": delivery("prize", 10, 399, [1], 10),
            "3": delivery("distractor", 4, 240),
            "4": delivery("long", 99, 400),
        }
        c["walkDelay"] = 0
        w = World(data, c, TestMap())
        w.rewards.clear()  # The microinstance gives no equipment.
        seconds, plan, _ = shortest(w)
        self.assertAlmostEqual(seconds, exhaustive(w, w.start()))
        self.assertEqual(seconds, 35)
        result, _ = beam(w, width=8)
        self.assertAlmostEqual(result[0].state.sec, seconds)
        self.assertEqual([a.key for a in plan], [1, 1, 2, 2])
        c["logCapacity"] = 1
        s = w.start()
        w.act(s, Action("accept", 1))
        self.assertFalse(w.available(s, 3))
        with self.assertRaises(Infeasible):
            w.act(s, Action("turnin", 2))

    def test_joint_camp_with_gathering(self):
        data, c = trial()
        c["target"] = 5
        # All three pickups are colocated. No hand-authored batch.
        q = {str(i): delivery(str(i), 1, 100) for i in range(1, 4)}
        for i, (kind, mob, n, p) in enumerate(
            [("kill", 705, 12, 1), ("drop", 705, 8, 0.5), ("gather", None, 1, 1)], 1
        ):
            q[str(i)]["objectives"] = [
                dict(
                    kind=kind,
                    index=1,
                    name=kind,
                    count=n,
                    p=p,
                    mob=mob,
                    item=i,
                    pos=[1, 11, 1],
                    spots=[],
                )
            ]
        data["quests"] = q
        w = World(data, c, TestMap())
        s = w.start()
        proposals = combine(w, s, focus(w, s, 1), [1, 2, 3], 5)
        complete = attempt(w, Label(s), proposals).state
        self.assertEqual(complete.done, {1, 2, 3})
        self.assertEqual(complete.pulls, 16)
        separate = w.start()
        for i in (1, 2, 3):
            separate = attempt(w, Label(separate), focus(w, separate, i)).state
        self.assertGreater(separate.sec, complete.sec)
        self.assertEqual(separate.pulls, 28)

    def test_shared_and_partial(self):
        data, c = trial()
        c["target"] = 5
        quests = {}
        for i in range(1, 6):
            row = quests[str(i)] = delivery(str(i), 1, 1)
            row["objectives"] = [
                dict(
                    kind="drop" if i == 1 else "kill",
                    index=1,
                    name="test",
                    count=8 if i == 1 else 12,
                    item=1 if i == 1 else None,
                    p=0.5 if i == 1 else 1,
                    mob=705,
                    pos=c["start"],
                    spots=[],
                )
            ]
        data["quests"] = quests
        w = World(data, c, TestMap())
        s = w.start()
        for i in range(1, 6):
            w.act(s, Action("accept", i))
        w.act(s, Action("work", 2, 1, 4))
        self.assertEqual(s.progress[3, 1], 4)
        self.assertEqual(s.progress[1, 1], 2)
        with self.assertRaises(Infeasible):
            w.act(s, Action("turnin", 1))
        w.act(s, Action("work", 1, 1))
        self.assertEqual(s.pulls, 16)
        self.assertTrue(all(not w.remaining(s, i) for i in s.active))


if __name__ == "__main__":
    unittest.main()
