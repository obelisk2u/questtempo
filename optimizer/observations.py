"""Reconstruct a run by event identity and session clock, retaining incomplete evidence."""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import pairwise
from statistics import mean

from .inputs import active_world, recording_context
from .recording import finite, merge_recordings, position, read_recording
from .trajectory import leg, movement, yards

__all__ = ["merge_recordings", "read_recording", "reconstruct"]


FOOD = {117, 414, 422, 2070, 2287, 3770, 3771, 4536, 4537, 4538, 4540, 4541, 4542, 4604, 4605, 4606}
BANDAGE = {1251, 2581, 3530, 3531}
ACTIVITIES = (
    "interruption",
    "calibration",
    "loading",
    "corpse",
    "combat",
    "loot",
    "shopping",
    "training",
    "quest",
    "object",
    "equipment",
    "navigation",
    "recovery",
    "acquisition",
    "spawnWait",
    "idle",
    "unknown",
)


def values(obj):
    return list(obj.values()) if isinstance(obj, dict) else obj


def stamp(e):
    return {
        "id": e["id"],
        "t": e["active"],
        "route": e["route"],
        "step": e["step"],
        "seq": e["seq"],
    }


def total(d):
    level, xp = d.get("level"), d.get("xp")
    if not (type(level) is int and 1 <= level <= 30 and type(xp) is int and xp >= 0):
        return None
    thresholds = active_world().thresholds
    if level > len(thresholds):
        return None
    return thresholds[level - 1] + xp


def snapshot(d, e, unavailable):
    inventory = d.get("inventory")
    active = d.get("active")
    # The 0.11.0 map scan returned a global flight directory (including
    # opposite-faction nodes) on a fresh character. Only count discoveries
    # verified at a flight master when the snapshot has that directory.
    flights = values(d.get("flights"))
    if d.get("flightNodes") is not None and d.get("flightEvidence") != "flightMaster":
        flights = None
    condition = (d.get("condition") or {}).get("16") or {}

    def supply(group):
        return sum(inventory.get(str(i), 0) for i in group) if inventory is not None else None

    progress = {}
    deadlines = {}
    for q, r in (active or {}).items():
        if "deadline" in r:
            deadlines[q] = r["deadline"]
        for i, g in r.get("goals", {}).items():
            qty = g.get("count")
            if g.get("finished") and g.get("required"):
                qty = g["required"]
            if type(qty) is int and qty >= 0:
                progress[f"{q}.{i}"] = qty
    fields = (
        "level xp maxXP rested money weapon weaponDps swing minDamage maxDamage skills class race "
        "buffs debuffs buffInfo debuffInfo talents talentTabs legacy slots free rage maxRage grouped "
        "spells condition armor attackPower strength agility stamina zone subzone completedPartial "
        "weaponSkillID weaponSkill weaponSkillMax weaponSkillModifier bagRangeEstimated "
        "reagentRangeUnknown flightNodes"
    )
    state = {k: d.get(k) for k in fields.split()}
    state.update(
        stamp(e),
        totalXP=total(d),
        pos=d.get("pos"),
        hp=d.get("health"),
        maxHp=d.get("maxHealth"),
        abilities=values(d.get("abilities")),
        inventory=inventory,
        equipment=d.get("equipped"),
        durability=[condition["current"], condition["max"]]
        if "current" in condition and "max" in condition
        else None,
        durabilityPct=d.get("durability"),
        inn=d.get("bind"),
        ready=d.get("hearth"),
        unlocked=flights,
        done=values(d.get("completed")),
        active=sorted(map(int, active)) if active is not None else None,
        progress=progress,
        deadlines=deadlines,
        food=supply(FOOD),
        bandages=supply(BANDAGE),
        decision=e.get("decision"),
        unavailable=sorted(unavailable),
        reason=d.get("reason"),
    )
    return state


def following_xp_source(events, index, cumulative, delta, categories):
    """An XP update can precede the corresponding reward or map notification."""
    current = events[index]
    if current["paused"]:
        return None
    match = None
    for j in range(index + 1, len(events)):
        row = events[j]
        k = row["kind"]
        if (
            row["break"]
            or row["session"] != current["session"]
            or row["t"] - current["t"] > 0.5
            or k in ("level", "pause", "resume", "logout", "leave", "enter", "session")
        ):
            break
        # Consecutive notifications of the same XP total are one gain.
        if k in ("state", "xp") and total(row["data"]) != cumulative:
            break
        if k in categories:
            if match or (k == "QUEST_TURNED_IN" and row["data"].get("xp") != delta):
                return None
            match = row
    return match


def state_series(events, guide, warnings):
    current = {}
    unavailable = set()
    states = []
    starts = {}
    levels = {}
    level_events = {}
    xp = []
    quests = []
    economy = []
    flags = []
    checkpoints = []
    last_total = None
    recent = []
    associated_later = set()
    settled = None
    cursor = {}
    confirmed = set()
    failures = []
    for event_index, e in enumerate(events):
        d, k, t = e["data"], e["kind"], e["active"]
        meta = stamp(e)
        if e["break"] or k in ("pause", "resume"):
            recent.clear()
        if e.get("step"):
            cursor[e["route"]] = e
        if k == "state":
            if d.get("cumulative") is not None and d["cumulative"] != total(d):
                warnings.append(f"Inconsistent XP snapshot {e['id']}")
            current = d.copy()
            current["pos"] = e["pos"]
            if d.get("completed") is not None:
                confirmed.update(values(d["completed"]))
                current["completed"] = sorted(confirmed)
            if d.get("active") is not None:
                unavailable.difference_update(map(int, d["active"]))
            unavailable.difference_update(values(d.get("completed")) or [])
            settled = snapshot(current, e, unavailable)
            if not e.get("step") and e["route"] in cursor:
                source = cursor[e["route"]]
                settled.update(
                    step=source["step"], decision=source.get("decision"), cursorSource=source["id"]
                )
        elif k == "position":
            current["pos"] = e["pos"]
            if d.get("hp") is not None:
                current["health"] = d["hp"]
            if d.get("rage") is not None:
                current["rage"] = d["rage"]
        elif k in (
            "xp",
            "money",
            "gear",
            "stats",
            "skills",
            "bags",
            "spells",
            "vitals",
            "auras",
            "transport",
            "capacity",
            "talents",
        ):
            current.update(d)
            if k == "gear" and d.get("equipped"):
                current["weapon"] = d["equipped"].get("16")
        elif (
            k == "item"
            and d.get("item")
            and isinstance(d.get("count"), int)
            and current.get("inventory") is not None
        ):
            current["inventory"] = current["inventory"] | {str(d["item"]): d["count"]}
        if k in ("flag", "note"):
            hint = guide.get((e["route"], e["step"]), {})
            q = d.get("quest") or hint.get("quest")
            if d.get("issue") == "quest" and q and hint.get("kind") == "accept":
                unavailable.add(q)
            flags.append(
                dict(
                    meta,
                    kind=d.get("issue") or "note",
                    text=d.get("text"),
                    quest=q,
                    pos=e["pos"] or current.get("pos"),
                    destination=position(d.get("destination") or {}) or hint.get("pos"),
                )
            )
        if k == "checkpoint":
            checkpoints.append(
                dict(meta, level=d.get("level"), trigger=d.get("trigger"), manual=d.get("manual"))
            )
        if (
            k in ("kill", "QUEST_TURNED_IN", "exploration", "bonus")
            and e["id"] not in associated_later
        ):
            recent.append((k, t, e["id"]))
        if k in ("xp", "level", "state"):
            l = d.get("level")
            if l:
                levels.setdefault(str(l), t)
                level_events.setdefault(str(l), meta)
            cumulative = total(d)
            if k != "level" and cumulative is not None and cumulative != last_total:
                if last_total is not None and cumulative < last_total:
                    warnings.append(f"XP decreased at {e['id']}. Check level synchronization.")
                else:
                    eligible = [v for v in recent if 0 <= t - v[1] <= 2]
                    categories = {
                        "kill": "kill",
                        "QUEST_TURNED_IN": "quest",
                        "exploration": "exploration",
                        "bonus": "bonus",
                    }
                    matches = [v for v in eligible if v[0] in categories]
                    source = d.get("source") or (
                        "initial"
                        if last_total is None
                        else categories[matches[0][0]]
                        if len(matches) == 1
                        else "unknown"
                    )
                    associated = matches[0][2] if len(matches) == 1 else None
                    method = (
                        "explicit"
                        if d.get("source")
                        else "initial"
                        if last_total is None
                        else "unique preceding event within 2s"
                        if associated
                        else "unknown"
                    )
                    if k == "xp" and source == "unknown" and not matches and last_total is not None:
                        next_event = following_xp_source(
                            events, event_index, cumulative, cumulative - last_total, categories
                        )
                        if next_event:
                            associated = next_event["id"]
                            associated_later.add(associated)
                            source = categories[next_event["kind"]]
                            method = "unique following event within 0.5s"
                    xp.append(
                        dict(
                            meta,
                            level=l,
                            xp=d["xp"],
                            totalXP=cumulative,
                            rested=d.get("rested"),
                            delta=cumulative - last_total if last_total is not None else None,
                            source=source,
                            associated=associated,
                            method=method,
                            inferred=method.startswith("unique"),
                        )
                    )
                    last_total = cumulative
                    recent.clear()
        q = d.get("quest")
        if q and (k.startswith("QUEST_") or k in ("progress", "availability", "available")):
            active = (current.get("active") or {}).copy()
            if k == "QUEST_ACCEPTED":
                unavailable.discard(q)
                active.setdefault(str(q), {})
            if k == "QUEST_TURNED_IN":
                confirmed.add(q)
                current["completed"] = sorted(set(values(current.get("completed")) or []) | {q})
            if k in ("QUEST_TURNED_IN", "QUEST_REMOVED") or (
                k == "progress" and d.get("active") is False
            ):
                active.pop(str(q), None)
            elif k == "progress":
                active[str(q)] = d
            if "active" in current:
                current["active"] = active
            goals = d.get("goals") or {}
            for i, g in goals.items() if goals else [(None, {})]:
                quests.append(
                    dict(
                        meta,
                        quest=q,
                        kind=k,
                        index=int(i) if i else None,
                        count=g.get("count"),
                        required=g.get("required"),
                        finished=g.get("finished"),
                        batch=d.get("batch"),
                        npc=d.get("npc"),
                        xp=d.get("xp"),
                        money=d.get("money"),
                        pos=e["pos"] or current.get("pos"),
                    )
                )
        if k == "step" and d.get("action") == "START":
            starts[e["id"]] = snapshot(current, e, unavailable)
        if k == "UI_ERROR_MESSAGE" or k == "progress" and d.get("failed"):
            failures.append(
                dict(meta, kind=k, code=d.get("code"), quest=d.get("quest"), money=d.get("money"))
            )
        if k in (
            "item",
            "money",
            "merchant",
            "trainer",
            "capacity",
            "gear",
            "stats",
            "PLAYER_EQUIPMENT_CHANGED",
            "UI_ERROR_MESSAGE",
        ):
            economy.append(dict(meta, kind=k, details=d))
        if k in (
            "state",
            "xp",
            "money",
            "gear",
            "stats",
            "vitals",
            "combat",
            "peace",
            "recovered",
            "death",
            "revived",
        ):
            states.append(
                dict(
                    meta,
                    kind=k,
                    pos=e["pos"] or current.get("pos"),
                    level=current.get("level"),
                    xp=current.get("xp"),
                    totalXP=total(current),
                    money=current.get("money"),
                    weapon=current.get("weapon"),
                    hp=d.get("health", current.get("health")),
                    maxHp=d.get("maxHealth", current.get("maxHealth")),
                    rage=d.get("rage", current.get("rage")),
                )
            )
    if settled:
        settled["unavailable"] = sorted(unavailable)
    return {
        "state": settled or {},
        "levels": levels,
        "levelEvents": level_events,
        "xp": xp,
        "states": states,
        "flags": flags,
        "quests": quests,
        "economy": economy,
        "checkpoints": checkpoints,
        "failures": failures,
    }, starts


def validate_state(facts, events, errors, warnings):
    s = facts["state"]
    if not s:
        errors.append("Missing complete character snapshot")
        return
    row = next(e for e in events if e["seq"] == s["seq"])
    if s.get("flightNodes") and s.get("unlocked") is None:
        warnings.append("Excluded unverified map flight directory from known flight points.")
    if "cursorSource" in s:
        warnings.append(f"Snapshot cursor restored from {s['cursorSource']}")
    for name in ("level", "xp", "totalXP", "active", "done", "money", "weapon", "pos"):
        if s.get(name) is None:
            errors.append(f"Unavailable character state field {name}")
    if s.get("completedPartial"):
        warnings.append("Completed quest list covers only recognized quests")
    thresholds = active_world().thresholds
    if (
        s.get("level")
        and s["level"] < len(thresholds)
        and s.get("totalXP") is not None
        and (
            s["totalXP"] >= thresholds[s["level"]]
            or row["data"].get("cumulative", s["totalXP"]) != s["totalXP"]
        )
    ):
        errors.append("Unsettled XP or inconsistent level threshold")
    if s.get("level") and s["level"] < max(map(int, facts["levels"]), default=0):
        errors.append("Latest character snapshot predates a level gain")
    if s.get("active") and set(s["active"]).intersection(s["done"] or []):
        errors.append("Conflicting active and completed quest records")
    age = events[-1]["active"] - s["t"]
    if age > 10 or s["route"] != events[-1]["route"] or row["session"] != events[-1]["session"]:
        errors.append("Stale character state. Create a new checkpoint after the character settles.")
    if s.get("pos") and any(
        e["seq"] > s["seq"]
        and e["kind"] == "position"
        and e.get("pos")
        and (e["pos"][0] != s["pos"][0] or (yards(e["pos"], s["pos"]) or 0) > 10)
        for e in events
    ):
        errors.append("Character moved after last complete snapshot")
    if any(
        e["seq"] > s["seq"]
        and e["kind"]
        in (
            "money",
            "gear",
            "item",
            "QUEST_ACCEPTED",
            "QUEST_TURNED_IN",
            "QUEST_REMOVED",
            "PLAYER_EQUIPMENT_CHANGED",
            "level",
            "kill",
        )
        for e in events
    ):
        errors.append("Character changed after last complete snapshot")
    if facts["xp"] and facts["xp"][-1]["totalXP"] != s.get("totalXP"):
        errors.append("Latest XP differs from last complete snapshot")
    warnings.extend(errors)


def instructions(events, guide, starts):
    visits = []
    current = None
    visited = Counter()

    def finish(e, status):
        nonlocal current
        current.update(
            end=e["active"], seconds=e["active"] - current["start"], endSeq=e["seq"], status=status
        )
        visits.append(current)
        current = None

    for e in events:
        d = e["data"]
        if e["kind"] != "step":
            continue
        action = d.get("action")
        key = e["route"], e["step"]
        hint = guide.get(key, {})
        if current and (
            action == "START" or (e["route"], e["step"]) != (current["route"], current["step"])
        ):
            finish(e, "interrupted")
        if current is None:
            current = dict(
                stamp(e),
                start=e["active"],
                startSeq=e["seq"],
                decision=e.get("decision"),
                kind=d.get("task") or hint.get("kind"),
                pos=position(d) or hint.get("pos"),
                quest=d.get("quest"),
                state=starts.get(e["id"]),
                activities=Counter(),
                unexpected=not bool(hint),
                repeated=bool(visited[key]),
                partial=action != "START",
                reason=d.get("reason"),
            )
            visited[key] += 1
        if action in ("END", "SKIP", "PAUSE", "REPORT"):
            current["reason"] = d.get("reason")
            finish(
                e,
                {"END": "completed", "SKIP": "skipped", "PAUSE": "partial", "REPORT": "reported"}[
                    action
                ],
            )
    if current:
        finish(events[-1], "incomplete")
    return visits


def activity(events, visits, guide):
    """Classify each half-open interval exactly once. Also retain coexisting labels."""
    spans = []
    totals = Counter({k: 0.0 for k in ACTIVITIES})
    flags = set()
    task = None
    idx = 0
    last_move = None
    prior = None
    health = None
    under = Counter()
    pause_label = "interruption"
    crowd_until = None
    operations = {}
    # A guide hint by itself cannot establish a real interaction. Link a
    # short stationary interval to a matching observed result on that card.
    for event in events:
        hint = guide.get((event["route"], event["step"]), {})
        d = event["data"]
        if (
            event["kind"] == "PLAYER_EQUIPMENT_CHANGED"
            and hint.get("mode") == "equip"
            and d.get("slot") == 16
            and (not d.get("item") or d["item"] == hint.get("item"))
        ):
            operations[event["seq"]] = "equipment"
        if (
            event["kind"] == "progress"
            and hint.get("kind") == "objective"
            and not hint.get("mob")
            and d.get("quest") == hint.get("quest")
            and d.get("goals", {}).get(str(hint.get("index")))
        ):
            operations[event["seq"]] = "object"
        if event["kind"] in ("QUEST_DETAIL", "QUEST_COMPLETE") and hint.get("object"):
            operations[event["seq"]] = "object"
    for e in events:
        if prior:
            dt = e["t"] - prior["t"]
            if dt > 0:
                labels = set(flags)
                if e["paused"]:
                    labels.add(pause_label)
                if e["break"]:
                    labels = (
                        {pause_label}
                        if e["paused"]
                        else {"loading" if e["session"] != prior["session"] else "unknown"}
                    )
                if last_move is not None and prior["t"] - last_move > 5:
                    labels.discard("navigation")
                    labels.discard("idle")
                if health is not None:
                    for threshold in (0.25, 0.5, 0.75):
                        if health < threshold and not e["paused"] and not e["break"]:
                            under[str(threshold)] += dt
                if (
                    "combat" not in labels
                    and task in ("level", "objective")
                    and "navigation" not in labels
                    and "idle" in labels
                ):
                    labels.add("searchOrWait")
                    if crowd_until and e["active"] <= crowd_until:
                        labels.update(("spawnWait", "inferred"))
                if (
                    e["seq"] in operations
                    and dt <= 8
                    and prior["step"] == e["step"]
                    and "idle" in labels
                ):
                    labels.update((operations[e["seq"]], "inferred"))
                if not labels:
                    labels.add("unknown")
                primary = next((name for name in ACTIVITIES if name in labels), "unknown")
                totals[primary] += dt
                start, end = prior["active"], e["active"]
                if (
                    spans
                    and spans[-1]["primary"] == primary
                    and spans[-1]["labels"] == sorted(labels)
                    and spans[-1]["step"] == prior["step"]
                    and spans[-1]["route"] == prior["route"]
                ):
                    spans[-1]["end"] = end
                    spans[-1]["seconds"] += dt
                else:
                    spans.append(
                        {
                            "start": start,
                            "end": end,
                            "seconds": dt,
                            "primary": primary,
                            "labels": sorted(labels),
                            "step": prior["step"],
                            "route": prior["route"],
                        }
                    )
                while idx < len(visits) and prior["seq"] >= visits[idx]["endSeq"]:
                    idx += 1
                if (
                    idx < len(visits)
                    and visits[idx]["startSeq"] <= prior["seq"] < visits[idx]["endSeq"]
                    and not e["paused"]
                ):
                    visits[idx]["activities"][primary] += dt
        k, d = e["kind"], e["data"]
        if e["break"]:
            flags.clear()
            health = None
        if e["break"] or k in ("target", "combat", "step", "death", "leave"):
            crowd_until = None
        if k == "flag" and d.get("issue") == "crowd":
            crowd_until = e["active"] + 30
        if k == "pause":
            pause_label = "calibration" if d.get("reason") == "calibration" else "interruption"
        if k == "step":
            task = d.get("task") if d.get("action") == "START" else None
            flags.difference_update(("quest", "object", "equipment", "acquisition", "spawnWait"))
        if k == "position":
            last_move = e["t"]
            flags.difference_update(("navigation", "idle", "swimming", "falling", "transport"))
            if finite(d.get("speed")):
                flags.add("navigation" if d["speed"] > 0 else "idle")
            for key, label in (("swim", "swimming"), ("fall", "falling"), ("taxi", "transport")):
                if d.get(key):
                    flags.add(label)
        if (
            k in ("state", "vitals", "combat", "peace", "recovered")
            and d.get("maxHealth")
            and finite(d.get("health"))
        ):
            health = d["health"] / d["maxHealth"]
        if k in ("leave", "logout", "session"):
            flags.add("loading")
        if k == "enter":
            flags.discard("loading")
        if k == "combat":
            flags.difference_update(("recovery", "acquisition", "spawnWait"))
            flags.add("combat")
        if k == "peace":
            flags.discard("combat")
            if health is not None and health < 0.95:
                flags.add("recovery")
        if k == "recovered" or health is not None and health >= 0.95:
            flags.discard("recovery")
        if k == "target" and d.get("mob") and not d.get("dead") and "combat" not in flags:
            flags.add("acquisition")
        if k == "death":
            flags = {"corpse"}
        if k == "revived":
            flags.discard("corpse")
        if k == "LOOT_OPENED":
            flags.add("loot")
        if k == "LOOT_CLOSED":
            flags.discard("loot")
        if k in ("trainer", "merchant"):
            label = "shopping" if k == "merchant" else "training"
            if d.get("open"):
                flags.add(label)
            else:
                flags.discard(label)
        if k in ("QUEST_DETAIL", "QUEST_COMPLETE", "GOSSIP_SHOW", "QUEST_PROGRESS"):
            flags.add("quest")
        if k in ("QUEST_ACCEPTED", "QUEST_TURNED_IN", "QUEST_FINISHED", "GOSSIP_CLOSED"):
            flags.discard("quest")
        if k in ("activity", "interaction") and d.get("activity") in ACTIVITIES:
            if d.get("open"):
                flags.add(d["activity"])
            else:
                flags.discard(d["activity"])
        prior = e
    return {
        "activities": dict(totals),
        "intervals": spans,
        "lowHealthSeconds": dict(under),
        "calibrationSeconds": totals["calibration"],
        "interruptionSeconds": totals["interruption"],
    }


def fights(events, guide, xp, warnings):
    groups = defaultdict(list)
    targets = {}
    actions = []
    kills = []
    seen = set()
    starts = {}
    for e in events:
        d, k = e["data"], e["kind"]
        if k == "target" and d.get("unit") is not None and not d.get("dead"):
            targets[e["session"], d["unit"]] = e["active"]
        if k == "action":
            actions.append(dict(stamp(e), details=d))
        if k not in (
            "combat",
            "kill",
            "peace",
            "action",
            "death",
            "sighting",
            "GROUP_ROSTER_UPDATE",
        ):
            continue
        enc = d.get("encounter") or d.get("start") or e["seq"]
        key = e["session"], enc
        if k == "kill":
            identity = (key, d["unit"]) if d.get("unit") is not None else (key, e["seq"])
            if identity in seen:
                warnings.append(f"Duplicate death {e['id']}")
                continue
            seen.add(identity)
            kills.append(e)
        if k == "combat":
            starts[key] = targets.get((e["session"], d.get("unit")))
        groups[key].append(e)
    credit = {x["associated"]: x["delta"] for x in xp if x["source"] == "kill" and x["associated"]}
    combat = []
    deaths = []
    for key, rows in groups.items():
        start = next((e for e in rows if e["kind"] == "combat"), None)
        peace = next((e for e in rows if e["kind"] == "peace"), None)
        dead = [e for e in rows if e["kind"] == "kill"]
        if not start and not dead:
            continue
        first = start or dead[0]
        d = first["data"]
        sts = [e for e in rows if e["kind"] == "action"]
        amounts = [
            e
            for e in sts
            if e["data"].get("incoming") is False
            and finite(e["data"].get("amount"))
            and e["data"]["amount"] > 0
            and e["data"].get("event") not in ("HEAL", "ENERGIZE")
        ]
        single = len(dead) == 1 and not any(e["data"].get("multi") for e in rows)
        solo = (
            single
            and dead[0]["data"].get("solo") is True
            and d.get("grouped") is not True
            and d.get("denied") is not True
            and not any(e["kind"] == "GROUP_ROSTER_UPDATE" for e in rows)
        )
        end = dead[0] if single else peace or (dead[-1] if dead else None)
        mob = dead[0]["data"].get("mob") if single else d.get("mob")
        task = guide.get((first["route"], first["step"]), {})
        elapsed = end["active"] - start["active"] if start and end else None
        seconds = elapsed if single and elapsed and elapsed > 0 else None
        killed = [
            dict(
                stamp(e),
                mob=e["data"].get("mob"),
                unit=e["data"].get("unit"),
                mobLevel=e["data"].get("mobLevel"),
                xp=credit.get(e["id"]),
                pos=e["pos"],
                encounter=key[1],
                session=e["session"],
            )
            for e in dead
        ]
        deaths.extend(killed)
        position_ = first["pos"] or (end and end["pos"])
        combat.append(
            dict(
                stamp(first),
                start=start["active"] if start else None,
                end=end["active"] if end else None,
                seconds=seconds,
                kill=bool(dead),
                kills=len(dead),
                solo=bool(solo),
                multi=len(dead) > 1 or any(e["data"].get("multi") for e in rows),
                mob=mob,
                mobHealth=d.get("hp"),
                mobMaxHealth=d.get("maxHP"),
                classification=d.get("classification"),
                mobLevel=d.get("mobLevel") or (dead[0]["data"].get("mobLevel") if dead else None),
                level=d.get("level"),
                weapon=d.get("weapon"),
                weaponSkill=d.get("weaponSkill"),
                weaponSkillID=d.get("weaponSkillID"),
                weaponDps=d.get("weaponDps"),
                swing=d.get("swing"),
                abilities=values(d.get("abilities")),
                durability=d.get("durability"),
                pos=position_,
                map=position_[0] if position_ else None,
                encounter=key[1],
                session=key[0],
                targeted=starts.get(key),
                hp=d.get("health"),
                rage=d.get("rage"),
                afterHp=peace["data"].get("health") if peace else None,
                afterRage=peace["data"].get("rage") if peace else None,
                encounterSeconds=peace["active"] - start["active"] if (start and peace) else None,
                peace=peace["active"] if peace else None,
                enemyDeaths=killed,
                actions=[e["id"] for e in sts],
                damage=sum(e["data"]["amount"] for e in amounts) if amounts else None,
                firstDamage=amounts[0]["active"] if amounts else None,
                competition=d.get("denied"),
                intentional=mob == task["mob"] if task.get("mob") and mob else None,
                **{"class": d.get("class")},
            )
        )
    return combat, sorted(deaths, key=lambda x: x["seq"]), kills, actions


def loot_trials(events, kills):
    from .inputs import catalog

    source = active_world().loot
    windows = defaultdict(list)
    rows = []
    for e in events:
        if e["kind"] == "loot" and e["data"].get("kill"):
            windows[e["session"], e["data"]["kill"]].append(e)
    for e in kills:
        d = e["data"]
        link = windows[e["session"], e["seq"]]
        win = link[0]["data"] if len(link) == 1 else {}
        mob = d.get("mob")
        for key, goal in d.get("eligible", {}).items():
            q, _, index = key.partition(".")
            quest = catalog(active_world().c["catalogFile"])["quests"].get(q, {})
            obj = next((o for o in quest.get("objectives", []) if str(o["index"]) == index), {})
            item = goal.get("item")
            alternates = source.get(str(item), {}).get("mobs", {})
            primary = bool(mob and mob == obj.get("mob"))
            eligible = bool(
                item
                and obj.get("item") == item
                and (primary or str(mob) in alternates)
                and d.get("solo") is True
                and finite(goal.get("before"))
                and finite(goal.get("required"))
                and 0 <= goal["before"] < goal["required"]
                and goal["required"] == obj.get("count")
            )
            result = win.get("results", {}).get(key)
            if not eligible:
                outcome = "ineligible"
            elif not link:
                outcome = "unobserved"
            elif (
                len(link) > 1
                or win.get("completeWindow") is not True
                or type(result) is not bool
                or "items" not in win
                or win.get("mob", mob) != mob
                or win.get("unit", d.get("unit")) != d.get("unit")
                or win.get("encounter", d.get("encounter")) != d.get("encounter")
                or "items" in win
                and bool(win["items"].get(str(item))) != result
            ):
                outcome = "ambiguous"
            else:
                outcome = "hit" if result else "miss"
            rows.append(
                dict(
                    stamp(e),
                    key=key,
                    item=item,
                    mob=mob,
                    primary=primary,
                    eligible=eligible,
                    before=goal.get("before"),
                    required=goal.get("required"),
                    outcome=outcome,
                    window=link[0]["id"] if len(link) == 1 else None,
                )
            )
            rows[-1]["id"] += f"/{key}"
    return rows


def camp_views(visits, combat, deaths, samples, intervals):
    output = []
    lookup = {(c["session"], c["encounter"]): c for c in combat}
    kills = [s["seq"] for s in deaths]
    positions = [s["seq"] for s in samples]
    times = [s["start"] for s in intervals]
    previous = {}
    for v in visits:
        mob_groups = defaultdict(list)
        for death in deaths[bisect_left(kills, v["startSeq"]) : bisect_right(kills, v["endSeq"])]:
            if v["startSeq"] <= death["seq"] <= v["endSeq"] and death.get("mob"):
                mob_groups[death["mob"]].append(death)
        for mob, rows in mob_groups.items():
            encounter = lookup[rows[0]["session"], rows[0]["encounter"]]
            start = encounter["start"]
            stop = rows[-1]["t"]
            duration = stop - start if start is not None else None
            gains = [row["xp"] for row in rows]
            gaps = []
            for prev, cur in pairwise(rows):
                seconds = cur["t"] - prev["t"]
                nxt = lookup[cur["session"], cur["encounter"]]
                when = nxt.get("targeted")
                links = samples[
                    bisect_right(positions, prev["seq"]) : bisect_right(positions, cur["seq"])
                ]
                # A forced position follows each death on supported clients. Exclude
                # the incoming edge to that sample, which belongs to the prior kill.
                links = [
                    r
                    for r in links
                    if prev["t"] < r["t"]
                    and (r["dt"] is None or r["t"] - r["dt"] >= prev["t"] - 1e-6)
                ]
                observed_seconds = sum(r["dt"] for r in links if r["distance"] is not None)
                coverage = observed_seconds / seconds if seconds > 0 else None
                distance = (
                    sum(r["distance"] for r in links)
                    if coverage
                    and coverage >= 0.9
                    and all(r["distance"] is not None for r in links)
                    else None
                )
                parts = Counter()
                for s in intervals[
                    max(0, bisect_left(times, prev["t"]) - 1) : bisect_right(times, cur["t"])
                ]:
                    if s["primary"] != "interruption":
                        parts[s["primary"]] += max(
                            0, min(s["end"], cur["t"]) - max(s["start"], prev["t"])
                        )
                gaps.append(
                    {
                        "seconds": seconds,
                        "distance": distance,
                        "distanceCoverage": coverage,
                        "acquire": when - prev["t"]
                        if when is not None and when >= prev["t"]
                        else None,
                        "recovery": parts["recovery"],
                        "combat": parts["combat"],
                        "downtime": seconds - parts["combat"],
                    }
                )

            def avg(name, gaps=gaps):
                vals = [r[name] for r in gaps if r[name] is not None]
                return mean(vals) if vals else None

            first = rows[min(9, len(rows) - 1)]["t"] - start if start is not None else None
            later = stop - rows[9]["t"] if len(rows) > 10 else None
            region = rows[0]["pos"][0] if rows[0]["pos"] else None
            prior = previous.get((mob, region))
            previous[mob, region] = stop
            durations = [lookup[r["session"], r["encounter"]]["seconds"] for r in rows]
            durations = [s for s in durations if s is not None]
            output.append(
                {
                    "id": f"{v['id']}/{mob}",
                    "step": v["step"],
                    "route": v["route"],
                    "mob": mob,
                    "kills": len(rows),
                    "start": start,
                    "end": stop,
                    "seconds": duration,
                    "pos": rows[0]["pos"],
                    "kpm": 60 * len(rows) / duration if duration else None,
                    "map": region,
                    "sincePrevious": start - prior
                    if start is not None and prior is not None
                    else None,
                    "combat": mean(durations) if durations else None,
                    "burstKpm": 60 * min(10, len(rows)) / first if first else None,
                    "sustainedKpm": 60 * (len(rows) - 10) / later if later else None,
                    "xpPerMinute": 60 * sum(gains) / duration
                    if duration and all(finite(x) for x in gains)
                    else None,
                    "gaps": gaps,
                    "acquire": avg("acquire"),
                    "distance": avg("distance"),
                    "recovery": avg("recovery"),
                    "downtime": avg("downtime"),
                    "confidence": "short visit" if len(rows) < 20 else "observed cycle",
                }
            )
    return output


def unloaded_snapshot(event):
    """Forever 71619 can return a reset L1 avatar during world teardown."""
    d = event["data"]
    return (
        event["kind"] == "state"
        and d.get("reason") in ("leave", "logout")
        and d.get("level") == 1
        and d.get("xp") == 0
        and d.get("maxXP") == 0
        and d.get("weapon") is None
        and event.get("pos") is None
    )


def settled_checkpoint(recording, guide):
    """Validate the last linked checkpoint separately from any later observations."""
    events = recording["events"]
    markers = {e["seq"]: e for e in events if e["kind"] == "checkpoint"}
    if not markers:
        return None
    for index in range(len(events) - 1, -1, -1):
        row = events[index]
        data = row["data"]
        # Session entry and reaching the target can also produce settled states.
        if row["kind"] != "state" or data.get("reason") != "settled":
            continue
        trigger = data.get("trigger")
        if type(trigger) is int and trigger in markers and trigger < row["seq"]:
            marker = markers[trigger]
            break
    else:
        return None

    errors = list(recording["errors"])
    warnings = []
    level = data.get("level")
    if (
        marker["session"] != row["session"]
        or marker["route"] != row["route"]
        or marker["data"].get("level", level) != level
    ):
        errors.append("Checkpoint and settled state disagree")
    ledger = recording.get("checkpoints")
    if ledger is not None:
        entries = ledger.values() if isinstance(ledger, dict) else ()
        matches = [r for r in entries if isinstance(r, dict) and r.get("seq") == trigger]
        entry = matches[0] if len(matches) == 1 else {}
        expected = dict(seq=trigger, state=row["seq"], session=row["session"])
        if "level" in entry:
            expected["level"] = level
        if entry.get("settled") is not True or any(
            type(entry.get(k)) is not int or entry[k] != v for k, v in expected.items()
        ):
            errors.append("Checkpoint ledger does not confirm settled state")
    # Merged events have unique positive sequence numbers in ascending order.
    if row["seq"] != index + 1:
        errors.append("Missing observations before settled checkpoint")

    # Rebuild the prefix so later quest flags and credits cannot change the cut.
    prefix = [e for e in events[: index + 1] if not unloaded_snapshot(e)]
    facts, _ = state_series(prefix, guide, warnings)
    validate_state(facts, prefix, errors, warnings)

    # Pausing the timer does not prevent movement or XP gains.
    xp = pos = None
    for i in range(len(events) - 1, index, -1):
        e = events[i]
        if unloaded_snapshot(e):
            continue
        if xp is None and e["kind"] in ("xp", "state"):
            d = e["data"]
            amount = total(d)
            if amount is not None:
                xp = dict(seq=e["seq"], level=d["level"], xp=d["xp"], totalXP=amount)
        if pos is None and e["kind"] in ("position", "state") and e["pos"]:
            pos = dict(seq=e["seq"], pos=e["pos"])
        if pos and xp:
            break
    return {
        "checkpoint": trigger,
        "through": row["seq"],
        "manual": marker["data"].get("manual"),
        "paused": row["paused"],
        "elapsed": row["t"],
        "seconds": row["active"],
        "state": facts["state"],
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "after": {
            "events": len(events) - index - 1,
            "elapsed": events[-1]["t"] - row["t"],
            "seconds": events[-1]["active"] - row["active"],
            "latestXP": xp,
            "latestPosition": pos,
        },
    }


def reconstruct(recording, steps, *, cfg=None):
    """Interpret counters and geometry only in the supplied model's frame."""
    with recording_context(cfg) as model:
        return _reconstruct(recording, steps, model.target)


def _reconstruct(recording, steps, target):
    guide = {(route, s["id"]): s for route, seq in steps.items() for s in seq}
    events = recording["events"]
    end = next(
        (
            e["seq"]
            for e in events
            if e["kind"] in ("level", "xp") and e["data"].get("level") == target
        ),
        None,
    )
    endpoint = None
    if end:
        endpoint = next(e for e in events if e["seq"] == end)
        # Preserve settled final observations but freeze elapsed time at the
        # level-triggering event even if UnitXP becomes readable a frame later.
        events = [
            e if e["seq"] <= end else e | {"t": endpoint["t"], "active": endpoint["active"]}
            for e in events
            if e["seq"] <= end or e["kind"] in ("xp", "level", "finish", "state", "kill", "peace")
        ]
    warnings = list(recording["warnings"])
    errors = list(recording["errors"])
    # Retain every original row in the archive. Ignore only the unloaded
    # state for derived metrics, keeping departure clocks and stale checks.
    reset = [e["seq"] for e in events if unloaded_snapshot(e)]
    if reset:
        warnings.append(f"Excluded unloaded character snapshots at departure {reset}")
        events = [e for e in events if not unloaded_snapshot(e)]
    facts, starts = state_series(events, guide, warnings)
    validate_state(facts, events, errors, warnings)
    facts.update(details(events, facts))
    visits = instructions(events, guide, starts)
    time = activity(events, visits, guide)
    samples, corridors = movement(events)
    annotate_movement(samples, guide, events)
    synthetic = bool(recording.get("synthetic")) or any(
        e["data"].get("synthetic") for e in events if e["kind"] == "session"
    )
    if synthetic:
        for corridor in corridors:
            corridor.update(synthetic=True, source="Synthetic fixture " + corridor["source"])
    travel = []
    idx = 0
    for visit in visits:
        hint = guide.get((visit["route"], visit["step"]), {})
        while idx < len(samples) and samples[idx]["seq"] < visit["startSeq"]:
            idx += 1
        j = idx
        while j < len(samples) and samples[j]["seq"] <= visit["endSeq"]:
            j += 1
        row = leg(visit, hint, [r for r in samples[idx:j] if not r["paused"]])
        if row:
            travel.append(row)
        idx = j
    combat, deaths, kills, actions = fights(events, guide, facts["xp"], warnings)
    drops = loot_trials(events, kills)
    camps = camp_views(visits, combat, deaths, samples, time["intervals"])
    if not math.isclose(sum(time["activities"].values()), events[-1]["t"], abs_tol=0.00001):
        raise ValueError("Timeline accounting failed")
    return dict(
        experiment=recording["experiment"],
        route=recording["route"],
        run=recording["run"],
        synthetic=synthetic,
        warnings=warnings,
        errors=errors,
        seconds=events[-1]["active"],
        elapsed=events[-1]["t"],
        endpoint=endpoint["id"] if endpoint else None,
        settledCheckpoint=settled_checkpoint(recording, guide),
        **facts,
        **time,
        instructions=visits,
        travel=travel,
        movement=samples,
        corridors=corridors,
        combat=combat,
        kills=deaths,
        drops=drops,
        camps=camps,
        actions=actions,
        deaths=[stamp(e) for e in events if e["kind"] == "death"],
    )


def annotate_movement(samples, guide, events):
    """Preserve ambiguity between route following, local search and ordinary motion."""
    prior = None
    seen = {}
    kills = []
    for event in events:
        if event["kind"] == "kill":
            seen[event["session"], event["seq"]] = event
        if event["kind"] == "loot":
            death = seen.get((event["session"], event["data"].get("kill")))
            if death and death.get("pos"):
                kills.append((event["active"], death))
    times = [k[0] for k in kills]
    for row in samples:
        hint = guide.get((row["route"], row["step"]), {})
        target = hint.get("pos")
        before = (prior or {}).get("pos")
        distance = yards(before, target)
        now = yards(row["pos"], target)
        prior = row
        index = bisect_left(times, row["t"])
        death = kills[index][1] if index < len(kills) and times[index] - row["t"] <= 4 else None
        context = "unclassified"
        certainty = "unknown"
        if row.get("paused"):
            context, certainty = "pause", "observed"
        elif row.get("taxi"):
            context, certainty = "transport", "observed"
        elif row.get("dead"):
            context, certainty = "corpse", "observed"
        elif row.get("speed") == 0:
            context, certainty = "stationary", "observed"
        elif row.get("combat"):
            context, certainty = "combat", "observed"
        elif not row["gap"] and now is not None and distance is not None:
            certainty = "inferred"
            if (
                death
                and death["seq"] < row["seq"]
                and (d := yards(row["pos"], death["pos"])) is not None
                and d <= 10
            ):
                context = "possible loot approach"
            elif hint.get("kind") in ("level", "objective") and now <= 50:
                context = "local search or movement between targets"
            elif now < distance:
                context = "toward destination"
            else:
                context = "detour or deviation"
        row.update(context=context, certainty=certainty)


def details(events, facts):
    """Conservative attribution of service costs, quest batches and sighting evidence."""
    money = None
    context = {}
    snapshots = {}
    services = []
    ledger = []
    sightings = {}
    batches = defaultdict(set)
    for quest in facts["quests"]:
        if quest.get("batch"):
            batches[quest["batch"]].add(quest["quest"])
    for quest in facts["quests"]:
        if quest.get("batch"):
            quest["sharedWith"] = sorted(batches[quest["batch"]] - {quest["quest"]})
    for e in events:
        d, k, t = e["data"], e["kind"], e["active"]
        if e["break"]:
            context.clear()
            snapshots.clear()
            money = None
        if k in ("merchant", "trainer"):
            if d.get("open"):
                context[k] = True
                snapshots[k] = e
            else:
                opened = snapshots.pop(k, None)
                context.pop(k, None)
                before = opened and opened["data"].get("money")
                after = d.get("money")
                services.append(
                    dict(
                        stamp(e),
                        kind=k,
                        npc=d.get("npc"),
                        before=before,
                        after=after,
                        seconds=t - opened["active"] if opened else None,
                        delta=after - before if finite(after) and finite(before) else None,
                    )
                )
        if k in ("MAIL_SHOW", "BANKFRAME_OPENED", "TRADE_SHOW", "LOOT_OPENED"):
            context[k.split("_")[0]] = True
        if k in ("MAIL_CLOSED", "BANKFRAME_CLOSED", "TRADE_CLOSED", "LOOT_CLOSED"):
            context.pop(k.split("_")[0], None)
        if k in ("money", "state", "combat", "merchant", "trainer") and finite(d.get("money")):
            after = d["money"]
            if money is None or after != money:
                ledger.append(
                    dict(
                        stamp(e),
                        kind="copper",
                        before=money,
                        after=after,
                        delta=after - money if money is not None else None,
                        context=sorted(context),
                    )
                )
            money = after
        if k == "item":
            before, after = d.get("before"), d.get("count")
            ledger.append(
                dict(
                    stamp(e),
                    kind="inventory",
                    item=d.get("item"),
                    before=before,
                    after=after,
                    delta=after - before if finite(before) and finite(after) else None,
                    context=sorted(context),
                )
            )
        if (
            k in ("sighting", "target", "mobHealth", "kill")
            and d.get("mob")
            and d.get("unit") is not None
        ):
            identity = (e["session"], d["mob"], d["unit"])
            row = sightings.setdefault(
                identity,
                dict(
                    stamp(e),
                    mob=d["mob"],
                    unit=d["unit"],
                    session=e["session"],
                    denied=None,
                    dead=None,
                    deathObserved=None,
                    world=None,
                    first=t,
                ),
            )
            row["last"] = t
            if d.get("denied") is not None:
                row["denied"] = bool(row["denied"] or d["denied"])
            if k == "kill" or d.get("dead") is True:
                row["dead"] = True
                if row["deathObserved"] is None:
                    row["deathObserved"] = t
            if row["world"] is None and all(finite(d.get(a)) for a in ("wx", "wy", "instance")):
                row["world"] = [d["instance"], d["wx"], d["wy"], d.get("wz")]
    # Co-location of two different observed units is weak evidence only.
    nearby = defaultdict(list)
    repeats = []
    for row in sightings.values():
        if not row["world"]:
            continue
        instance, x, y, z = row["world"]
        a, b = math.floor(x / 5), math.floor(y / 5)
        candidates = [
            prior
            for i in range(a - 1, a + 2)
            for j in range(b - 1, b + 2)
            for prior in nearby.get((instance, row["mob"], i, j), ())
            if prior["last"] < row["first"]
            and math.hypot(prior["world"][1] - x, prior["world"][2] - y) <= 5
            and (z is None or prior["world"][3] is None or abs(prior["world"][3] - z) <= 4)
        ]
        if candidates:
            prior = max(candidates, key=lambda s: s["last"])
            repeats.append(
                {
                    "mob": row["mob"],
                    "earlier": prior["id"],
                    "later": row["id"],
                    "betweenSightings": row["first"] - prior["last"],
                    "confidence": "co-location only",
                }
            )
        nearby[instance, row["mob"], a, b].append(row)
    return {
        "ledger": ledger,
        "services": services,
        "sightings": list(sightings.values()),
        "repeatedLocations": repeats,
    }
