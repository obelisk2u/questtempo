# Reproduction guide

To build the quest-only addon, start with the [game example](#optional-game-example). The offline studies use a separate simulator. Run commands from the repository root with Python 3.12–3.14. Each recipe writes underneath `build/`. The CLI overwrites reports with the same filename. Use a new `--out` for a new experiment. Data builders require a fresh destination.

## Offline example

[The valley bundle](../examples/valley/) is invented. The graph has seven landmarks, the log holds five quests and the target is 2,650 cumulative XP. Replacing the bundle changes the optimization instance. The [19-event fixture](../examples/session.lua) is a separate invented outing for illustrating a fit. Its three encounters are not measurements from a player or a prospective test of the selected route.

```sh
python -m optimizer demo
python -m optimizer generate --out build/trial
python -m optimizer replay --seed 2718 --out build/trial
python -m optimizer calibrate --recording examples/session.lua --out build/trial
python -m optimizer benchmark --worlds 64 --repeats 3 --bootstrap 1000 --use-fit --out build/trial
python -m optimizer replay --seed 2718 --use-fit --out build/trial
```

* `generate` writes a policy, search counts, local edits, replay steps, cards and decision trace to `route.json`. The default width is 8 with two local improvement passes. The central plan has 18 decisions and 22 cards at about 661 seconds. The stochastic replay at seed 2718 takes about 634 seconds. Expect small differences across environments.
* `calibrate` checks schema, order and synthetic provenance, reconstructs active time, and writes applied changes and priors. For goal `2.1`, Beta(5,5) becomes Beta(7,6). Inspect withheld parameters in `held`. `--use-fit` checks that the saved input digest matches the base profile. A fitted benchmark also passes the conditional priors to world sampling.
* `demo` runs the original benchmark and writes a separate replan from **zero XP** under `calibrated/`. The standalone `benchmark --use-fit` above regenerates and evaluates the fitted plan directly in `build/trial/`. The two experiments condition on different parameters. Neither estimates the causal effect of calibration on gameplay.
* The CLI uses a separate benchmark seed equal to `--seed` plus 100,000. World $i$ uses this seed plus $i$. Within world $i$, gameplay draw $j$ uses 10,000 times that world seed plus $j$, counting from zero. Use 2–10,000 repeats and at least two worlds. The paired bootstrap uses seed 721700. Use a fresh, disjoint block for a final test after changing search settings. Keep the commit, inputs, seeds and interpreter version. The model digest identifies input content rather than program revisions.

### Can a policy be resumed?

A **checkpoint** changes the start state as well as potentially the parameters. [The integration test](../tests/test_pipeline.py) exercises repair, candidate generation and an overhead-aware comparison. For a minimal, synthetic start-state example, run this after `demo`.

```python
from pathlib import Path
from optimizer import rolling
from optimizer.inputs import actions, profile
from optimizer.forecast import predictions
from optimizer.model import read

folder = Path("build")
route, cfg = read(folder / "route.json"), profile()
state = dict(pos=cfg["start"], xp=0, level=1, weapon=1, active=[],
             done=[], money=0, step=route["cards"][0]["id"])
paths, notes = rolling.candidates(cfg, state, route, budget=1)
scores, draws = rolling.evaluate(paths, cfg, state, {}, n=16, seed=202000)
print(rolling.select(scores, cost=120))
predictions(folder, "example", actions(route["policy"]), cfg, n=16)
```

Here the budget controls the search effort and the switch costs 120 seconds by assumption. Sixteen draws suffice to check the interface. A deployment decision needs a much larger independent sample, a valid live snapshot and explicit cost assumptions. `predictions` above freezes forecasts for the original policy. It writes per-draw files and a profile with resolved local paths. Keep those files private.

## Optional game example

[Coldridge](../tools/coldridge.py) reads a pinned [English quest file](https://raw.githubusercontent.com/JIVESCORP/eg-link-output-wowf/ae3e0bd6a490924fc550dc2e6e4ec3224945d630/data/wowf/1.60.1.71346/quests.enUS.json) from Efficient Games into memory. Network access occurs only with `--fetch`. To use a local copy instead, replace `--fetch` with `--file private/quests.enUS.json`. Both paths check the SHA-256, product and build. A failed fingerprint means the input needs review.

To plan from all eligible quests, use the catalog directly. The start is map 1426 at 30%, 71%. The optional `--travel` file supplies map names and yard dimensions. Neither XP simulation nor a character profile is needed to build this guide.

```sh
python tools/coldridge.py --fetch
python tools/build_addon.py --catalog build/coldridge/catalog.json \
  --start 1426 30 71 --target 4 --travel build/coldridge/travel.json --out build/game
```

Inspect `build/game/QuestTempo/Route.lua` before following the [installation instructions](addon.md#install-and-play). The builder stages a folder and leaves the game directory untouched. The [quest planner](../optimizer/quest_order.py) orders eligible quests by prerequisites, level and distance. The addon can choose nearby available work as your position changes.

To keep a reviewed sequence instead, generate a full simulation and import its quest actions. The simulator can skip some of the five quests. The importer preserves the original card numbers and omits all non-quest actions.

```sh
python -m optimizer generate --profile build/coldridge/profile.json --out build/guide
python -m optimizer replay --profile build/coldridge/profile.json --out build/guide
python tools/build_addon.py --steps build/guide/route.json \
  --catalog build/coldridge/catalog.json --target 4 --out build/import
```

For custom raw steps, use a positive `decision`, a `kind`, instruction `text` and a `pos` array of map ID and X/Y percentages. Each `accept` or `turnin` names a numeric `quest`. An `objective` uses `goals` containing one or more `[questID, logIndex, targetCount]` triples with one-based indices and cumulative counts. Include at least one quest action. A final grind is unnecessary.

**Evidence.** Data from Efficient Games (https://efficient.games), licensed under CC BY 4.0. The importer selects quests 179, 182, 183, 233 and 234 from build 1.60.1.71346. It extracts titles, level, race and objective fields, converts counter indices to one-based form and flags supplied parcels. Data from the Forever guide's players (guide.wow4ever.se), licensed under CC BY 4.0. The [young wolf record](https://guide.wow4ever.se/en/npc/705) informs an initial 76/142 meat rate. This estimate assumes all 142 kills were eligible for loot. The [landmarks](addon.md#evidence-and-tests) use coordinates rounded to whole percentages. Both sources use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

**Assumptions.** The five contacts and counters have a manually reviewed planning order. The six approximate sites are connected in both directions by six pairs of links on a nominal 5,200 × 3,470 yard frame with a 1.18 detour factor. XP payouts, starting weapon performance and many pacing parameters are estimates. No terrain, profession, training or item-market data are imported. A run can change with the build, race, prior quest state, equipment, competition or a blocked route. This small adapter cannot reconstruct the historical level 30 instance.

## Bundle contract

These files describe a complete offline simulation. The direct catalog builder uses only the quest catalog and, optionally, map names and sizes from the travel file.

| File | Interpretation |
|---|---|
| [profile.json](../examples/valley/profile.json) | Relative filenames, product-specific character constraints, starts, service sites, gold in copper, durations in seconds, speed in yards per second, probabilities on 0–1, assumed modifiers and explicit overrides. |
| [catalog.json](../examples/valley/catalog.json) | Quests and mobs keyed by integer IDs encoded as strings. Each eligible quest has contacts, requirements, XP and indexed objective counters. `kill` and `drop` reference a mob. Drops need item ID and probability. Gather and interaction objectives carry a position and count. |
| [warrior.json](../examples/valley/warrior.json) | XP increments starting with zero, initial weapon, eligible proficiencies, DPS, weapon speeds, prices, rewards and training choices. |
| [navigation.json](../examples/valley/navigation.json) | Map frames, points in `[map, xPercent, yPercent]`, attachment records, cells and directed edges. Edge fields start with source and target point indices, yards, wet yards, risk yards, ascent, descent, road, uncertainty flag and path geometry. |
| [travel.json](../examples/valley/travel.json) | Map dimensions, names, links, inn locations, transit, flight unlocks, fares and optional observed timings. The example has no paid transit. Graph-building for independent terrain is documented [separately](paths.md). |
| [scenarios.json](../optimizer/scenarios.json) | Persistent parameter ranges, prior strengths and caps. They are conditional modeling choices. |

For an independent bundle, copy the five example JSON files into an ignored directory, supply your own authorized inputs and pass `--profile private/profile.json`. Keep the `synthetic` flag consistent. A game bundle needs game IDs and verified quest-log indices. Preserve provenance at field level. Exclude unsupported offers, cycles, missing predecessors, uncertain item sources and inaccessible locations pending review. Restart the process when replacing cached files. [inputs.py](../optimizer/inputs.py) checks core invariants. These checks cannot prove the catalog matches the server.

### Flight master discovery

Flight discovery applies only to offline simulations. To price a visit even when no flight is planned, add a `flightNodes` mapping to the local `travel.json`. Each name must already exist in `unlocks` with a reachable location on the directed graph. Use distinct, positive taxi node IDs from the matching client build. These IDs are different from map IDs, NPC IDs and the temporary menu slot.

For example, a fictional bundle could include these two fields.

```json
{
  "unlocks": {"Ridge": [1, 32, 45]},
  "flightNodes": {"Ridge": 41}
}
```

Regenerate the simulation and inspect `route.json` for `service` cards with `mode` set to `flight` and a `flightNode` value. If the policy never stops on that map, or no feasible insertion exists, the planner will not add a visit. Omitting the mapping keeps the original optional travel choices. Adding a flight master can increase total route time even at the best available stop.

## Rebuild the figures and demo

```sh
python tools/figures.py
python tools/build_site.py
python tools/check_docs.py
```

The [results file](../studies/results.json) contains curated study summaries. The [route file](../studies/route.json) contains coarsened positions, decision order, labels and modeled timing. The HTML uses [local templates](../tools/site/) and no network requests. Its progress, search and sensitivity data are precomputed. Playback updates the displayed state. The independent wolf example recomputes its probability distribution in the browser. To check generated bytes without rewriting the files, pass `--check` to either generator.
