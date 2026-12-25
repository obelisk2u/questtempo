"""Nested simulation with fixed environmental draws and separate conditional gameplay seeds."""

import math
import random
import statistics as st
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .inputs import catalog, world
from .model import read
from .replay import replay

RANGES = read(Path(__file__).with_name("scenarios.json"))
AXES = (
    "combat",
    "recovery",
    "density",
    "respawn",
    "competition",
    "travel",
    "death",
    "income",
    "uncertainLinks",
)


def triangle(key, u):
    lo, mid, hi = RANGES[key]
    if u < (mid - lo) / (hi - lo):
        return lo + math.sqrt(u * (hi - lo) * (mid - lo))
    return hi - math.sqrt((1 - u) * (hi - lo) * (hi - mid))


@lru_cache(maxsize=4)
def drop_table(path=None):
    """Use an explicit strength or a conservative source-class prior per item."""
    table = {}
    for i, q in catalog(path)["quests"].items():
        if not q["eligible"]:
            continue
        for o in q["objectives"]:
            if o["kind"] != "drop":
                continue
            key = f"{i}.{o['index']}"
            src = o.get("pSource", "estimate")
            fallback = RANGES["assumedStrength" if src == "estimate" else "scoutStrength"]
            n = min(RANGES["lootCap"], o.get("strength", fallback))
            if n <= 0:
                raise ValueError("Nonpositive drop strength")
            table[key] = (o["p"], n, src)
    return table


def draw(base, seed, priors=None):
    """Gaussian copula for related triangular sensitivities, one world at a time."""
    rng = random.Random(seed)
    priors = priors or {}

    def normal():
        return rng.gauss(0, 1)

    pace, pressure = normal(), normal()
    factors = {}
    for name in AXES:
        z = normal()
        if name in ("combat", "recovery", "death"):
            z = 0.75 * pace + math.sqrt(1 - 0.75**2) * z
        if name in ("density", "competition"):
            z = (0.8 if name == "competition" else -0.8) * pressure + 0.6 * z
        factors[name] = triangle(name, st.NormalDist().cdf(z))
    # Three pathfinder configurations allow uncertainty to change actual paths.
    lo, mid, hi = RANGES["uncertainLinks"]
    u = factors["uncertainLinks"]
    factors["uncertainLinks"] = min((lo, mid, hi), key=lambda x: abs(x - u))
    post = priors.get("speed") or {}
    if post.get("n") and 0 < post["low"] <= post["median"] <= post["high"]:
        speed = rng.triangular(post["low"], post["high"], post["median"])
        factors["travel"] *= base["speed"] / speed
    c = perturb(base, factors)
    rates = dict(base["dropRates"])
    ratios = []
    for key, (p, n, source) in drop_table(base.get("catalogFile")).items():
        post = priors.get("dropRates", {}).get(key)
        p = base["dropRates"].get(key, p)
        if post and post.get("n"):
            a, b = post["alpha"], post["beta"]
        elif p == 1 and source != "estimate":
            rates[key] = 1
            continue
        else:
            center = p if p < 1 else RANGES["trophyPrior"]
            a, b = center * n, (1 - center) * n
        rates[key] = max(0.001, rng.betavariate(a, b))
        ratios.append(rates[key] / p)
    factors["drops"] = st.mean(ratios) if ratios else 1.0
    kills = dict(c["killSeconds"])
    for key, post in priors.get("killSeconds", {}).items():
        if post.get("n") and 0 < post["low"] <= post["median"] <= post["high"]:
            kills[key] = rng.triangular(post["low"], post["high"], post["median"])
    for key in ("acceptSeconds", "turnSeconds", "lootSeconds", "acquireSeconds"):
        post = priors.get(key)
        if post and post["n"]:
            c[key] = rng.triangular(post["low"], post["high"], post["median"])
    c.update(dropRates=rates, killSeconds=kills)
    return c, factors


def perturb(base, changes):
    c = dict(base)
    for name, keys in dict(
        combat=["combatScale"],
        recovery=["recoveryBase", "recoveryPerLevel"],
        density=["density"],
        respawn=["respawn"],
        travel=["travelScale"],
        death=["deathChance"],
        income=["incomeBase", "incomePerLevel"],
        uncertainLinks=["navigationUncertainty"],
    ).items():
        for key in keys:
            c[key] *= changes.get(name, 1)
    if "competition" in changes:
        c["competition"] = min(
            0.95, base["competition"] * changes["competition"] / RANGES["competition"][1]
        )
    if "drops" in changes:
        c["dropRates"] = {
            k: min(1, base["dropRates"].get(k, p) * changes["drops"])
            for k, (p, _, _) in drop_table(base.get("catalogFile")).items()
        }
    return c


def cvar(times, tail=0.1):
    if not 0 < tail <= 1 or not times:
        raise ValueError("Invalid tail or empty sample")
    ranked = sorted(times, reverse=True)
    mass = len(times) * tail
    k = int(mass)
    return (sum(ranked[:k]) + (mass - k) * (ranked[k] if k < len(ranked) else 0)) / mass


def summary(runs, limit):
    times = sorted(s.sec for s in runs)
    avg = lambda it: round(st.mean(it), 3)
    q = lambda p: round(times[math.ceil(len(times) * p) - 1], 3)
    return dict(
        samples=len(runs),
        mean=avg(times),
        median=round(st.median(times), 3),
        std=round(st.stdev(times), 3) if len(times) > 1 else None,
        p90=q(0.9),
        p95=q(0.95),
        cvar90=round(cvar(times), 3),
        time={
            k: avg(s.times[k] for s in runs) for k in sorted(set().union(*(s.times for s in runs)))
        },
        levels={l: avg(s.marks[l] for s in runs) for l in sorted(runs[0].marks)},
        xpPerHour=avg(limit * 3600 / s.sec for s in runs),
        deaths=avg(s.deaths for s in runs),
        pulls=avg(s.pulls for s in runs),
        grindPulls=avg(s.filler for s in runs),
        grindPct=avg(100 * s.filler / s.pulls if s.pulls else 0 for s in runs),
        quests=avg(len(s.done) for s in runs),
    )


def evaluate(policy, base, seed, n=1024, rep=1, *, old=False, priors=None, retain=False):
    """rep=1 uses fixed parameters. rep>=2 draws n worlds and replays each rep times."""
    if rep > 10000:
        raise ValueError("At most 10,000 gameplay seeds per world")
    if rep < 1 or n < 1 or (rep > 1 and (n < 2 or old)):
        raise ValueError(
            "Use positive counts and at least two revised-model worlds for nested evaluation"
        )
    runs = []
    failures = Counter()
    failed_runs = 0
    groups = []
    for i in range(n if rep > 1 else 1):
        if rep > 1:
            cfg, factors = draw(base, seed + i, priors)
        else:
            cfg, factors = base, {}
        w = world(cfg, old=old)
        group = []
        for j in range(rep if rep > 1 else n):
            sim_seed = (seed + i) * 10000 + j if rep > 1 else seed + j
            s, _, issues = replay(w, policy, seed=sim_seed)
            runs.append(s)
            group.append(s.sec)
            failures.update(issues)
            failed_runs += bool(issues)
        groups.append((factors, group))
    result = summary(runs, w.limit)
    result.update(failedActions=dict(failures), runsWithFailures=failed_runs)
    if rep > 1:
        means = [st.mean(v) for _, v in groups]
        within = st.mean(st.variance(v) for _, v in groups)
        between = max(0, st.variance(means) - within / rep)
        result.update(
            worlds=n,
            repeats=rep,
            aleatoricSD=round(math.sqrt(within), 3),
            epistemicSD=round(math.sqrt(between), 3),
            meanSE=round(st.stdev(means) / math.sqrt(n), 3),
        )
        if retain:
            result["worldMeans"] = [round(m, 3) for m in means]
    elif n > 1:
        result["meanSE"] = round(result["std"] / math.sqrt(n), 3)
    if retain:
        result["seconds"] = [round(v.sec, 2) for v in runs]
    return result
