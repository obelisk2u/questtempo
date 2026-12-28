"""Place requested flight master visits between complete route decisions."""

from itertools import groupby

from .model import Action, Infeasible
from .replay import replay


def schedule_flights(world, policy):
    """Minimize total replay time within the first feasible visit to each zone.

    An unlock can change the best later journey, fare, or hearth timing.
    Replaying the candidate also produces the real waypoints to and from
    the master instead of inserting a pin across a terrain barrier.
    """
    policy = tuple(policy)
    requested = world.travel.flight_nodes
    if not requested:
        return policy
    known = world.start().unlocked
    policy = tuple(a for a in policy if a.kind != "unlock" or a.key not in known)
    for name in sorted(requested.keys() - known):
        zone = world.travel.unlocks[name][0]
        positions = []

        def boundary(i, state):
            safe = not state.deadlines and not any(
                world.q[q].get("immediate") for q in state.active
            )
            positions.append((state.pos[0], i, safe and name not in state.unlocked))

        replay(world, policy, strict=True, before_action=boundary)
        unlock = Action("unlock", name)
        # The search may already have planned this discovery. If so, only
        # consider moving it earlier, keeping any ride that depends on it.
        for location, visit in groupby(positions, key=lambda p: p[0]):
            if location != zone:
                continue
            best = None
            for _, i, allowed in visit:
                if not allowed:
                    continue
                trial = policy[:i] + (unlock,) + tuple(a for a in policy[i:] if a != unlock)
                try:
                    result, _, _ = replay(world, trial, strict=True)
                except Infeasible:
                    continue
                if name in result.unlocked and (best is None or result.sec < best[0]):
                    best = result.sec, trial
            if best is not None:
                policy = best[1]
                break
    return policy
