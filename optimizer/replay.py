"""Replay a policy under live guards. Build instructions only in the deterministic pass."""

import math
import statistics
from collections import Counter

from .model import Action, Infeasible
from .search import ranked_grinds


def camp(w, s, level):
    """Select a feasible fallback for the current map, including travel time."""

    def price(mob):
        m = w.mobs[mob]
        try:
            legs = w.travel.path(s.pos, m["pos"], s.unlocked, s.money)
        except ValueError:
            return math.inf
        return sum(z.seconds + z.wait for z in legs) + 45 * abs(reference - m["level"])

    if s.level < level:
        reference = s.level
        options = ranked_grinds(w, s)
        if not options:
            raise Infeasible(f"No outdoor grind candidates for {s.level}")
        return min(options, key=lambda a: price(a.key))
    # A guard satisfied on the planning path still needs a useful live marker.
    reference = level - 1
    possible = [
        m
        for m in w.grinds
        if -3 <= w.mobs[m]["level"] - reference <= min(1, w.c["maxMobDelta"])
        and w.mob_floors[m] <= reference
        and w.kill_xp(reference, w.mobs[m]["level"])
    ]
    closest = min(possible, key=price, default=None)
    return (
        Action("grind", closest, level)
        if closest is not None and math.isfinite(price(closest))
        else None
    )


def gate(w, s, level):
    while s.level < min(level, w.target):
        w.act(s, camp(w, s, level))


def requirement(w, a, state=None):
    """Level needed before executing an action, including implicit catch-up work."""
    if a.kind == "turnin" and state is not None and a.key in state.active:
        return max(
            (requirement(w, Action("work", *j), state) for j in w.remaining(state, a.key)),
            default=1,
        )
    if a.kind in ("accept", "work"):
        if a.kind == "work" and state is not None:
            j = a.key, a.index
            if state.progress.get(j, 0) >= (a.amount or w.obj[j]["count"]):
                return 1
        if a.key in w.avoid_quests:
            raise Infeasible(f"Excluded solo quest {a.key}")
        if a.kind == "accept":
            return w.quest_levels[a.key]
        return w.work_level(a.key, a.index)
    if a.kind == "weapon":
        return w.weapons[a.key]["level"]
    if a.kind == "grind":
        if a.key in w.avoid_mobs:
            raise Infeasible(f"Excluded solo camp {a.key}")
        return w.mob_floors[a.key]
    return 1


def replay(w, actions, seed=None, guide=False, strict=False, *, before_action=None):
    """Undo no elapsed time. A failed delivery loses its reward and dependent offers."""
    s = w.start(seed, report=True, guide=guide)
    trace, issues = [], Counter()
    last_gate = s.level
    guaranteed = {j for j, n in s.progress.items() if n >= w.obj[j]["count"]}
    for num, a in enumerate((*actions, Action("gate", w.target)), 1):
        terminal = num > len(actions)
        if s.level >= w.target and not (terminal and guide):
            if not guide:
                break
            continue
        if terminal and guide and s.steps and s.steps[-1].get("until") == w.target:
            break
        s.decision = num
        if before_action is not None:
            before_action(num - 1, s)
        before = (s.sec, s.xp, s.pulls, s.money)
        if guide:
            start = len(s.steps)
        try:
            if a.kind in ("work", "turnin") and a.key not in s.active:
                raise Infeasible("Missing pickup")
            required = min(w.target, a.key if a.kind == "gate" else requirement(w, a, s))
            if guide and required > last_gate and s.level >= required:
                alt = camp(w, s, required)
                if alt:
                    m = w.mobs[alt.key]
                    s.steps.append(
                        dict(
                            kind="grind",
                            until=required,
                            metadata=dict(mob=alt.key, safeLevel=w.mob_floors[alt.key]),
                            level=s.level,
                            decision=num,
                            pos=m["pos"],
                            text=f"If short of level {required}, hunt {m['name']} or nearby same-level enemies.",
                        )
                    )
                last_gate = required
            gate(w, s, required)
            if a.kind == "turnin" and s.level < w.target:
                # Incidental drops while passing through or grinding are uncertain.
                # Check every row before returning even when the expected count was sufficient.
                for j in w.rows[a.key]:
                    if s.progress[j] < w.obj[j]["count"]:
                        w.act(s, Action("work", *j))
                    elif guide and j not in guaranteed and a.key not in w.avoid_quests:
                        o = w.obj[j]
                        s.steps.append(
                            dict(
                                kind="objective",
                                decision=num,
                                pos=o["pos"],
                                level=s.level,
                                text=f"If still needed, finish {o['name']} ×{o['count']} before returning.",
                                goals=[[*j, o["count"]]],
                            )
                        )
            if a.kind == "grind":
                last_gate = max(last_gate, a.index)
            if a.kind != "gate" and s.level < w.target:
                w.act(s, a)
        except Infeasible as error:
            if strict:
                raise
            issues[str(error)] += 1
            # Keep actual spend, discard failed work and never claim the hand-in.
            failed = {i for i, t in s.deadlines.items() if t < s.sec}
            if a.kind in ("turnin", "work"):
                failed.add(a.key)
            for i in failed:
                s.active -= {i}
                s.deadlines.pop(i, None)
                for row in w.rows[i]:
                    s.progress.pop(row, None)
        if guide:
            for step in s.steps[start:]:
                for i, k, t in step.get("goals", ()):
                    if t == w.obj[i, k]["count"]:
                        guaranteed.add((i, k))
            trace.append(
                dict(
                    decision=num,
                    action=a._asdict(),
                    end=round(s.sec, 2),
                    seconds=round(s.sec - before[0], 2),
                    xp=s.xp - before[1],
                    pulls=s.pulls - before[2],
                    copper=s.money,
                    deltaCopper=s.money - before[3],
                    level=s.level,
                    weapon=s.weapon,
                    active=sorted(s.active),
                    steps=list(range(start + 1, len(s.steps) + 1)),
                )
            )
            if s.journeys is not None:
                trace[-1].update(totalXP=s.xp, times=dict(s.times))
    if s.level < w.target or s.money < 0 or not math.isclose(s.sec, sum(s.times.values())):
        raise Infeasible("Policy failed validation")
    return s, trace, issues


def stats(w, actions, seeds):
    runs, issues = [], Counter()
    for seed in seeds:
        s, _, notes = replay(w, actions, seed=seed)
        runs.append(s)
        issues.update(notes)
    times = sorted(s.sec for s in runs)
    mean = statistics.mean(times)
    stdev = statistics.stdev(times) if len(times) > 1 else 0
    avg = lambda iterable: round(statistics.mean(iterable), 2)
    quantile = lambda p: round(times[math.ceil(len(times) * p) - 1], 2)
    return dict(
        samples=len(runs),
        mean=round(mean, 2),
        median=round(statistics.median(times), 2),
        std=round(stdev, 2),
        p90=quantile(0.9),
        p95=quantile(0.95),
        meanSE=round(stdev / math.sqrt(len(times)), 2),
        time={
            k: avg(s.times[k] for s in runs) for k in sorted(set().union(*(s.times for s in runs)))
        },
        levels={l: avg(s.marks[l] for s in runs) for l in range(1, w.target + 1)},
        xpPerHour=avg(w.limit * 3600 / s.sec for s in runs),
        deaths=avg(s.deaths for s in runs),
        pulls=avg(s.pulls for s in runs),
        grindPulls=avg(s.filler for s in runs),
        quests=avg(len(s.done) for s in runs),
        skippedActions=dict(issues),
    )
