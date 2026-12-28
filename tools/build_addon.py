"""Stage the introduction or a locally reviewed game replay as a QuestTempo addon."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from optimizer.quest_order import plan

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


def compile_route(steps: list | dict, catalog: dict, target: int, *, local_order=False) -> str:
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
    expanded = "group" in steps[0] or steps[-1]["kind"] == "level"
    last = steps[-1]
    if last["kind"] in ("grind", "level") and last.get("until", last.get("level")) != target:
        raise ValueError("Requested target disagrees with the replay")
    # Preserve the original ordinal of every retained forecast row, even
    # when intermediate navigation, service and fallback rows disappear.
    unlocks = {}
    if local_order:
        for raw in reversed(steps):
            if raw["kind"] == "accept":
                qid = raw["quest"]
                q = catalog["quests"][str(qid)]
                for parent in q["requires"]:
                    unlocks[parent] = max(unlocks.get(parent, 0), q.get("level") or 0,
                                          unlocks.get(qid, 0))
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
                if quest.get("immediate") or quest.get("timeLimit"):
                    card["urgent"] = True
                if action == "accept":
                    if quest.get("exclusive"):
                        card["exclusive"] = [positive(i) for i in quest["exclusive"]]
                    if qid in unlocks:
                        card["unlockLevel"] = positive(unlocks[qid])
                if excluded:
                    card["readyOnly"] = True
                if raw.get("manual") or details.get("manual"):
                    card["manual"] = True
                cards.append(card)
        elif action in ("service", "travel", "level", "grind"):
            cards.append(row)
        else:
            raise ValueError(f"Unsupported action at step {group}")
    for i, row in enumerate(cards, 1):
        if row.get("mob"):
            creature = catalog.get("mobs", {}).get(str(row["mob"]), {})
            if row.get("item") and creature.get("name"):
                row["mobName"] = label(creature["name"])
            if creature.get("level"):
                upper = max(positive(v) for v in [creature["level"], *(creature.get("levels") or [])])
                row["safeLevel"] = max(row.get("safeLevel", 1), upper - 2)
        row["id"] = f"opt-{row['decision']}-{i}"
        if expanded and steps[i - 1].get("id", row["id"]) != row["id"]:
            raise ValueError("Unexpected forecast card ID")
    cards = [c for c in cards if c["kind"] in QUEST_ACTIONS]
    if not cards:
        raise ValueError("A guide needs at least one quest action")
    body = "localOrder=" + lua(local_order) + ",catalog=" + lua(quests) + ",\nroute={\n" + ",\n".join(map(lua, cards)) + "\n}"
    key = hashlib.sha256(body.encode()).hexdigest()[:16]
    return (
        "-- Local QuestTempo replay. Check data permissions before sharing.\n"
        "local _, ns = ...\n"
        f'ns.program = {{key="{key}",target={target},label="Quest plan",{body}}}\n'
    )


def compile_catalog(catalog, target, start, travel=None):
    """Build directly from reviewed quest data, without a leveling simulation."""
    reject_synthetic(catalog)
    travel = travel or {}
    reject_synthetic(travel)
    point(start)
    sizes = travel.get("sizes", {})

    def distance(a, b):
        if a[0] != b[0]:
            return 2100
        width, height = sizes.get(str(a[0]), (5000, 3300))
        return math.hypot(width * (a[1] - b[1]), height * (a[2] - b[2])) / 100

    steps = plan(catalog, start, distance=distance, target=target, maps=travel.get("maps"))
    return compile_route(steps, catalog, target, local_order=True)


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
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--steps", type=Path, help="JSON replay steps or forecast cards")
    source.add_argument("--start", nargs=3, metavar=("MAP", "X", "Y"),
                        help="Plan from a quest catalog starting at MAP and X Y percentages")
    parser.add_argument("--travel", type=Path, help="Optional local map names and sizes for --start")
    parser.add_argument("--catalog", type=Path, help="Corresponding quest catalog JSON")
    parser.add_argument("--target", type=int, help="Final player level")
    parser.add_argument("--out", type=Path, required=True, help="Parent of a new QuestTempo folder")
    args = parser.parse_args()
    if args.travel and not args.start:
        parser.error("--travel requires --start")
    route = None
    try:
        if args.steps or args.start or args.catalog or args.target is not None:
            if not (args.steps or args.start) or not args.catalog or args.target is None:
                parser.error("Supply --catalog and --target with either --start or --steps")
            catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
            if args.start:
                zone, x, y = args.start
                travel = json.loads(args.travel.read_bytes()) if args.travel else None
                route = compile_catalog(catalog, args.target, (int(zone), float(x), float(y)), travel)
            else:
                route = compile_route(json.loads(args.steps.read_bytes()), catalog, args.target)
        print(stage(args.out, route))
    except (ValueError, TypeError, OSError, KeyError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
