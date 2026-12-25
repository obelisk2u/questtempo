"""Validated inputs for a single run. Relative paths belong to the profile file."""

import math
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from .model import Action, World, read
from .navigation import Navigation
from .travel import DATA, Travel

DEFAULT = DATA / "profile.json"
_current = ContextVar("recording_world", default=None)


def profile(path: str | Path = DEFAULT) -> dict:
    """Resolve a bundle once, leaving the JSON on disk unchanged."""
    path = Path(path)
    cfg = read(path)
    for key in (
        "catalogFile",
        "navigationFile",
        "character",
        "killXpTable",
        "dropTable",
        "corridorFile",
    ):
        if cfg.get(key):
            cfg[key] = str(path.parent / cfg[key])
            if not Path(cfg[key]).is_file():
                raise ValueError(f"Missing input {key} in {path.name}")
    if type(cfg.get("synthetic")) is not bool:
        raise ValueError("Declare synthetic as a boolean")
    if not 2 <= cfg["target"] <= 30 or cfg["logCapacity"] < 1:
        raise ValueError("Expected target 2–30 and positive quest capacity")
    if not 0 <= cfg["competition"] < 1:
        raise ValueError("Competition must permit respawns")
    for key in ("speed", "respawn", "nearbySpawns", "density", "combatScale", "killXpScale"):
        if not (math.isfinite(cfg[key]) and cfg[key] > 0):
            raise ValueError(f"Expected positive finite {key}")
    hero = read(cfg["character"])
    xp = hero["xp"]
    if not xp or xp[0] != 0 or len(xp) < cfg["target"] or any(x <= 0 for x in xp[1:]):
        raise ValueError("XP increments must start at zero, increase and cover the target")
    rows = catalog(cfg["catalogFile"])
    if rows.get("synthetic") is not cfg["synthetic"]:
        raise ValueError("Catalog and profile provenance disagree")
    nav = read(cfg["navigationFile"])
    transport = read(Path(cfg["navigationFile"]).parent / nav["travel"])
    for name, doc in (("Character", hero), ("Map", nav), ("Travel", transport)):
        if doc.get("synthetic") is not cfg["synthetic"]:
            raise ValueError(f"{name} and profile provenance disagree")
    count = len(nav["points"])
    if not count or len(nav["access"]) != count:
        raise ValueError("Each landmark needs one access record")
    for source, dest, distance, wet, risk, *_ in nav["edges"]:
        if not all(type(i) is int and 0 <= i < count for i in (source, dest)):
            raise ValueError("Unknown edge endpoint")
        if not all(math.isfinite(d) and d >= 0 for d in (distance, wet, risk)):
            raise ValueError("Dijkstra requires nonnegative finite edge lengths")
    if not all(type(x) is int and x > 0 for x in (cfg["target"], cfg["logCapacity"])):
        raise ValueError("Level and log capacity must be integers")
    return cfg


def override(c, patch):
    result = dict(c)
    for k, v in patch.items():
        if k not in c:
            raise ValueError(f"Unknown setting {k}")
        result[k] = c[k] | v if isinstance(v, dict) else v
    return result


@lru_cache(maxsize=6)
def _travel(old, speed, uncertainty, waypoints, corridors, file=DATA / "navigation.json"):
    if old:
        return Travel(speed, Path(file).parent / read(file)["travel"])
    return Navigation(speed, uncertainty, corridors, waypoints, file)


@lru_cache(maxsize=4)
def catalog(path=None):
    """Only expose quests whose objective and predecessor references resolve."""
    data = read(path or DATA / "catalog.json")
    quests = {int(k): q for k, q in data["quests"].items() if q["eligible"]}
    visiting, done = set(), set()

    def check(i):
        if i in done:
            return
        if i in visiting or i not in quests:
            raise ValueError(f"Unresolvable prerequisite {i}")
        visiting.add(i)
        q = quests[i]
        for pred in q["requires"]:
            check(pred)
        indices = set()
        for o in q["objectives"]:
            if o["index"] in indices or o["count"] <= 0:
                raise ValueError(f"Duplicate or empty counter on {i}")
            indices.add(o["index"])
            if o["kind"] in ("kill", "drop") and str(o["mob"]) not in data["mobs"]:
                raise ValueError(f"Missing mob on quest {i}")
            if o["kind"] == "drop" and not (o.get("item") and 0 < o.get("p", 0) <= 1):
                raise ValueError(f"Missing drop evidence on quest {i}")
        visiting.remove(i)
        done.add(i)

    for i in quests:
        check(i)
    return data


def world(cfg: dict | None = None, *, old: bool = False, waypoints: bool = False) -> World:
    c = cfg if cfg is not None else profile()
    return World(
        catalog(c["catalogFile"]),
        c,
        _travel(
            old,
            c["speed"],
            c["navigationUncertainty"],
            waypoints,
            c.get("corridorFile"),
            c["navigationFile"],
        ),
    )


def actions(rows) -> tuple[Action, ...]:
    return tuple(Action.from_json(a) for a in rows)


@contextmanager
def recording_context(cfg=None):
    """Scope map projections and XP conversion to one recording."""
    model = world(cfg)
    token = _current.set(model)
    try:
        yield model
    finally:
        _current.reset(token)


def active_world():
    model = _current.get()
    return model if model is not None else world()
