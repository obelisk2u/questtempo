"""Reduce five build-specific EG records plus hand-checked facts to a local model.

Network is opt-in. This reproduces the short public example, not the atlas study.
Data from Efficient Games (https://efficient.games), licensed under CC BY 4.0.
Data from the Forever guide's players (guide.wow4ever.se), licensed under CC BY 4.0.
See docs/inputs.md for measurement units, assumptions and attribution.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
from urllib.request import urlopen

REV = "ae3e0bd6a490924fc550dc2e6e4ec3224945d630"
URL = (
    f"https://raw.githubusercontent.com/JIVESCORP/eg-link-output-wowf/{REV}/"
    "data/wowf/1.60.1.71346/quests.enUS.json"
)
DIGEST = "c21b0d47195aa1f41d30a00ee151a560add947dca895c89354b545e04faea0eb"
BASE = Path(__file__).resolve().parents[1] / "examples" / "valley"
MAP = 1426
# Approximate regions from the introductory cards. Links are modeling assumptions.
POINTS = [[MAP, x, y] for x, y in ((30, 71), (29, 73), (23, 71), (21, 71), (25, 76), (26, 79))]
LINKS = ((0, 1), (0, 2), (1, 2), (2, 3), (2, 4), (4, 5))
ACTORS = {658: ("Sten Stoutarm", 0), 714: ("Talin Keeneye", 2), 786: ("Grelin Whitebeard", 4)}
CAMPS = {
    705: ("Ragged Young Wolf", 1, 1),
    708: ("Small Crag Boar", 3, 3),
    706: ("Frostmane Troll Whelp", 4, 5),
}
# id -> start, finish, planned predecessors, base payout estimate, primary mob
JOBS = {
    179: (658, 658, [], 80, 705),
    233: (658, 714, [179], 190, None),
    234: (714, 786, [233], 270, None),
    183: (714, 714, [], 250, 708),
    182: (786, 786, [], 360, 706),
}


def contact(i):
    name, point = ACTORS[i]
    return dict(id=i, name=name, pos=POINTS[point])


def normalize(rows):
    """Join by ID. Distinguish a provided parcel from an item still to collect."""
    quests = {}
    for i, (begin, end, requires, xp, mob) in JOBS.items():
        q = rows[str(i)]
        if not int(q["raceMask"], 16) & 4:
            raise ValueError(f"Ineligible race for {i}")
        jobs = []
        for obj in q.get("objectives", []):
            key = obj["objectId"]
            if obj["type"] == "item" and key == q.get("startItemId") and obj["amount"] == 1:
                continue
            drop = obj["type"] == "item" and key == 750
            if not mob or not (drop or (obj["type"] == "monster" and key == mob)):
                raise ValueError(f"Unsupported objective for {i}")
            name, _, point = CAMPS[mob]
            goal = dict(
                index=obj["storageIndex"] + 1,
                kind="drop" if drop else "kill",
                name="Wolf meat" if drop else name,
                count=obj["amount"],
                mob=mob,
                item=key if drop else None,
                pos=POINTS[point],
                spots=[],
                p=1,
            )
            if drop:
                goal.update(p=76 / 142, pSource="Forever Scout", strength=142)
            jobs.append(goal)
        if len(jobs) != int(bool(mob)):
            raise ValueError(f"Unexpected objective count for {i}")
        quests[i] = dict(
            title=q["title"],
            eligible=True,
            min=q["minLevel"],
            level=q["level"],
            start=contact(begin),
            end=contact(end),
            requires=requires,
            xp=xp,
            money=0,
            wait=0,
            objectives=jobs,
            items=[],
            followups=[j for j, r in JOBS.items() if i in r[2]],
        )
    return quests


def geometry():
    # A small directed landmark model. No elevations, walls or server paths.
    width, height = 5200, 3470
    cells = [[height * (1 - y / 100), width * (1 - x / 100), 0, 0] for _, x, y in POINTS]
    access = [dict(offset=0, choices=1, outside=False, cell=i) for i in range(len(cells))]
    links = [[i, j, round(1.18 * math.dist(cells[i], cells[j]), 3)] for i, j in LINKS]
    edges = [[a, b, d, 0, 0, 0, 0, 0, 1, []] for i, j, d in links for a, b in ((i, j), (j, i))]
    nav = dict(
        synthetic=False,
        source="Assumed outdoor links",
        travel="travel.json",
        maps={MAP: [0, 0, 0, height, width]},
        points=POINTS,
        access=access,
        cells=cells,
        edges=edges,
    )
    travel = dict(
        synthetic=False,
        maps={MAP: "Dun Morogh"},
        sizes={MAP: [width, height]},
        observations=[],
        points=POINTS,
        grid=links,
        inns={},
        unlocks={},
        regions=[],
        interiors=[],
        transit=[],
        flights=[],
        crossings=[],
        estimates=dict(
            flight_interaction=4, off_road_factor=1.18, interior_factor=1.4, short_connector=20
        ),
    )
    return nav, travel


def build(raw: bytes, folder: Path):
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Unexpected Efficient Games snapshot. No files written.")
    payload = json.loads(raw)
    if payload["meta"]["clientBuild"] != "1.60.1.71346" or payload["meta"]["product"] != "wowf":
        raise ValueError("Wrong game build")
    quests = normalize(payload["quests"])
    mobs = {
        i: dict(name=name, level=level, pos=POINTS[point], grind=True)
        for i, (name, level, point) in CAMPS.items()
    }
    c = json.loads((BASE / "profile.json").read_bytes())
    c.update(
        synthetic=False,
        start=POINTS[0],
        startInn=None,
        target=4,
        vendors=[],
        trainers=[],
        respawn=180,
        logCapacity=20,
        chargeSpell=100,
        defensiveSpell=71,
        maxMobDelta=1,
    )
    hero = {
        "synthetic": False,
        "class": "WARRIOR",
        "race": "Dwarf",
        "xp": [0, 400, 900, 1400],
        "creation": {"weapon": 0, "expectedSkills": ["axe"], "skillIDs": [44]},
        "weapons": [
            dict(
                id=0,
                name="Starting weapon",
                type="axe",
                dps=1.9,
                speed=2.5,
                verified=True,
                level=1,
                source="equipped",
            )
        ],
        "training": [],
        "food": [],
    }
    nav, travel = geometry()
    catalog = dict(
        synthetic=False,
        source=URL,
        attribution=payload["meta"]["attribution"],
        quests=quests,
        mobs=mobs,
        profile={k: c[k] for k in ("race", "class", "faction", "raceMask")},
    )
    folder.mkdir(exist_ok=False, parents=True)
    for name, data in dict(
        profile=c, catalog=catalog, warrior=hero, navigation=nav, travel=travel
    ).items():
        (folder / (name + ".json")).write_text(
            json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
    print(f"Built {len(quests)} Coldridge candidates in {folder}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--fetch", action="store_true", help="Read pinned public EG file into memory"
    )
    group.add_argument("--file", type=Path, help="Use a local copy of that file")
    parser.add_argument("--out", type=Path, default=Path("build/coldridge"))
    args = parser.parse_args()
    if args.fetch:
        with urlopen(URL, timeout=30) as stream:
            data = stream.read(8_000_000)
    else:
        data = args.file.read_bytes()
    build(data, args.out)
