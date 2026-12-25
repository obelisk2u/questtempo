"""XP-banded label search. Only the current offers, objective rows and services generate moves."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import chain

from .model import Action, Infeasible


@dataclass(slots=True)
class Label:
    state: object
    actions: tuple = ()


def distance(w, a, b):
    if a[0] != b[0]:
        return 300.0
    return w.travel.rough(a, b)


def ranked_grinds(w, s):
    """One-level options, keeping a local camp and alternatives on other maps."""
    key = s.pos, s.level
    if key not in w._grind_cache:
        choices = []
        for mob in w.grinds:
            m = w.mobs[mob]
            gap = m["level"] - s.level
            if -3 <= gap <= min(1, w.c["maxMobDelta"]) and w.kill_xp(s.level, m["level"]):
                pos = m["pos"]
                score = distance(w, s.pos, pos) + 42 * abs(gap)
                choices.append((score, mob))
        w._grind_cache[key] = [m for _, m in sorted(choices)]
    return [Action("grind", m, s.level + 1) for m in w._grind_cache[key]]


def offers(w, s):
    for i, q in w.q.items():
        if (
            s.level - 5 <= q["level"] <= s.level + w.c["maxQuestDelta"]
            and w.available(s, i)
            and all(
                not w.obj[j]["mob"]
                or w.mobs[w.obj[j]["mob"]]["level"] <= s.level + w.c["maxMobDelta"]
                for j in w.rows[i]
            )
        ):
            yield i


def service_options(w, s):
    def visit(pos):
        def time(origin):
            try:
                return sum(
                    leg.seconds + leg.wait
                    for leg in w.travel.path(origin, pos, s.unlocked, s.money)
                )
            except ValueError:
                return float("inf")

        direct = time(s.pos)
        if s.inn and s.ready <= s.sec:
            return min(direct, w.c["hearthCast"] + time(w.travel.inns[s.inn]))
        return direct

    def closest(points):
        return min(enumerate(points), key=lambda t: visit(t[1][1]), default=(None, None))

    if s.wear > 0.55 * w.c["durabilityPulls"] or (not s.food and s.money >= w.c["foodPrice"]):
        k, v = closest(w.c["vendors"])
        if v and (s.wear > 0.8 * w.c["durabilityPulls"] or distance(w, s.pos, v[1]) < 20):
            yield Action("shop", k)
    train = [
        (visit(pos), k) for k, (_, pos, cap) in enumerate(w.c["trainers"]) if w.learnable(s, cap)
    ]
    if train:
        yield Action("train", min(train)[1])
    for k, v in w.weapons.items():
        if (
            v["source"] == "vendor"
            and v["price"] <= s.money
            and v["level"] <= s.level
            and v["dps"] > w.weapons[s.weapon]["dps"]
        ):
            yield Action("weapon", k)
    for k, p in w.travel.inns.items():
        if k != s.inn and distance(w, s.pos, p) < 24:
            yield Action("bind", k)
    for k, p in w.travel.unlocks.items():
        if k not in s.unlocked and distance(w, s.pos, p) < 32:
            yield Action("unlock", k)


def focus(w, s, i):
    """Nonbinding macro. Each visit may also be proposed alone or with nearby work."""
    q = w.q[i]
    active = i in s.active
    origin = s.pos if active else q["start"]["pos"]
    end = q["end"]["pos"]
    tasks = list(w.remaining(s, i) if active else w.rows[i])
    route = [] if active else [Action("accept", i)]
    while tasks:
        _, row, origin = min(
            (distance(w, origin, p) + 0.32 * distance(w, p, end), j, p)
            for j in tasks
            for p in w.points[j]
        )
        route.append(Action("work", *row, spot=origin))
        tasks.remove(row)
    route.append(Action("turnin", i))
    return tuple(route)


def destination(w, a):
    if a.kind == "work":
        return a.spot or w.points[a.key, a.index][0]
    if a.kind == "grind":
        return w.mobs[a.key]["pos"]
    return w.q[a.key]["start" if a.kind == "accept" else "end"]["pos"]


def along(w, start, p, end):
    """Extra approximate seconds to insert p. Never treat two maps as adjacent."""
    if start[0] != p[0] or end[0] != p[0]:
        return min(distance(w, start, p), distance(w, end, p)) * 2
    return distance(w, start, p) + distance(w, p, end) - distance(w, start, end)


def combine(w, s, route, available, radius):
    """Insert compatible pickups, work on the way, and return only where efficient."""
    main = route[-1].key
    if w.q[main].get("timeLimit") or w.q[main].get("immediate"):
        return route
    initial = route[0].kind == "accept"
    hub = destination(w, route[0]) if initial else s.pos
    stops = [hub] + [destination(w, a) for a in route[int(initial) :]]
    prey = {w.obj[a.key, a.index]["mob"] for a in route if a.kind == "work"} - {None}
    extra, rows = [], []
    for i in chain(sorted(s.active), available):
        q = w.q[i]
        if i == main or q.get("timeLimit") or q.get("immediate"):
            continue
        held = i in s.active
        if (
            not held
            and min(distance(w, hub, q["start"]["pos"]), distance(w, s.pos, q["start"]["pos"]))
            > radius
        ):
            continue
        other = w.remaining(s, i) if held else w.rows[i]
        work = []
        share = False
        for j in other:
            if w.obj[j]["mob"] in prey:
                share = True
                continue
            # Pick the closest observed point to any segment.
            detour, k, p = min(
                (along(w, a, p, b), k, p)
                for k, (a, b) in enumerate(zip(stops, stops[1:]))
                for p in w.points[j]
            )
            if detour < radius:
                o = w.obj[j]
                partial = 0
                # A passing opportunity with another stop still ahead.
                if (
                    k + 2 < len(stops)
                    and o["kind"] in ("drop", "kill")
                    and o["count"] - s.progress.get(j, 0) >= 6
                    and detour < radius / 3
                ):
                    partial = (o["count"] + s.progress.get(j, 0)) // 2
                work.append((k, Action("work", *j, amount=partial, spot=p)))
        near_end = distance(w, stops[-1], q["end"]["pos"]) <= radius
        if not share and not work and not (near_end and not other):
            continue
        if not held:
            if len(s.active) + len(extra) + int(initial) >= w.c["logCapacity"]:
                continue
            extra.append(Action("accept", i))
        rows.extend(work)
        if (
            near_end
            and not any(a.amount for _, a in work)
            and len(work) + sum(w.obj[j]["mob"] in prey for j in other) == len(other)
        ):
            rows.append((len(stops), Action("turnin", i)))
    if not rows and not extra:
        return route
    out = []
    if initial:
        extra.append(route[0])
    cursor = s.pos
    while extra:
        a = min(extra, key=lambda x: distance(w, cursor, destination(w, x)))
        extra.remove(a)
        out.append(a)
        cursor = destination(w, a)
    for k, step in enumerate(route[int(initial) :]):
        out.extend(a for idx, a in rows if idx == k)
        out.append(step)
    out.extend(a for idx, a in rows if idx == len(stops))
    return tuple(out)


def proposals(w, s, radius):
    if s.deadlines:
        yield focus(w, s, min(s.deadlines, key=s.deadlines.get))
        return
    available = list(offers(w, s))
    jobs = list(chain(sorted(s.active), available))

    # Preserve a cross-map option for each zone even in a crowded hub.
    def proximity(i):
        q = w.q[i]
        return (0 if i in s.active else distance(w, s.pos, q["start"]["pos"])) - q["xp"] * 0.022

    jobs.sort(key=proximity)
    seen = set()
    for rank, i in enumerate(jobs):
        q = w.q[i]
        zone = q["start"]["pos"][0]
        if rank >= 12 and zone in seen and i not in s.active and not w.rewards.get(i):
            continue
        seen.add(zone)
        route = focus(w, s, i)
        yield route
        if rank < 8 and not (q.get("timeLimit") or q.get("immediate")):
            combo = combine(w, s, route, available, radius)
            if combo != route:
                yield combo
                if combo[-1].kind == "turnin" and any(a.kind == "work" for a in combo):
                    yield combo[: max(k + 1 for k, a in enumerate(combo) if a.kind == "work")]
            if route[0].kind == "accept":
                yield route[:1]
            if route[-2:-1] and route[-2].kind == "work":
                yield route[:-1]
                if len(route) > 2 and route[0].kind == "work":
                    yield route[:1]
    for a in chain(ranked_grinds(w, s)[:3], service_options(w, s)):
        yield (a,)


def attempt(w, label, route):
    s = label.state.fork()
    used = []
    for a in route:
        if a.kind == "work" and (a.key, a.index) in s.progress:
            if s.progress[a.key, a.index] >= (a.amount or w.obj[a.key, a.index]["count"]):
                continue
        w.act(s, a)
        used.append(a)
        if s.level >= w.target:
            break
    return Label(s, label.actions + tuple(used))


def potential(w, s, future):
    """Heuristic cost to a common XP frontier. Never applied to terminal labels."""
    l = s.level
    # Approximate seconds saved on the next block of pulls from current equipment.
    pulls = min(60 + 4 * l, (w.limit - s.xp) / (45 + 5 * l))
    tempo = ((1.3 + 0.54 * l) / w.weapons[s.weapon]["dps"]) ** w.c["weaponExponent"]
    tempo *= max(0.55, 1 - w.c["abilityBenefit"] * len(s.abilities))
    combat = (w.c["baseFight"] + w.c["fightPerLevel"] * l) * w.c["combatScale"]
    wear = max(0, s.wear + pulls - w.c["durabilityPulls"])
    benefit = 0.16
    pending = 0
    for i in sorted(s.active):
        q = w.q[i]
        completed = sum(s.progress[j] / w.obj[j]["count"] for j in w.rows[i])
        fraction = (completed + 0.15) / (len(w.rows[i]) + 0.15)
        pending += max(
            0, benefit * q["xp"] * fraction - 10 - distance(w, s.pos, q["end"]["pos"]) * 0.65
        )
    # Value newly reachable next links, capped at one horizon of work.
    unlock = sum(
        min(650, w.q[j]["xp"])
        for i in sorted(s.done)
        if i in w.q
        for j in w.q[i].get("followups", ())
        if j in w.q and j not in s.done and w.q[j]["min"] <= l + 1 and w.q[j]["level"] >= l - 2
    )
    return (
        s.sec
        - (s.xp - w.thresholds[l - 1]) * benefit
        - min(500, pending) * 0.8
        + future
        * (
            pulls * combat * (tempo - 1)
            + min(pulls, wear) * combat * 0.4
            - min(150, unlock * 0.07)
            - 10 * len(s.unlocked)
            - 15 * (s.inn is not None and s.ready <= s.sec)
        )
    )


def prune(w, labels, width, future):
    distinct = {}
    for label in labels:
        key = label.state.label()
        if key not in distinct or label.state.sec < distinct[key].state.sec:
            distinct[key] = label
    best = sorted(distinct.values(), key=lambda x: potential(w, x.state, future))
    # Give some slots to other locations, weapons and log states.
    chosen, deferred, keys = [], [], set()
    for label in best:
        s = label.state
        key = s.pos, s.weapon, s.active, len(s.abilities)
        if key in keys and len(chosen) >= max(1, width // 2):
            deferred.append(label)
        else:
            keys.add(key)
            chosen.append(label)
        if len(chosen) == width:
            break
    return (chosen + deferred)[:width]


def beam(w, width=8, bands=6, rounds=3, future=0.75, radius=24, *, measure=False):
    """Increasing XP bins make single pickups and full macros comparable."""
    frontier = defaultdict(list)
    first = w.start()
    low, high = w.thresholds[first.level - 1 : first.level + 1]
    initial = (first.level - 1) * bands + bands * (first.xp - low) // (high - low)
    frontier[initial] = [Label(first)]
    stats = Counter()
    finished = []
    unique = set()
    for bucket in range(initial, (w.target - 1) * bands):
        here = frontier.pop(bucket, [])
        for _ in range(rounds):
            if not here:
                break
            batch = prune(w, here, width, future)
            stats["pruned"] += len(here) - len(batch)
            here = []
            for label in batch:
                stats["expanded"] += 1
                if measure:
                    unique.add(label.state.label())
                for route in dict.fromkeys(proposals(w, label.state, radius)):
                    stats["proposed"] += 1
                    try:
                        out = attempt(w, label, route)
                    except Infeasible:
                        stats["infeasible"] += 1
                        continue
                    s = out.state
                    if s.level >= w.target:
                        finished.append(out)
                        continue
                    low, high = w.thresholds[s.level - 1 : s.level + 1]
                    b = (s.level - 1) * bands + bands * (s.xp - low) // (high - low)
                    if b == bucket:
                        here.append(out)
                    else:
                        frontier[b].append(out)
        stats["roundCut"] += len(here)
    stats["finished"] = len(finished)
    if measure:
        stats["uniqueExpanded"] = len(unique)
    if not finished:
        raise Infeasible("No solution under the selected search budget")
    finished.sort(key=lambda label: label.state.sec)
    return finished, dict(stats)
