"""Paired percentile bootstrap for retained results from robust.evaluate."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping

from .robust import cvar

_METRICS = ("mean", "p90", "cvar90")


def _statistics(seconds: list[float]) -> tuple[float, float, float]:
    """Pooled statistics, including fractional weight at the CVaR boundary."""
    values = sorted(seconds)
    n = len(values)
    return math.fsum(values) / n, values[math.ceil(0.9 * n) - 1], cvar(values)


def _layout(row: Mapping) -> tuple[int, int]:
    n = row.get("samples")
    worlds, repeats = row.get("worlds", n), row.get("repeats", 1)
    if any(type(v) is not int for v in (n, worlds, repeats)):
        raise ValueError("Missing or invalid policy sample counts")
    if worlds < 2 or repeats < 1 or worlds * repeats != n:
        raise ValueError("Need at least two independent blocks with equal replication")
    values = row.get("seconds")
    if not isinstance(values, list) or len(values) != n:
        raise ValueError("Expected all replay times from evaluate(..., retain=True)")
    if any(type(t) not in (int, float) or not math.isfinite(t) or t < 0 for t in values):
        raise ValueError("Expected finite nonnegative replay times")
    return worlds, repeats


def paired(
    results: Mapping[str, Mapping],
    reference: str = "beam",
    *,
    samples: int = 1000,
    seed: int = 721700,
) -> dict:
    """Estimate differences in seconds, alternative minus reference.

    Evaluate every policy on the same ordered seeds before calling. Dimensions
    can be checked here, but summary records cannot verify the seed alignment.
    Each draw selects whole worlds with replacement and shares those indices
    across policies. For fixed parameters each independent run is a block.
    Report pointwise Monte Carlo intervals conditional on the fitted model.
    """
    if reference not in results or len(results) < 2:
        raise ValueError("Need a reference and at least one alternative policy")
    if type(samples) is not int or samples < 40:
        raise ValueError("Use at least 40 resamples for the 2.5% and 97.5% percentiles")
    layouts = {_layout(r) for r in results.values()}
    if len(layouts) != 1:
        raise ValueError("All policies must share the same number of blocks and repeats")
    blocks, repeats = layouts.pop()
    columns = {key: r["seconds"] for key, r in results.items()}
    observed = {key: _statistics(v) for key, v in columns.items()}
    effects = {k: [[] for _ in _METRICS] for k in columns if k != reference}
    rng = random.Random(seed)
    for _ in range(samples):
        draw = rng.choices(range(blocks), k=blocks)
        indices = [i * repeats + j for i in draw for j in range(repeats)]
        # Take differences of policy statistics after recomputing each tail.
        resampled = {k: _statistics([values[i] for i in indices]) for k, values in columns.items()}
        for k, stats in effects.items():
            for i, values in enumerate(stats):
                values.append(resampled[k][i] - resampled[reference][i])

    comparisons = {}
    for key, stats in effects.items():
        comparisons[key] = {}
        for i, metric in enumerate(_METRICS):
            values = sorted(stats[i])
            comparisons[key][metric] = {
                "change": round(observed[key][i] - observed[reference][i], 3),
                "low": round(values[math.ceil(0.025 * samples) - 1], 3),
                "high": round(values[math.ceil(0.975 * samples) - 1], 3),
            }
    return {
        "reference": reference,
        "unit": "seconds",
        "direction": "alternative minus reference",
        "confidence": 0.95,
        "bootstrap": samples,
        "seed": seed,
        "blocks": blocks,
        "repeats": repeats,
        "comparisons": comparisons,
    }
