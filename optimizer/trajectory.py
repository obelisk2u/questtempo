"""Directed, gap-aware movement evidence and matching against frozen guide legs."""

from __future__ import annotations

import math
import statistics as st
from collections import Counter
from itertools import pairwise

from .inputs import active_world
from .recording import finite


def nav():
    return active_world().travel


def yards(a, b):
    if not a or not b or a[0] not in nav().frames or b[0] not in nav().frames:
        return None
    return nav().straight(a, b)


def step_distance(a, b):
    """Screen the interval into b, returning a distance and reason if unusable."""
    dt = b["t"] - a["t"]
    p, q = a["pos"], b["pos"]
    if not p or not q or p[0] != q[0] or a.get("instance") != b.get("instance"):
        return None, "coordinates or frame changed"
    if a.get("taxi") or b.get("taxi") or a.get("mode") in ("flight", "transport", "taxi"):
        return None, "transport"
    d = yards(p, q)
    if d is None:
        return None, "unknown map"
    if dt == 0 and d == 0:
        return 0.0, None
    measured = [r["speed"] for r in (a, b) if finite(r["speed"]) and r["speed"] >= 0]
    if not 0 < dt <= 1.5 and not (
        0 < dt <= 12 and d < 0.15 and len(measured) == 2 and max(measured) == 0
    ):
        return None, "sampling gap"
    if d > min(18, max(measured + [7])) * dt * 1.45 + 0.65:
        return None, "discontinuity"
    if all(finite(r.get(k)) for r in (a, b) for k in ("wx", "wy")):
        ground = math.hypot(b["wx"] - a["wx"], b["wy"] - a["wy"])
        if abs(ground - d) > max(2, 0.4 * d):
            return None, "inconsistent world coordinates"
    if all(finite(r.get("wz")) for r in (a, b)) and abs(a["wz"] - b["wz"]) > max(3, dt * 12):
        return None, "vertical discontinuity"
    return d, None


def movement(events):
    samples = []
    corridors = []
    batch = []

    def finish():
        if len(batch) >= 8 and batch[-1]["t"] - batch[0]["t"] >= 3:
            start, end = batch[0], batch[-1]
            if yards(start["pos"], end["pos"]) >= 8:
                corridors.append(
                    {
                        "source": f"{start['id']} to {end['id']}",
                        "start": start["t"],
                        "end": end["t"],
                        "points": [s["pos"] for s in batch],
                        "seconds": end["t"] - start["t"],
                        "direction": "forward",
                        "review": True,
                        "route": start["route"],
                        "step": start["step"],
                    }
                )
        batch.clear()

    previous = None
    for e in events:
        k = e["kind"]
        if e["break"] or k in (
            "pause",
            "resume",
            "zone",
            "leave",
            "enter",
            "death",
            "revived",
            "logout",
        ):
            previous = None
            finish()
        elif k == "combat":
            finish()
        if k != "position":
            continue
        d = e["data"]
        row = {
            k: d.get(k)
            for k in (
                "mode",
                "combat",
                "dead",
                "afk",
                "mounted",
                "swim",
                "fall",
                "taxi",
                "indoor",
                "speed",
                "hp",
                "rage",
                "wx",
                "wy",
                "wz",
                "instance",
                "facing",
            )
        }
        row.update(
            id=e["id"],
            seq=e["seq"],
            step=e["step"],
            route=e["route"],
            t=e["active"],
            pos=e["pos"],
            paused=e["paused"],
        )
        if previous and not e["paused"]:
            distance, reason = step_distance(previous, row)
        else:
            distance, reason = None, "start or boundary"
        row.update(distance=distance, gap=reason, dt=row["t"] - previous["t"] if previous else None)
        samples.append(row)
        clean = (
            not e["paused"]
            and row["pos"]
            and row["mode"] in ("foot", "walk", "run")
            and all(
                row[k] is False
                for k in ("combat", "dead", "afk", "fall", "swim", "taxi", "mounted")
            )
            and finite(row["speed"])
            and 0 < row["speed"] <= 10
        )
        if not clean or (
            batch
            and (
                distance is None
                or distance < 0.05
                or row["dt"] > 1
                or row["dt"] < 0.05
                or row["step"] != previous["step"]
                or row["route"] != previous["route"]
            )
        ):
            finish()
        if clean:
            if batch and row["t"] - batch[0]["t"] > 30:
                last = batch[-1]
                finish()
                batch.append(last)
            batch.append(row)
        previous = None if e["paused"] else row
    finish()
    return samples, corridors


def geometry(step):
    lines = []
    along = 0
    edges = step.get("edges") or [{"path": step.get("path", [])}]
    for i, edge in enumerate(edges):
        path = edge.get("path") or []
        for a, b in pairwise(path):
            if a[0] != b[0] or a[0] not in nav().frames:
                continue
            x, y = nav().world(a)
            u, v = nav().world(b)
            length = math.hypot(u - x, v - y)
            if length:
                lines.append((i, a[0], x, y, u - x, v - y, length, along))
                along += length
    return lines


def project(point, lines):
    if not point or point[0] not in nav().frames:
        return None
    x, y = nav().world(point)
    nearest = None
    for i, m, a, b, u, v, length, along in lines:
        if point[0] != m:
            continue
        f = max(0, min(1, ((x - a) * u + (y - b) * v) / length**2))
        row = (math.hypot(x - a - f * u, y - b - f * v), i, along + length * f)
        if nearest is None or row < nearest:
            nearest = row
    return nearest


def leg(visit, step, samples):
    """Measure up to first observed arrival within radius or the end of a travel task."""
    path = step.get("path") or []
    destination = step.get("pos") or visit["pos"]
    if not path and visit["kind"] != "travel":
        return None
    if visit["status"] == "skipped":
        return None
    radius = step.get("radius") or 8
    # Forced samples around progress and combat events can share a clock
    # tick. Keep one status without drawing a zero-time path.
    samples = [
        r
        for i, r in enumerate(samples)
        if not i or r["t"] != samples[i - 1]["t"] or r["pos"] != samples[i - 1]["pos"]
    ]
    if visit["kind"] != "travel":
        close = [
            (i, d)
            for i, row in enumerate(samples)
            if (d := yards(row["pos"], destination)) is not None and d <= radius
        ]
        end = next((i for i, d in close if d <= 0.5 or samples[i].get("speed") == 0), None)
        if end is None and close:
            end = close[0][0]
        if end is not None:
            samples = samples[: end + 1]
    groups = []
    rates = []
    labels = Counter()
    distances = []
    projected = []
    lines = geometry(step)
    edges = [
        {
            "a": edge.get("a"),
            "b": edge.get("b"),
            "confidence": edge.get("confidence"),
            "predictedSeconds": edge.get("seconds"),
            "predictedDistance": edge.get("yards"),
            "samples": 0,
            "seconds": 0.0,
            "distance": 0.0,
            "deviation": [],
        }
        for edge in step.get("edges") or []
    ]
    missing = 0
    previous = None
    mode = Counter()
    for i, row in enumerate(samples):
        if row["mode"]:
            mode[row["mode"]] += 1
        if row["pos"] and (not i or row["gap"] or not groups):
            groups.append([])
        if row["pos"]:
            groups[-1].append(row["pos"])
        if i and row["gap"]:
            missing += 1
        marker = project(row["pos"], lines)
        if marker:
            projected.append(marker[0])
        if i and row["distance"] is not None:
            d, dt = row["distance"], row["dt"]
            distances.append(d)
            moving = d >= 0.15 or (finite(row["speed"]) and row["speed"] > 0)
            labels["moving" if moving else "stationary"] += dt
            if row["combat"]:
                labels["combat"] += dt
            if moving and row["speed"] and row["speed"] > 0:
                rates.append(row["speed"])
            if marker:
                if previous and moving and marker[0] > 8 and marker[0] > previous[0] + 0.1:
                    labels["diverging"] += dt
                if previous and moving and previous[0] > 8 and marker[0] < previous[0] - 0.1:
                    labels["correcting"] += dt
                if marker[1] < len(edges):
                    edge = edges[marker[1]]
                    edge["samples"] += 1
                    edge["seconds"] += dt
                    edge["distance"] += d
                    edge["deviation"].append(marker[0])
        previous = marker
    for edge in edges:
        dev = edge.pop("deviation")
        edge["crossTrack"] = st.mean(dev) if dev else None
        if not dev:
            edge.update(seconds=None, distance=None)
    direct = yards(samples[0]["pos"], samples[-1]["pos"]) if len(samples) > 1 else None
    planned = yards(path[0], path[-1]) if path else None
    total = sum(distances) if distances else None
    predicted = step.get("predictedDistance")
    end = samples[-1]["t"] if samples and visit["kind"] != "travel" else visit["end"]
    start = visit["start"]
    seconds = end - start if visit["kind"] == "travel" or len(samples) > 1 else None
    coverage = sum(labels[k] for k in ("moving", "stationary")) / seconds if seconds else None
    complete = bool(
        coverage
        and coverage >= 0.9
        and not missing
        and len(samples) > 1
        and visit["status"] == "completed"
        and not visit.get("partial")
        and all(r["pos"] for r in samples)
    )
    return {
        "id": visit["id"],
        "step": visit["step"],
        "route": visit["route"],
        "decision": visit["decision"],
        "mode": mode.most_common(1)[0][0] if mode else None,
        "start": start,
        "end": end,
        "seconds": seconds,
        "map": destination[0] if destination else None,
        "moving": labels["moving"] if distances else None,
        "stationary": labels["stationary"] if distances else None,
        "combat": labels["combat"]
        if distances and any(s["combat"] is not None for s in samples)
        else None,
        "distance": total,
        "direct": direct,
        "path": max(groups, key=len, default=[]),
        "segments": groups,
        "predictedPath": path,
        "predictedSeconds": step.get("predictedSeconds"),
        "predictedDistance": predicted,
        "detour": total / direct if direct and complete else None,
        "predictedDetour": predicted / planned if planned and predicted else None,
        "crossTrack": st.mean(projected) if projected else None,
        "maxCrossTrack": max(projected, default=None),
        "correctionSeconds": labels["correcting"] if distances and projected else None,
        "divergenceSeconds": labels["diverging"] if distances and projected else None,
        "speed": st.median(rates) if rates else None,
        "speeds": rates,
        "edges": edges,
        "missingLinks": missing,
        "coverage": coverage,
        "complete": complete,
        "confidence": "inferred" if complete else "partial",
    }
