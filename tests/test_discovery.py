"""Schedule flight discoveries on fictional directed routes."""

import contextlib
import io
import json
import tempfile
from pathlib import Path
from unittest import TestCase

from optimizer.__main__ import generate
from optimizer.continuation import Continuation
from optimizer.discovery import schedule_flights
from optimizer.inputs import DEFAULT, profile, world
from optimizer.model import Action, World, read
from optimizer.replay import replay
from optimizer.travel import Leg, Travel
from tests.test_optimizer import delivery, trial

STOP = Action("unlock", "Ridge")
ROUTE = tuple(Action(kind, q) for q in (21, 22) for kind in ("accept", "turnin"))


class Directed:
    def __init__(self):
        self.flight_nodes = {"Ridge": 41}
        self.unlocks = {"Ridge": (1, 4, 1)}
        self.times = {
            (1, 2): 10,
            (2, 3): 40,
            (3, 5): 4,
            (5, 6): 5,
            (1, 4): 4,
            (2, 4): 1,
            (3, 4): 1,
            (5, 4): 1,
            (4, 2): 9,
            (4, 3): 55,
            (4, 5): 4,
            (4, 6): 10,
        }

    def path(self, a, b, unlocked, money):
        edge = a[1], b[1]
        if edge not in self.times:
            raise ValueError("No path")
        if edge == (2, 3) and "Ridge" in unlocked and money >= 3:
            return (Leg(b, 2, cost=3, mode="flight"),)
        return (Leg(b, self.times[edge]),)


def directed(copper=0):
    data, cfg = trial()
    cfg.update(startCopper=copper, walkDelay=0)
    data["quests"] = {
        "21": delivery("Post", 3, 200, start=2),
        "22": delivery("Reply", 6, 200, [21], start=5),
    }
    return World(data, cfg, Directed())


class DiscoveryTests(TestCase):
    def test_directed_cost_and_downstream_fare(self):
        for copper, slot, travel in ((0, 2, 60), (3, 0, 24)):
            with self.subTest(copper=copper):
                w = directed(copper)
                planned = schedule_flights(w, ROUTE)
                self.assertEqual(planned, ROUTE[:slot] + (STOP,) + ROUTE[slot:])
                end, _, _ = replay(w, planned, strict=True)
                self.assertEqual(end.times["travel"], travel)
                self.assertEqual(end.money, 0)
                self.assertEqual(end.done, {21, 22})
                self.assertEqual(end.unlocked, {"Ridge"})
                self.assertEqual(schedule_flights(w, planned), planned)

    def test_move_existing_visit_earlier_without_duplicating_it(self):
        late = ROUTE[:3] + (STOP,) + ROUTE[3:]
        self.assertEqual(schedule_flights(directed(3), late), (STOP,) + ROUTE)
        early = (STOP,) + ROUTE
        self.assertEqual(schedule_flights(directed(), early), early)

    def test_do_not_interrupt_timed_or_immediate_delivery(self):
        w = directed()
        # Make the cheapest stop fall between the first pickup and hand-in.
        w.travel.times[4, 3] = 2
        self.assertEqual(schedule_flights(w, ROUTE).index(STOP), 1)
        for field in ("timeLimit", "immediate"):
            with self.subTest(field=field):
                w.q[21][field] = 1000
                self.assertEqual(schedule_flights(w, ROUTE).index(STOP), 2)
                del w.q[21][field]

    def test_prefer_first_viable_visit_even_when_the_return_detour_is_shorter(self):
        w = directed()
        w.q[21]["end"]["pos"][0] = 2
        w.travel.times[4, 6] = 6
        self.assertEqual(schedule_flights(w, ROUTE).index(STOP), 0)
        del w.travel.times[4, 2], w.travel.times[4, 3]
        self.assertEqual(schedule_flights(w, ROUTE).index(STOP), 3)

    def test_unreachable_detours_and_unvisited_maps(self):
        w = directed()
        w.travel.unlocks["Ridge"] = (2, 4, 1)
        self.assertEqual(schedule_flights(w, ROUTE), ROUTE)
        w = directed()
        del w.travel.times[4, 5]
        self.assertEqual(schedule_flights(w, ROUTE).index(STOP), 0)
        for dest in (2, 3, 6):
            del w.travel.times[4, dest]
        self.assertEqual(schedule_flights(w, ROUTE), ROUTE)


class FlightInputs(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.nav = self.root / "navigation.json"
        self.nav.write_bytes((DEFAULT.parent / "navigation.json").read_bytes())
        self.file = self.root / "travel.json"
        self.data = read(DEFAULT.parent / self.file.name)
        self.data["unlocks"] = {"Ridge": self.data["points"][1], "Lake": self.data["points"][2]}
        self.cfg = profile() | {"navigationFile": str(self.nav)}

    def test_legacy_bundle_does_not_schedule_flights(self):
        self.file.write_text(json.dumps(self.data))
        w = world(self.cfg)
        self.assertEqual(w.travel.flight_nodes, {})
        self.assertEqual(schedule_flights(w, ()), ())

    def test_node_ids_require_a_unique_known_name_and_positive_integer(self):
        bad = [None, [], {"Other": 41}, {"Ridge": 41, "Lake": 41}]
        bad.extend({"Ridge": n} for n in (True, "41", 0, -1, 41.5, 2**31))
        for mapping in bad:
            with self.subTest(mapping=mapping):
                self.file.write_text(json.dumps(self.data | {"flightNodes": mapping}))
                with self.assertRaisesRegex(ValueError, "flightNodes"):
                    Travel(file=self.file)

    def test_generated_card_and_known_checkpoint(self):
        self.file.write_text(json.dumps(self.data | {"flightNodes": {"Ridge": 41}}))
        with contextlib.redirect_stdout(io.StringIO()):
            result = generate(self.cfg, self.root, width=2, passes=1)
        (card,) = [c for c in result["cards"] if c.get("mode") == "flight"]
        self.assertEqual((card["kind"], card["flightNode"]), ("service", 41))
        self.assertEqual(card["pos"], tuple(self.data["unlocks"]["Ridge"]))
        self.assertEqual(result["policy"][card["decision"] - 1], STOP)
        self.assertEqual(schedule_flights(world(self.cfg), ()), (STOP,))
        state = {
            "pos": self.cfg["start"],
            "level": 1,
            "xp": 0,
            "money": 0,
            "weapon": 1,
            "active": [],
            "done": [],
            "unlocked": ["Ridge"],
        }
        resumed = Continuation(self.cfg, state)
        self.assertEqual(schedule_flights(resumed, ()), ())
        self.assertEqual(schedule_flights(resumed, (STOP,)), ())
