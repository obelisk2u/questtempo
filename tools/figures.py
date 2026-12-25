"""Render the QuestTempo study plates from public aggregates with Python alone."""

import argparse
import json
import math
from html import escape
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
PAPER, INK, MUTED, GRID = "#fbf9f3", "#193a38", "#506864", "#d3dcd5"
TEAL, RUST, BLUE, AMBER, PLUM = "#176956", "#af4a27", "#4865a1", "#94611c", "#795685"
TINT = "#dcebe3"


def xy(points):
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in points)


def scale(a, b, x, y):
    return lambda v: x + (y - x) * (v - a) / (b - a)


class Plate:
    """Small SVG drawing surface with fixed type scale and explicit background."""

    def __init__(self, number, topic, title, subtitle, height=615):
        self.h = height
        self.parts = [
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="{height}" '
                f'viewBox="0 0 1120 {height}" role="img" aria-labelledby="title desc">'
            ),
            f'<title id="title">{escape(title)}</title><desc id="desc">{escape(subtitle)}</desc>',
            '<g font-family="Arial, Helvetica, sans-serif" stroke-linejoin="round" stroke-linecap="round">',
        ]
        self.rect(0, 0, 1120, height, PAPER)
        self.rect(0, 0, 1120, 6, TEAL)
        self.text(44, 40, "QUESTTEMPO   /   " + topic.upper(), 15, TEAL, bold=True, spaced=True)
        self.text(1076, 40, f"FIG.  {number:02}", 15, MUTED, "end", True, spaced=True)
        self.text(42, 87, title, 38, bold=True, serif=True)
        self.text(44, 120, subtitle, 19, MUTED)

    def text(
        self, x, y, label, size=18, color=INK, anchor="start", bold=False, serif=False, spaced=False
    ):
        style = ' font-weight="bold"' if bold else ""
        if serif:
            style += ' font-family="Georgia, Times New Roman, serif"'
        if spaced:
            style += ' letter-spacing="1.6"'
        self.parts.append(
            f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" text-anchor="{anchor}" '
            f'fill="{color}"{style}>{escape(str(label))}</text>'
        )

    def rect(self, x, y, w, h, color, r=0):
        self.parts.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{r}" fill="{color}"/>'
        )

    def line(self, x, y, u, v, color=GRID, width=1.3, dash=""):
        self.path([(x, y), (u, v)], color, width, dash)

    def path(self, points, color, width=2, dash=""):
        style = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<polyline points="{xy(points)}" fill="none" stroke="{color}" stroke-width="{width}"{style}/>'
        )

    def fill(self, points, color):
        self.parts.append(f'<polygon points="{xy(points)}" fill="{color}"/>')

    def dot(self, x, y, color, r=6, stroke=PAPER):
        self.parts.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{color}" stroke="{stroke}" stroke-width="1.8"/>'
        )

    def arrow(self, x, y, u, v, color=TEAL, radius=8):
        angle = math.atan2(v - y, u - x)
        dx, dy = radius * math.cos(angle), radius * math.sin(angle)
        self.fill([(u + dx, v + dy), (u - dx + dy, v - dy - dx), (u - dx - dy, v - dy + dx)], color)

    def legend(self, x, y, color, label, dash=""):
        self.line(x, y, x + 30, y, color, 4, dash)
        self.text(x + 42, y + 6, label, 17, bold=True)

    def finish(self, note):
        self.line(44, self.h - 59, 1076, self.h - 59)
        self.text(44, self.h - 24, note, 16, MUTED)
        return "\n".join(self.parts + ["</g>", "</svg>", ""])


def architecture():
    c = Plate(
        1,
        "Architecture",
        "From world data to the next decision",
        "Offline search generates an ordered policy. A player follows the guide and can record what happened.",
        645,
    )
    stages = [
        ("Inputs", "Quest and map data", "Optional local telemetry"),
        ("Estimation", "Resolve requirements", "Fit player parameters"),
        ("Simulation", "World and character", "Travel, combat, camps"),
        ("Search", "Generate actions", "Beam and local search"),
        ("Evaluation", "Replay candidates", "Compare means and tails"),
        ("Guide", "Load generated steps", "Display goals in game"),
        ("Play", "Player chooses actions", "Log events if enabled"),
        ("Recalibration", "Recover saved state", "Update remaining costs"),
    ]
    for i, (stage, first, second) in enumerate(stages):
        x, y = 44 + (i if i < 4 else 7 - i) * 266, 158 if i < 4 else 360
        accent, shade = (PLUM, "#efe8ef") if i in (5, 6) else (TEAL, TINT)
        c.rect(x, y, 234, 145, shade, 10)
        c.text(
            x + 16,
            y + 31,
            f"{i + 1:02}    " + ("IN GAME" if i in (5, 6) else "OFFLINE"),
            14,
            accent,
            bold=True,
            spaced=True,
        )
        c.text(x + 16, y + 67, stage, 23, INK, bold=True)
        c.text(x + 16, y + 99, first, 17, INK)
        c.text(x + 16, y + 124, second, 17, INK)
        if i not in (3, 7):
            a, b = (x + 239, x + 255) if i < 4 else (x - 5, x - 21)
            c.line(a, y + 72, b, y + 72, INK, 2)
            c.arrow(a, y + 72, b, y + 72, INK, 6)
    c.line(959, 312, 959, 343, INK, 2)
    c.arrow(959, 312, 959, 344, INK, 7)
    c.path([(161, 351), (161, 332), (427, 332), (427, 316)], TEAL, 2, "6 4")
    c.arrow(427, 332, 427, 316, TEAL, 6)
    c.text(
        44,
        552,
        "At a checkpoint, evaluate a replacement against continuing the current policy from the same state.",
        19,
        TEAL,
        bold=True,
    )
    return c.finish(
        "Replanning runs outside the game. The guide displays instructions and leaves movement and combat to the player."
    )


def strategies(d):
    c = Plate(
        5,
        "Simulation   /   Levels 1–20",
        "Eight policies across two sets of assumptions",
        "Mean completion time in minutes. All eight policies face the same model within each column.",
        665,
    )
    x = scale(500, 1000, 260, 861)
    c.legend(252, 162, TEAL, "Fixed parameters")
    c.legend(526, 162, RUST, "Varying parameters")
    for i, color, label in [(952, TEAL, "Fixed"), (1076, RUST, "Varying")]:
        c.text(i, 168, label, 17, color, "end", True)
    for t in range(500, 1001, 100):
        c.line(x(t), 185, x(t), 548)
        c.text(x(t), 579, f"{t:,}", 17, MUTED, "middle")
    for j, r in enumerate(d["strategies"]):
        a, b, y = r["fixed"]["mean"], r["varying"]["mean"], 208 + j * 45
        c.text(44, y + 6, r["name"], 19, INK, bold=r["id"] == "original")
        c.line(x(a), y, x(b), y, "#97aca2", 4)
        c.dot(x(a), y, TEAL, 8)
        c.rect(x(b) - 7, y - 7, 14, 14, RUST, 2)
        c.text(952, y + 6, f"{a:.1f}", 19, TEAL, "end", True)
        c.text(1076, y + 6, f"{b:.1f}", 19, RUST, "end", True)
    return c.finish(
        "1,024 runs per fixed policy. Varying parameters use 200 worlds × 5 runs. Lines connect the two means."
    )


def allocation(d):
    c = Plate(
        6,
        "Simulation   /   Levels 1–20",
        "Shorter journeys offset more time in combat",
        "Mean minutes per run with fixed parameters. Both policies must earn the full XP quota.",
        631,
    )
    rows = [next(s for s in d["strategies"] if s["id"] == k) for k in ("manual", "original")]
    categories = [
        ("Travel", "travel"),
        ("Fighting", "fighting"),
        ("Recovery", "recovering"),
        ("Waiting", "waiting"),
        ("Loot", "loot"),
        ("Interaction", "interaction"),
        ("Gathering", "gathering"),
        ("Corpse runs", "corpse"),
    ]
    x = scale(0, 400, 213, 810)
    for t in range(0, 401, 100):
        c.line(x(t), 182, x(t), 550)
        c.text(x(t), 167, t, 17, MUTED, "middle")
    for i, color in enumerate((BLUE, TEAL)):
        c.text(948 + 128 * i, 167, ("Authored", "Incumbent")[i], 17, color, "end", True)
    for j, (name, k) in enumerate(categories):
        y = 207 + j * 46
        c.text(44, y + 6, name, 19)
        for i, (r, color) in enumerate(zip(rows, (BLUE, TEAL))):
            v = r["fixed"]["allocation"][k]
            c.rect(x(0), y - 13 + i * 15, x(v) - x(0), 11, color, 2)
            c.text(948 + 128 * i, y + 6, f"{v:.1f}", 19, color, "end", True)
    return c.finish(
        "1,024 simulations per policy. Waiting includes target acquisition and respawn delays. Totals may differ by rounding."
    )


def sensitivity(d):
    c = Plate(
        7,
        "Paired simulations   /   Levels 6–30",
        "Camp assumptions move the forecast by hours",
        "Change in mean minutes from the reference policy under one perturbation at a time.",
        677,
    )
    x = scale(-150, 175, 381, 966)
    rows = sorted(d["sensitivity"], key=lambda r: -r["delta"])
    for t in range(-150, 151, 50):
        c.line(x(t), 194, x(t), 571, INK if not t else GRID, 2 if not t else 1.3)
        c.text(x(t), 600, f"{t:+d}" if t else "0", 17, MUTED, "middle")
    c.text(381, 170, "Faster", 18, TEAL, bold=True)
    c.text(964, 170, "Slower", 18, RUST, "end", True)
    c.text(1076, 170, "Minutes", 17, MUTED, "end")
    for j, r in enumerate(rows):
        y, v = 219 + j * 47, r["delta"]
        color = TEAL if v < 0 else RUST
        c.text(44, y + 6, r["name"], 18)
        c.line(x(0), y, x(v), y, TINT if v < 0 else "#edd7cb", 15)
        c.dot(x(v), y, color, 6)
        c.line(x(r["low"]), y, x(r["high"]), y, color, 3)
        for side in ("low", "high"):
            c.line(x(r[side]), y - 5, x(r[side]), y + 5, color, 2)
        c.text(1076, y + 6, f"{v:+.1f}", 19, color, "end", True)
    return c.finish(
        "1,024 pairs per change. 95% familywise Monte Carlo intervals. Unequal input ranges preclude a general importance ranking."
    )


def convergence(d):
    c = Plate(
        4,
        "Beam search   /   Levels 1–20",
        "A larger beam can return a slower route",
        "Mean completion time in minutes over 256 held-out runs. Each point represents one search width.",
        694,
    )
    rows = d["convergence"]
    for j, (k, label) in enumerate(
        [
            ("width", "Beam width"),
            ("states", "Expanded states"),
            ("wallSeconds", "Wall seconds"),
            ("peakMiB", "Peak MiB"),
        ]
    ):
        left, top = 100 + 539 * (j % 2), 182 + 244 * (j // 2)
        lo, hi = math.log(rows[0][k]), math.log(rows[-1][k])
        x = scale(lo, hi, left, left + 410)
        y = scale(570, 605, top + 145, top)
        c.text(left - 45, top - 16, label, 19, INK, bold=True)
        for t in (570, 580, 590, 600):
            c.line(left, y(t), left + 410, y(t))
            c.text(left - 12, y(t) + 5, t, 15, MUTED, "end")
        pts = [(x(math.log(r[k])), y(r["mean"])) for r in rows]
        c.path(pts, TEAL, 2.7)
        for (u, v), r in zip(pts, rows):
            color = RUST if r["width"] == 100 else TEAL
            c.line(u, y(r["mean"] - 1.96 * r["se"]), u, y(r["mean"] + 1.96 * r["se"]), color, 2)
            c.dot(u, v, color, 6)
            val = r[k]
            tick = f"{val / 1000:.1f}k" if k == "states" else f"{val:,.0f}"
            c.text(u, top + 173, tick, 15, MUTED, "middle")
    return c.finish(
        "Horizontal scales are logarithmic. Whiskers show ±1.96 Monte Carlo SE. Orange marks width 100 in every panel."
    )


def progression(d):
    c = Plate(
        3,
        "Field check   /   Levels 1–6",
        "One recorded run and its next forecast",
        "Upper panel, levels 1–6. Forecasts were frozen before play. Each point marks the first crossing of a level.",
        927,
    )
    x, y = scale(0, 65, 115, 1030), scale(1, 6, 487, 207)
    c.legend(47, 160, TEAL, "Varying median")
    c.legend(307, 160, BLUE, "Fixed median", "6 4")
    c.legend(528, 160, RUST, "One run")
    c.rect(714, 152, 32, 16, TINT)
    c.text(759, 166, "Varying P05–P95", 17, bold=True)
    for level in range(1, 7):
        c.line(x(0), y(level), x(65), y(level))
        c.text(90, y(level) + 6, f"Lv {level}", 17, MUTED, "end")
    for t in range(0, 66, 5):
        c.text(x(t), 524, t, 17, MUTED, "middle")
    rows = d["progression"]

    def coords(key, fixed=False):
        return [(x(0), y(1))] + [
            (x((r["fixed"] if fixed else r)[key]), y(r["level"])) for r in rows
        ]

    c.fill(coords("p05") + coords("p95")[::-1], TINT)
    for key, color, fixed in (
        ("median", TEAL, False),
        ("median", BLUE, True),
        ("observed", RUST, False),
    ):
        pts = coords(key, fixed)
        c.path(pts, color, 3, "7 5" if fixed else "")
        for u, v in pts:
            c.dot(u, v, color, 6)
    c.text(115, 555, "Active minutes", 17, MUTED)
    c.text(1030, 555, "Calibration checkpoint follows level 6", 17, RUST, "end", True)
    c.line(44, 574, 1076, 574)
    c.text(44, 608, "After calibration", 22, TEAL, bold=True)
    c.text(
        237,
        608,
        "Forecast only. Hours from the level 6 checkpoint under the expanded level 30 model.",
        18,
    )
    x, y = scale(0, 36, 115, 1030), scale(6, 30, 809, 646)
    for level in (6, 10, 15, 20, 25, 30):
        c.line(x(0), y(level), x(36), y(level))
        c.text(90, y(level) + 6, f"Lv {level}", 17, MUTED, "end")
    for t in range(0, 37, 4):
        c.text(x(t), 840, f"{t} h", 17, MUTED, "middle")

    def future(key):
        levels = d["horizon"]["schedule"]
        return [(x(levels[str(i)][key] / 60), y(i)) for i in range(6, 31)]

    c.fill(future("p05") + future("p95")[::-1], TINT)
    c.path(future("median"), TEAL, 3)
    for i, (u, v) in enumerate(future("median"), 6):
        if i == 6 or i % 5 == 0:
            c.dot(u, v, TEAL)
    c.text(1020, 794, f"{d['horizon']['n']:,} simulations", 17, TEAL, "end", True)
    return c.finish(
        "Top panel uses 1,024 simulations per forecast. Bands show each level’s P05–P95 interval. Later levels remain unobserved."
    )


def navigation(d):
    nav = d["navigation"]
    c = Plate(
        8,
        "Field check   /   Walking",
        "Where the player diverged from the guide",
        f"Distance to the nearest point on the planned path, in yards. Each of {nav['legs']} recorded walks has equal weight.",
        644,
    )
    x, y = scale(0, 1, 102, 734), scale(0, 75, 498, 192)
    c.legend(93, 162, TEAL, "Median")
    c.legend(249, 162, RUST, "90th percentile", "5 4")
    c.rect(489, 153, 29, 16, TINT)
    c.text(530, 168, "Middle 50%", 17, INK, bold=True)
    for t in range(0, 76, 15):
        c.line(x(0), y(t), x(1), y(t))
        c.text(87, y(t) + 6, t, 17, MUTED, "end")
    for j in range(6):
        c.text(x(j / 5), 530, f"{20 * j}%", 17, MUTED, "middle")

    def series(key):
        return [(x(p["fraction"]), y(p[key])) for p in nav["offset"]]

    c.fill(series("q75") + series("q25")[::-1], TINT)
    c.path(series("p90"), RUST, 3, "6 5")
    c.path(series("median"), TEAL, 3)
    for u, v in series("median"):
        c.dot(u, v, TEAL, 5)
    c.line(x(0), y(0), x(1), y(0), INK, 2)
    c.text(418, 562, "Share of recorded walking distance", 18, MUTED, "middle")
    c.line(777, 164, 777, 552)
    for j, (value, a, b) in enumerate(
        [
            (
                f"{nav['absoluteLengthError']['median']:.0f} yd",
                "Median absolute error",
                "in total path length",
            ),
            (f"{nav['above50']} of {nav['legs']}", "Walks with a length", "error above 50 yards"),
            (
                f"{nav['above50off']} of {nav['legs']}",
                "Walks straying over",
                "50 yards from the plan",
            ),
        ]
    ):
        c.text(817, 214 + j * 127, value, 34, TEAL, bold=True, serif=True)
        c.text(817, 244 + j * 127, a, 18)
        c.text(817, 268 + j * 127, b, 18)
    return c.finish(
        "One run. Zero means on the planned line. A different starting position can produce a large offset without a path error."
    )


def combined_probability(n):
    """CDF for max(12, time to the eighth success) with fair independent drops."""
    if n < 12:
        return 0
    return 1 - sum(math.comb(n, k) for k in range(8)) / (2**n)


def overlap():
    c = Plate(
        9,
        "Worked example   /   Synthetic",
        "One hunt can satisfy two stopping rules",
        "Kill 12 wolves and obtain eight pelts. Every kill counts for both tasks and drops a pelt independently with p = 0.5.",
        652,
    )
    c.rect(44, 151, 1032, 110, TINT, 9)
    for x, a, b in [
        (64, "Pick up both", "Activate before pulling"),
        (350, "Hunt wolves", "Stop when both finish"),
        (631, "Nearby objective", "Share the same visit"),
        (902, "Turn in", "Claim rewards"),
    ]:
        c.text(x, 196, a, 22, TEAL, bold=True)
        c.text(x, 230, b, 17)
    for x in (302, 580, 856):
        c.line(x - 17, 204, x + 6, 204, TEAL, 2)
        c.arrow(x, 204, x + 6, 204)
    c.text(44, 302, "Probability both tasks are complete", 19, INK, bold=True)
    x, y = scale(6, 30, 105, 671), scale(0, 1, 512, 326)
    for t in (0, 0.25, 0.5, 0.75, 1):
        c.line(x(6), y(t), x(30), y(t))
        c.text(91, y(t) + 6, f"{t:.0%}", 16, MUTED, "end")
    for k in range(6, 31, 3):
        c.text(x(k), 540, k, 16, MUTED, "middle")
    points = [(x(6), y(0))]
    for n in range(7, 31):
        points.extend([(x(n), points[-1][1]), (x(n), y(combined_probability(n)))])
    c.path(points, TEAL, 3)
    c.dot(x(12), y(combined_probability(12)), RUST, 7)
    c.text(
        x(12) - 7,
        y(combined_probability(12)) - 16,
        f"{combined_probability(12):.1%}",
        18,
        RUST,
        "end",
        True,
    )
    c.text(390, 574, "Wolves killed", 17, MUTED, "middle")
    # E[max(12,N)] = E[N] + sum_{n < 12} P(N <= n), N ~ NegBin(8,1/2).
    joint = 16 + sum(sum(math.comb(n, k) for k in range(8, n + 1)) / 2**n for n in range(8, 12))
    c.line(730, 299, 730, 559)
    for j, (s, label, color) in enumerate(
        [
            ("28.00", "Expected kills separately", MUTED),
            (f"{joint:.2f}", "Expected kills together", TEAL),
        ]
    ):
        c.text(775, 365 + j * 116, s, 50, color, bold=True, serif=True)
        c.text(775, 399 + j * 116, label, 18)
    return c.finish(
        "The nearby stop shares travel. Its work and any detour still cost time. The calculation counts wolf kills only."
    )


def symbol(c, kind, x, y):
    if kind == "pickup":
        c.dot(x, y, TEAL, 7)
    elif kind == "objective":
        c.fill([(x - 7, y), (x, y - 7), (x + 7, y), (x, y + 7)], RUST)
    elif kind == "turnin":
        c.rect(x - 5, y - 5, 11, 11, BLUE, 1)
    elif kind == "grind":
        c.dot(x, y, PAPER, 6, PLUM)
        c.dot(x, y, PLUM, 4)
    elif kind == "service":
        c.fill([(x - 7, y + 6), (x, y - 7), (x + 7, y + 6)], AMBER)
    else:
        raise ValueError(f"Unexpected task type {kind}")


def route(data):
    steps = data["steps"]
    end = steps[-1]
    duration = f"{end['seconds'] // 60}m {end['seconds'] % 60:02d}s"
    c = Plate(
        2,
        "Generated route   /   Reference replay",
        f"The opening circuit through {data['title']}",
        f"Dwarf Warrior     •     {len(steps)} decisions     •     {end['xp']:,} XP     •     {duration} simulated     •     Level {end['level']} at the pass",
        788,
    )
    c.rect(42, 148, 699, 510, "#edf1e9", 10)
    c.line(762, 148, 762, 719)
    c.text(785, 162, "STEP", 13, MUTED, bold=True, spaced=True)
    c.text(866, 162, "TASK", 13, MUTED, bold=True, spaced=True)
    c.text(1076, 162, "SITE", 13, MUTED, "end", True, spaced=True)

    def project(p):
        return 49 + 7.03 * p[0], 110 + 6.48 * p[1]

    for j in range(1, 10):
        c.line(project([10 * j, 0])[0], 159, project([10 * j, 0])[0], 647, "#dee7dd", 1, "3 6")
    for j in range(1, 9):
        c.line(54, project([0, 10 * j])[1], 729, project([0, 10 * j])[1], "#dee7dd", 1, "3 6")

    sites = {}
    for i, row in enumerate(steps):
        where = tuple(row["path"][-1])
        letter = sites.setdefault(where, chr(ord("A") + len(sites)))
        y = 191 + i * 22.3
        c.text(800, y, f"{i + 1:02}", 16, MUTED, "middle")
        symbol(c, row["kind"], 843, y - 6)
        c.text(866, y, row["label"], 17)
        c.text(1062, y, letter, 16, TEAL, "middle", True)
        if row["kind"] == "grind":
            u, v = project(where)
            c.dot(u, v, "#ebdfef", 36, PLUM)

    # Slightly separate opposing arrows at the midpoints of repeated trail segments.
    lines = set()
    arrows = []
    via = set()
    for row in steps:
        via.update(project(p) for p in row["via"])
        points = [project(p) for p in row["path"]]
        travel = [(a, b) for a, b in pairwise(points) if math.dist(a, b) > 0]
        if travel:
            for a, b in travel:
                lines.add(tuple(sorted((a, b))))
            arrows.append(max(travel, key=lambda pair: math.dist(*pair)))
    for width, shade in [(9, PAPER), (4, TEAL)]:
        for a, b in sorted(lines):
            c.line(*a, *b, shade, width)
    for a, b in sorted(set(arrows)):
        f = 0.66 if (b, a) in arrows else 0.5
        mid = [s + f * (u - s) for s, u in zip(a, b)]
        c.arrow(*a, *mid, TEAL, 6)
    for x, y in sorted(via):
        c.dot(x, y, PAPER, 3, TEAL)
    labels = [
        ("Start", 2, -30),
        ("Wolves", 43, 28),
        ("Camp", -41, -31),
        ("Level gate", -94, 8),
        ("Mail", 7, -30),
        ("Boars", -6, 44),
        ("Inn", 46, 7),
        ("Journal", 61, 6),
        ("Pass", 0, -31),
    ]
    for (p, letter), (caption, dx, dy) in zip(sites.items(), labels, strict=True):
        x, y = project(p)
        c.dot(x, y, INK, 17)
        c.text(x, y + 6, letter, 17, PAPER, "middle", True)
        c.text(x + dx, y + dy, caption, 17, INK, "middle", True)
    c.line(81, 213, 81, 184, MUTED, 2)
    c.arrow(81, 213, 81, 184, MUTED, 6)
    c.text(81, 239, "N", 15, MUTED, "middle", True)
    for i, (kind, title) in enumerate(
        [
            ("pickup", "Pickup"),
            ("objective", "Objective"),
            ("turnin", "Turn-in"),
            ("grind", "Grind"),
            ("service", "Service"),
        ]
    ):
        x = 57 + 139 * i
        symbol(c, kind, x, 697)
        c.text(x + 14, 703, title, 17, bold=True)
    return c.finish(
        "Stops are approximate. Connections and waypoint dots are hand-drawn. Arrows show direction. Letters identify sites."
    )


def validate(d, itinerary):
    """Catch incompatible units, populations, time budgets and edits to the aggregates."""
    if (d["format"], d["unit"]) != (1, "minutes unless specified"):
        raise ValueError("Unexpected study format")
    for s in d["strategies"]:
        for scenario, n in (("fixed", 1024), ("varying", 1000)):
            row = s[scenario]
            total = sum(row["allocation"].values())
            if row["n"] != n or abs(row["mean"] - total) > 0.005:
                raise ValueError(f"Inconsistent runs or time budget for {s['name']}")
    for item in d["sensitivity"]:
        if not item["low"] <= item["delta"] <= item["high"]:
            raise ValueError(f"Invalid paired interval for {item['name']}")
    horizon = d["horizon"]
    gain = horizon["locked"]["mean"] - horizon["segments"]["6-30"]["mean"]
    if abs(gain - horizon["gain"]["mean"]) > 0.002:
        raise ValueError("Paired saving does not reconcile with the route means")
    for a, b in pairwise(itinerary["steps"]):
        if a["path"][-1] != b["path"][0] or a["seconds"] > b["seconds"]:
            raise ValueError("Discontinuous route or decreasing time")


def render():
    def load(name):
        return json.loads((ROOT / "studies" / f"{name}.json").read_text(encoding="utf-8"))

    d = load("results")
    itinerary = load("route")
    validate(d, itinerary)
    return {
        "architecture": architecture(),
        "route": route(itinerary),
        "progression": progression(d),
        "convergence": convergence(d),
        "strategies": strategies(d),
        "allocation": allocation(d),
        "sensitivity": sensitivity(d),
        "navigation": navigation(d),
        "overlap": overlap(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="fail if any published figure is stale"
    )
    args = parser.parse_args()
    target = ROOT / "docs" / "figures"
    if not args.check:
        target.mkdir(parents=True, exist_ok=True)
    stale = []
    plates = render()
    for name, body in plates.items():
        ElementTree.fromstring(body)
        path = target / f"{name}.svg"
        if args.check:
            if not path.exists() or path.read_bytes() != body.encode("utf-8"):
                stale.append(path.name)
        else:
            path.write_bytes(body.encode("utf-8"))
    if stale:
        raise SystemExit(
            "Regenerate with python tools/figures.py. Stale files: " + ", ".join(stale)
        )
    print(f"{'Checked' if args.check else 'Rendered'} {len(plates)} figures.")


if __name__ == "__main__":
    main()
