"""Exact reference for finite deterministic microinstances, independent of beam pruning."""

from heapq import heappop, heappush
from itertools import count

from .model import Action, Infeasible


def discrete(world, state):
    """Finite alphabet for the reference problem. No repeatable grinds or services."""
    for i in world.q:
        if world.available(state, i):
            yield Action("accept", i)
    for i in sorted(state.active):
        left = world.remaining(state, i)
        if not left:
            yield Action("turnin", i)
        for j in left:
            for pos in world.points[j]:
                yield Action("work", *j, spot=pos)


def shortest(world, actions=discrete):
    queue, seq, times = [], count(), {}
    heappush(queue, (0, next(seq), world.start(), ()))
    while queue:
        _, _, state, path = heappop(queue)
        key = state.label()
        if key in times:
            continue
        times[key] = state.sec
        if state.level >= world.target:
            return state.sec, path, len(times)
        for a in actions(world, state):
            other = state.fork()
            try:
                world.act(other, a)
            except Infeasible:
                continue
            heappush(queue, (other.sec, next(seq), other, path + (a,)))
    raise Infeasible("Unreachable XP quota with this action set")
