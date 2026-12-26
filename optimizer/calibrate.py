"""Local, data-only calibration for consented guide telemetry and normalized evidence."""

from __future__ import annotations

import math
import random
import statistics as st
from collections import defaultdict
from copy import copy
from functools import lru_cache

from .model import read


def quantile(xs, p):
    return sorted(xs)[max(0, math.ceil(len(xs) * p) - 1)]


def metrics(pairs):
    errors = [x["predicted"] - x["observed"] for x in pairs]
    if not errors:
        return {
            "n": 0,
            "mae": None,
            "mdape": None,
            "bias": None,
            "p90Abs": None,
            "p95Abs": None,
            "p95Under": None,
        }
    absolute = list(map(abs, errors))
    return {
        "n": len(errors),
        "mae": round(st.mean(absolute), 4),
        "mdape": round(st.median(100 * e / r["observed"] for e, r in zip(absolute, pairs)), 4),
        "bias": round(st.mean(errors), 4),
        "p90Abs": round(quantile(absolute, 0.9), 4),
        "p95Abs": round(quantile(absolute, 0.95), 4),
        "p95Under": round(quantile([max(0, -e) for e in errors], 0.95), 4),
    }


def positive(x):
    return type(x) in (float, int) and math.isfinite(x) and x > 0


def walker(r, scale):
    return (
        r.get("kind") == "position"
        and r.get("mode") == "foot"
        and all(r.get(k) is False for k in ("afk", "combat", "dead"))
        and r.get("map") in scale
        and all(positive(r.get(k)) and r[k] < 1 for k in ("x", "y"))
        and positive(r.get("speed"))
        and r["speed"] <= 10
    )


def contiguous(a, b, scale):
    dt = b["at"] - a["at"]
    if a["map"] != b["map"] or not 0.35 <= dt <= 1.8:
        return False
    w, h = scale[a["map"]]
    d = 100 * math.hypot(w * (b["x"] - a["x"]), h * (b["y"] - a["y"]))
    if a.get("instance") != b.get("instance"):
        return False
    if a.get("wz") is not None and b.get("wz") is not None:
        d = math.hypot(d, a["wz"] - b["wz"])
    # Reject jumps, portals and likely loading stalls. A long gap is not a road.
    return 0.25 * dt <= d <= max(a["speed"], b["speed"]) * dt * 1.25 + 1


def tracks(rows, scale):
    segment = []
    for r in [*rows, None]:
        if r and r["kind"] == "progress":
            continue
        valid = r and walker(r, scale)
        if segment and (
            not valid or not contiguous(segment[-1], r, scale) or r["at"] - segment[0]["at"] > 30
        ):
            if len(segment) >= 5 and segment[-1]["at"] - segment[0]["at"] >= 4:
                yield segment
            segment = [segment[-1]] if valid and contiguous(segment[-1], r, scale) else []
        if valid:
            segment.append(r)


@lru_cache(maxsize=4)
def pins(nav):
    cells = defaultdict(list)
    for pin, access in zip(nav.points, nav.access):
        if access:
            m, x, y = pin
            w, h = nav.scale[m]
            cells[m, int(w * x / 8), int(h * y / 8)].append(pin)
    return cells


def matched_walk(nav, points, segment, excluded, review, number):
    """Compare the longest contained directed interval with both ends near known pins."""
    m = points[0][0]
    w, h = nav.scale[m]
    grid = pins(nav)
    matches = []
    for i, (_, x, y) in enumerate(points):
        a, b = int(w * x / 8), int(h * y / 8)
        nearby = (
            (math.hypot((x - p[1]) * w, (y - p[2]) * h), p)
            for u in range(a - 1, a + 2)
            for v in range(b - 1, b + 2)
            for p in grid.get((m, u, v), ())
        )
        distance, pin = min(nearby, default=(math.inf, None))
        if distance <= 8:
            if not matches or matches[-1][2] != pin:
                matches.append((i, distance, pin))
            elif distance < matches[-1][1]:
                matches[-1] = (i, distance, pin)
    if len(matches) < 2:
        excluded["walkNoMatchedPins"] += 1
        return
    i, d0, a = matches[0]
    j, d1, b = matches[-1]
    elapsed = segment[j]["at"] - segment[i]["at"]
    if elapsed < 4 or nav.straight(a, b) < max(21, 4 * (d0 + d1)):
        excluded["walkLowResolution"] += 1
        return
    try:
        edges = nav.describe(a, b)
    except ValueError:
        review.append(
            {"corridor": number, "origin": a, "destination": b, "reason": "No walk predicted"}
        )
        excluded["walkUnreachable"] += 1
        return
    if not edges or any(e["mode"] != "walk" for e in edges):
        excluded["walkModeMismatch"] += 1
        return
    predicted = sum(e["seconds"] + e["wait"] for e in edges)
    if predicted > 1.5 * elapsed and predicted - elapsed >= 8:
        review.append(
            {
                "corridor": number,
                "origin": a,
                "destination": b,
                "reason": "Observed shorter passage",
                "predicted": predicted,
                "observed": elapsed,
            }
        )
    return {
        "mode": "walk",
        "source": "local",
        "map": m,
        "origin": a,
        "destination": b,
        "snapYards": [d0, d1],
        "observed": elapsed,
        "predicted": predicted,
    }


def ability_ids(row):
    values = row.get("abilities")
    if isinstance(values, dict):
        values = list(values.values())
    if not isinstance(values, list) or not all(type(i) is int and i > 0 for i in values):
        return None
    return frozenset(values)


def combat_prediction(w, r):
    """Use the production model at the measured level, weapon and spell availability."""
    mob, weapon, level, ml = (
        r.get("mob"),
        r.get("weapon"),
        r.get("level"),
        r.get("mobLevel"),
    )
    if (
        r.get("class") != w.c["class"]
        or weapon not in w.weapons
        or mob not in w.mobs
        or type(ml) is not int
        or type(level) is not int
        or not 1 <= level < w.target
        or ml < 1
        or r.get("map") not in w.travel.scale
        or r.get("durability") == 0
    ):
        return None
    sim = copy(w)
    sim.mobs = w.mobs | {mob: w.mobs[mob] | {"level": ml}}
    sim.camp_sink = None
    s = sim.start(report=True)
    s.level, s.weapon, s.xp = level, weapon, w.thresholds[level - 1]
    s.pos = (r["map"], *s.pos[1:])
    abilities = ability_ids(r)
    if abilities is not None:
        s.abilities = s.abilities | abilities
    sim.combat(s, mob, 1)
    return s.times["fighting"]


def baseline(w, mob):
    data = w.mobs[mob]
    level = data["level"]
    hp = data.get("hp") or data.get("health")
    factor = max(0.5, min(3, hp / (28 + 16 * level + 0.7 * level**2))) if hp else 1
    return w.c["killSeconds"].get(
        str(mob), (w.c["baseFight"] + level * w.c["fightPerLevel"]) * factor
    )


def pooled_combat(w, pairs):
    """Normalize kit and level first. Pool residuals within map, class and mob level band."""
    by_mob = defaultdict(list)
    peers = defaultdict(list)
    for r in pairs:
        if not r["fit"]:
            continue
        group = r["map"], r["class"], r["mobLevel"] // 5, r["competition"]
        ratio = r["observed"] / r["predicted"]
        peers[group].append((r["mob"], ratio))
        by_mob[r["mob"]].append((group, ratio))
    result = {}
    for mob, rows in by_mob.items():
        n = len(rows)
        donors = [
            v
            for g in sorted({g for g, _ in rows}, key=str)
            for other, v in peers[g]
            if other != mob
        ]
        # Eight equivalent observations. Retain model mean when peers are sparse.
        center = (sum(donors) + 8) / (len(donors) + 8)
        values = [v for _, v in rows]
        ratio = (sum(values) + 8 * center) / (n + 8)
        scatter = max(0.25, st.stdev(values) if n > 1 else 0)
        spread = 1.645 * math.sqrt(
            scatter**2 / (n + 8) + (8 / (n + 8)) ** 2 * 0.25**2 / (len(donors) + 8)
        )
        ref = baseline(w, mob)
        result[str(mob)] = {
            "n": n,
            "peers": len(donors),
            "median": ratio * ref,
            "low": max(0.01, ratio - spread) * ref,
            "high": (ratio + spread) * ref,
        }
    return result


def speed_fit(values):
    if not values:
        return None
    # Block resampling over moving bouts, so a long run does not count as hundreds of players.
    rng = random.Random(2317)
    draws = [st.median(rng.choices(values, k=len(values))) for _ in range(512)]
    center = st.median(values)
    return {
        "n": len(values),
        "median": center,
        "low": min(center, quantile(draws, 0.05)),
        "high": max(center, quantile(draws, 0.95)),
    }


def beta_fit(hit, n):
    a, b = hit + 0.5, n - hit + 0.5
    rng = random.Random(913)
    draws = [rng.betavariate(a, b) for _ in range(4096)]
    return {
        "n": n,
        "successes": hit,
        "alpha": a,
        "beta": b,
        "mean": a / (a + b),
        "low": quantile(draws, 0.05),
        "high": quantile(draws, 0.95),
    }


def drop_key(w, key, item, mob):
    i, j = map(int, key.split("."))
    o = w.obj.get((i, j))
    if o and o["kind"] == "drop" and o["mob"] == mob and o.get("item") == item:
        return key


def aggregate_batches(files):
    """Validate Forever aggregate batches and reject duplicate provider/batch pairs."""
    seen = set()
    for path in files:
        data = read(path)
        key = (data.get("provider"), data.get("batch"))
        if not all(isinstance(k, str) and k for k in key) or key in seen:
            raise ValueError("Missing or repeated aggregate provider/batch")
        seen.add(key)
        if (
            data.get("version") != 1
            or data.get("product") != "wowf"
            or type(data.get("build")) is not int
            or data["build"] < 70790
        ):
            raise ValueError("Expected Forever release aggregate schema 1")
        yield data


def shared_pace(pairs):
    # Normal-normal pooling of robust log duration ratios. Use the pre-fit
    # conditional control (same weapon, level and prey), never the fitted replay.
    data = defaultdict(list)
    for p in pairs:
        if (
            p["metric"] == "conditionalFight"
            and p.get("mob")
            and p["observed"]
            and p["predicted"]
            and p["observed"] > 0
            and p["predicted"] > 0
        ):
            data[p["mob"]].append(math.log(p["observed"] / p["predicted"]))
    precision, score = 1 / 0.18**2, 0
    groups = {}
    for mob, sample in sorted(data.items()):
        logratio = st.median(sample)
        # Conservative effective sample cap for repeated kills in one camp.
        v = 0.18**2 + 0.42**2 / min(6, len(sample))
        precision += 1 / v
        score += logratio / v
        groups[mob] = dict(n=len(sample), ratio=math.exp(logratio), variance=v)
    return dict(
        ratio=math.exp(score / precision),
        logSD=precision**-0.5,
        groups=groups,
        n=sum(len(x) for x in data.values()),
    )
