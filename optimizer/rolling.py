"""Full-horizon candidates and a paired, uncertainty-aware decision to switch."""

from __future__ import annotations

import math
import statistics as st
from collections import Counter
from time import monotonic

from .continuation import Continuation
from .forecast import program, stats
from .inputs import actions
from .model import Action, Infeasible
from .refine import clean, refine
from .replay import camp, replay, requirement
from .robust import draw
from .search import beam, focus


def repair(w, previous, current):
    """Resume at the actual cursor. Reinsert only necessary missing pickups.

    Try a whole controlled transition on a copy before accepting it. Never reset
    completed work or assume the balance the deterministic plan had here.
    """
    old = actions(previous["policy"])
    cards = previous.get("cards") or previous["steps"]
    first = next((r["decision"] for r in cards if r["id"] == current), None)
    if not first:
        raise Infeasible("Unknown current guide instruction")
    s = w.start()
    out = []
    changes = []

    def take(a):
        nonlocal s
        if s.level >= w.target:
            return
        t = s.fork()
        added = []

        def prepare(action):
            level = min(w.target, requirement(w, action, t))
            while t.level < level:
                gate = camp(w, t, t.level + 1)
                w.act(t, gate)
                added.append(gate)
            if t.level >= w.target:
                raise Infeasible("Required level outside remaining horizon")

        if a.kind == "accept" and (a.key in s.active or a.key in s.done):
            return
        if a.kind in ("work", "turnin"):
            if a.key in t.done:
                return
            if a.key not in t.active:
                pick = Action("accept", a.key)
                prepare(pick)
                if not w.available(t, a.key):
                    raise Infeasible("Missing or inaccessible quest")
                w.act(t, pick)
                added.append(pick)
            if a.kind == "work" and t.progress[a.key, a.index] >= (
                a.amount or w.obj[a.key, a.index]["count"]
            ):
                return
            if a.kind == "turnin":
                for j in w.remaining(t, a.key):
                    x = Action("work", *j)
                    prepare(x)
                    w.act(t, x)
                    added.append(x)
        if a.kind == "grind" and t.level >= a.index:
            return
        if a.kind == "weapon" and (
            a.key not in w.weapons or w.weapons[a.key]["dps"] <= w.weapons[t.weapon]["dps"]
        ):
            return
        prepare(a)
        w.act(t, a)
        out.extend(added + [a])
        s = t

    urgent = sorted(s.deadlines, key=s.deadlines.get) + [
        q for q in sorted(s.active) if w.q[q].get("immediate") and not w.remaining(s, q)
    ]
    for i in urgent:
        if i in s.active:
            for a in focus(w, s, i):
                take(a)
    for i, a in enumerate(old[first - 1 :], first):
        if s.level >= w.target:
            break
        try:
            take(a)
        except Infeasible as e:
            changes.append(dict(decision=i, action=a, reason=str(e)))
    while s.level < w.target:
        take(camp(w, s, s.level + 1))
    result = clean(w, tuple(out))
    replay(w, result, strict=True)
    return result, changes


def checkpoint_options(w, policy):
    """Compare collecting together, cashing in ready work and leaving an ongoing camp."""
    s = w.start()
    first = policy[0]
    if first.kind != "work" or first.key not in s.active:
        return
    mob = w.obj[first.key, first.index]["mob"]
    if not mob:
        return
    ready = [
        a
        for a in policy[:12]
        if a.kind == "turnin" and a.key in s.active and not w.remaining(s, a.key)
    ]
    overlap = [
        a
        for a in policy[:12]
        if a.kind == "accept"
        and w.available(s, a.key)
        and any(w.obj[j]["mob"] == mob for j in w.rows[a.key])
    ]
    for label, prefix in (("ready", ready), ("shared", overlap), ("ready-shared", ready + overlap)):
        if prefix:
            yield label, tuple(prefix) + tuple(a for a in policy if a not in prefix)
    for key in (first.key, *(a.key for a in overlap)):
        yield (
            f"omit-{key}",
            tuple(a for a in policy if a.kind not in ("accept", "work", "turnin") or a.key != key),
        )


def candidates(cfg, state, previous, budget):
    w = Continuation(cfg, state)
    policies = {}
    notes = dict(assumptions=w.assumptions, errors={})
    try:
        incumbent, notes["repairs"] = repair(w, previous, state["step"])
        policies["incumbent"] = incumbent
    except Infeasible as exc:
        notes["errors"]["incumbent"] = str(exc)
    # Reuse the established width experiments. Width 50 took ~35 s on the
    # original hardware. The budget is a target and includes policy validation.
    width = (
        250
        if budget >= 500
        else 100
        if budget >= 240
        else 50
        if budget >= 90
        else 24
        if budget >= 45
        else 6
        if budget >= 16
        else 2
    )
    passes = 2 if budget >= 90 else 1 if budget >= 30 else 0
    notes["width"] = width
    try:
        results, notes["search"] = beam(
            w, width=width, bands=6 if budget >= 30 else 4, rounds=3 if budget >= 30 else 2
        )
        policies[f"beam-{width}"] = clean(w, results[0].actions)
        del results
    except Infeasible as exc:
        notes["errors"]["beam"] = str(exc)
    if passes:
        for key, policy in list(policies.items()):
            try:
                better, hist = refine(w, policy, passes)
                notes[key + "Refinement"] = hist
                if better not in policies.values():
                    policies[key + "-local"] = better
            except Infeasible as exc:
                notes["errors"][key + "-local"] = str(exc)
    if budget >= 90 and "incumbent" in policies:
        for name, option in checkpoint_options(w, policies["incumbent"]):
            try:
                changed = clean(w, option)
                replay(w, changed, strict=True)
                if changed not in policies.values():
                    policies[name] = changed
            except Infeasible as exc:
                notes["errors"][name] = str(exc)
    for key, policy in list(policies.items()):
        try:
            program(policy, cfg, state)
        except (Infeasible, ValueError, KeyError) as exc:
            notes["errors"][key] = str(exc)
            del policies[key]
    if not policies or "incumbent" not in policies:
        raise Infeasible(
            f"Could not certify a repaired incumbent. Keep the existing guide. {notes['errors']}"
        )
    return policies, notes


def evaluate(policies, cfg, state, priors, n, seed):
    samples = {k: [] for k in policies}
    failed = {k: Counter() for k in policies}
    factors = []
    central = Continuation(cfg, state)
    for i in range(n):
        c, f = draw(cfg, seed + i, priors)
        factors.append(f)
        varied = Continuation(c, state)
        for name, policy in policies.items():
            row = {}
            for mode, w in (("fixed", central), ("uncertain", varied)):
                try:
                    end, _, issues = replay(w, policy, seed * 10000 + i)
                except Infeasible as e:
                    failed[name][str(e)] += 1
                    continue
                row[mode] = dict(
                    seconds=end.sec,
                    travel=end.times["travel"],
                    grindKills=end.filler,
                    kills=end.pulls,
                    failed=int(bool(issues)),
                    failures=sum(issues.values()),
                    quests=len(end.done) - len(w.checkpoint.done),
                )
            samples[name].append(row)
    comparisons = {}
    main = samples["incumbent"]
    if failed["incumbent"]:
        raise Infeasible(
            f"Unresolved incumbent simulations {failed['incumbent']}. Keep the existing guide."
        )
    for name, data in samples.items():
        if failed[name]:
            comparisons[name] = dict(excluded=dict(failed[name]))
            continue
        by = {}
        for mode in ("fixed", "uncertain"):
            by[mode] = {k: stats([r[mode][k] for r in data]) for k in data[0][mode]}
            gain = [
                base[mode]["seconds"] - trial[mode]["seconds"]
                for base, trial in zip(main, data, strict=True)
            ]
            z = st.NormalDist().inv_cdf(1 - 0.025 / max(1, len(policies) - 1))
            hw = z * st.stdev(gain) / math.sqrt(n)
            by[mode]["saving"] = stats(gain) | dict(
                lower=st.mean(gain) - hw, upper=st.mean(gain) + hw
            )
        y = [r["uncertain"]["seconds"] for r in data]
        sensitivity = {}
        for axis in factors[0]:
            x = [f[axis] for f in factors]
            if len(set(x)) > 1 and len(set(y)) > 1:
                sensitivity[axis] = st.correlation(x, y)
        comparisons[name] = by | dict(correlation=sensitivity)
    return comparisons, dict(seed=seed, draws=factors, runs=samples)


def select(comparisons, cost):
    # Use marginal expected time with posterior/environment draws for the
    # decision. Fixed-profile rankings and slow tails are shown separately.
    qualified = [
        k
        for k, v in comparisons.items()
        if "excluded" not in v and v["uncertain"]["saving"]["lower"] > cost
    ]
    return min(
        qualified, key=lambda k: comparisons[k]["uncertain"]["seconds"]["mean"], default="incumbent"
    )


def optimize(cfg, state, previous, priors, budget, interruption, started, seed):
    policies, notes = candidates(cfg, state, previous, budget)
    n = (
        1024
        if budget >= 240
        else 512
        if budget >= 90
        else 192
        if budget >= 45
        else 64
        if budget >= 16
        else 16
    )
    # Count computation already incurred, the expected forecast pass and the
    # operator's additional installation and restart time exactly once.
    tests, raw = evaluate(policies, cfg, state, priors, n, seed)
    overhead = monotonic() - started + interruption + 0.022 * n
    chosen = select(tests, overhead)
    return dict(
        selected=chosen,
        policies=policies,
        comparison=tests,
        notes=notes,
        samples=n,
        budget=budget,
        interruption=interruption,
        projectedCost=overhead,
    ), raw
