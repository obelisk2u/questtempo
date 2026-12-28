"""Offline priorities for a quest-only guide. Live progress determines the next card."""

import math
from functools import lru_cache
from graphlib import TopologicalSorter


def _unsafe(row):
    """Catalog risk uses the 0–3 scale. Reserve the highest tier for group play."""
    return (
        any(row.get(k) for k in ("unsafe", "elite", "boss", "raid", "dungeon", "group"))
        or (row.get("groupSize") or 1) > 1
        or (row.get("risk") or 0) >= 3
    )


def _floors(catalog, qid, quest):
    """Separate offer eligibility from each counter's highest known spawn level."""
    game = not catalog.get("synthetic")
    if not quest.get("eligible") or quest.get("repeatable") or _unsafe(quest):
        return None
    if game and qid == 433:
        return None
    result = {0: max(1, quest["min"], (quest.get("level") or 0) - 2)}
    mobs = catalog.get("mobs", {})
    for o in quest["objectives"]:
        mob = o.get("mob")
        creature = mobs.get(str(mob), mobs.get(mob, {})) if mob else {}
        if _unsafe(o) or _unsafe(creature) or (game and mob == 1117):
            return None
        upper = max([creature.get("level") or 0, *(creature.get("levels") or [])])
        index = o["index"]
        if index in result or not 1 <= index <= 32 or o["count"] < 1:
            raise ValueError(f"Invalid objective for quest {qid}")
        result[index] = max(result[0], upper - 2)
    return result


def _requested(quests, subset):
    if subset is None:
        return set(quests)
    pending = set(map(int, subset))
    if pending - quests.keys():
        raise ValueError("Unknown quest in subset")
    included = set()
    while pending:
        i = pending.pop()
        included.add(i)
        pending.update(p for p in quests[i]["requires"] if p in quests and p not in included)
    return included


def _step(kind, i, q, row, floor, decision, maps):
    pos = list(row["pos"])
    result = {"kind": kind, "quest": i, "pos": pos, "decision": decision}
    if maps:
        result["area"] = maps.get(pos[0]) or maps.get(str(pos[0]))
    if kind != "turnin":
        result["metadata"] = {"safeLevel": floor}
    if kind == "accept":
        result["text"] = f"Accept {q['title']} from {row['name']}."
    elif kind == "turnin":
        result["text"] = f"Turn in {q['title']} to {row['name']}."
    else:
        result["goals"] = [[i, row["index"], row["count"]]]
        label = row.get("name") or q["title"]
        verb = {"kill": "Defeat ", "drop": "Collect ", "gather": "Collect "}.get(row["kind"], "")
        result["text"] = f"{verb}{label} ×{row['count']}."
    return result


def plan(catalog, start, *, speed=7, distance=None, subset=None, maps=None, target=30, capacity=20):
    """Order reviewed quests without inferring XP, grinding or adding service stops.

    The optional subset includes its eligible ancestors. Missing or excluded
    prerequisites keep their descendants out. A quest must be workable before
    target. The list is a priority order, not a prediction that every quest
    will be offered or that its XP alone will reach target.

    distance(a, b) can supply directed yards between (map, x%, y%) tuples.
    Otherwise use a rough zone scale and a five-minute penalty for changing
    maps. Estimates rank stops only. The bounded level window, clustering
    radius and one-level preference are heuristics, not exact optimization.
    """
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Expected a positive speed")
    if type(capacity) is not int or capacity < 1 or type(target) is not int or target < 2:
        raise ValueError("Invalid quest capacity or target")
    quests = {int(k): q for k, q in catalog["quests"].items()}
    graph = TopologicalSorter()
    floors, bands = {}, {}
    for i in sorted(_requested(quests, subset)):
        q = quests[i]
        levels = _floors(catalog, i, q)
        if levels and max(levels.values()) < target:
            graph.add(i, *q["requires"])
            floors[i], bands[i] = levels, max(levels.values())
    graph.prepare()

    @lru_cache(maxsize=8192)
    def seconds(a, b):
        if a == b:
            return 0
        if distance is None:
            if a[0] != b[0]:
                return 300
            return math.hypot(50 * (a[1] - b[1]), 33 * (a[2] - b[2])) / speed
        yards = distance(a, b)
        if yards is None:
            return math.inf
        if math.isnan(yards) or yards < 0:
            raise ValueError("Negative or invalid travel distance")
        return yards / speed

    steps, active, offers = [], {}, set()
    here, urgent, last = tuple(start), None, None

    def choices():
        if urgent is None and len(active) < capacity:
            for i in offers:
                yield i, "accept", quests[i]["start"]
        for i, remaining in active.items():
            if urgent is not None and i != urgent:
                continue
            if remaining:
                for obj in remaining.values():
                    yield i, "objective", obj
            else:
                yield i, "turnin", quests[i]["end"]

    def rank(choice):
        i, kind, row = choice
        pos = tuple(row["pos"])
        travel = seconds(here, pos)
        # Finish nearby pickups together, sweep nearby objectives in
        # either quest order, and batch hand-ins before leaving a hub.
        close = pos[0] == here[0] and travel <= 18 and bands[i] == low
        priority = {"accept": 1, "objective": 2, "turnin": 3}[kind]
        if close and kind == last:
            priority = 0
        cost = travel + 90 * (bands[i] - low)
        return (not close, priority if close else 0, cost, bands[i], i, row.get("index", 0))

    while True:
        # Excluded parents can appear as graph roots. Never mark them done.
        offers.update(i for i in graph.get_ready() if i in floors)
        todo = list(choices())
        if not todo:
            break
        low = min(bands[i] for i, _, _ in todo)

        i, kind, row = min((a for a in todo if bands[a[0]] <= low + 1), key=rank)
        q = quests[i]
        floor = floors[i][row["index"] if kind == "objective" else 0]
        steps.append(_step(kind, i, q, row, floor, len(steps) + 1, maps))
        here, last = tuple(row["pos"]), kind
        if kind == "accept":
            offers.remove(i)
            active[i] = {o["index"]: o for o in q["objectives"]}
            if q.get("timeLimit") or q.get("immediate"):
                urgent = i
        elif kind == "objective":
            del active[i][row["index"]]
        else:
            graph.done(i)
            del active[i]
            urgent = None
    return steps
