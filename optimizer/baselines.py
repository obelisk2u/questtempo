"""Independent single-job rate, nearest endpoint and supplied-order baselines."""

from .model import Action, Infeasible
from .replay import camp, gate, requirement
from .search import (
    Label,
    attempt,
    destination,
    distance,
    focus,
    offers,
    ranked_grinds,
    service_options,
)


def support(w, s):
    """Identical service policy for all baseline strategies."""
    if s.deadlines:
        return
    for a in service_options(w, s):
        if a.kind == "shop" and s.wear < 0.75 * w.c["durabilityPulls"]:
            continue
        if a.kind == "weapon":
            pos = w.weapons[a.key]["position"]
        elif a.kind == "train":
            pos = w.c["trainers"][a.key][1]
        elif a.kind == "unlock":
            pos = w.travel.unlocks[a.key]
        elif a.kind == "bind":
            pos = w.travel.inns[a.key]
        else:
            yield a
            continue
        if distance(w, s.pos, pos) <= (55 if a.kind in ("train", "weapon") else 10):
            yield a


def nearest(w, s):
    """Shortest feasible travel time to a single quest action, including an offer."""
    if s.deadlines:
        return focus(w, s, min(s.deadlines, key=s.deadlines.get))
    pool = [Action("accept", i) for i in offers(w, s)]
    for i in sorted(s.active):
        left = w.remaining(s, i)
        if left:
            pool.extend(Action("work", *j, spot=p) for j in left for p in w.points[j])
        else:
            pool.append(Action("turnin", i))

    def cost(a):
        probe = s.fork()
        try:
            w.move(probe, destination(w, a))
        except Infeasible:
            return float("inf")
        return probe.sec - s.sec

    for a in sorted(pool, key=cost):
        try:
            w.act(s.fork(), a)
        except Infeasible:
            continue
        return (a,)
    return (camp(w, s, s.level + 1),)


def greedy(w, s):
    """Best immediate XP per second from a complete single job or one level of grinding."""
    routes = [focus(w, s, i) for i in offers(w, s)]
    routes += [(a,) for a in ranked_grinds(w, s)]
    best = (0, None)
    for route in routes:
        try:
            label = attempt(w, Label(s), route)
        except Infeasible:
            continue
        t = label.state
        score = (min(w.limit, t.xp) - s.xp) / (t.sec - s.sec)
        if score > best[0]:
            best = score, label.actions
    if not best[1]:
        raise Infeasible("Greedy baseline exhausted")
    return best[1]


def baseline(w, mode, authored=()):
    if mode not in ("existing", "nearest", "greedy"):
        raise ValueError("Unknown baseline")
    if mode == "existing" and not authored:
        raise ValueError("Supply the authored action sequence")
    s, actions = w.start(), []
    original, omitted = authored, []
    todo = iter(original)
    while s.level < w.target:
        for service in list(support(w, s)):
            try:
                s = attempt(w, Label(s), (service,)).state
            except Infeasible:
                continue
            actions.append(service)
        if mode == "existing":
            a = next(todo, None)
            if a is None:
                break
            route = (a,)
        else:
            route = (nearest if mode == "nearest" else greedy)(w, s)
        for a in route:
            if s.level >= w.target:
                break
            try:
                child = s.fork()
                gate(w, child, a.key if a.kind == "gate" else requirement(w, a, child))
                if a.kind == "turnin" and a.key in child.active:
                    for j in w.remaining(child, a.key):
                        w.act(child, Action("work", *j))
                if a.kind != "gate":
                    w.act(child, a)
                s = child
                actions.append(a)
            except Infeasible:
                if mode != "existing":
                    raise
                if a.kind == "accept":
                    omitted.append(a.key)
        if len(actions) > 4000:
            raise Infeasible("Baseline failed to advance")
    return tuple(actions), omitted
