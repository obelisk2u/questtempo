"""Joint kill and collection stopping times, in eligible pulls."""

import math
from functools import lru_cache


@lru_cache(maxsize=4096)
def expected(kills, drops):
    """drops is a tuple of (successes needed, probability) per independent item."""
    if kills < 0 or any(r < 0 or not 0 < p <= 1 for r, p in drops):
        raise ValueError("Invalid kill count or drop requirement")
    if not drops:
        return float(kills)
    if len(drops) == 1 and kills <= drops[0][0]:
        r, p = drops[0]
        return r / p
    # Maintain Pr(Bin(n,p)=j) for 0 <= j < r. Stop when even the
    # sum of the remaining expected waiting times is negligible.
    masses = [[1.0] + [0.0] * (r - 1) if r else [] for r, p in drops]
    n, mean = 0, 0.0
    while True:
        if n >= kills:
            residual = sum(
                sum((len(m) - j) * x for j, x in enumerate(m)) / p
                for m, (_, p) in zip(masses, drops)
            )
            if residual < 1e-8:
                return mean
            mean += 1 - math.prod(max(0.0, 1 - sum(m)) for m in masses)
        else:
            mean += 1
        for m, (_, p) in zip(masses, drops):
            for j in range(len(m) - 1, -1, -1):
                m[j] = m[j] * (1 - p) + (m[j - 1] * p if j else 0)
        n += 1


def sample(kills, drops, rng, stops=None):
    """Sum independent geometric waits for each item, sharing all eligible pulls."""
    n = kills
    for r, p in drops:
        if not 0 < p <= 1:
            raise ValueError("Invalid drop probability")
        count = r
        if p < 1:
            log_miss = math.log1p(-p)
            count += sum(int(math.log1p(-rng.random()) / log_miss) for _ in range(r))
        if stops is not None:
            stops.append(count)
        n = max(n, count)
    return n
