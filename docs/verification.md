# Verification record

**25 December 2026 · publication candidate 0.1.1**

The checks use an isolated copy containing only the publication index, followed by a clean Git clone. Local runs used macOS on Apple silicon with CPython 3.12.12 and 3.14.2. The [workflow](../.github/workflows/check.yml) also targets Python 3.13 on Linux. The offline test suite needs neither a game installation nor any upstream datasets.

## Clean environment

From the root of a new checkout, with no inherited Python path or active environment, run the following. A C++17 compiler enables ten surface-graph tests. The Lua tests need a platform with a Lupa 2.9 wheel.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: -r requirements-dev.txt
python -c "from lupa.lua51 import LuaRuntime"
python -m unittest discover -s tests -v
python -m optimizer demo
python tools/build_addon.py --out build/intro
python tools/figures.py --check
python tools/build_site.py --check
python tools/figures.py
python tools/build_site.py
python tools/check_docs.py
git diff --exit-code
git status --short
```

| Check | Result |
|---|---|
| Unit and integration tests | **63 passed** on both local interpreters, including 19 addon and builder tests, 7 solo difficulty tests, 10 surface-graph tests, 5 paired bootstrap tests, 8 input tests and 14 solver and pipeline tests. No skips. |
| Fictional route | 400 expanded labels, 8,797 proposals, 18 decisions and 22 cards. Central replay 661.0 s. Seed 2718 reached level 4 in 633.9 s with six hand-ins and four dedicated grind kills. |
| Recording | 19 fictional events over 32 s. Two observed hits, one miss, Beta(7,6). The calibrated search produced 20 decisions and 24 cards. Tests also withhold a rate on incomplete loot, reject a truncated recording and reject mismatched profiles. |
| Benchmark | 64 worlds × 3 repeats per policy and 1,000 paired bootstrap samples. Mean seconds were 822.4 nearest, 1,084.4 greedy and 779.2 beam. These are example-model outcomes only. |
| Reproducibility | The default route, replay, fitted summary and benchmark JSON agreed across both local Python versions. Rebuilding all nine SVGs and the single offline HTML file yielded an unchanged tracked tree. |
| Standalone commands | The separate [generate, replay, calibrate and fitted benchmark steps](inputs.md#offline-example) succeeded. The fitted route replayed with the corresponding profile. The checkpoint example exercised incumbent repair, scoring, selection and forecast generation. |
| Game adapter | The optional [pinned data recipe](inputs.md#optional-game-example) checked the source digest and produced five quest candidates, eight decisions and nine cards. A seed-2718 replay reached 4 in 954.2 simulated seconds. A separate mocked client advanced through all nine generated cards. No live client was used. |
| Presentation | Local Markdown destinations, anchors, image references and SVG structure checked. A local GitHub Flavored Markdown rendering loaded both README illustrations under light and dark browser preferences. A browser check covered playback, stop selection, comparison controls, the wolf calculator, reduced motion and viewport widths from 320 to 1,920 pixels. The demo ran offline. |
| Publication boundary | Tracked file list, source credits and fresh history reviewed. No private save, account or character identifiers, personal paths, chat, raw player tracks, credentials or bundled upstream archives found. See the [audit and exclusions](privacy-and-licensing.md). |

## How to interpret the checks

The tests exercise the actual Python transitions and run the addon against a simulated Lua 5.1 environment. They cannot establish the behavior of restricted client APIs, validate every game offer or confirm terrain connectivity in a live build. The GitHub-style preview checks content and layout locally. GitHub's own math rendering and mobile UI can differ. Two historical game-reference sites restricted automated link checks. The optional data import uses an independently pinned, verified source.

The figures reconstruct historical comparisons from published aggregates. Replaying the full 1–30 study requires additional inputs outside this checkout. Search variation, omitted mechanisms and selection bias remain possible. Pattern scanning and manual review reduce disclosure risk. They cannot establish perfect anonymity or grant rights over third-party material.

## Before a public release

1. Confirm the owner is comfortable sharing the rounded, single-session measurements. Keep the [MIT notice](../LICENSE.md) with copies of the software and the data notices with the relevant inputs.
2. Inspect the repository's rendered README, [study limits](results.md) and downloaded [interactive demo](index.html). Check CI for the proposed revision. Retain the separate game build and synthetic fixture labels.
3. Keep live-client support marked experimental until a consenting tester checks offer and reward behavior, progression, map placement and recording persistence on the named build. Recheck current addon terms before distributing a playable release.
4. Make any visibility change separately after review. The static site is self-contained in `docs/index.html`. Pages is optional and would require a separate deployment decision. No external sharing or collaboration follows from these technical checks.
