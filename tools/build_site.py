"""Assemble the offline demo from reviewed, small study summaries.

This build has no access to (or need for) recordings, game data, or a network.
Run with --check to verify that the checked-in page matches the sources.
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "site"
OUTPUT = ROOT / "docs" / "index.html"


def select(row, fields):
    """Copy only fields meant for the public page."""
    return {name: row[name] for name in fields.split()}


def route_data():
    route = json.loads((ROOT / "studies/route.json").read_text(encoding="utf-8"))
    out = select(route, "title width height source inputs")
    steps = []
    open_tasks = set()
    for raw in route["steps"]:
        step = select(raw, "kind label detail task path via seconds level xp fights")
        if len(step["path"]) < 2 or step["path"][1:-1] != step["via"]:
            raise ValueError(f"Invalid waypoints at {step['label']}")
        for x, y in step["path"]:
            if not (0 <= x <= out["width"] and 0 <= y <= out["height"]):
                raise ValueError("Point outside the local diagram")
        if steps and (
            steps[-1]["path"][-1] != step["path"][0]
            or any(steps[-1][k] > step[k] for k in ("xp", "level", "seconds"))
        ):
            raise ValueError(f"Broken replay sequence at {step['label']}")
        task = step["task"]
        if step["kind"] == "pickup":
            if task in open_tasks:
                raise ValueError("Duplicate pickup")
            open_tasks.add(task)
        elif step["kind"] == "turnin":
            open_tasks.remove(task)
        elif step["kind"] == "objective" and task not in open_tasks:
            raise ValueError("Missing pickup")
        steps.append(step)
    if open_tasks or len(steps) != 24:
        raise ValueError("Expected the complete 24-decision opening")
    return dict(out, steps=steps)


def study_data():
    study = json.loads((ROOT / "studies/results.json").read_text(encoding="utf-8"))
    metrics = "mean median p90 p95 cvar90 xph turns travel grind failureRate se"
    strategies = [
        dict(
            select(row, "id name"),
            fixed=select(row["fixed"], metrics),
            varying=select(row["varying"], metrics),
        )
        for row in study["strategies"]
    ]
    return {
        "strategies": strategies,
        "sweeps": {
            scope: [
                select(row, "width states proposals wallSeconds peakMiB mean se")
                for row in study[scope]
            ]
            for scope in ("convergence", "shortSweep")
        },
        "progression": [
            dict(
                select(row, "level observed median p05 p95"),
                fixed=select(row["fixed"], "median p05 p95"),
            )
            for row in study["progression"]
        ],
        "sensitivity": [
            select(row, "name delta low high") for row in study["sensitivity"]
        ],
    }


def render():
    """Inline assets so the page also works when opened via file://."""
    data = {"route": route_data(), **study_data()}
    text = json.dumps(data, allow_nan=False, ensure_ascii=True, separators=(",", ":"))
    page = (SOURCE / "index.html").read_text(encoding="utf-8")
    for token, body in (
        ("STYLE", (SOURCE / "style.css").read_text(encoding="utf-8")),
        ("SCRIPT", (SOURCE / "demo.js").read_text(encoding="utf-8")),
        ("STUDY", text.replace("<", r"\u003c")),
    ):
        if page.count(f"{{{{{token}}}}}") != 1:
            raise ValueError(f"Missing or duplicate slot for {token}")
        page = page.replace(f"{{{{{token}}}}}", body)
    return page.encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check without writing")
    args = parser.parse_args()
    page = render()
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_bytes() != page:
            parser.error("Rebuild the demo with python tools/build_site.py")
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_bytes(page)
    print(f"docs/index.html ({len(page):,} bytes)")
