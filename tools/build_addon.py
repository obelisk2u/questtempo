"""Stage the introduction or a locally reviewed game replay as a QuestTempo addon."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "addon" / "QuestTempo"
QUEST_ACTIONS = {"accept", "objective", "turnin"}


def positive(value: object, maximum: int = 2**31 - 1) -> int:
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError(f"Expected an integer in 1..{maximum}")
    return value


def label(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        raise ValueError("Expected a non-empty label of at most 1024 characters")
    return value


def point(pos: list) -> tuple[int, float, float]:
    zone, x, y = pos
    if not all(type(c) in (int, float) and 0 <= c <= 100 for c in (x, y)) or (x == y == 0):
        raise ValueError("Expected a valid position in map percentages")
    return positive(zone), round(x / 100, 7), round(y / 100, 7)


def lua(value: object) -> str:
    """Emit only data literals. Escape UI control sequences as well as Lua delimiters."""
    if isinstance(value, str):
        text = "".join(c if ord(c) >= 32 else " " for c in value)
        return json.dumps(text.replace("|", "||"), ensure_ascii=False)
    if isinstance(value, dict):
        entries = (f"[{lua(k)}]={lua(v)}" for k, v in value.items() if v is not None)
        return "{" + ",".join(entries) + "}"
    if isinstance(value, (list, tuple)):
        return "{" + ",".join(map(lua, value)) + "}"
    if value is None:
        return "nil"
    if type(value) not in (int, float, bool) or not math.isfinite(value):
        raise ValueError("Not a scalar")
    return json.dumps(value, allow_nan=False)


def reject_synthetic(obj: object) -> None:
    if isinstance(obj, dict):
        if obj.get("synthetic") is True:
            raise ValueError("Synthetic worlds and replays must stay offline")
        for v in obj.values():
            reject_synthetic(v)
    elif isinstance(obj, list):
        for v in obj:
            reject_synthetic(v)


def objective_spec(quest: dict) -> dict:
    rows = {}
    for o in quest["objectives"]:
        index = positive(o["index"], 32)
        if index in rows:
            raise ValueError("Duplicate objective index")
        kind = {"drop": "item", "kill": "monster"}.get(o["kind"], o["kind"])
        ref = o.get("item") or o.get("mob")
        rows[index] = [label(kind), positive(ref) if ref else None, positive(o["count"])]
    return rows


def guard_quest(card: dict, quest: dict, details: dict) -> None:
    """Rebuild the solo floor even when staging an older or raw replay."""
    if card["kind"] == "turnin":
        return
    levels = quest.get("level"), details.get("questLevel")
    nominal = max((positive(v) for v in levels if v not in (None, 0, -1)), default=0)
    card["safeLevel"] = max(card["level"], nominal - 2, positive(details.get("safeLevel", 1)))
    if nominal:
        card["questLevel"] = nominal
    else:
        card["manual"] = True
        card["warning"] = (
            "Quest level unknown. Check the color manually. Avoid orange or red quests. "
            + card.get("warning", "")
        ).strip()


def quest_card(row: dict, quest: dict, index: int | None, count: int | None) -> dict:
    row.update(
        requires=[positive(q) for q in quest["requires"]],
        level=positive(quest["min"]),
        title=label(quest["title"]),
    )
    if row["kind"] != "objective":
        npc = quest["start" if row["kind"] == "accept" else "end"]
        obj = npc.get("kind") in ("object", "objects", "gameobject")
        actor = positive(npc["id"]) if npc.get("id") and not obj else None
        row.update(
            name=label(npc["name"]),
            npc=actor,
            object=obj,
            manual=not actor
            or bool(quest.get("cost") or quest.get("timeLimit") or quest.get("manual")),
            timeLimit=quest.get("timeLimit") or None,
        )
        warnings = []
        if row["timeLimit"] is not None:
            warnings.append(f"Time limit {positive(row['timeLimit'])} seconds.")
        if quest.get("cost"):
            warnings.append(f"Reserve {positive(quest['cost'])} copper.")
        if quest.get("check") and row["kind"] == "accept":
            warnings.append(label(quest["check"]))
        if warnings:
            row["warning"] = " ".join(warnings)
        return row
    positive(index, 32)
    goal = next((o for o in quest["objectives"] if o["index"] == index), None)
    if goal is None:
        raise ValueError("No matching quest objective")
    positive(count, goal["count"])
    spots = [point(p) for p in goal.get("spots", [])]
    row.update(
        index=index,
        mapLabel=label(goal.get("name") or quest["title"]),
        mob=positive(goal["mob"]) if goal.get("mob") else None,
        item=positive(goal["item"]) if goal.get("item") else None,
        partial=count if count < goal["count"] else None,
        spots=[[x, y] for zone, x, y in spots if zone == row["map"]],
    )
    return row


def compile_route(steps: list | dict, catalog: dict, target: int) -> str:
    """Keep card IDs aligned with forecast.expanded_cards and drop non-guide fields."""
    reject_synthetic(steps)
    reject_synthetic(catalog)
    if isinstance(steps, dict):
        if steps.get("target", target) != target:
            raise ValueError("Requested target disagrees with the replay")
        steps = steps.get("cards") or steps["steps"]
    if positive(target, 30) < 2 or not isinstance(steps, list) or not steps:
        raise ValueError("Expected a replay ending at level 2 through 30")
    profile = catalog.get("profile", {})
    for field, expected in (("race", "DWARF"), ("class", "WARRIOR")):
        if str(profile.get(field, expected)).upper() != expected:
            raise ValueError("Only the Dwarf Warrior profile is supported")
    expanded = steps[-1]["kind"] == "level"
    cards, quests = [], {}
    for group, raw in enumerate(steps, 1):
        zone, x, y = point(raw["pos"])
        action = raw["kind"]
        details = raw if expanded else raw.get("metadata", {})
        if action != "turnin" and (details.get("mob") == 1117 or raw.get("mob") == 1117):
            raise ValueError("The solo route excludes Rockjaw Bonesnappers")
        row = dict(
            decision=positive(raw["decision"]),
            group=positive(raw["group"]) if expanded else group,
            kind=action,
            text=label(raw["text"]),
            area=label(raw.get("area") or f"Map {zone}"),
            map=zone,
            x=x,
            y=y,
            unverified=True,
        )
        if action in QUEST_ACTIONS:
            if action == "objective":
                goals = (
                    [[raw["quest"], raw["index"], raw["need"]]] if expanded else raw["goals"]
                )
                if not goals:
                    raise ValueError("An objective requires a quest and counter")
            else:
                goals = [[raw["quest"], None, None]]
            for qid, index, count in goals:
                quest = catalog["quests"][str(positive(qid))]
                excluded = qid == 433 or any(
                    o.get("mob") == 1117 for o in quest["objectives"]
                )
                if excluded and action != "turnin":
                    raise ValueError("The solo route excludes The Public Servant and its hunt")
                if quest.get("eligible") is False and not excluded:
                    raise ValueError("An ineligible quest appears in the replay")
                quests[qid] = dict(objectives=objective_spec(quest))
                card = quest_card(dict(row, quest=qid), quest, index, count)
                guard_quest(card, quest, details)
                if excluded:
                    card["readyOnly"] = True
                if raw.get("manual") or details.get("manual"):
                    card["manual"] = True
                cards.append(card)
        elif action in ("service", "travel"):
            row["title"] = "Planned stop" if action == "service" else "Travel"
            row["radius"] = 20
            for field in ("item", "quantity"):
                if details.get(field):
                    row[field] = positive(details[field])
            if details.get("mode"):
                row["mode"] = label(details["mode"])
            if "flightNode" in details:
                if action != "service" or row.get("mode") != "flight":
                    raise ValueError("A flight node must belong to a flight master service")
                row.update(
                    flightNode=positive(details["flightNode"]),
                    manual=True,
                    title="Learn the flight path",
                )
            if details.get("spells"):
                row["spells"] = [positive(i) for i in details["spells"]]
            cards.append(row)
        elif action == ("level" if expanded else "grind"):
            level = positive(raw["level" if expanded else "until"], target)
            row.update(kind="level", level=level, title=f"Reach level {level}")
            mob = details.get("mob") or raw.get("mob")
            if mob:
                row["mob"] = positive(mob)
                if details.get("safeLevel"):
                    row["safeLevel"] = positive(details["safeLevel"])
            cards.append(row)
        else:
            raise ValueError(f"Unsupported action at step {group}")
    if cards[-1]["kind"] != "level" or cards[-1]["level"] != target:
        raise ValueError("The last step must be a fallback hunt to the target level")
    for i, row in enumerate(cards, 1):
        if row.get("mob"):
            creature = catalog.get("mobs", {}).get(str(row["mob"]), {})
            if creature.get("level"):
                upper = max(positive(v) for v in [creature["level"], *(creature.get("levels") or [])])
                row["safeLevel"] = max(row.get("safeLevel", 1), upper - 2)
        row["id"] = f"opt-{row['decision']}-{i}"
        if expanded and steps[i - 1].get("id", row["id"]) != row["id"]:
            raise ValueError("Unexpected forecast card ID")
    body = "catalog=" + lua(quests) + ",\nroute={\n" + ",\n".join(map(lua, cards)) + "\n}"
    key = hashlib.sha256(body.encode()).hexdigest()[:16]
    return (
        "-- Local QuestTempo replay. Check data permissions before sharing.\n"
        "local _, ns = ...\n"
        f'ns.program = {{key="{key}",target={target},label="Generated route",{body}}}\n'
    )


def stage(output: Path, route: str | None = None) -> Path:
    """Copy only manifest files. Never merge into an existing directory."""
    toc = SOURCE / "QuestTempo.toc"
    names = [toc.name, "Bindings.xml", "Credits.txt"]
    names.extend(
        line for line in toc.read_text(encoding="utf-8").splitlines() if line.endswith(".lua")
    )
    if any(Path(name).name != name or not (SOURCE / name).is_file() for name in names):
        raise ValueError("Invalid package manifest")
    root = output / SOURCE.name
    root.mkdir(parents=True)
    for name in names:
        if route and name == "Route.lua":
            (root / name).write_text(route, encoding="utf-8")
        else:
            shutil.copyfile(SOURCE / name, root / name)
    return root


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=Path, help="JSON replay steps or forecast cards")
    parser.add_argument("--catalog", type=Path, help="Corresponding quest catalog JSON")
    parser.add_argument("--target", type=int, help="Final player level")
    parser.add_argument("--out", type=Path, required=True, help="Parent of a new QuestTempo folder")
    args = parser.parse_args()
    inputs = [args.steps, args.catalog, args.target]
    if any(i is not None for i in inputs) and None in inputs:
        parser.error("Supply --steps, --catalog and --target together")
    route = None
    try:
        if args.steps:
            route = compile_route(
                json.loads(args.steps.read_text(encoding="utf-8")),
                json.loads(args.catalog.read_text(encoding="utf-8")),
                args.target,
            )
        print(stage(args.out, route))
    except (ValueError, TypeError, OSError, KeyError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
