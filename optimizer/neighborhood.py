"""Experimental adaptive ruin and repair, kept separate from production selection."""

import itertools
import math
import random
from collections import Counter

from .model import Action, Infeasible
from .refine import JOBS, clean, mutations
from .replay import replay
from .search import Label, attempt, combine, distance, focus, offers, ranked_grinds

OPERATORS = ("chain", "region", "service", "returns", "grind_to_jobs", "jobs_to_grind", "overlap")
REPAIRS = ("nearest", "efficient", "sample")


def descendants(w, chosen, taken):
    removed = set(chosen)
    while True:
        extra = {i for i in taken - removed if removed.intersection(w.q[i]["requires"])}
        if not extra:
            return removed
        removed.update(extra)


def vary(w, route, op, strategy, rng):
    taken = [a.key for a in route if a.kind == "accept"]
    positions = lambda kinds: [j for j, a in enumerate(route) if a.kind in kinds]

    def choose(options):
        if not options:
            raise Infeasible("No operator target")
        return rng.choice(options)

    if op in ("returns", "service"):
        kinds = {"turnin"} if op == "returns" else {"train", "weapon", "shop", "bind", "unlock"}
        i = choose(positions(kinds))
        j = i + 1
        while j < min(len(route), i + 4) and route[j].kind in kinds:
            j += 1
        group = list(route[i:j])
        if strategy == "sample":
            rng.shuffle(group)
        left = route[:i] + route[j:]
        stop = rng.randint(max(0, i - 9), min(len(left), i + 10))
        return left[:stop] + tuple(group) + left[stop:]
    if op == "grind_to_jobs":
        pivot = choose(positions({"grind"}))
        tail = route[pivot + 1 :]
        prefix = route[:pivot]
        goal = route[pivot].index
    else:
        q = choose(taken)
        if op == "chain":
            while True:
                parents = [i for i in w.q[q]["requires"] if i in taken]
                if not parents:
                    break
                q = parents[0]
        removed = {q}
        if op in ("region", "overlap"):
            center = w.q[q]["start"]["pos"]
            near = sorted(taken, key=lambda i: distance(w, center, w.q[i]["start"]["pos"]))
            removed.update(
                i
                for i in near[: rng.randint(2, 6)]
                if distance(w, center, w.q[i]["start"]["pos"]) < 150
            )
        removed = descendants(w, removed, set(taken))
        pivot = next(i for i, a in enumerate(route) if a.kind == "accept" and a.key in removed)
        prefix = route[:pivot]
        tail = tuple(a for a in route[pivot:] if a.kind not in JOBS or a.key not in removed)
        goal = None
    state = w.start()
    for a in prefix:
        w.act(state, a)
    jobs = {a.key for a in tail if a.kind in JOBS}
    replacement = []
    if op == "jobs_to_grind":
        replacement.append(choose(ranked_grinds(w, state)[:3]))
    else:
        for _ in range(rng.randint(1, 4)):
            if state.level >= w.target:
                break
            opts = [i for i in offers(w, state) if i not in jobs]
            near = lambda i, origin=state.pos: distance(w, origin, w.q[i]["start"]["pos"])
            nearby = sorted(opts, key=near)[:7]
            if not nearby:
                break
            if strategy == "nearest":
                i = nearby[0]
            elif strategy == "efficient":
                i = max(nearby, key=lambda q: w.q[q]["xp"] / (near(q) + 15))
            else:
                i = choose(nearby)
            insert = focus(w, state, i)
            if op in ("overlap", "region", "grind_to_jobs"):
                insert = combine(w, state, insert, nearby, rng.choice([12, 30, 50]))
            child = attempt(w, Label(state), insert)
            replacement.extend(child.actions)
            state = child.state
            if goal and state.level >= goal:
                break
        if goal and state.level < goal:
            replacement.append(Action("grind", route[pivot].key, goal))
    return prefix + tuple(replacement) + tail


def adaptive(w, start, budget, seed=277):
    rng = random.Random(seed)
    best = current = start
    initial = minimum = cost = replay(w, start, strict=True)[0].sec
    weights = {k: 1 for k in OPERATORS + REPAIRS}
    tried, feasible, accepted, won = (Counter() for _ in range(4))
    seen = {start}
    for t in range(budget):

        def choose(names):
            return rng.choices(names, [weights[k] for k in names])[0]

        op, repair = choose(OPERATORS), choose(REPAIRS)
        tried[op] += 1
        score = 0
        try:
            proposal = clean(w, vary(w, current, op, repair, rng))
            if proposal not in seen:
                seen.add(proposal)
                sec = replay(w, proposal, strict=True)[0].sec
                feasible[op] += 1
                temp = 100 * (0.02 ** (t / max(1, budget)))
                if sec < cost or rng.random() < math.exp(min(0, (cost - sec) / temp)):
                    accepted[op] += 1
                    score = 3 if sec < cost else 1
                    current, cost = proposal, sec
                    if sec < minimum:
                        best, minimum = proposal, sec
                        won[op] += 1
                        score = 9
        except Infeasible:
            pass
        for k in (op, repair):
            weights[k] = max(0.15, 0.94 * weights[k] + 0.06 * score)
    return best, dict(
        budget=budget,
        seed=seed,
        initial=initial,
        best=minimum,
        attempts=tried,
        validDistinct=feasible,
        accepted=accepted,
        improvements=won,
        weights=weights,
    )


def tidy(w, p):
    # Do not pick up and partially work a quest simply to gain kill XP.
    used = {a.key for a in p if a.kind == "turnin"}
    q = clean(w, tuple(a for a in p if a.kind not in JOBS or a.key in used))
    if not w.start().active.issubset(used):
        raise Infeasible("Would leave an existing quest")
    return q


def boundaries(w, p):
    s = w.start()
    cuts = {}
    for j, a in enumerate(p):
        was = s.level
        w.act(s, a)
        if s.level > was:
            cuts[s.level] = j + 1
    return cuts


def joints(w, parents):
    cuts = {k: boundaries(w, p) for k, p in parents.items()}
    for k, p in parents.items():
        yield p, (k,)
    for a, b in itertools.permutations(parents, 2):
        for level, cut in cuts[a].items():
            if level >= w.target or level not in cuts[b]:
                continue
            yield parents[a][:cut] + parents[b][cuts[b][level] :], (a, b, level)


def moves(w, p):
    s = w.start()
    for k, a in enumerate(p):
        if a.kind == "grind":
            # Include every level-compatible camp, even across a map boundary.
            for option in ranked_grinds(w, s):
                if option.key != a.key and option.index == a.index:
                    yield p[:k] + (option,) + p[k + 1 :], ("camp", k, option.key)
        if a.kind not in JOBS and a.kind != "grind":
            for j in range(max(0, k - 10), min(k + 11, len(p))):
                if j != k:
                    rem = p[:k] + p[k + 1 :]
                    yield rem[:j] + (a,) + rem[j:], ("reschedule", k, j)
        if a.kind in ("train", "shop", "grind", "weapon"):
            for uid, weapon in w.weapons.items():
                if (
                    weapon["source"] == "vendor"
                    and w.weapon_upgrade(s, uid)
                    and s.money >= weapon["price"]
                ):
                    rem = tuple(
                        b
                        for b in p[k:]
                        if not (b.kind == "weapon" and w.weapons[b.key]["dps"] <= weapon["dps"])
                    )
                    yield p[:k] + (Action("weapon", uid),) + rem, ("advance", k, uid)
        w.act(s, a)


def budget_moves(w, p):
    yield from mutations(w, p)
    for k, a in enumerate(p):
        if a.kind in ("train", "weapon"):
            rem = p[:k] + p[k + 1 :]
            for j in range(max(0, k - 28), min(len(rem), k + 29)):
                if rem[j].kind not in (
                    "train",
                    "weapon",
                    "shop",
                    "grind",
                    "bind",
                    "turnin",
                    "unlock",
                ):
                    continue
                yield rem[:j] + (a,) + rem[j:]
            if a.kind == "weapon":
                for i, b in enumerate(p[:k]):
                    if b.kind == "weapon":
                        yield p[:i] + p[i + 1 :]
    s = w.start()
    for k, a in enumerate(p):
        if a.kind in ("grind", "shop", "train", "weapon"):
            for site, (_, pos, cap) in enumerate(w.c["trainers"]):
                if w.learnable(s, cap) and (pos[0] == s.pos[0] or a.kind == "grind"):
                    yield p[:k] + (Action("train", site),) + p[k:]
            for uid, weapon in w.weapons.items():
                if (
                    weapon["source"] == "vendor"
                    and w.weapon_upgrade(s, uid)
                    and s.money >= weapon["price"]
                ):
                    rem = tuple(
                        b
                        for b in p[k:]
                        if not (b.kind == "weapon" and w.weapons[b.key]["dps"] <= weapon["dps"])
                    )
                    yield p[:k] + (Action("weapon", uid),) + rem
        w.act(s, a)
