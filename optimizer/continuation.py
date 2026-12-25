"""Construct a simulator at an observed checkpoint. The release graph stays immutable."""

from __future__ import annotations

from collections import Counter
from functools import lru_cache

from .inputs import _travel, catalog
from .model import Infeasible, World
from .navigation import FILE, Navigation


@lru_cache(maxsize=3)
def route_catalog(path=None):
    return catalog(path)


@lru_cache(maxsize=8)
def approach(point, speed, uncertainty, detailed, file=FILE, corridors=None):
    # Isolate the ephemeral origin from regular travel, even across different runs.
    nav = Navigation(speed, uncertainty, waypoints=detailed, file=file, corridors=corridors)
    nav.origin_warning = None
    if point in nav.indices:
        nav._locate(point)
        return nav
    if nav.attach(point):
        nav.origin_warning = (
            "First connection uses a single mapped floor in this terrain cell. Verify the exit."
        )
        return nav
    # Only outgoing access. A hypothetical approach to a documented pin is
    # neither an observed corridor nor permission to cut across the map later.
    region = nav._region(point)
    choices = [
        (nav.straight(point, p), i)
        for i, p in enumerate(nav.points)
        if nav.access[i] and p[0] == point[0] and nav._region(p) == region and nav.graph[i]
    ]
    if not choices:
        raise Infeasible(f"No local exit from checkpoint {point}. Keep using the existing guide.")
    d, j = min(choices)
    if d > 250:
        raise Infeasible(
            f"No reliable local exit within 250 yards of {point}. Keep using the existing guide."
        )
    i = nav._register(point, dict(source="checkpoint", registered=True, choices=1))
    dest = nav.points[j]
    nav.origin_warning = (
        f"Unverified first approach, {d:.0f} yd direct. Find a safe way to the marker. "
        "Watch for walls and changes of floor."
    )
    # Existing offline ground estimate applies to this one access leg only.
    yards = d * nav._factor(region)
    nav._append_edge(
        i,
        j,
        [point, dest],
        yards,
        yards * uncertainty / speed,
        "uncertain",
        "Checkpoint approach estimate only",
    )
    nav._observed[-1]["hint"] = nav.origin_warning
    return nav


def known(name, mapping):
    if not name or not isinstance(name, str):
        return None
    matches = [k for k in mapping if k.casefold() in name.casefold()]
    return max(matches, key=len, default=None)


class Continuation(World):
    def __init__(self, cfg, state=None, detailed=False):
        speed, uncertainty = cfg["speed"], cfg["navigationUncertainty"]
        if state is None and cfg.get("navigationFile"):
            nav = Navigation(
                speed,
                uncertainty,
                waypoints=detailed,
                file=cfg["navigationFile"],
                corridors=cfg.get("corridorFile"),
            )
        elif state is None:
            nav = _travel(False, speed, uncertainty, detailed, None)
        else:
            if not state.get("pos") or len(state["pos"]) != 3:
                raise Infeasible(
                    "No checkpoint coordinates. Keep the current guide until a valid snapshot."
                )
            nav = approach(
                tuple(state["pos"]),
                speed,
                uncertainty,
                detailed,
                cfg.get("navigationFile", FILE),
                cfg.get("corridorFile"),
            )
        self.catalog = route_catalog(cfg.get("catalogFile"))
        super().__init__(self.catalog, cfg, nav)
        self.assumptions = []
        self.checkpoint = None
        self.observer = None
        if state is not None:
            self.checkpoint = self.initialize(state)

    def initialize(self, row):
        s = super().start()
        if not 2 <= self.target <= 30:
            raise Infeasible("Unsupported checkpoint horizon")
        warn = self.assumptions.append
        if getattr(self.travel, "origin_warning", None):
            warn(self.travel.origin_warning)
        s.pos = tuple(row["pos"])
        for k in ("level", "xp", "money", "weapon", "active", "done"):
            if row.get(k) is None:
                raise Infeasible(f"Missing {k} at checkpoint. Provide a settled snapshot.")
        s.level = row["level"]
        if not 1 <= s.level < self.target:
            raise Infeasible("No remaining levels to optimize")
        s.xp = self.thresholds[s.level - 1] + row["xp"]
        if not self.thresholds[s.level - 1] <= s.xp < self.thresholds[s.level] or row.get(
            "totalXP"
        ) not in (None, s.xp):
            raise Infeasible(
                "Level and XP are inconsistent. Use the settled observation after level-up."
            )
        s.money = row["money"]
        if s.money < 0:
            raise Infeasible("Invalid money")
        s.weapon = row["weapon"]
        self.resume_weapon_skills(s, row.get("skills"))
        if s.weapon not in self.weapons:
            all_weapons = {w["id"]: w for w in self.character["weapons"]}
            speed = row.get("swing")
            dps = row.get("weaponDps")
            if s.weapon in all_weapons and all_weapons[s.weapon].get("dps"):
                self.weapons[s.weapon] = all_weapons[s.weapon]
            else:
                if not dps and speed and row.get("minDamage") and row.get("maxDamage"):
                    dps = (row["minDamage"] + row["maxDamage"]) / (2 * speed)
                if not dps or not speed or not (0 < dps < 1e4 and 0 < speed < 20):
                    raise Infeasible(
                        f"Missing damage and speed for weapon {s.weapon}. Keep the installed guide."
                    )
                self.weapons[s.weapon] = dict(
                    id=s.weapon,
                    type="observed",
                    source="equipped",
                    dps=dps,
                    speed=speed,
                    level=1,
                )
                warn(
                    "Unknown main hand uses observed DPS, which can include attack power and buffs."
                )
        if row.get("skills"):
            # Only explicit known/unknown proficiencies can rule out a weapon.
            for name, skill in zip(
                self.character["creation"]["expectedSkills"],
                self.character["creation"]["skillIDs"],
                strict=True,
            ):
                if isinstance(row["skills"], dict) and row["skills"].get(str(skill)) is False:
                    for k in list(self.weapons):
                        if k != s.weapon and self.weapons[k]["type"] == name:
                            del self.weapons[k]
                            for ws in self.rewards.values():
                                if k in ws:
                                    ws.remove(k)
        else:
            warn(
                "Weapon skills unavailable. Retain catalog proficiencies and confirm usability in game."
            )
        relevant = set(self.c["initialAbilities"]) | {t["id"] for t in self.skills}
        for spells in self.c["questSpells"].values():
            relevant.update(spells)
        if row.get("abilities") is not None:
            s.abilities = frozenset(row["abilities"]) & relevant
        else:
            warn("Training unavailable. Assume only initial skills.")
        dur = row.get("durability")
        pct = (
            dur[0] / dur[1]
            if dur and len(dur) == 2 and dur[0] is not None and dur[1]
            else row.get("durabilityPct")
        )
        if pct is not None:
            if pct > 1:
                pct /= 100
            s.wear = round((1 - max(0, min(1, pct))) * self.c["durabilityPulls"])
        else:
            warn("Main-hand wear unavailable. Use the initial durability prior.")
        for k in ("food", "bandages"):
            if row.get(k) is not None:
                setattr(s, k, row[k])
            else:
                warn(f"No {k} count. Plan without its recovery benefit.")
        if row.get("ready") is not None:
            s.inn = known(row.get("inn"), self.travel.inns)
            s.ready = max(0, row["ready"])
        if not s.inn:
            warn("No known ready time and bind pair. Exclude hearth until binding.")
        s.unlocked = frozenset(
            filter(None, (known(n, self.travel.unlocks) for n in row.get("unlocked") or []))
        )
        if row.get("unlocked") is None:
            warn("No readable flight list. Rely on subsequent unlocks.")
        s.done = frozenset(row["done"])
        held = set(row["active"]) - s.done
        s.active = frozenset(held.intersection(self.q))
        if held - s.active:
            self.c = dict(self.c, logCapacity=max(0, self.c["logCapacity"] - len(held - s.active)))
            warn(f"Reserved log slots for unmodeled active quests {sorted(held - s.active)}.")
        for q in s.active:
            if self.q[q].get("timeLimit"):
                deadline = (row.get("deadlines") or {}).get(str(q))
                if not deadline or deadline <= 0:
                    raise Infeasible(
                        f"Timed quest {q} lacks a reliable remaining deadline. Keep the guide."
                    )
                s.deadlines[q] = deadline
            for j in self.rows[q]:
                o = self.obj[j]
                value = (row.get("progress") or {}).get(f"{q}.{j[1]}")
                if value is None:
                    value = (
                        (row.get("inventory") or {}).get(str(o.get("item")))
                        if o.get("item")
                        else None
                    )
                    warn(
                        f"Quest {q}.{j[1]} lacks progress. Use carried items or plan the full count."
                    )
                s.progress[j] = min(o["count"], max(0, value or 0))
        # Apply directly flagged unavailable quests and let prerequisite checks
        # prevent descendant offers. No inaccessible reward is ever credited.
        self.unavailable = set(row.get("unavailable") or [])
        # Reserve inventory needed by held quests. For unaccepted quests,
        # credit only unambiguous carried item IDs, once the quest is accepted.
        # Never let an item already committed to one hand-in serve another.
        self.carried = {}
        inventory = row.get("inventory") or {}
        if inventory:
            quantities = Counter(o.get("item") for o in self.obj.values())
            for j, o in self.obj.items():
                item = o.get("item")
                if item and quantities[item] == 1 and o["kind"] == "drop" and j[0] not in held:
                    count = min(o["count"], inventory.get(str(item), 0))
                    if count:
                        self.carried[j] = count
                        warn(
                            f"Keep {count} × {o['name']} for {self.q[j[0]]['title']}. Verify credit on pickup."
                        )
        return s

    def available(self, s, i):
        return i not in getattr(self, "unavailable", ()) and super().available(s, i)

    def start(self, seed=None, report=False, guide=False):
        result = super().start(seed, report, guide)
        if self.checkpoint is None:
            return result
        s = self.checkpoint.fork()
        s.rng, s.steps, s.times, s.journeys = (
            result.rng,
            result.steps,
            result.times,
            result.journeys,
        )
        if report:
            s.marks = {s.level: 0}
        return s

    def act(self, s, a):
        if self.observer:
            self.observer.begin(s, a)
        try:
            super().act(s, a)
            if a.kind == "accept" and getattr(self, "carried", None):
                for j in self.rows[a.key]:
                    if j in self.carried and j in s.progress:
                        s.progress[j] = self.carried[j]
        except Infeasible:
            if self.observer:
                self.observer.end(s, False)
            raise
        if self.observer:
            self.observer.end(s, True)

    def move(self, s, dest):
        start = s.sec
        super().move(s, dest)
        if self.observer:
            self.observer.travel = s.sec - start

    def equip(self, s, w):
        start = s.sec
        super().equip(s, w)
        if self.observer:
            self.observer.equipping = s.sec - start
