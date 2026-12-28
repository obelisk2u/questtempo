"""Offline landmark paths. Coordinates are (UI map, x percent, y percent).

Lengths, transport records, how to refresh them and their limitations are
described in docs/methods.md. No network calls in the solver.
"""

import bisect
import heapq
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

DATA = Path(__file__).resolve().parents[1] / "examples" / "valley"


@lru_cache(maxsize=4)
def _fare_bands(fees):
    fares = {0}
    for amount in fees:
        if amount:
            fares |= {value + amount for value in fares}
    return tuple(sorted(fares))


class Leg(NamedTuple):
    pos: tuple
    seconds: float
    wait: float = 0
    cost: int = 0
    mode: str = "walk"
    hint: str = ""


class Travel:
    def __init__(self, speed=7.0, file=DATA / "travel.json"):
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError("speed must be positive")
        self.speed = speed
        data = json.loads(Path(file).read_bytes())
        road = data
        self.scale = {int(m): (w / 100, h / 100) for m, (w, h) in road["sizes"].items()}
        self.maps = {int(m): name for m, name in road["maps"].items()}
        self.extended = "terrain" in data
        self.observations = data.get("observations", [])
        self.inns = {k: tuple(v) for k, v in data["inns"].items()}
        self.unlocks = {k: tuple(v) for k, v in data["unlocks"].items()}
        # A reviewed name-to-node mapping opts a master into discovery.
        # Keep legacy bundles and their optional ride choices unchanged.
        self.flight_nodes = data.get("flightNodes", {})
        if (
            not isinstance(self.flight_nodes, dict)
            or any(
                name not in self.unlocks or type(node) is not int or not 0 < node < 2**31
                for name, node in self.flight_nodes.items()
            )
            or len(set(self.flight_nodes.values())) != len(self.flight_nodes)
        ):
            raise ValueError("flightNodes must map unlock names to distinct positive node IDs")
        self.cfg = cfg = data["estimates"]
        self.regions, self.interiors = data["regions"], data["interiors"]
        self.points = list(map(tuple, data["points"]))
        self.regions_at = [self._region(p) for p in self.points]
        self._build_graph(data)

        # Travel paths depend on unlocked terminals and *which* fares are
        # affordable. Avoid caching one copy for every possible purse.
        self.rides = []
        for _, a, b, copper, yards in data["flights"]:
            leg = Leg(
                self.unlocks[b],
                yards / cfg["flight_speed"] + cfg["flight_interaction"],
                0,
                copper,
                "flight",
                f"Fly from {a} to {b} ({copper} copper).",
            )
            self.rides.append((self.unlocks[a], leg, frozenset((a, b))))
        terminals = {tuple(p): label for label, p in data.get("terminals", {}).items()}
        for mode, a, b, period, forward, reverse in data["transit"]:
            for src, dst, ride in ((a, b, forward), (b, a, reverse)):
                label = terminals.get(tuple(dst), self.maps[dst[0]])
                overhead = {"tram": "tram_access", "boat": "boat_load"}.get(mode)
                seconds = ride + (cfg[overhead] if overhead else 0)
                hint = f"Take the {mode} to {label}."
                self.rides.append(
                    (tuple(src), Leg(tuple(dst), seconds, period / 2, 0, mode, hint), frozenset())
                )
        self.fares = _fare_bands(tuple(leg.cost for _, leg, _ in self.rides))
        # Per-instance caches keep separate speed and terrain calibrations independent.
        self._connect = lru_cache(maxsize=4096)(self._connect)
        self._walk = lru_cache(maxsize=65536)(self._walk)
        self._rides_from = lru_cache(maxsize=1024)(self._rides_from)
        self._path = lru_cache(maxsize=65536)(self._path)

    def _region(self, p):
        m, x, y = p
        if m not in self.scale or not 0 <= x <= 100 or not 0 <= y <= 100:
            raise ValueError(f"unsupported position {p}")
        for name, zone, x1, y1, x2, y2 in self.regions:
            if zone == m and x1 <= x <= x2 and y1 <= y <= y2:
                return name
        return m

    def _yards(self, a, b):
        w, h = self.scale[a[0]]
        return math.hypot((a[1] - b[1]) * w, (a[2] - b[2]) * h)

    def rough(self, a, b):
        """Optimistic estimate for ranking, excluding hearth and transports."""
        return self._yards(a, b) / self.speed if a[0] == b[0] else 0.0

    def _factor(self, region):
        return self.cfg["interior_factor" if region in self.interiors else "off_road_factor"]

    def _build_graph(self, data):
        # Separate indoor compartments cannot acquire an accidental shortcut
        # through a wall or across the mountain by proximity to another pin.
        points = self.points
        graph = [{} for _ in points]
        crossings = {}
        for a, b, hint, *kind in data["crossings"]:
            i, j = points.index(tuple(a)), points.index(tuple(b))
            crossings[i, j] = crossings[j, i] = hint
            if kind:
                graph[i][j] = graph[j][i] = self._yards(a, b) * self.cfg["interior_factor"]
        self.edge_hints = crossings
        for i, j, length in data["grid"]:
            if self.regions_at[i] != self.regions_at[j] and (i, j) not in crossings:
                raise ValueError("unmarked crossing")
            # An 8-yard grid can snap both ends toward each other.
            if points[i][0] == points[j][0]:
                length = max(length, self._yards(points[i], points[j]))
            graph[i][j] = graph[j][i] = length
        for i, j in crossings:
            if j not in graph[i]:
                raise ValueError(f"missing distance for {crossings[i, j]}")
        for i, a in enumerate(points):
            for j in range(i):
                cell = self.regions_at[i]
                if cell != self.regions_at[j] or j in graph[i]:
                    continue
                length = self._yards(a, points[j])
                if length <= 16 or cell in self.interiors:
                    graph[i][j] = graph[j][i] = length * self._factor(cell)
        self.distances, self.previous = [], []
        for start in range(len(points)):
            dist = [math.inf] * len(points)
            prev = [None] * len(points)
            dist[start] = 0
            queue = [(0, start)]
            while queue:
                cost, u = heapq.heappop(queue)
                if cost != dist[u]:
                    continue
                for v, length in graph[u].items():
                    total = cost + length
                    if total < dist[v]:
                        dist[v] = total
                        prev[v] = u
                        heapq.heappush(queue, (total, v))
            self.distances.append(dist)
            self.previous.append(prev)

    def _connect(self, p):
        cell = self._region(p)
        factor = self._factor(cell)
        nearest = sorted(
            (self._yards(p, q), j) for j, q in enumerate(self.points) if self.regions_at[j] == cell
        )
        if not nearest:
            raise ValueError(f"no accessible landmarks near {p}")
        # Never let a point already on the graph replace its measured edges
        # with direct approaches to neighboring nodes.
        limit = nearest[0][0] + min(50, nearest[0][0])
        return cell, tuple((d * factor, i) for d, i in nearest[:3] if d <= limit)

    def _walk(self, a, b):
        """Shortest walk, or infinity when a scheduled service is necessary."""
        if a == b:
            return 0.0, ()
        cell, left = self._connect(a)
        endcell, right = self._connect(b)
        dist, start, end = min(
            (x + self.distances[i][j] + y, i, j) for x, i in left for y, j in right
        )
        if not math.isfinite(dist):
            return math.inf, ()
        if cell == endcell and (left[0][0] or right[0][0]):
            gap = self._yards(a, b)
            direct = gap * self._factor(cell)
            if gap <= self.cfg["short_connector"] and direct < dist:
                return direct / self.speed, (Leg(b, direct / self.speed),)
        # Emit compulsory entrances, border crossings and transport access
        # points. Ordinary grid landmarks do not become extra player tasks.
        path = []
        v = end
        while v != start:
            u = self.previous[start][v]
            if (u, v) in self.edge_hints:
                path.append((u, v, self.edge_hints[u, v]))
            v = u
        legs, offset = [], 0.0
        initial = self._yards(a, self.points[start]) * self._factor(cell)
        for u, v, hint in reversed(path):
            # The first marker points to the approach to the crossing.
            # Avoid attaching the entrance instruction to a point already
            # inside a cave, or to the opposite side of a mountain pass.
            arrival = (
                f"Continue into {self.maps[self.points[v][0]]}."
                if self.points[u][0] != self.points[v][0]
                else ""
            )
            if initial + self.distances[start][u] == offset:
                arrival = hint
            for k, label in ((u, hint), (v, arrival)):
                length = initial + self.distances[start][k]
                if length > offset:
                    legs.append(Leg(self.points[k], (length - offset) / self.speed, hint=label))
                offset = length
        if dist > offset:
            legs.append(Leg(b, (dist - offset) / self.speed))
        return dist / self.speed, tuple(legs)

    def _rides_from(self, src, unlocked):
        """Terminal graph with walking already contracted into interchanges."""
        links = []
        for origin, leg, needs in self.rides:
            if not needs <= unlocked:
                continue
            walk, steps = self._walk(src, origin)
            if math.isfinite(walk):
                if steps and not steps[-1].hint:
                    approach = {
                        "flight": "Go to the flight master.",
                        "boat": "Go to the pier and check the destination.",
                        "tram": "Go to the Deeprun Tram entrance.",
                        "airship": "Go to the airship dock.",
                        "portal": "Go to the portal.",
                        "lift": "Approach the Great Lift and avoid the guards.",
                    }
                    steps = steps[:-1] + (steps[-1]._replace(hint=approach[leg.mode]),)
                links.append((leg, walk + leg.seconds + leg.wait, steps + (leg,)))
        return links

    def _path(self, a, b, unlocked, budget):
        best, answer = self._walk(a, b)
        # Label setting with non-negative time and fare. At a terminal, an
        # earlier arrival dominates only if it also spent no more copper.
        spent = {}
        queue = [(0, 0, a, ())]
        while queue:
            seconds, cost, here, steps = heapq.heappop(queue)
            if seconds >= best:
                break
            if spent.get(here, math.inf) <= cost:
                continue
            spent[here] = cost
            if steps:
                final, walk = self._walk(here, b)
                if seconds + final < best:
                    best, answer = seconds + final, steps + walk
            for leg, dt, extra in self._rides_from(here, unlocked):
                fare = cost + leg.cost
                if fare <= budget and seconds + dt < best and fare < spent.get(leg.pos, math.inf):
                    heapq.heappush(queue, (seconds + dt, fare, leg.pos, steps + extra))
        if not math.isfinite(best):
            raise ValueError(f"no path between {a} and {b}")
        return answer

    def path(self, origin, dest, unlocked=frozenset(), money=0):
        """Fastest affordable path within the model. Wait is extra, in seconds."""
        a, b = tuple(origin), tuple(dest)
        if a == b:
            self._region(a)
            return ()
        if a[0] == b[0] and not (self.extended and a[0] in (1438, 1444)):
            seconds, steps = self._walk(a, b)
            if not math.isfinite(seconds):
                raise ValueError(f"no path between {a} and {b}")
            return steps
        budget = self.fares[bisect.bisect_right(self.fares, max(0, money)) - 1]
        return self._path(a, b, frozenset(unlocked), budget)
