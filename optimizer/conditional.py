"""Retrospective one-action forecasts at observed boundaries. No hindsight fitting."""

from copy import copy

from .continuation import Continuation
from .model import Action, Infeasible
from .replay import requirement


def approach_seconds(nav, step, state, profile):
    """Estimate remaining travel on the frozen centerline from the observed origin.

    Avoid connecting arbitrary observations to the graph or extrapolating over
    another floor. An approach outside the corridor has no defensible estimate.
    """
    path = step.get("path")
    pos = state.get("pos")
    if not pos:
        return None
    if not path:
        direct = nav.straight(pos, step["pos"])
        return 0 if direct is not None and direct <= 20 else None
    if any(e["mode"] != "walk" for e in step["edges"]):
        return step["predictedSeconds"]
    nearest = min(
        ((nav.straight(pos, p), i) for i, p in enumerate(path) if p[0] == pos[0]), default=None
    )
    if not nearest or nearest[0] > 30:
        return None
    d, index = nearest
    lengths = [nav.straight(a, b) for a, b in zip(path, path[1:], strict=False)]
    if None in lengths or not sum(lengths):
        return step["predictedSeconds"]
    return d / profile["speed"] + step["predictedSeconds"] * sum(lengths[index:]) / sum(lengths)


def predict(base, step, state):
    """No consumption of observations after START. Rebuild partial work and live costs."""
    if not state or not step or state.get("level") is None:
        return {}
    w = copy(base)
    w.assumptions = []
    w.weapons = base.weapons.copy()
    w.rewards = type(base.rewards)(list, {k: list(v) for k, v in base.rewards.items()})
    travel = approach_seconds(w.travel, step, state, w.c)
    kind = step["kind"]
    if kind == "travel":
        return dict(seconds=travel, approach=travel)
    try:
        s = w.initialize(state)
        # This card's approach is scored separately. Do not replay all earlier
        # waypoints for a second time.
        s.pos = tuple(step["pos"])
        if kind == "level":
            a = Action("grind", step["mob"], step["level"])
        elif kind == "objective":
            a = Action("work", step["quest"], step["index"], step.get("partial") or 0, s.pos)
        elif kind in ("turnin", "accept"):
            a = Action(kind, step["quest"])
        else:
            a = Action.from_json(step["action"])
        before = s.xp
        if step.get("mode") == "equip":
            if s.weapon != step["item"]:
                w.equip(s, step["item"])
        elif requirement(w, a, s) > s.level:
            raise Infeasible("Level gate missing at observed step")
        else:
            w.act(s, a)
            if a.kind in ("turnin", "weapon") and s.weapon != state["weapon"]:
                s.sec -= w.c["equipSeconds"]
                if w.weapons[s.weapon]["type"] != w.weapons[state["weapon"]]["type"]:
                    s.sec -= min(60, 3 * s.level)
        return dict(
            seconds=s.sec + travel if travel is not None else None,
            approach=travel,
            work=s.sec,
            kills=s.pulls,
            xp=s.xp - before,
            afterCopper=s.money,
            assumptions=w.assumptions,
        )
    except (Infeasible, KeyError, TypeError, ValueError) as exc:
        return dict(approach=travel, unavailable=str(exc))


def replay_observed(analysis, forecasts):
    worlds = {k: Continuation(p["profile"]) for k, p in forecasts.items()}
    cards = {(k, s["id"]): s for k, p in forecasts.items() for s in p["steps"]}
    output = []
    for visit in analysis["instructions"]:
        v = visit
        step = cards.get((v["route"], v["step"]))
        if not step or v["status"] != "completed" or v.get("partial"):
            continue
        result = predict(worlds[v["route"]], step, v.get("state"))
        row = dict(
            route=v["route"],
            step=v["step"],
            t=v["start"],
            status=v["status"],
            observed=v["seconds"],
            original=forecasts[v["route"]]["fixed"]["instructions"][v["step"]]["duration"],
            conditional=result,
        )
        if result.get("seconds") is not None:
            row["error"] = v["seconds"] - result["seconds"]
        output.append(row)
    return output
