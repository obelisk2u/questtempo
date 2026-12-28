"""Local changes evaluated over the entire remaining route, including future grind gates."""

from .model import Action, Infeasible
from .replay import replay
from .search import Label, attempt, destination, distance, focus, offers, ranked_grinds

JOBS = {"accept", "work", "turnin"}
NEARBY_SECONDS = 115


def clean(w, actions):
    """Remove redundant clicks and pickups that never contribute work or a hand-in."""
    used = {a.key for a in actions if a.kind in ("work", "turnin")}
    s = w.start()
    out = []
    for a in actions:
        if s.level >= w.target:
            break
        if a.kind == "accept" and a.key not in used:
            continue
        if a.kind == "work":
            j = a.key, a.index
            if s.progress.get(j, 0) >= (a.amount or w.obj[j]["count"]):
                continue
        if a.kind == "grind" and s.level >= a.index:
            continue
        w.act(s, a)
        out.append(a)
    return tuple(out)


def before_grind(w, s, actions, k):
    """Move one nearby scheduled quest ahead of a level gate, retaining its exact work."""
    if s.deadlines or destination(w, actions[k])[0] != s.pos[0]:
        return
    # A pickup alone may be slower, even when its hand-in saves several
    # pulls. Try the complete job as one move. Stop at services, timed work
    # and map boundaries. Repeated level gates at local camps are fine.
    jobs = {}
    start = k + 1
    for j, a in enumerate(actions[start : start + 16], start):
        if a.kind not in JOBS and a.kind != "grind":
            break
        if destination(w, a)[0] != s.pos[0]:
            break
        if a.kind == "grind":
            continue
        q = w.q[a.key]
        if q.get("timeLimit") or q.get("immediate"):
            break
        indices = jobs.setdefault(a.key, [])
        indices.append(j)
        if a.kind != "turnin":
            continue
        if a.key not in s.active and not w.available(s, a.key):
            continue
        if distance(w, s.pos, destination(w, actions[indices[0]])) > NEARBY_SECONDS:
            continue
        # Moving the reward before its equip level can lose the upgrade.
        if any(w.weapons[item]["level"] > s.level for item in w.rewards.get(a.key, ())):
            continue
        job = tuple(actions[i] for i in indices)
        rest = tuple(actions[i] for i in range(k, j) if i not in indices)
        yield actions[:k] + job + rest + actions[j + 1 :]


def mutations(w, actions):
    """Destroy a job, exchange visits, or insert a nearby offer before a later grind."""
    taken = {a.key for a in actions if a.kind == "accept"}
    for q in sorted(taken):
        yield tuple(a for a in actions if a.kind not in JOBS or a.key != q)
    for k, a in enumerate(actions):
        if a.kind not in JOBS:
            yield actions[:k] + actions[k + 1 :]
        if a.kind in ("train", "shop"):
            # A fast hearth to one vendor can leave a long return journey.
            # Compare all service locations over the remaining itinerary.
            sites = w.c["trainers" if a.kind == "train" else "vendors"]
            for site in range(len(sites)):
                if site != a.key:
                    yield actions[:k] + (Action(a.kind, site),) + actions[k + 1 :]
        if k + 1 < len(actions):
            yield actions[:k] + (actions[k + 1], a) + actions[k + 2 :]
    # A chain's marginal value includes everything it unlocks one link ahead.
    label = Label(w.start())
    for k, a in enumerate(actions):
        s = label.state
        if a.kind == "grind":
            yield from before_grind(w, s, actions, k)
            # Merge or split long repeated camps when a different eligible
            # target has better XP, terrain, incidental credit or health.
            for choice in ranked_grinds(w, s)[:5]:
                if choice.key != a.key and s.level + 1 == a.index:
                    yield actions[:k] + (choice,) + actions[k + 1 :]
        if a.kind == "grind" or k == 0 or actions[k - 1].kind == "turnin":
            options = [i for i in offers(w, s) if i not in taken]
            near = lambda i, origin=s.pos: distance(w, origin, w.q[i]["start"]["pos"])
            for i in sorted(options, key=near)[:4]:
                if near(i) > NEARBY_SECONDS:
                    break
                job = focus(w, s, i)
                yield actions[:k] + job + actions[k:]
                if w.q[i].get("followups"):
                    try:
                        after = attempt(w, label, job).state
                    except Infeasible:
                        continue
                    for child in w.q[i]["followups"]:
                        if child in w.q and child not in taken and w.available(after, child):
                            yield actions[:k] + job + focus(w, after, child) + actions[k:]
                # Insert a pickup before an existing compatible camp and its
                # hand-in afterwards. The engine computes joint stopping time.
                targets = {w.obj[j]["mob"] for j in w.rows[i]} - {None}
                if targets and near(i) <= 40:
                    for l in range(k, len(actions)):
                        later = actions[l]
                        if later.kind == "work" and w.obj[later.key, later.index]["mob"] in targets:
                            yield (
                                actions[:k]
                                + job[:1]
                                + actions[k : l + 1]
                                + job[1:]
                                + actions[l + 1 :]
                            )
                            break
        label = attempt(w, label, (a,))


def refine(w, actions, passes):
    history = []
    best = clean(w, actions)
    base = replay(w, best, strict=True)[0].sec
    for _ in range(passes):
        score, chosen = base, best
        checked = valid = 0
        for trial in dict.fromkeys(mutations(w, best)):
            checked += 1
            try:
                trial = clean(w, trial)
                seconds = replay(w, trial, strict=True)[0].sec
            except Infeasible:
                continue
            valid += 1
            if seconds < score - 1e-8:
                score, chosen = seconds, trial
        history.append(
            dict(tried=checked, valid=valid, before=round(base, 2), after=round(score, 2))
        )
        if chosen == best:
            break
        best, base = chosen, score
    return best, history
