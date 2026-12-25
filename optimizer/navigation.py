"""Directed Forever terrain routes, with separate affordable scheduled services.

See docs/methods.md for inference limits, provenance and rebuild instructions.
"""

import heapq
import itertools
import json
import math
from collections import defaultdict
from functools import cached_property, lru_cache
from pathlib import Path
from statistics import median

from .travel import DATA, Leg, Travel

FILE = DATA / "navigation.json"
SOURCE = "Directed terrain graph"
CELL = 1600 / 201


def _world(p, frames):
    m, x, y = p
    _, south, east, north, west = frames[m]
    return north - y * (north - south) / 100, west - x * (west - east) / 100


def _local(x, y, m, frames):
    _, south, east, north, west = frames[m]
    return (
        m,
        round(100 * (west - y) / (west - east), 5),
        round(100 * (north - x) / (north - south), 5),
    )


@lru_cache(maxsize=2)
def _load(file):
    return json.loads(Path(file).read_bytes())


def _calibrate(rides, unlocks, interaction, observations=None):
    hist = defaultdict(list)
    for row in observations or ():
        if row["build"] <= 71619:
            key = unlocks[row["origin"]], unlocks[row["destination"]]
            for duration, count in row["durationCounts"].items():
                hist[key].extend([float(duration)] * count)
    evidence = {}
    for i, (a, leg, req) in enumerate(rides):
        values = hist.get((a, leg.pos), [])
        if leg.mode == "flight" and len(values) >= 3:
            rides[i] = a, leg._replace(seconds=median(values) + interaction), req
            evidence[a, leg.pos] = len(values)
    return evidence


def _simplify(xy, tolerance):
    """Indices of significant bends. Retain all geometry for inspection."""
    stack = [(0, len(xy) - 1)]
    keep = {0, len(xy) - 1}
    while stack:
        i, j = stack.pop()
        x, y = xy[i]
        dx, dy = xy[j][0] - x, xy[j][1] - y
        norm = dx * dx + dy * dy or 1
        worst, split = tolerance, 0
        for k in range(i + 1, j):
            u, v = xy[k][0] - x, xy[k][1] - y
            t = min(1, max(0, (u * dx + v * dy) / norm))
            d = math.hypot(u - t * dx, v - t * dy)
            if d > worst:
                worst, split = d, k
        if split:
            keep.add(split)
            stack.extend(((i, split), (split, j)))
    return sorted(keep)


class Navigation(Travel):
    def __init__(self, speed=7, uncertainty=1.0, corridors=None, waypoints=True, file=FILE):
        if not math.isfinite(uncertainty) or uncertainty <= 0:
            raise ValueError("uncertainty must be positive")
        self.uncertainty = uncertainty
        self.waypoints = waypoints
        self.dataset = _load(Path(file))
        self.corridors = corridors
        super().__init__(speed, Path(file).parent / self.dataset["travel"])
        self.flight_samples = _calibrate(
            self.rides, self.unlocks, self.cfg["flight_interaction"], self.observations
        )
        self._source = lru_cache(maxsize=1200)(self._source)
        self._edge = lru_cache(maxsize=4096)(self._edge)

    def world(self, p):
        return _world(p, self.frames)

    def straight(self, a, b):
        if self.frames[a[0]][0] != self.frames[b[0]][0]:
            return None
        return math.dist(self.world(a), self.world(b))

    def _build_graph(self, data):
        d = self.dataset
        self.frames = {int(m): v for m, v in d["maps"].items()}
        self.points = list(map(tuple, d["points"]))
        self.indices = {p: i for i, p in enumerate(self.points)}
        self.access = list(d["access"])
        self.cells = d["cells"]
        self._raw = d["edges"]
        self._observed = []
        self.graph = [[] for _ in self.points]
        self.timing = []
        self.barriers = [
            {"name": hint, "path": [a, b], "kind": "entrance" if kind else "crossing"}
            for a, b, hint, *kind in data["crossings"]
        ]
        self.flight_yards = {
            (self.unlocks[a], self.unlocks[b]): yd for _, a, b, _, yd in data["flights"]
        }
        for k, (a, b, yd, wet, risk, up, down, road, narrow, _, *_) in enumerate(self._raw):
            p, q = self.access[a], self.access[b]
            uncertain = (
                narrow or p["outside"] or q["outside"] or p["choices"] > 1 or q["choices"] > 1
            )
            gap = p["offset"] + q["offset"]
            distance = yd + gap
            seconds = (distance + 0.48 * wet + 0.12 * risk) / self.speed
            if uncertain:
                seconds *= self.uncertainty
            self.timing.append((seconds, distance, "uncertain" if uncertain else "inferred"))
            self.graph[a].append((b, seconds, k))
        if self.corridors:
            self._overlay(self.corridors)

    def _source(self, start):
        dist = [math.inf] * len(self.points)
        prev = [-1] * len(self.points)
        dist[start] = 0
        q = [(0, start)]
        while q:
            d, u = heapq.heappop(q)
            if d != dist[u]:
                continue
            for v, c, k in self.graph[u]:
                alt = d + c
                if alt < dist[v]:
                    dist[v] = alt
                    prev[v] = k
                    heapq.heappush(q, (alt, v))
        return dist, prev

    def _geometry(self, a, b, path):
        p, q = self.points[a], self.points[b]
        m = p[0]
        result = [p]
        for i, node in enumerate(path):
            x, y, *_ = self.cells[node]
            sample = _local(x, y, m, self.frames)
            if m != q[0]:
                there = _local(x, y, q[0], self.frames)
                if (i >= len(path) / 2 or not self._inside(sample)) and self._inside(there):
                    m = q[0]
                    sample = there
            if not self._inside(sample):
                for zone, f in self.frames.items():
                    if f[0] == self.frames[m][0] and self._inside(
                        test := _local(x, y, zone, self.frames)
                    ):
                        sample = test
                        break
            result.append(sample)
        result.append(q)
        return result

    @staticmethod
    def _inside(p):
        return 0 <= p[1] <= 100 and 0 <= p[2] <= 100

    def _edge(self, k):
        if k >= len(self._raw):
            return self._observed[k - len(self._raw)]
        a, b, yd, wet, risk, up, down, road, narrow, cells, *flags = self._raw[k]
        sec, yards, confidence = self.timing[k]
        path = self._geometry(a, b, cells)
        mode = "walk" if not wet else "swim" if wet >= yd - 0.01 else "mixed"
        return {
            "a": a,
            "b": b,
            "path": path,
            "yards": yards,
            "seconds": sec,
            "mode": mode,
            "confidence": confidence,
            "source": self.dataset.get("source", SOURCE),
            "wait": 0,
            "cost": 0,
            "hint": "",
            "swimYards": wet,
            "riskYards": risk,
            "roadYards": road,
            "ascent": up,
            "descent": down,
            "restricted": narrow,
            "drops": flags[0] if flags else 0,
            "prerequisites": [],
        }

    @cached_property
    def edges(self):
        return [self._edge(i) for i in range(len(self.timing))]

    def _locate(self, p):
        i = self.indices.get(p)
        if i is None or not self.access[i]:
            raise ValueError(f"no documented terrain attachment for {p}")
        return i

    def _connect(self, p):
        # Disable the inherited nearest-neighbor method even for callers
        # inspecting private terminal connectors.
        return self._region(p), ((0.0, self._locate(tuple(p))),)

    def _append_edge(self, a, b, path, yards, seconds, confidence, source):
        k = len(self.timing)
        self.graph[a].append((b, seconds, k))
        self.timing.append((seconds, yards, confidence))
        self._observed.append(
            {
                "a": a,
                "b": b,
                "path": path,
                "yards": yards,
                "seconds": seconds,
                "mode": "walk",
                "confidence": confidence,
                "source": source,
                "wait": 0,
                "cost": 0,
                "hint": "",
                "prerequisites": [],
            }
        )
        self.__dict__.pop("edges", None)

    def _register(self, p, meta):
        i = len(self.points)
        self.points.append(p)
        self.access.append(meta)
        self.indices[p] = i
        self.graph.append([])
        # The caches are installed after constructor-supplied observations.
        for f in (self._source, self._walk, self._path, self._rides_from):
            if hasattr(f, "cache_clear"):
                f.cache_clear()
        return i

    def _cell(self, p):
        x, y = self.world(p)
        return p[0], math.floor(x / CELL), math.floor(y / CELL)

    @cached_property
    def _unambiguous(self):
        result = defaultdict(list)
        for i, p in enumerate(self.dataset["points"]):
            a = self.access[i]
            if a and not a["outside"] and a["choices"] == 1:
                result[self._cell(p)].append(i)
        return result

    def attach(self, p):
        """Explicitly register a same-cell pin, or return [] without changing the graph.

        Both directions terminate on one and the same standing point. Never
        connect a new pin across a cell boundary or between possible floors.
        """
        p = tuple(p)
        self._region(p)
        if p in self.indices:
            i = self._locate(p)
            access = self.access[i]
            if access.get("observation"):
                confidence = "verified"
            elif access["choices"] > 1 or access.get("registered"):
                confidence = "uncertain"
            else:
                confidence = "inferred"
            return [
                {
                    "a": i,
                    "b": i,
                    "path": [p],
                    "yards": 0.0,
                    "seconds": 0.0,
                    "cost": 0,
                    "wait": 0,
                    "mode": "walk",
                    "confidence": confidence,
                    "source": access.get("source", SOURCE),
                    "hint": "",
                }
            ]
        choices = self._unambiguous.get(self._cell(p), ())
        if not choices or len({self.access[i]["cell"] for i in choices}) != 1:
            return []
        j = min(choices, key=lambda i: self.access[i]["offset"])
        access = self.access[j]
        x, y, _z, _layer = self.cells[access["cell"]]
        pad = _local(x, y, p[0], self.frames)
        offset = math.dist(self.world(p), (x, y))
        if offset > CELL or not self._inside(pad):
            return []
        i = self._register(p, dict(access, offset=offset, registered=True))
        path = [p, pad, self.points[j]]
        yards = offset + access["offset"]
        seconds = yards * self.uncertainty / self.speed
        for a, b, points in ((i, j, path), (j, i, path[::-1])):
            self._append_edge(
                a,
                b,
                points,
                yards,
                seconds,
                "uncertain",
                "One reachable same-cell floor, unverified subcell access",
            )
        return [self._observed[-2]]

    def _overlay(self, corridors):
        if isinstance(corridors, (str, Path)):
            corridors = json.loads(Path(corridors).read_bytes())
        if isinstance(corridors, dict):
            corridors = corridors["corridors"]
        for row in corridors:
            pts = list(map(tuple, row["points"]))
            seconds = float(row["seconds"])
            source = row["source"]
            if (
                len(pts) < 2
                or not source
                or not math.isfinite(seconds)
                or seconds <= 0
                or len({p[0] for p in pts}) != 1
            ):
                raise ValueError("Expected a timed, single-map movement corridor with source")
            for p in pts:
                self._region(p)
            yards = sum(self.straight(x, y) for x, y in itertools.pairwise(pts))
            if not yards or pts[0] == pts[-1]:
                continue
            for p in (pts[0], pts[-1]):
                if not self.attach(p):
                    self._register(p, {"source": source, "observation": True})
            a, b = self.indices[pts[0]], self.indices[pts[-1]]
            self._append_edge(a, b, pts, yards, seconds, "verified", source)

    def _trace(self, a, b):
        i, j = self._locate(a), self._locate(b)
        _, prev = self._source(i)
        edges = []
        while j != i:
            k = prev[j]
            if k < 0:
                raise ValueError(f"no path between {a} and {b}")
            edges.append(self._edge(k))
            j = edges[-1]["a"]
        return list(reversed(edges))

    def _walk(self, a, b):
        i, j = self._locate(a), self._locate(b)
        if i == j:
            return 0.0, ()
        seconds = self._source(i)[0][j]
        if not math.isfinite(seconds):
            return math.inf, ()
        return seconds, (Leg(b, seconds),)

    def describe(self, origin, dest, unlocked=frozenset(), money=0):
        here = tuple(origin)
        result = []
        for leg in super().path(here, dest, unlocked, money):
            if leg.mode == "walk":
                result.extend(self._trace(here, leg.pos))
                if leg.hint:
                    result[-1] = dict(result[-1], hint=leg.hint)
            else:
                key = here, leg.pos
                n = self.flight_samples.get(key)
                source = (
                    f"Observed flight median, n={n}" if n else "transport estimates in travel.json"
                )
                req = sorted(
                    name
                    for name, pos in self.unlocks.items()
                    if leg.mode == "flight" and pos in key
                )
                result.append(
                    {
                        "path": [here, leg.pos],
                        "yards": self.flight_yards.get(key),
                        "seconds": leg.seconds,
                        "wait": leg.wait,
                        "cost": leg.cost,
                        "mode": leg.mode,
                        "confidence": "inferred" if n else "uncertain",
                        "source": source,
                        "hint": leg.hint,
                        "prerequisites": req,
                    }
                )
            here = leg.pos
        return result

    def path(self, origin, dest, unlocked=frozenset(), money=0):
        if not self.waypoints:
            return super().path(origin, dest, unlocked, money)
        legs = []
        for e in self.describe(origin, dest, unlocked, money):
            path = e["path"]
            if e["mode"] not in ("walk", "mixed", "swim"):
                legs.append(
                    Leg(
                        path[-1],
                        e["seconds"],
                        e["wait"],
                        e["cost"],
                        e["mode"],
                        e["hint"],
                    )
                )
                continue
            xy = list(map(self.world, path))
            keep = set(_simplify(xy, 6 if e.get("restricted") else 12))
            keep.update(i for i in range(1, len(path)) if path[i - 1][0] != path[i][0])
            distance = [0.0]
            for a, b in itertools.pairwise(xy):
                distance.append(distance[-1] + math.dist(a, b))
            elapsed = 0
            for i in sorted(keep - {0}):
                final = i == len(path) - 1
                offset = e["seconds"] if final else e["seconds"] * distance[i] / (distance[-1] or 1)
                hint = (
                    e["hint"]
                    if final
                    else (
                        "Swim along the marked route."
                        if e["mode"] == "swim"
                        else "Follow the marked passage."
                    )
                )
                legs.append(Leg(path[i], offset - elapsed, mode=e["mode"], hint=hint))
                elapsed = offset
        return tuple(legs)
