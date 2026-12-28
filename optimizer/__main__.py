"""Run the same search, guarded replay and calibration on local input bundles."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from .baselines import baseline
from .discovery import schedule_flights
from .forecast import program
from .inputs import DEFAULT, actions, override, profile, world
from .model import Infeasible, read
from .observations import read_recording, reconstruct
from .paired import paired
from .refine import clean, refine
from .replay import replay
from .robust import evaluate
from .search import beam
from .sequential import fit

EXAMPLE = DEFAULT.parents[1] / "session.lua"


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
    path.write_text(payload + "\n", encoding="utf-8")


def digest(cfg: dict) -> str:
    """Bind a policy to its exact inputs, independently of checkout location."""
    c = dict(cfg)
    for key in (
        "character",
        "catalogFile",
        "navigationFile",
        "dropTable",
        "killXpTable",
        "corridorFile",
    ):
        if c.get(key):
            c[key] = read(c[key])
    nav = c["navigationFile"]
    c["travel"] = read(Path(cfg["navigationFile"]).parent / nav["travel"])
    content = json.dumps(c, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(content).hexdigest()


def calibrate(cfg, recording: Path, out: Path) -> dict:
    """Report only fitted sufficient statistics. Never echo raw events to the terminal."""
    data = read_recording(recording)
    synthetic = bool(data.get("synthetic")) or any(
        e["kind"] == "session" and e["data"].get("synthetic") for e in data["events"]
    )
    if synthetic != cfg["synthetic"]:
        raise ValueError("Recording and model provenance differ")
    sample = reconstruct(data, {}, cfg=cfg)
    if sample["errors"]:
        raise ValueError(f"Refusing to fit {len(sample['errors'])} recording integrity errors")
    fitted = fit(sample, cfg)
    metrics = {k: fitted[k] for k in ("patch", "priors", "held")}
    metrics.update(
        synthetic=synthetic,
        seconds=sample["seconds"],
        events=len(data["events"]),
        warnings=len(sample["warnings"]),
        model=digest(cfg),
    )
    write(out / "fit.json", metrics)
    print(f"Processed {metrics['events']} events over {metrics['seconds']:g} active seconds.")
    return metrics


def generate(cfg, out: Path, width: int, passes: int) -> dict:
    """Select on a deterministic approximation. Keep independent evaluation out of search."""
    model = world(cfg)
    started = time.perf_counter()
    finalists, counts = beam(model, width=width, measure=True)
    raw = clean(model, finalists[0].actions)
    selected, history = refine(model, raw, passes)
    selected = schedule_flights(model, selected)
    elapsed = time.perf_counter() - started
    steps, cards, decisions = program(selected, cfg)
    for step in steps:
        step["area"] = model.travel.maps[step["pos"][0]]
    central = replay(model, selected, strict=True)[0]
    if central.level != model.target:
        raise Infeasible("No completed policy")
    report = {
        "synthetic": cfg["synthetic"],
        "model": digest(cfg),
        "target": model.target,
        "policy": selected,
        "seconds": central.sec,
        "width": width,
        "passes": passes,
        "search": counts,
        "refinement": history,
        "steps": steps,
        "cards": cards,
        "decisions": decisions,
    }
    write(out / "route.json", report)
    print(
        f"Expanded {counts['expanded']} labels in {elapsed:.3f} s. "
        f"{len(selected)} decisions, {len(cards)} cards, central time {central.sec:.1f} s."
    )
    return report


def replay_policy(cfg, route, out: Path, seed: int) -> dict:
    if route["model"] != digest(cfg) or cfg["synthetic"] != route["synthetic"]:
        raise ValueError("Profile differs from saved policy. Regenerate or reapply its fit.")
    model = world(cfg)
    state, _, issues = replay(model, actions(route["policy"]), seed)
    result = {
        "synthetic": cfg["synthetic"],
        "seed": seed,
        "level": state.level,
        "seconds": state.sec,
        "time": state.times,
        "handIns": len(state.done),
        "grind": state.filler,
        "failures": issues,
    }
    write(out / "replay.json", result)
    print(f"Replay seed {seed} reached level {state.level} in {state.sec:.1f} s.")
    return result


def benchmark(cfg, route, out, seed, worlds, repeats, priors=None, *, bootstrap=1000):
    model = world(cfg)
    policies = {mode: baseline(model, mode)[0] for mode in ("nearest", "greedy")}
    policies["beam"] = actions(route["policy"])
    estimates = {
        name: evaluate(p, cfg, seed, n=worlds, rep=repeats, priors=priors, retain=True)
        for name, p in policies.items()
    }
    intervals = paired(estimates, reference="beam", samples=bootstrap)
    # Replay vectors are transient. Only persist the aggregate comparison.
    for estimate in estimates.values():
        estimate.pop("seconds")
        estimate.pop("worldMeans", None)
    write(
        out / "benchmark.json",
        {
            "synthetic": cfg["synthetic"],
            "seed": seed,
            "model": digest(cfg),
            "worlds": worlds,
            "repeats": repeats,
            "results": estimates,
            "paired": intervals,
        },
    )
    title = "Synthetic Bell Valley" if cfg["synthetic"] else "Local input model"
    rows = [
        f"# QuestTempo · {title}",
        "",
        (
            f"Simulated to level {cfg['target']} on {worlds} common world draws with "
            f"{repeats} gameplay draws each. Starting seed {seed}. Times in seconds."
        ),
        "",
        "| Policy | Mean | Median | P95 | Worst 10% mean | Travel | Grind kills | Quest returns | Mean SE |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, r in estimates.items():
        rows.append(
            f"| {key} | {r['mean']:.1f} | {r['median']:.1f} | {r['p95']:.1f} | "
            f"{r['cvar90']:.1f} | {r['time'].get('travel', 0):.1f} | {r['grindPulls']:.2f} | "
            f"{r['quests']:.2f} | {r['meanSE']:.2f} |"
        )
    rows.extend(
        [
            "",
            (
                "SE uses independent world means. Route selection used the fixed profile. "
                "The JSON includes replay failures and separate within-world and between-world estimates."
            ),
        ]
    )
    rows.extend(
        [
            "",
            "## Paired differences from beam search",
            "",
            (
                "Positive differences mean the alternative took longer. Entries show seconds "
                "and pointwise 95% percentile intervals for Monte Carlo sampling error."
            ),
            "",
            "| Policy minus beam | Mean | P90 | Worst 10% mean |",
            "|---|---:|---:|---:|",
        ]
    )
    for name, comparison in intervals["comparisons"].items():
        cells = []
        for metric in ("mean", "p90", "cvar90"):
            r = comparison[metric]
            cells.append(f"{r['change']:+.2f} [{r['low']:+.2f}, {r['high']:+.2f}]")
        rows.append(f"| {name} | " + " | ".join(cells) + " |")
    rows.extend(
        [
            "",
            (
                f"Each of {bootstrap:,} bootstrap draws resampled whole worlds with replacement "
                f"and used the same world indices for every policy (seed {intervals['seed']}). "
                "All gameplay replicates stayed together. Tail statistics were recomputed per policy "
                "on the pooled times, recorded to 0.01 seconds. The intervals condition on this "
                "simulator and can be unstable with few worlds."
            ),
        ]
    )
    (out / "benchmark.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows[4:]))
    return estimates


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["demo", "generate", "replay", "calibrate", "benchmark"])
    parser.add_argument("--profile", type=Path, default=DEFAULT)
    parser.add_argument("--out", type=Path, default=Path("build"))
    parser.add_argument("--recording", type=Path, default=EXAMPLE)
    parser.add_argument("--use-fit", action="store_true", help="Use fit.json in the output folder")
    parser.add_argument("--width", type=int, default=8)
    parser.add_argument("--passes", type=int, default=2)
    parser.add_argument("--seed", type=int, default=2718)
    parser.add_argument("--worlds", type=int, default=64)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument(
        "--bootstrap",
        type=int,
        default=1000,
        help="Paired world resamples for benchmark intervals (default 1000)",
    )
    args = parser.parse_args(argv)
    if args.bootstrap < 40:
        parser.error("Use at least 40 bootstrap resamples.")
    if min(args.worlds, args.repeats) < 2 or args.width < 1 or args.passes < 0 or args.seed < 0:
        parser.error("Use width >=1, nonnegative passes and seed, and >=2 worlds and repeats.")
    out, command = args.out, args.command
    if command == "demo" and args.use_fit:
        parser.error("Run demo with the original profile")
    try:
        cfg = profile(args.profile)
        print("QuestTempo · " + ("synthetic example" if cfg["synthetic"] else "local inputs"))
        if command == "calibrate":
            calibrate(cfg, args.recording, out)
            return
        priors = None
        if args.use_fit:
            fitted = read(out / "fit.json")
            if fitted["model"] != digest(cfg) or fitted["synthetic"] != cfg["synthetic"]:
                raise ValueError("Mismatched calibration")
            cfg = override(cfg, fitted["patch"])
            priors = fitted["priors"]
        if command == "replay":
            route = read(out / "route.json")
        else:
            route = generate(cfg, out, args.width, args.passes)
        if command in ("demo", "replay"):
            replay_policy(cfg, route, out, args.seed)
        if command == "demo":
            fitted = calibrate(cfg, args.recording, out)
            revised = override(cfg, fitted["patch"])
            print("Replanning with the fitted profile")
            generate(revised, out / "calibrated", args.width, args.passes)
        if command in ("demo", "benchmark"):
            benchmark(
                cfg,
                route,
                out,
                args.seed + 100000,
                args.worlds,
                args.repeats,
                priors,
                bootstrap=args.bootstrap,
            )
        print(f"Outputs in {out}")
    except (KeyError, IndexError, ValueError, OSError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
