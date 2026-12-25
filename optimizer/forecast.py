"""Prospective replay. Keep card-level draws, directed path evidence and conditioning explicit."""

from __future__ import annotations

import gzip
import json
import math
import statistics as st
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import pairwise

from .continuation import Continuation
from .replay import replay
from .robust import draw


def stats(values):
    x = sorted(values)
    if not x:
        return None
    n = len(x)
    mu = sum(x) / n

    def q(p):
        return round(x[math.ceil(n * p) - 1], 4)

    return dict(
        n=n,
        mean=round(mu, 4),
        median=round(st.median(x), 4),
        std=round(math.sqrt(sum((v - mu) ** 2 for v in x) / (n - 1)), 4) if n > 1 else None,
        p05=q(0.05),
        p90=q(0.9),
        p95=q(0.95),
    )


def service(w, s, policy, step):
    text = step["text"]
    a = policy[step["decision"] - 1]
    if text.startswith(("Equip ", "Buy ")):
        item = next(
            k
            for k, v in w.weapons.items()
            if text.startswith(("Equip " + v["name"] + " ", "Buy " + v["name"] + " "))
        )
        return dict(mode="equip" if text.startswith("Equip ") else "buy", item=item, quantity=1)
    if a.kind == "train":
        return dict(
            mode="train",
            spells=[
                t["id"]
                for t in w.skills
                if f"{t['name']} {t['rank']}." in text or f"{t['name']} {t['rank']}," in text
            ],
        )
    return dict(mode={"unlock": "flight"}.get(a.kind, a.kind))


def paths(w, s, steps):
    """Split at the exact geometry vertices used by Navigation.path, retaining edge IDs."""
    cursor = 0
    for trip in s.journeys:
        origin, dest = trip["origin"], trip["dest"]
        d = trip["decision"]
        while cursor < len(steps) and (
            steps[cursor]["decision"] < d
            or (
                steps[cursor]["decision"] == d
                and steps[cursor]["kind"] != "travel"
                and steps[cursor]["pos"] != dest
            )
        ):
            cursor += 1
        if trip["kind"] == "hearth":
            edges = [
                dict(
                    path=[origin, dest],
                    mode="hearth",
                    confidence="inferred",
                    seconds=w.c["hearthCast"],
                    source="Hearthstone",
                    yards=0,
                )
            ]
        else:
            edges = w.travel.describe(origin, dest, frozenset(trip["unlocked"]), trip["copper"])
        for edge in edges:
            vertices = edge["path"]
            lengths = [w.travel.straight(a, b) or 0 for a, b in pairwise(vertices)]
            total = sum(lengths)
            prev = 0
            for j, point in enumerate(vertices[1:], 1):
                if cursor >= len(steps) or steps[cursor]["decision"] != d:
                    raise ValueError(f"Journey {d} has no matching card")
                step = steps[cursor]
                final = j == len(vertices) - 1
                hit = step["pos"] == tuple(point)
                if not final and not hit:
                    continue
                frac = sum(lengths[prev:j]) / total if total else float(final)
                scale = (
                    w.c["travelScale"] * (1 + w.c["walkDelay"])
                    if edge["mode"] in ("walk", "mixed", "swim")
                    else 1
                )
                seconds = (edge["seconds"] * scale + edge.get("wait", 0)) * frac
                part = {k: edge[k] for k in ("a", "b", "source", "confidence", "mode") if k in edge}
                path = vertices[prev : j + 1]
                part.update(seconds=seconds, yards=(edge.get("yards") or 0) * frac, path=path)
                step["edges"].append(part)
                step["path"].extend(path[1:] if step["path"] else path)
                step["predictedDistance"] += part["yards"]
                step["predictedSeconds"] += seconds
                prev = j
                if hit and (not final or point == dest or step["kind"] == "travel"):
                    cursor += 1
    return steps


def expanded_cards(steps, catalog, target, maps):
    """One forecast card per visible counter at a joint stop."""
    route = []
    for n, step in enumerate(steps, 1):
        kind = step["kind"]
        zone, x, y = step["pos"]
        if str(zone) not in maps or not (0 <= x <= 100 and 0 <= y <= 100):
            raise ValueError(f"Invalid step {n} waypoint {step['pos']}")
        data = dict(
            decision=step["decision"],
            group=n,
            kind=kind,
            text=step["text"],
            gate=step["level"],
            area=maps[str(zone)],
            map=zone,
            unverified=True,
            x=round(x / 100, 7),
            y=round(y / 100, 7),
        )
        data.update(step.get("metadata", {}))
        if kind == "grind":
            route.append(
                dict(data, kind="level", level=step["until"], title=f"Reach level {step['until']}")
            )
        elif kind in ("travel", "service"):
            title = "Travel to " + data["area"] if kind == "travel" else "Planned stop"
            route.append(dict(data, title=title, radius=20))
        elif kind in ("accept", "turnin", "objective"):
            goals = step["goals"] if kind == "objective" else [(step["quest"], None, None)]
            if not goals:
                raise ValueError(f"Missing goals for step {n}")
            for qid, index, count in goals:
                q = catalog["quests"][str(qid)]
                row = dict(
                    data, quest=qid, requires=q["requires"], level=q["min"], title=q["title"]
                )
                if kind == "objective":
                    obj = next(o for o in q["objectives"] if o["index"] == index)
                    if obj.get("mob"):
                        row.update(mob=obj["mob"], item=obj.get("item"))
                    if not 0 < count <= obj["count"]:
                        raise ValueError(f"Invalid target {qid}.{index} = {count}")
                    spots = [
                        [round(a / 100, 7), round(b / 100, 7)]
                        for m, a, b in obj.get("spots", [])
                        if m == zone and 0 < a < 100 and 0 < b < 100
                    ]
                    row.update(
                        index=index,
                        mapLabel=obj.get("name") or q["title"],
                        partial=count if count < obj["count"] else None,
                        spots=spots or None,
                    )
                else:
                    npc = q["start" if kind == "accept" else "end"]
                    is_object = npc.get("kind") in ("object", "objects", "gameobject")
                    warnings = []
                    if q.get("timeLimit"):
                        warnings.append(f"Finish within {q['timeLimit']}s of pickup.")
                    if q.get("cost"):
                        warnings.append(f"Budget {q['cost']} copper.")
                    if kind == "accept" and q.get("check"):
                        warnings.append(q["check"])
                    row.update(
                        name=npc.get("name"),
                        object=is_object,
                        npc=None if is_object else npc.get("id"),
                        timeLimit=q.get("timeLimit"),
                        warning=" ".join(warnings) or None,
                        manual=bool(q.get("cost") or q.get("timeLimit")),
                    )
                route.append(row)
        else:
            raise ValueError(f"Unknown action at step {n}: {kind}")
    if not route or route[-1]["kind"] != "level" or route[-1]["level"] != target:
        raise ValueError("The final fallback must be a grind to the target level")
    for i, row in enumerate(route, 1):
        row["id"] = f"opt-{row['decision']}-{i}"

    return route


def program(policy, cfg, state=None):
    w = Continuation(cfg, state, True)
    s, trace, _ = replay(w, policy, guide=True, strict=True)
    for step in s.steps:
        if step["kind"] == "grind":
            step["metadata"] = dict(
                mob=next(
                    (
                        m
                        for m in w.grinds
                        if tuple(w.mobs[m]["pos"]) == tuple(step["pos"])
                        and w.mobs[m]["name"] in step["text"]
                    ),
                    None,
                )
            )
        if step["kind"] == "service":
            step["metadata"] = service(w, s, policy, step)
    if state and w.travel.origin_warning:
        first = next(
            (step for step in s.steps if not step["text"].startswith("If short")), s.steps[0]
        )
        if w.travel.origin_warning not in first["text"]:
            first["text"] = w.travel.origin_warning + " " + first["text"]
    if state and w.carried:
        for step in s.steps:
            if step["kind"] == "accept":
                for j, count in w.carried.items():
                    if j[0] == step["quest"]:
                        step["text"] += f" Check credit for {count} × {w.obj[j]['name']} in bags."
    steps = expanded_cards(
        s.steps, w.catalog, w.target, {str(k): v for k, v in w.travel.maps.items()}
    )
    for r in steps:
        raw = s.steps[r["group"] - 1]
        r.update(
            pos=tuple(raw["pos"]), path=[], edges=[], predictedSeconds=0.0, predictedDistance=0.0
        )
        if r["kind"] == "objective":
            o = w.obj[r["quest"], r["index"]]
            r.update(mob=o["mob"], need=r.get("partial") or o["count"], item=o["item"])
        if r["kind"] == "level":
            r["mob"] = next(
                (
                    m
                    for m in w.grinds
                    if tuple(w.mobs[m]["pos"]) == r["pos"] and w.mobs[m]["name"] in r["text"]
                ),
                None,
            )
        r["action"] = (
            list(policy[r["decision"] - 1])
            if r["decision"] <= len(policy)
            else ["gate", w.target, 0, 0, []]
        )
    paths(w, s, steps)
    return s.steps, steps, trace


@lru_cache(8192)
def _distance(nav, start, end, unlocked, money):
    return sum(e.get("yards") or 0 for e in nav.describe(start, end, unlocked, money))


class Observer:
    def __init__(self, w, steps):
        self.w = w
        w.observer = self
        w.camp_sink = self.camp
        self.by = defaultdict(list)
        for r in steps:
            self.by[r["decision"]].append(r)

    def reset(self):
        self.samples = {}
        self.species = defaultdict(Counter)
        self.totals = Counter(
            distance=0, attempts=0, grinding=0, grossCopper=0, unmatchedSeconds=0, failedSeconds=0
        )
        self.activities = Counter()
        self.attempts = Counter()

    def begin(self, s, a):
        self.a = a
        self.before = s.sec, s.xp, s.money, s.pos, s.weapon, s.unlocked
        self.times = s.times.copy()
        self.travel = self.equipping = 0.0
        self.work = Counter()
        self.stops = {}
        self.startrows = (
            [
                r
                for r in self.w.shared(
                    s, a.key if a.kind == "grind" else self.w.obj[a.key, a.index]["mob"]
                )
            ]
            if a.kind in ("grind", "work")
            else []
        )
        mob = (
            a.key
            if a.kind == "grind"
            else self.w.obj[a.key, a.index]["mob"]
            if a.kind == "work"
            else None
        )
        self.needed = {
            j: v
            for j, v in s.progress.items()
            if mob
            and self.w.obj[j]["kind"] == "drop"
            and v < self.w.obj[j]["count"]
            and (j in self.startrows or j in self.w.incidental.get(mob, {}))
        }

    def camp(self, s, mob, grind, data):
        self.work.update(data)
        self.species[str(mob)].update(data)
        if grind:
            self.totals["grinding"] += data["seconds"]
        for j in self.needed:
            if s.progress[j] >= self.w.obj[j]["count"]:
                continue
            o = self.w.obj[j]
            attempts = min(data["pulls"], self.stops.get(o["item"] or j, data["pulls"]))
            self.truncate(
                j, -max(0, attempts - int(s.level >= self.w.target and attempts == data["pulls"]))
            )

    def truncate(self, j, excess):
        self.attempts["%s.%s" % j] -= excess
        self.totals["attempts"] -= excess
        self.work["attempts"] -= excess

    def end(self, s, success):
        a = self.a
        start, xp, cash, pos, weapon, unlocked = self.before
        if start == s.sec and not self.work:
            return
        work = self.work
        self.totals["grossCopper"] += max(0, s.money - cash)
        path_distance = 0
        if pos != s.pos:
            hearth = s.ready > start and s.inn and s.ready - self.w.c["hearthCooldown"] > start
            point = self.w.travel.inns[s.inn] if hearth else pos
            path_distance = _distance(self.w.travel, point, s.pos, unlocked, cash)
        approach = work["movement"] * self.w.c["speed"]
        self.totals["distance"] += path_distance + approach
        rows = self.by[s.decision]
        targets = [
            r
            for r in rows
            if (
                a.kind == "grind"
                and r["kind"] == "level"
                and r["level"] == a.index
                or a.kind == "work"
                and r["kind"] == "objective"
                and (r["quest"], r["index"]) in [*self.startrows, (a.key, a.index)]
                or a.kind in ("accept", "turnin")
                and r["kind"] == a.kind
                and r["quest"] == a.key
                or a.kind not in ("grind", "work", "accept", "turnin")
                and r["kind"] == "service"
                and r.get("mode") != "equip"
            )
        ]
        if not targets and a.kind == "grind":
            targets = [r for r in rows if r["kind"] == "level"]
        target = targets[0] if targets else None
        travel = []
        if target:
            idx = rows.index(target)
            while idx > 0 and rows[idx - 1]["kind"] == "travel":
                idx -= 1
                travel.insert(0, rows[idx])
        weight = sum(r["predictedSeconds"] for r in travel + [target] if r)
        cursor = start
        moved = 0
        for r in travel:
            f = r["predictedSeconds"] / weight if weight else 0
            seconds = self.travel * f
            if seconds:
                self.add(
                    r,
                    cursor,
                    seconds,
                    xp,
                    cash,
                    weapon,
                    dict(navigation=seconds),
                    path_distance * f,
                )
            cursor += seconds
            moved += f
        dur = max(0, s.sec - cursor - self.equipping)
        t = s.times - self.times
        acts = Counter(
            navigation=max(0, self.travel * (1 - moved) + work["movement"]),
            acquisition=work["acquire"],
            combat=t["fighting"],
            loot=t["loot"],
            recovery=t["recovering"],
            corpse=t["corpse"],
            spawnWait=work["respawnWait"],
            object=t["gathering"],
        )
        extra = dur - sum(acts.values())
        if extra > 1e-6:
            activity = {
                "accept": "quest",
                "turnin": "quest",
                "train": "training",
                "shop": "shopping",
                "weapon": "shopping",
                "work": "spawnWait",
                "bind": "quest",
                "unlock": "quest",
            }.get(a.kind, "unknown")
            acts[activity] += extra
        if not success and dur > 0:
            self.totals["failedSeconds"] += dur
        self.add(
            target,
            cursor,
            dur,
            s.xp,
            s.money,
            weapon,
            dict(+acts),
            path_distance * (1 - moved) + approach,
            work["pulls"],
            work["attempts"],
            work["deaths"],
            success,
        )
        if self.equipping:
            equip = next((r for r in rows if r.get("mode") == "equip"), None)
            self.add(
                equip,
                s.sec - self.equipping,
                self.equipping,
                s.xp,
                s.money,
                s.weapon,
                dict(equipment=self.equipping),
                0,
            )

    def add(
        self,
        r,
        start,
        duration,
        xp,
        money,
        weapon,
        activities,
        distance,
        kills=0,
        attempts=0,
        deaths=0,
        success=True,
    ):
        self.activities.update(activities)
        if not r:
            self.totals["unmatchedSeconds"] += duration
            return
        key = r["id"]
        if key in self.samples:
            self.totals["unmatchedSeconds"] += duration
            return
        self.samples[key] = dict(
            arrival=start,
            duration=duration,
            xp=xp,
            money=money,
            weapon=weapon,
            distance=distance,
            kills=kills,
            attempts=attempts,
            deaths=deaths,
            success=int(success),
            **activities,
        )

    def run(self, policy, seed):
        self.reset()
        s, _, errors = replay(self.w, policy, seed)
        if any(v < 0 for v in self.attempts.values()) or any(
            row["attempts"] < 0 for row in self.samples.values()
        ):
            raise ValueError("Negative quest drop attempt count")
        if abs(sum(self.activities.values()) - s.sec) > 0.01:
            raise ValueError("Non-additive card clock")
        self.totals.update(
            seconds=s.sec,
            xp=s.xp,
            money=s.money,
            kills=s.pulls,
            deaths=s.deaths,
            quests=len(s.done) - len(self.w.checkpoint.done if self.w.checkpoint else ()),
            grindKills=s.filler,
            failed=int(bool(errors)),
            **s.times,
        )
        mobs = {
            k: dict(
                kpm=60 * v["pulls"] / v["seconds"],
                seconds=(v["fighting"] + v["extraAggro"]) / v["pulls"],
                kills=v["pulls"],
                xp=v["xp"],
                acquisition=v["acquire"] / v["pulls"],
                recovery=v["recovering"] / v["pulls"],
                movement=v["movement"] / v["pulls"],
            )
            for k, v in self.species.items()
            if v["pulls"]
        }
        return dict(
            totals=self.totals,
            levels=s.marks,
            activities=self.activities,
            attempts=self.attempts,
            mobs=mobs,
            instructions=self.samples,
            failures=errors,
        )


METRICS = "arrival duration xp money weapon distance kills attempts deaths success".split()
CATEGORIES = "navigation acquisition combat loot recovery corpse spawnWait object shopping quest training equipment unknown".split()


def summary(rows, n):
    series = defaultdict(list)
    for row in rows:
        for k, v in row.items():
            series[k].append(v)
    return {k: stats(x + [0] * (n - len(x))) for k, x in series.items()}


def simulate(folder, policy, steps, cfg, state, priors, n, uncertain, seed):
    name = "uncertain" if uncertain else "fixed"
    columns = METRICS + CATEGORIES
    cards = defaultdict(list)
    mobs = defaultdict(list)
    totals, levels, activities, attempts = [], [], [], []
    with gzip.GzipFile(
        filename=str(folder / f"{name}.jsonl.gz"), mode="wb", mtime=0, compresslevel=4
    ) as f:
        f.write((json.dumps(dict(columns=columns, ids=[r["id"] for r in steps])) + "\n").encode())
        for i in range(n):
            if uncertain or not i:
                c, factors = draw(cfg, seed + i, priors) if uncertain else (cfg, {})
                observer = Observer(Continuation(c, state), steps)
            row = observer.run(policy, seed * 10000 + i)
            totals.append(row["totals"])
            activities.append(row["activities"])
            levels.append(row["levels"])
            attempts.append(row["attempts"])
            for k, v in row["mobs"].items():
                mobs[k].append(v)
            sample = {}
            for k, v in row.pop("instructions").items():
                cards[k].append(v)
                xs = [round(v.get(c, 0), 4) for c in columns]
                while xs[-1] == 0:
                    xs.pop()
                sample[k] = xs
            row.update(
                seed=seed * 10000 + i,
                world=seed + i if uncertain else None,
                factors=factors,
                cards=sample,
            )
            f.write((json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode())
    result = dict(
        samples=n,
        seed=seed,
        totals=summary(totals, n),
        levels=summary(levels, n),
        activities=summary(activities, n),
        attempts=summary(attempts, n),
        mobs={k: summary(v, len(v)) for k, v in mobs.items()},
        instructions={},
    )
    for r in steps:
        values = cards[r["id"]]
        hist = Counter(str(x["weapon"]) for x in values)
        metrics = summary(values, len(values))
        metrics.pop("weapon", None)
        result["instructions"][r["id"]] = dict(
            probability=len(values) / n,
            weapons=dict(hist),
            activities={k: metrics.pop(k) for k in CATEGORIES if k in metrics},
            **{k: metrics.get(k) for k in METRICS if k != "weapon"},
        )
    return result


def predictions(folder, route, policy, cfg, state=None, priors=None, origin=0, n=1024, seed=801000):
    raw, steps, trace = program(policy, cfg, state)
    (folder / "steps.json").write_text(json.dumps({"steps": raw, "synthetic": cfg["synthetic"]}))
    report = dict(
        route=route,
        origin=origin,
        startXP=state["totalXP"] if state else 0,
        steps=steps,
        decisions=trace,
        policy=policy,
        profile=cfg,
    )
    for i, mode in enumerate(["fixed", "uncertain"]):
        report[mode] = simulate(
            folder, policy, steps, cfg, state, priors, n, bool(i), seed + 100000 * i
        )
    (folder / "predictions.json").write_text(
        json.dumps(report, separators=(",", ":"), allow_nan=False)
    )
    return report
