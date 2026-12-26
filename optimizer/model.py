"""Feasible actions and elapsed-time transitions shared by planning and replay."""

from __future__ import annotations

import bisect
import json
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from itertools import accumulate
from pathlib import Path
from typing import NamedTuple

from . import drops


def read(path):
    return json.loads(Path(path).read_bytes())


def forever_reward(base, gap=0):
    """Convert unrounded DB2 XP to an unbuffed Forever hand-in.

    The level adjustment comes before client award rounding. Keep tenths
    as integers so boundary cases do not depend on floating point ties.
    """
    tenths = base * min(10, max(5, 20 - 2 * gap))
    unit = 5 if tenths <= 1000 else 10 if tenths <= 5000 else 25 if tenths <= 10000 else 50
    return ((tenths // 10 + unit // 2) // unit) * unit


class Action(NamedTuple):
    kind: str
    key: int | str
    index: int = 0
    # Absolute target for a partial objective. Zero means finish the camp.
    amount: int = 0
    spot: tuple = ()

    @classmethod
    def from_json(cls, row):
        return cls(*row[:4], tuple(row[4]))


def quest_floor(quest: dict, max_delta: int = 2) -> int:
    """A solo route waits until the quest is at most two levels above the player."""
    if type(max_delta) is not int or max_delta < 0:
        raise ValueError("maxQuestDelta must be a nonnegative integer")
    return max(1, quest["min"], quest.get("level", 0) - min(2, max_delta))


class Infeasible(ValueError):
    pass


@dataclass(slots=True)
class State:
    pos: tuple
    weapon: int
    money: int
    abilities: frozenset
    food: int
    bandages: int
    inn: str | None
    xp: int = 0
    level: int = 1
    sec: float = 0
    done: frozenset = frozenset()
    active: frozenset = frozenset()
    progress: dict = field(default_factory=dict)
    deadlines: dict = field(default_factory=dict)
    population: dict = field(default_factory=dict)
    journeys: list | None = None
    wear: int = 0
    unlocked: frozenset = frozenset()
    ready: float = 0
    pulls: int = 0
    filler: int = 0
    deaths: float = 0
    # Only replay needs accounting and instruction generation.
    times: Counter | None = None
    marks: dict | None = None
    steps: list | None = None
    decision: int = 0
    rng: random.Random | None = None
    rush_ready: float = 0
    rush_expires: float = 0
    weapon_skills: tuple = ()

    def fork(self):
        """Search only. Immutable sets are shared, mutable counters are isolated."""
        assert self.rng is self.times is self.steps is None
        return replace(
            self,
            progress=self.progress.copy(),
            deadlines=self.deadlines.copy(),
            population=self.population.copy(),
        )

    def label(self):
        if self.population:
            from .population import label
        label_key = (
            self.pos,
            self.xp,
            self.done,
            self.active,
            tuple(sorted(self.progress.items())),
            self.weapon,
            self.money,
            self.abilities,
            self.wear,
            self.food,
            self.bandages,
            self.inn,
            max(0, self.ready - self.sec),
            self.unlocked,
            tuple(sorted((q, t - self.sec) for q, t in self.deadlines.items())),
            label(self) if self.population else (),
        )
        if self.weapon_skills:
            label_key += (self.weapon_skills,)
        if self.rush_ready > self.sec or self.rush_expires > self.sec:
            return label_key + (
                max(0, self.rush_ready - self.sec),
                max(0, self.rush_expires - self.sec),
            )
        return label_key

    def spend(self, category, seconds):
        self.sec += seconds
        if self.times is not None:
            self.times[category] += seconds

    def step(self, kind, text, **fields):
        if self.steps is not None:
            self.steps.append(
                dict(
                    kind=kind,
                    pos=self.pos,
                    text=text,
                    level=self.level,
                    decision=self.decision,
                    **fields,
                )
            )


class World:
    def __init__(self, catalog, config, travel):
        self.c = c = config
        self.travel = travel
        self.target = c["target"]
        self.character = w = read(c["character"])
        if any(
            c[k] != catalog.get("profile", c)[k] for k in ("race", "class", "faction", "raceMask")
        ):
            raise ValueError("Rebuild the catalog with the selected profile")
        if not 0 <= c["competition"] <= 1 or any(
            c[k] <= 0
            for k in (
                "density",
                "nearbySpawns",
                "durabilityPulls",
                "combatScale",
                "speed",
                "killXpScale",
            )
        ):
            raise ValueError("Invalid probability, speed, XP or throughput")
        if not 0 <= c["respawnJitter"] < 1:
            raise ValueError("Invalid relative respawn variation")
        if w["class"] != c["class"] or w["race"] != c["race"]:
            raise ValueError(
                "Provide matching character data and rebuild eligibility for the profile"
            )
        self.thresholds = list(accumulate(w["xp"][: self.target]))
        if not 2 <= self.target <= len(self.thresholds):
            raise ValueError("Missing XP thresholds")
        self.limit = self.thresholds[-1]
        self.xp_table = read(c["killXpTable"])["rows"] if c.get("killXpTable") else {}
        self.loot = read(c["dropTable"])["items"] if c.get("dropTable") else {}
        self.incidental = defaultdict(dict)
        self.weapons = {
            v["id"]: v
            for v in w["weapons"]
            if v["verified"] and v["type"] in w["creation"]["expectedSkills"]
        }
        self.skills = [
            t for t in w["training"] if t["priority"] == "core" and t["cost"] is not None
        ]
        self.progression = w.get("leveling")
        if self.progression:
            self.rank_weights = {int(i): x for i, x in self.progression["rankWeights"].items()}
            self.skill_index = {kind: i for i, kind in enumerate(w["creation"]["expectedSkills"])}
            self.talent_ranks = [{}]
            for level in range(1, self.target + 1):
                talents = self.talent_ranks[-1].copy()
                for row in w["talents"]:
                    if row["level"] == level:
                        talents[row["entryID"]] = row["rank"]
                self.talent_ranks.append(talents)
        self.rewards = defaultdict(list)
        for k, weapon in self.weapons.items():
            if weapon.get("questID"):
                self.rewards[weapon["questID"]].append(k)
        self.mobs = {int(k): v | c["mobOverrides"].get(k, {}) for k, v in catalog["mobs"].items()}
        # Named encounters can remain dangerous even when their level turns yellow.
        # Keep the catalog intact so a held, ready quest can still be handed in.
        solo = not c["synthetic"] and c["race"] == "Dwarf" and c["class"] == "WARRIOR"
        self.avoid_mobs = {1117} if solo else set()  # Rockjaw Bonesnapper
        self.avoid_quests = {433} if solo else set()  # The Public Servant
        self.grinds = tuple(
            m for m, row in self.mobs.items() if row["grind"] and m not in self.avoid_mobs
        )
        # Use the highest known spawn level for safety while leaving expected
        # XP and combat time based on the modeled representative creature.
        delta = c["maxMobDelta"]
        if type(delta) is not int or delta < 0:
            raise ValueError("maxMobDelta must be a nonnegative integer")
        self.mob_floors = {
            m: max(1, max([row["level"], *(row.get("levels") or [])]) - min(delta, 2))
            for m, row in self.mobs.items()
        }
        self.quest_levels = {}
        self.q, self.obj, self.rows, self.points = {}, {}, {}, {}
        for key, q in catalog["quests"].items():
            if not q["eligible"]:
                continue
            i = int(key)
            self.q[i] = q | {"xp": c["questXp"].get(key, q["xp"])}
            self.quest_levels[i] = quest_floor(q, c["maxQuestDelta"])
            if any(o.get("mob") in self.avoid_mobs for o in q["objectives"]):
                self.avoid_quests.add(i)
            self.rows[i] = tuple((i, o["index"]) for o in q["objectives"])
            for j, o in zip(self.rows[i], q["objectives"]):
                p = c["dropRates"].get(f"{i}.{j[1]}", o.get("p"))
                if o["kind"] == "drop" and not (p and 0 < p <= 1):
                    raise ValueError(f"Bad drop probability for {j}")
                self.obj[j] = o | {"p": p}
                if o["kind"] == "drop" and o["name"] == self.mobs[o["mob"]]["name"]:
                    self.obj[j]["name"] = c["itemLabels"].get(str(o["item"]), o["name"])
                if o["kind"] == "drop":
                    for alt, (_, pct, _) in (
                        self.loot.get(str(o["item"]), {}).get("mobs", {}).items()
                    ):
                        if (
                            int(alt) != o["mob"]
                            and int(alt) in self.mobs
                            and pct
                            and 0 < pct <= 100
                        ):
                            self.incidental[int(alt)][j] = pct / 100
                self.points[j] = tuple(
                    dict.fromkeys(tuple(p) for p in [o["pos"], *o["spots"]] if p[0] == o["pos"][0])
                )
        self._grind_cache = {}

    def start(self, seed=None, report=False, guide=False):
        c = self.c
        s = State(
            tuple(c["start"]),
            self.character["creation"]["weapon"],
            c["startCopper"],
            frozenset(c["initialAbilities"]),
            c["startFood"],
            c["startBandages"],
            c["startInn"],
            rng=random.Random(seed) if seed is not None else None,
            marks={1: 0} if report else None,
            times=Counter() if report else None,
            steps=[] if guide else None,
            journeys=[] if guide and c.get("recordJourneys") else None,
        )
        self.resume_weapon_skills(s, None)
        s.spend("creation", c["creationSeconds"])
        return s

    def resume_weapon_skills(self, s, skills):
        if not self.progression:
            return
        values = []
        for key in self.character["creation"]["skillIDs"]:
            row = skills.get(str(key)) if isinstance(skills, dict) else None
            rank = row.get("rank") if isinstance(row, dict) else None
            values.append(rank if type(rank) is int and rank > 0 else 1)
        s.weapon_skills = tuple(values)

    def practice(self, s, weapon, pulls):
        """Approximate skill buildup. No free proficiency with an untrained type."""
        slot = self.skill_index.get(weapon["type"])
        if slot is None:
            return
        ranks = s.weapon_skills
        cap = self.progression["skillCapPerLevel"] * s.level
        if ranks[slot] < cap:
            rank = min(cap, ranks[slot] + self.progression["skillPerPull"] * pulls)
            s.weapon_skills = ranks[:slot] + (rank,) + ranks[slot + 1 :]

    def gain(self, s, xp):
        s.xp += xp
        level = bisect.bisect_right(self.thresholds, s.xp)
        if s.marks is not None:
            for l in range(s.level + 1, level + 1):
                s.marks[l] = s.sec
        s.level = level

    def work_level(self, quest: int, index: int) -> int:
        """Gate the quest itself and the combat target independently."""
        floor = self.quest_levels[quest]
        mob = self.obj[quest, index].get("mob")
        if mob:
            floor = max(floor, self.mob_floors[mob])
        return floor

    def available(self, s, i):
        q = self.q[i]
        return (
            i not in s.active
            and i not in s.done
            and len(s.active) < self.c["logCapacity"]
            and s.done.isdisjoint(q.get("exclusive", ()))
            and s.active.isdisjoint(q.get("exclusive", ()))
            and s.done.isdisjoint(q.get("blockedBy", ()))
            and s.active.isdisjoint(q.get("blockedBy", ()))
            and not any(i in self.q[j].get("blockedBy", ()) for j in s.active)
            and i not in self.avoid_quests
            and self.quest_levels[i] <= s.level
            and s.done.issuperset(q["requires"])
        )

    def remaining(self, s, i):
        return [j for j in self.rows[i] if s.progress[j] < self.obj[j]["count"]]

    def kill_xp(self, player, mob):
        delta = mob - player
        raw = self.xp_table.get(f"{player}:{mob}")
        if delta < -max(4, player // 10 + 5):
            return 0
        if raw:
            xp = raw[0]
        else:
            xp = (45 + 5 * player) * (
                1 + 0.05 * min(4, delta) if delta >= 0 else max(0.0, 1 + delta / (5 + player // 7))
            )
        return round(xp * self.c["killXpScale"])

    def training_factor(self, abilities):
        """Utility unlocks, active moves and incremental ranks have different effects."""
        weight = len(abilities)
        if self.progression:
            weight = sum(self.rank_weights.get(i, 1) for i in abilities)
        return max(0.55, 1 - self.c["abilityBenefit"] * weight)

    def arms_factors(self, level, weapon, abilities):
        """Approximate effective damage and post-fight recovery on the suggested path."""
        if not self.progression:
            return 1, 1
        rank = self.talent_ranks[level].get
        p = self.progression
        # Tooltip bonuses are conditional. The shares and uptime are modeling priors.
        bonus = p["critRate"] * 0.20 * rank(130680, 0) * p["bleedShare"]
        bonus += p["critRate"] * 0.10 * rank(130677, 0) * p["abilityShare"]
        if 772 in abilities:
            bonus += p["rendShare"] * (0, 0.12, 0.23, 0.35)[rank(130686, 0)]
        if 7384 in abilities:
            bonus += p["overpowerShare"] * 0.25 * rank(130682, 0)
        if 100 in abilities:
            bonus += p["chargeRankBenefit"] * rank(130685, 0)
        if weapon["type"].startswith("2H "):
            bonus += 0.02 * rank(130678, 0)
        parry = 0.01 * rank(130687, 0) if 3127 in abilities else 0
        effort = self.c.get("armsAdherence", 1)
        return 1 / (1 + effort * bonus), 1 - effort * parry * p["parryShare"]

    def move(self, s, dest):
        dest = tuple(dest)
        if dest == s.pos:
            return

        def legs(p):
            try:
                return self.travel.path(p, dest, s.unlocked, s.money)
            except ValueError as error:
                raise Infeasible(str(error)) from error

        # A route may be impossible on foot but reachable after a hearth.
        try:
            path = legs(s.pos)
        except Infeasible:
            if not s.inn or s.ready > s.sec:
                raise
            path = None
        scale = self.c.get("travelScale", 1.0)
        delay = self.c.get("walkDelay")

        def adjusted(z):
            return z.seconds * (
                scale * (1 + (delay or 0)) if z.mode in ("walk", "swim", "mixed") else 1
            )

        def duration(route):
            return math.inf if route is None else sum(adjusted(z) + z.wait for z in route)

        def record(kind, start, end):
            if s.journeys is not None and start != end:
                s.journeys.append(
                    dict(
                        decision=s.decision,
                        kind=kind,
                        origin=start,
                        dest=end,
                        copper=s.money,
                        unlocked=sorted(s.unlocked),
                        at=s.sec,
                        inn=s.inn,
                    )
                )

        if s.inn and s.ready <= s.sec:
            point = self.travel.inns[s.inn]
            try:
                alt = legs(point)
            except Infeasible:
                alt = None
            if alt is not None and self.c["hearthCast"] + duration(alt) < duration(path):
                record("hearth", s.pos, point)
                s.spend("interaction", self.c["hearthCast"])
                s.pos = point
                s.step(
                    "travel", f"Use your Hearthstone to {s.inn} if ready. Otherwise travel there."
                )
                s.ready = s.sec + self.c["hearthCooldown"]
                path = alt
        if path is None:
            raise Infeasible(f"No route to {dest}")
        record("path", s.pos, dest)
        for j, leg in enumerate(path):
            if leg.cost > s.money:
                raise Infeasible("Missing fare")
            s.money -= leg.cost
            if delay is None:
                seconds = adjusted(leg) * (s.rng.uniform(0.88, 1.12) if s.rng else 1)
            elif s.rng and leg.mode in ("walk", "swim", "mixed"):
                seconds = scale * leg.seconds * (1 + s.rng.uniform(0, 2 * delay))
            else:
                seconds = adjusted(leg)
            s.spend("travel", seconds)
            s.spend("waiting", leg.wait * (s.rng.uniform(0, 2) if s.rng else 1))
            origin, s.pos = s.pos, tuple(leg.pos)
            if leg.mode != "walk" or origin[0] != s.pos[0] or (j + 1 < len(path) and leg.hint):
                fallback = {
                    "mixed": "Follow the route across the water and continue on foot.",
                    "swim": "Swim to the marked point.",
                }.get(leg.mode, f"Continue via {leg.mode}.")
                s.step("travel", leg.hint or fallback)
        if s.pos != dest:
            raise Infeasible(f"Incomplete path from {s.pos} to {dest}")

    def combat(self, s, mob, n, risk=0, grind=False):
        """Batch up to each XP, supply and wear boundary. Stop on the winning kill."""
        if self.c.get("populationModel"):
            from .population import combat

            return combat(self, s, mob, n, risk, grind)
        c, m, rng = self.c, self.mobs[mob], s.rng
        weapon = self.weapons[s.weapon]
        delta_hp = m.get("hp") or m.get("health")
        density = m.get("density") or c["density"]
        respawn = m.get("respawn") or c["respawn"]
        spawn_count = max(1, round(c["nearbySpawns"] * density))
        initial_spawns = spawn_count
        while n > 0 and s.level < self.target:
            l = s.level
            xp = self.kill_xp(l, m["level"])
            k = min(n, math.ceil((self.thresholds[l] - s.xp) / xp)) if xp else n
            uses = s.bandages or s.food
            if uses:
                k = min(k, uses)
            if s.wear < c["durabilityPulls"]:
                k = min(k, c["durabilityPulls"] - s.wear)
            delta = max(-5, min(6, m["level"] - l))
            tempo = ((1.3 + 0.54 * l) / weapon["dps"]) ** c["weaponExponent"]
            tempo *= self.training_factor(s.abilities)
            arms, defense = self.arms_factors(l, weapon, s.abilities)
            tempo *= arms
            tempo *= max(0.55, 1 + 0.10 * delta + 0.05 * max(0, delta) ** 2)
            if s.wear >= c["durabilityPulls"]:
                tempo *= c["repairPenalty"]
            hp = 1
            if isinstance(delta_hp, (int, float)) and delta_hp:
                hp = max(0.5, min(3, delta_hp / (28 + 16 * m["level"] + 0.7 * m["level"] ** 2)))
            seconds = c["killSeconds"].get(str(mob), (c["baseFight"] + c["fightPerLevel"] * l) * hp)
            seconds *= tempo * c["combatScale"] * max(0.9, 1 - 0.035 * (weapon["speed"] - 2.5))
            exposure = (1 + 0.38 * risk**2) * max(0.4, 1 + 0.6 * delta) * min(3, tempo)
            if c["defensiveSpell"] in s.abilities:
                exposure *= 0.85
            death = min(0.8, c["deathChance"] * exposure)
            approach = c["pullYards"] / (c["speed"] * math.sqrt(density))
            if c["chargeSpell"] in s.abilities:
                approach *= 0.8
            recovery = (
                (c["recoveryBase"] + l * c["recoveryPerLevel"])
                * max(0.5, tempo)
                * (1 + 0.12 * risk)
                * defense
            )
            if s.bandages:
                s.bandages -= k
                recovery *= c["bandageRecovery"]
            elif s.food:
                s.food -= k
                recovery *= c["foodRecovery"]
            # Finite population throughput plus competition for the next spawn.
            cycle = seconds + approach + recovery + c["lootSeconds"]
            # Integrate the positive part of a uniform respawn interval.
            # Each consumed spawn in this visit gets counted only once.
            interval = respawn / spawn_count
            spread = interval * c["respawnJitter"]
            lo, hi = interval - spread, interval + spread
            limited = max(0, k - initial_spawns)
            initial_spawns = max(0, initial_spawns - k)
            if rng:
                fight = rng.gammavariate(k * 16, seconds / 16)
                deaths = sum(rng.random() < death for _ in range(k))
                missed = sum(rng.random() < c["competition"] for _ in range(k))
                waiting = limited * max(0, rng.uniform(lo, hi) - cycle) + missed * rng.uniform(
                    0, interval
                )
                approach *= rng.uniform(0.65, 1.35)
            else:
                fight, deaths = seconds * k, death * k
                excess = (
                    interval - cycle
                    if cycle <= lo
                    else 0
                    if cycle >= hi
                    else (hi - cycle) ** 2 / (4 * spread)
                )
                waiting = limited * excess + k * c["competition"] * interval / 2
            s.deaths += deaths
            s.spend("corpse", deaths * c["corpseSeconds"])
            s.spend("fighting", fight)
            s.spend("travel", k * approach)
            s.spend("waiting", waiting)
            # The last kill awards XP before looting or sitting to recover.
            post = k - int(s.xp + k * xp >= self.limit)
            s.spend("recovering", post * recovery)
            s.spend("loot", post * c["lootSeconds"])
            s.money += post * round(c["incomeBase"] + c["incomePerLevel"] * l)
            s.pulls += k
            s.wear += k
            if grind:
                s.filler += k
            if self.progression:
                self.practice(s, weapon, k)
            self.gain(s, k * xp)
            n -= k

    def shared(self, s, mob):
        return [
            j
            for j, value in s.progress.items()
            if self.obj[j]["mob"] == mob
            and value < self.obj[j]["count"]
            and self.obj[j]["kind"] in ("kill", "drop")
        ]

    def work(self, s, a):
        j = a.key, a.index
        if j not in s.progress:
            raise Infeasible("Quest is not active")
        o = self.obj[j]
        goal = a.amount or o["count"]
        if goal > o["count"] or goal < 1:
            raise Infeasible("Invalid objective target")
        if s.progress[j] >= goal:
            return
        if a.key in self.avoid_quests or s.level < self.work_level(*j):
            raise Infeasible(f"Outside solo difficulty limits for quest {a.key}")
        pos = tuple(a.spot) if a.spot else self.points[j][0]
        if pos not in self.points[j]:
            raise Infeasible("Unknown objective location")
        self.move(s, pos)
        if not any(s.progress[row] for row in self.rows[a.key]):
            s.spend("waiting", self.q[a.key]["wait"])
        mob = o["mob"]
        if o["kind"] not in ("kill", "drop"):
            if self.c.get("purchaseObjective", {}).get(str(a.key)) == a.index:
                price = self.q[a.key]["cost"]
                if s.money < price:
                    raise Infeasible("Objective purchase cost")
                s.money -= price
            label = o["name"]
            if o["kind"] == "gather":
                label = f"Collect {label} ×{goal}"
            s.step("objective", label + ".", goals=[[a.key, a.index, goal]])
            cost = self.c["gatherSeconds" if o["kind"] == "gather" else "interactSeconds"]
            s.spend("gathering", cost * (goal - s.progress[j]))
            s.progress[j] = goal
            return
        rows = self.shared(s, mob)
        kills, items, goals = 0, {}, []
        for row in rows:
            other = self.obj[row]
            # An intermediate stop has only one mandatory target. Incidental
            # progress on other counters comes from the same actual pulls.
            if a.amount and row != j:
                continue
            # A held high-level quest can receive incidental credit, never extend the hunt.
            if row[0] in self.avoid_quests or self.quest_levels[row[0]] > s.level:
                continue
            count = goal if row == j else other["count"]
            needed = count - s.progress[row]
            goals.append([*row, count])
            if other["kind"] == "kill":
                kills = max(kills, needed)
            else:
                key = other["item"] or row
                items[key] = (max(needed, items.get(key, (0,))[0]), other["p"])
        rates = tuple(items.values())
        observer = getattr(self, "observer", None)
        stops = [] if observer else None
        n = (
            drops.sample(kills, rates, s.rng, stops)
            if s.rng
            else round(drops.expected(kills, rates))
        )
        if observer:
            observer.stops = dict(zip(items, stops))
        if s.steps is not None:
            labels = [f"{self.obj[i, k]['name']} ×{t}" for i, k, t in goals]
            hint = "Along the way, hunt" if a.amount else "Hunt"
            name = self.mobs[mob]["name"]
            text = f"{hint} {name}"
            if len(labels) == 1 and o["kind"] == "kill" and name == o["name"]:
                text += f" ×{goal}."
            else:
                text += ". " + ", ".join(labels) + ". Stop when credited."
            s.step("objective", text + self.loot_hint(s, mob), goals=goals)
        self.combat(s, mob, n, self.exposure(mob, rows))
        if s.level < self.target:
            self.credit(s, mob, rows, n, goals)

    def loot_hint(self, s, mob):
        if s.steps is None:
            return ""
        labels = [
            self.obj[j]["name"]
            for j, p in self.incidental.get(mob, {}).items()
            if j in s.progress and s.progress[j] < self.obj[j]["count"]
        ]
        return " Also loot " + ", ".join(labels) + " if dropped." if labels else ""

    def credit(self, s, mob, rows, n, goals=()):
        guaranteed = {(i, k): t for i, k, t in goals}
        other = self.incidental.get(mob, {})
        rows = rows + [j for j in other if j in s.progress and s.progress[j] < self.obj[j]["count"]]
        rolls = {}
        observer = getattr(self, "observer", None)
        hits = {} if observer and s.rng else None
        for j in rows:
            o = self.obj[j]
            if j in guaranteed:
                s.progress[j] = guaranteed[j]
                continue
            if o["kind"] == "kill":
                gain = n
            else:
                key = o["item"] or j
                if key not in rolls:
                    p = other.get(j, o["p"])
                    if hits is not None:
                        # Keep consuming the same rolls as an unobserved replay.
                        # Each objective stops once, at its own last required hit.
                        hits[key] = [trial for trial in range(1, n + 1) if s.rng.random() < p]
                        rolls[key] = len(hits[key])
                    else:
                        rolls[key] = (
                            sum(s.rng.random() < p for _ in range(n)) if s.rng else round(n * p)
                        )
                gain = rolls[key]
                needed = o["count"] - s.progress[j]
                if hits is not None and 0 < needed <= gain:
                    looted = n - int(s.level >= self.target)
                    observer.truncate(j, max(0, looted - hits[key][needed - 1]))
            s.progress[j] = min(o["count"], s.progress[j] + gain)

    def exposure(self, mob, rows):
        return max(
            [
                self.mobs[mob].get("risk", self.c["campRisk"]),
                *(self.q[i].get("risk") or 0 for i, _ in rows),
            ]
        )

    def grind(self, s, a):
        mob, until = a.key, a.index
        if s.level >= until:
            return
        if mob in self.avoid_mobs or not self.mobs[mob]["grind"]:
            raise Infeasible("Not a repeatable camp")
        if self.mob_floors[mob] > s.level:
            raise Infeasible(f"Outside solo difficulty limits for mob {mob}")
        self.move(s, self.mobs[mob]["pos"])
        s.step(
            "grind",
            f"Hunt single {self.mobs[mob]['name']} pulls until level {until}. "
            "If unavailable, use nearby same-level enemies." + self.loot_hint(s, mob),
            until=until,
            metadata=dict(mob=mob, safeLevel=self.mob_floors[mob]),
        )
        while s.level < until:
            xp = self.kill_xp(s.level, self.mobs[mob]["level"])
            if xp <= 0:
                raise Infeasible("No grind XP")
            n = math.ceil((self.thresholds[s.level] - s.xp) / xp)
            rows = self.shared(s, mob)
            self.combat(s, mob, n, self.exposure(mob, rows), grind=True)
            self.credit(s, mob, rows, n)

    def weapon_value(self, s, key):
        """Match the combat kernel for cases where switching loses a 2H talent."""
        weapon = self.weapons[key]
        if not self.progression:
            return weapon["dps"]
        arms, _ = self.arms_factors(s.level, weapon, s.abilities)
        speed = max(0.9, 1 - 0.035 * (weapon["speed"] - 2.5))
        return weapon["dps"] ** self.c["weaponExponent"] / (speed * arms)

    def weapon_upgrade(self, s, w):
        item = self.weapons[w]
        return (
            s.level >= item["level"]
            and item["dps"] > self.weapons[s.weapon]["dps"]
            and (not self.progression or self.weapon_value(s, w) > self.weapon_value(s, s.weapon))
        )

    def equip(self, s, w):
        item = self.weapons[w]
        if not self.weapon_upgrade(s, w):
            raise Infeasible("Weapon unavailable or redundant")
        if self.weapons[s.weapon]["type"] != item["type"]:
            if self.progression and item["type"] in self.skill_index:
                rank = s.weapon_skills[self.skill_index[item["type"]]]
                deficit = max(0, self.progression["skillCapPerLevel"] * s.level - rank)
                s.spend("fighting", deficit * self.progression["skillSeconds"])
            else:
                s.spend("interaction", min(60, 3 * s.level))
        s.step("service", f"Equip {item['name']} if proficient and an upgrade.")
        s.spend("interaction", self.c["equipSeconds"])
        s.weapon = w
        s.wear = 0

    def learnable(self, s, cap, reserve=0):
        cash = s.money - reserve
        result = []
        known = set(s.abilities) if self.progression else None
        for t in self.skills:
            if t["id"] in s.abilities or t["level"] > min(cap, s.level):
                continue
            if known is not None and t.get("requiresSpell") and t["requiresSpell"] not in known:
                continue
            if t["cost"] > cash:
                break
            result.append(t)
            if known is not None:
                known.add(t["id"])
            cash -= t["cost"]
        return result

    def service(self, s, a):
        c = self.c
        if a.kind == "bind":
            if s.inn == a.key:
                raise Infeasible("Already bound")
            self.move(s, self.travel.inns[a.key])
            s.inn = a.key
            s.step("service", f"Set your Hearthstone at the {a.key} inn.")
        elif a.kind == "unlock":
            if a.key in s.unlocked:
                raise Infeasible("Already discovered")
            self.move(s, self.travel.unlocks[a.key])
            s.unlocked |= {a.key}
            s.step("service", f"Speak to the flight master at {a.key} to unlock this flight point.")
        elif a.kind == "train":
            name, pos, cap = c["trainers"][a.key]
            self.move(s, pos)
            reserve = a.amount if self.progression else 0
            if reserve < 0:
                raise Infeasible("Invalid training reserve")
            skills = self.learnable(s, cap, reserve)
            if not skills:
                raise Infeasible("No affordable ranks")
            s.money -= sum(t["cost"] for t in skills)
            s.abilities |= {t["id"] for t in skills}
            s.spend("interaction", len(skills) * c["trainSeconds"])
            labels = ", ".join(f"{t['name']} {t['rank']}" for t in skills)
            keep = (
                f" Keep {reserve // 100}s {reserve % 100}c for the next weapon." if reserve else ""
            )
            s.step("service", f"Train with {name} if affordable.{keep} {labels}.")
        elif a.kind == "weapon":
            w = self.weapons[a.key]
            if w["source"] != "vendor":
                raise Infeasible("No vendor")
            if self.progression:
                if not self.weapon_upgrade(s, a.key):
                    raise Infeasible("Weapon unavailable or redundant")
                # Only observed offers with the same budgeted price and verified pins.
                for alt in w.get("alternatives", ()):
                    if alt.get("observed") and alt["position"][0] == s.pos[0]:
                        w = dict(w, position=alt["position"], vendor=alt["name"])
                        break
            self.move(s, w["position"])
            if s.money < w["price"]:
                raise Infeasible("Cannot afford weapon")
            s.money -= w["price"]
            s.step("service", f"Buy {w['name']} from {w['vendor']} if available ({w['price']}c).")
            self.equip(s, a.key)
        elif a.kind == "shop":
            name, pos = c["vendors"][a.key]
            self.move(s, pos)
            tasks = []
            repair = round(s.wear * c["repairCopper"])
            if s.wear and s.money >= repair:
                s.wear = 0
                s.money -= repair
                tasks.append("repair at a smith")
            price = c["foodPrice"]
            if self.progression:
                price = max(
                    row["price"] for row in self.character["food"] if row["level"] <= s.level
                )
            if not s.food and s.money >= price:
                s.money -= price
                s.food = c["foodStack"]
                if self.progression:
                    tasks.append(
                        f"buy {s.food} level-appropriate food nearby if stocked ({price}c budget)"
                    )
                else:
                    tasks.append(f"buy {s.food} food if stocked")
            if not tasks:
                raise Infeasible("No purchases")
            s.step("service", f"In {name}, " + " and ".join(tasks) + ".")
        else:
            raise Infeasible(f"Unknown action {a.kind}")
        s.spend("interaction", c["serviceSeconds"])

    def act(self, s, a):
        if s.level >= self.target:
            return
        i, c = a.key, self.c
        for held in s.active:
            if (
                self.q[held].get("immediate")
                and not self.remaining(s, held)
                and a != Action("turnin", held)
            ):
                raise Infeasible("Must return immediately")
        if a.kind == "accept":
            if not self.available(s, i):
                raise Infeasible(f"Unavailable quest {i}")
            q = self.q[i]
            self.move(s, q["start"]["pos"])
            text = f"Accept {q['title']} from {q['start']['name']}."
            if q.get("acceptHint"):
                text += " " + q["acceptHint"]
            s.spend("interaction", c["acceptSeconds"])
            s.active |= {i}
            s.progress.update(dict.fromkeys(self.rows[i], 0))
            if q.get("timeLimit"):
                s.deadlines[i] = s.sec + q["timeLimit"]
                text += f" Timed, {q['timeLimit']}s."
            s.step("accept", text, quest=i)
        elif a.kind == "turnin":
            if i not in s.active or self.remaining(s, i):
                raise Infeasible(f"Incomplete quest {i}")
            q = self.q[i]
            self.move(s, q["end"]["pos"])
            cost = 0 if str(i) in c.get("purchaseObjective", {}) else q.get("cost") or 0
            if s.money < cost:
                raise Infeasible("Quest cost")
            if not self.rows[i]:
                s.spend("waiting", q["wait"])
            s.spend("interaction", c["turnSeconds"])
            if i in s.deadlines and s.sec > s.deadlines.pop(i):
                raise Infeasible("Timed delivery expired")
            text = f"Turn in {q['title']} to {q['end']['name']}."
            if q.get("turnHint"):
                text = q["turnHint"] + " " + text
            s.step("turnin", text, quest=i)
            s.money += q["money"] - cost
            s.active -= {i}
            s.done |= {i}
            for j in self.rows[i]:
                del s.progress[j]
            s.abilities |= set(c["questSpells"].get(str(i), ()))
            factor = max(0.1, 1 - 0.2 * max(0, s.level - q["level"] - 5))
            award = q["xp"] * factor
            if q.get("foreverBaseXP") and str(i) not in c["questXp"]:
                award = forever_reward(q["foreverBaseXP"], s.level - q["level"])
            self.gain(s, round(award * c["questXpScale"]))
            if s.level < self.target:
                upgrades = [
                    w
                    for w in self.rewards[i]
                    if self.weapons[w]["level"] <= s.level
                    and self.weapons[w]["dps"] > self.weapons[s.weapon]["dps"]
                ]
                w = max([s.weapon, *upgrades], key=lambda k: self.weapon_value(s, k))
                if w != s.weapon:
                    if s.steps is not None and (
                        not self.progression or self.weapons[w].get("choice", True)
                    ):
                        s.steps[-1]["text"] += f" Choose {self.weapons[w]['name']} if usable."
                    self.equip(s, w)
        elif a.kind == "work":
            self.work(s, a)
        elif a.kind == "grind":
            self.grind(s, a)
        else:
            self.service(s, a)
        if s.money < 0 or any(s.sec > t for t in s.deadlines.values()):
            raise Infeasible("Money or timer violation")
