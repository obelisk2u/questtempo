"""Score frozen forecasts first. Refit once from the union of unique observations."""

from __future__ import annotations

import math
import random
import statistics as st
from collections import Counter, defaultdict

from . import calibrate
from .conditional import replay_observed
from .forecast import stats
from .inputs import world
from .robust import drop_table


def valid(v):
    return type(v) in (int, float) and math.isfinite(v)


def errors(rows):
    usable = [r for r in rows if valid(r.get("error"))]
    n = len(usable)
    result = dict(n=n, missing=len(rows) - n)
    if not n:
        return result
    diff = [r["error"] for r in usable]
    relative = [r["error"] / r["predicted"] for r in usable if r["predicted"]]
    coverage = [r["covered"] for r in usable if "covered" in r]
    # Adjacent pulls and timing errors are correlated. Resample entire
    # five-minute time blocks. Avoid spurious intervals on one or two bouts.
    blocks = defaultdict(list)
    for r in usable:
        blocks[int(r["t"] // 300)].append(r["error"])
    ci = None
    if len(blocks) >= 4:
        rng = random.Random(1579)
        units = [(sum(g), len(g)) for g in blocks.values()]
        samples = []
        for _ in range(400):
            total, k = map(sum, zip(*rng.choices(units, k=len(units)), strict=True))
            samples.append(total / k)
        samples.sort()
        ci = [samples[10], samples[389]]
    return result | dict(
        bias=st.mean(diff),
        median=st.median(diff),
        mae=st.mean(map(abs, diff)),
        rmse=math.sqrt(st.mean(x * x for x in diff)),
        relative=st.mean(relative) if relative else None,
        coverage=st.mean(coverage) if coverage else None,
        coverageN=len(coverage),
        blocks=len(blocks),
        bias95=ci,
    )


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["metric"]].append(r)
    return {k: errors(v) for k, v in groups.items()}


def crossing_event(analysis, level):
    # The level announcement can arrive before updated XP, even in a
    # different session. Use that first event's sequence and route.
    return analysis.get("levelEvents", {}).get(str(level)) or next(
        (e for e in analysis["xp"] if e["level"] == int(level)), None
    )


def compare(analysis, forecasts):
    """Predictions keyed by release. Unknown actions never acquire a fabricated duration."""
    rows = []
    cards = {(route, s["id"]): s for route, p in forecasts.items() for s in p["steps"]}

    def add(metric, t, measured, predicted, **tags):
        mid = predicted.get("mean") if isinstance(predicted, dict) else predicted
        r = dict(metric=metric, t=t, observed=measured, predicted=mid, **tags)
        if valid(measured) and valid(mid):
            r["error"] = measured - mid
            if isinstance(predicted, dict) and "p05" in predicted:
                r["covered"] = int(predicted["p05"] <= measured <= predicted["p95"])
        rows.append(r)
        return r

    ranked = []
    progress = []
    for visit in analysis["instructions"]:
        route, key = visit["route"], visit["step"]
        pred = forecasts.get(route)
        step = cards.get((route, key), {})
        state = visit.get("state") or {}
        pos = state.get("pos") or step.get("pos")
        tags = dict(
            route=route,
            step=key,
            zone=pos[0] if pos else None,
            level=state.get("level"),
            weapon=state.get("weapon"),
            quest=step.get("quest"),
            mob=step.get("mob"),
            activity=visit.get("kind"),
        )
        t = visit["start"]
        live = visit["status"] == "completed" and not visit.get("partial")
        if not pred:
            continue
        known = pred["fixed"]["instructions"].get(key, {})
        measured = visit["seconds"] if live else None
        r = add("duration", t, measured, known.get("duration"), **tags)
        add(
            "uncertainDuration",
            t,
            measured,
            pred["uncertain"]["instructions"].get(key, {}).get("duration"),
            **tags,
        )
        add("arrival", t, t - pred["origin"], known.get("arrival"), **tags)
        if "error" not in r:
            continue
        observed = visit.get("activities", {})
        costs = known.get("activities", {})
        by = {}
        for activity in set(observed) | set(costs):
            # Intervals with complete additive accounting have zero time in
            # absent primary labels. Unknown API fields remain unavailable.
            if not observed:
                continue
            field = add(
                "activitySeconds",
                t,
                observed.get(activity, 0),
                costs.get(activity, 0),
                **(tags | dict(activity=activity)),
            )
            if "error" in field:
                by[activity] = field["error"]
        reason = max(by, key=lambda k: abs(by[k])) if by else "duration"
        ranked.append(r | dict(reason=reason, components=by))
        # Re-evaluate the observed work quantity in its actual state. Avoid
        # equating the original target count with remaining work after deviations.
        if state and step.get("quest") and step.get("index") and "progress" in state:
            progress.append(
                dict(
                    route=route,
                    step=key,
                    t=t,
                    quest=step["quest"],
                    remaining=max(
                        0,
                        step["need"]
                        - (state.get("progress") or {}).get(f"{step['quest']}.{step['index']}", 0),
                    ),
                )
            )
    levels = []
    if not forecasts:
        raise ValueError("Provide at least one issued forecast")
    initial_key = min(forecasts, key=lambda k: forecasts[k]["origin"])
    initial = forecasts[initial_key]
    for level, t in analysis["levels"].items():
        if not valid(t) or int(level) <= 1:
            continue
        # A continuation may be packaged but installed later or never. Attribute
        # the level to the release in use when it was first observed.
        crossing = crossing_event(analysis, level)
        active = forecasts.get(crossing["route"]) if crossing else None
        active = active if active and active["origin"] < t else None
        for name, p in (("original", initial), ("prospective", active)):
            if not p:
                continue
            for mode in ("fixed", "uncertain"):
                info = p[mode]["levels"].get(str(level))
                if info:
                    shifted = {
                        k: v + p["origin"] if k in ("mean", "p05", "p95") else v
                        for k, v in info.items()
                    }
                    levels.append(
                        add(
                            name + "Level." + mode,
                            t,
                            t,
                            shifted,
                            route=p["route"],
                            level=int(level),
                        )
                    )
        # Compare the same future interval on both schedules without
        # confusing accumulated past error with the new model's performance.
        prior = [
            (int(k), v)
            for k, v in analysis["levels"].items()
            if v is not None and v < t and int(k) < int(level)
        ]
        if prior:
            l, at = max(prior)
            for name, p in (("original", initial), ("prospective", active)):
                if not p:
                    continue
                f = p["fixed"]["levels"]
                if str(l) in f and str(level) in f and at >= p["origin"]:
                    add(
                        name + "LevelInterval",
                        t,
                        t - at,
                        f[str(level)]["mean"] - f[str(l)]["mean"],
                        route=p["route"],
                        level=int(level),
                    )
    travel = []
    for leg in analysis["travel"]:
        pred = forecasts.get(leg["route"], initial)
        sp = pred["profile"]["speed"]
        t = leg["start"]
        common = dict(step=leg["step"], route=leg["route"], zone=leg.get("map"), segment=leg["id"])
        add("journey", t, leg.get("seconds"), leg.get("predictedSeconds"), **common)
        add(
            "yards",
            t,
            leg.get("distance") if leg.get("complete") else None,
            leg.get("predictedDistance"),
            **common,
        )
        d, l, speed = leg.get("distance"), leg.get("predictedDistance"), leg.get("speed")
        detail = common | {
            k: leg.get(k)
            for k in ("stationary", "combat", "crossTrack", "correctionSeconds", "complete")
        }
        if (
            leg.get("complete")
            and speed
            and d
            and l
            and leg.get("mode") in ("walk", "foot", "run", "moving")
        ):
            detail.update(
                speedSeconds=d * (1 / speed - 1 / sp),
                extraPathSeconds=(d - l) / sp,
                conditionalMoving=l / speed,
                connectivity="review" if d > 1.5 * l and d - l > 40 else "unknown",
            )
            add("conditionalMoving", t, leg["moving"], l / speed, **common)
        travel.append(detail)
    sims = {k: world(p["profile"]) for k, p in forecasts.items()}
    for c in analysis["combat"]:
        route = c.get("route") or initial_key
        if route not in forecasts:
            continue
        pos = c.get("pos")
        mob = c.get("mob")
        tags = dict(
            route=route,
            level=c.get("level"),
            mob=mob,
            weapon=c.get("weapon"),
            zone=pos[0] if pos else c.get("map"),
            step=c.get("step"),
        )
        duration = c.get("seconds") if c.get("solo") and c.get("kill") else None
        info = forecasts.get(route, initial)["fixed"]["mobs"].get(str(mob), {})
        add(
            "fight",
            c.get("start") or c.get("t") or 0,
            duration,
            info.get("seconds", {}).get("mean"),
            **tags,
        )
        condition = {**c, "class": "WARRIOR", "map": tags["zone"]}
        predicted = calibrate.combat_prediction(sims[route], condition)
        add("conditionalFight", c.get("start") or c.get("t") or 0, duration, predicted, **tags)
    for camp in analysis.get("camps", []):
        route = camp.get("route") or initial_key
        if route not in forecasts:
            continue
        mob = camp.get("mob")
        f = forecasts.get(route, initial)["fixed"]["mobs"].get(str(mob), {})
        add(
            "killsPerMinute",
            camp.get("start") or 0,
            camp.get("kpm"),
            f.get("kpm"),
            mob=mob,
            step=camp.get("step"),
            route=route,
        )
    conditional = replay_observed(analysis, forecasts)
    for r in conditional:
        add(
            "conditionalDuration",
            r["t"],
            r["observed"],
            r["conditional"].get("seconds"),
            route=r["route"],
            step=r["step"],
        )
    by = {}
    for name in ("route", "level", "mob", "weapon", "quest", "zone", "step", "activity", "segment"):
        sets = defaultdict(list)
        for r in rows:
            if r.get(name) is not None:
                key = (r["route"] + "/" if name == "step" else "") + str(r[name])
                sets[key].append(r)
        by[name] = {k: summarize(v) for k, v in sets.items()}
    ranked.sort(key=lambda r: -abs(r["error"]))
    causes = Counter()
    for r in ranked:
        for k, v in r["components"].items():
            causes[k] += abs(v)
    return dict(
        pairs=rows,
        conditional=conditional,
        residuals=summarize(rows),
        groups=by,
        ranked=ranked,
        priorities=causes.most_common(),
        prospective=levels,
        navigation=travel,
        remainingObjectives=progress,
    )


def shrink(values, prior, weight=12):
    """Robust center shrunk toward the profile with a nonzero uncertainty floor."""
    center = st.median(values)
    n = len(values)
    mu = (weight * prior + n * center) / (weight + n)
    scatter = max(0.08 * prior, 1.4826 * st.median(abs(x - center) for x in values))
    half = 1.645 * scatter / math.sqrt(n)
    return dict(
        n=n, center=center, prior=prior, median=mu, low=max(0.01, mu - half), high=mu + half
    )


def fit(analysis, cfg=None):
    w = world(cfg)
    rates = drop_table(w.c.get("catalogFile"))
    params = {}
    priors = {}
    observations = defaultdict(list)
    proposals = {}
    # One speed estimate per clean walking bout, never four trials per second.
    for leg in analysis["travel"]:
        if (
            leg.get("mode") in ("foot", "walk", "run", "moving")
            and leg.get("complete")
            and leg.get("combat") == 0
            and (leg.get("moving") or 0) >= 4
            and 3 < (leg.get("speed") or 0) < 10
            and not leg.get("missingLinks")
        ):
            observations["speed"].append(leg["speed"])
    for r in analysis["instructions"]:
        if r.get("status") != "completed" or r.get("partial"):
            continue
        activities = r.get("activities", {})
        if r.get("kind") in ("accept", "turnin") and 0 < activities.get("quest", 0) < 60:
            observations["acceptSeconds" if r["kind"] == "accept" else "turnSeconds"].append(
                activities["quest"]
            )
    # Per-bout medians keep a very large camp from dominating personal pace.
    for camp in analysis["camps"]:
        gaps = [g for g in camp["gaps"] if g.get("seconds")]
        if len(gaps) < 4:
            continue
        # Loot and pull preparation windows must have distinct, observed
        # endpoints. Searching and recovery do not become reaction time.
        t0, t1 = camp["start"], camp["end"]
        if t0 is None or t1 is None:
            continue
        for label, key in (("loot", "lootSeconds"), ("acquisition", "acquireSeconds")):
            windows = [
                r["seconds"]
                for r in analysis["intervals"]
                if r["primary"] == label
                and r["step"] == camp["step"]
                and t0 <= r["start"] < t1
                and 0.05 < r["seconds"] < 8
            ]
            if len(windows) >= 3:
                observations[key].append(st.median(windows))
    for key, values in observations.items():
        if not values:
            continue
        est = shrink(values, w.c[key])
        if key == "speed":
            b = calibrate.speed_fit(values)
            est.update(low=min(b["low"], est["low"]), high=max(b["high"], est["high"]))
        proposals[key] = est
        if len(values) >= 5:
            params[key] = est["median"]
            priors[key] = est
    combat = []
    for c in analysis["combat"]:
        if (
            c.get("multi")
            or not c.get("solo")
            or not c.get("kill")
            or not c.get("pos")
            or not c.get("seconds")
        ):
            continue
        r = c | {"map": c["pos"][0], "class": "WARRIOR", "competition": "unknown"}
        v = calibrate.combat_prediction(w, r)
        if not v:
            continue
        combat.append(
            r
            | dict(
                observed=c["seconds"],
                predicted=v,
                fit=c.get("abilities") is not None
                and c.get("durability") is not None
                and 0.25 < c["seconds"] / v < 4,
            )
        )
    estimates = calibrate.pooled_combat(w, combat)
    proposals["killSeconds"] = estimates
    for key, p in estimates.items():
        if p["n"] >= 5:
            params.setdefault("killSeconds", {})[key] = p["median"]
            priors.setdefault("killSeconds", {})[key] = p
    seen = set()
    counts = defaultdict(Counter)
    for d in analysis["drops"]:
        key = d.get("key")
        if not d.get("primary") or not key or key not in rates or (d["id"], key) in seen:
            continue
        if not calibrate.drop_key(w, key, d.get("item"), d.get("mob")):
            continue
        seen.add((d["id"], key))
        counts[key][d.get("outcome", "ambiguous")] += 1
    proposals["dropRates"] = {}
    for key, c in counts.items():
        p, strength, source = rates[key]
        n = c["hit"] + c["miss"]
        if p == 1:
            p = 0.95
        a = p * strength + c["hit"]
        b = (1 - p) * strength + c["miss"]
        rng = random.Random(887)
        post = stats([rng.betavariate(a, b) for _ in range(4096)])
        est = dict(
            n=n,
            source=source,
            counts=dict(c),
            alpha=a,
            beta=b,
            mean=a / (a + b),
            low=post["p05"],
            high=post["p95"],
        )
        proposals["dropRates"][key] = est
        if n and not c["unobserved"] and not c["ambiguous"]:
            params.setdefault("dropRates", {})[key] = est["mean"]
            priors.setdefault("dropRates", {})[key] = est
    return dict(
        patch=params,
        priors=priors,
        proposals=proposals,
        observations=dict(observations),
        independentUnits="One run. Bout summaries and model priors limit precision.",
        held=[
            "nearbySpawns",
            "density",
            "competition",
            "respawn",
            "deathChance",
            "weaponExponent",
            "killXpScale",
        ],
    )


def validation(analysis, logs):
    """Compare newly observed level crossings with both forecasts made at the same cut.

    Avoid attributing a change in route or new starting position to calibration.
    Route versions never installed stay explicitly off policy and are not scored.
    """
    result = []
    for row in logs:
        issued = row["route"]
        prior = row.get("beforeFit", {})
        trained = row.get("afterFit", {})
        for l, t in analysis["levels"].items():
            if t <= row["origin"] or int(l) <= row["level"] or l not in trained:
                continue
            crossing = crossing_event(analysis, l)
            if not crossing or crossing["seq"] <= row["through"] or crossing["route"] != issued:
                continue
            measured = t - row["origin"]
            post = trained[l]
            out = dict(
                route=issued,
                level=int(l),
                observed=measured,
                fitted=post,
                error=measured - post["mean"],
                covered=post["p05"] <= measured <= post["p95"],
            )
            if l in prior:
                err = measured - prior[l]["mean"]
                out.update(
                    original=prior[l],
                    originalError=err,
                    absoluteErrorReduction=abs(err) - abs(out["error"]),
                )
            result.append(out)
    return result
