# QuestTempo

QuestTempo generates **level 1–30 Dwarf Warrior routes** for **World of Warcraft Forever**. The Python optimizer searches for the fastest route it can find given a character, a quest log and a world model. The Lua addon displays each step and can record how long it takes.

A five-minute detour for wolf pelts might be worth skipping. If you already need to kill wolves and the turn-in is on your way back, those same pelts can be almost free. QuestTempo models that overlap when deciding which quests to pick up together.

![Opening of a generated Dwarf Warrior route showing pickups, objectives, grinding and returns in decision order](docs/figures/route.svg)

*First 24 decisions of a simulated route starting at zero XP. The map is schematic.*

[Install the addon](docs/addon.md) · [Build a route](docs/inputs.md) · [Methods](docs/methods.md) · [Benchmarks](docs/results.md)

## Getting started

- **Explore the route** in the [interactive demo](docs/index.html). Click **Download raw file** on GitHub and open the file locally. You can replay the opening, compare strategies and change the pelt drop rate.
- **Play the Coldridge introduction** by copying [addon/QuestTempo](addon/QuestTempo/) into the Forever client's `Interface/AddOns` directory. Enable QuestTempo on a fresh Dwarf Warrior and type `/qt status`. The 15 included cards cover levels 1–4. Recording and quest helpers are off by default.
- **Generate a route** with the offline example below or [import five Coldridge quests](docs/inputs.md#optional-game-example). Longer routes require a matching quest catalog, character profile and travel data. The [level 30 study](docs/results.md#fresh-start) covers 261 decisions and 1,214 cards. The full game dataset isn’t included.

## Five-minute example

Run this from the project root with **Python 3.12–3.14**. The demo uses only the standard library.

```sh
python -m optimizer demo
```

This runs a search over ten invented quests in Bell Valley, replays the result, fits a synthetic recording, replans and evaluates three strategies on common random draws. Inspect `build/route.json` for the selected actions and cards, `build/replay.json` for the time budget, `build/fit.json` for the update, `build/calibrated/route.json` for the new plan and `build/benchmark.md` for the original comparison. Two hits and one miss move the example pelt estimate from 0.50 to 7/13.

Run each stage separately to change the search budget or compare the fitted model.

```sh
python -m optimizer generate --width 8 --passes 2
python -m optimizer replay --seed 2718
python -m optimizer calibrate --recording examples/session.lua
python -m optimizer benchmark --use-fit --worlds 64 --repeats 3
python -m optimizer replay --use-fit --seed 2718
```

`benchmark` regenerates the route in the chosen output folder. Keep separate folders with `--out` to preserve earlier runs. [Input formats, seeds and recipes](docs/inputs.md) explain the difference between a refit and a checkpoint restart.

See [development and testing](CONTRIBUTING.md) for the Lua client mock, terrain tests and documentation checks.

## The optimization problem

A state $s_t$ describes position, level and cumulative XP, active and completed quests, objective counters, equipment, abilities, currency, modeled inventory, travel unlocks and cooldowns. Actions include partial work, deliveries, grinding, training, purchases and transport decisions. Let $X_L$ be the cumulative XP threshold for level $L$, $\theta$ a persistent world and player configuration, and $\xi_t$ the next realization of gameplay randomness.

$$
\tau_L=\inf\{t:X(s_t)\geq X_L\},\qquad
\pi^\star \in \arg\min_{\pi}\ \mathbb{E}_{\theta,\xi}
\left[\sum_{t=0}^{\tau_L-1} c(s_t,\pi(s_t),\theta,\xi_t)\right].
$$

Each transition must respect eligibility, precedences, map connectivity, level gates, log space, item requirements and affordability. This is a stochastic shortest-path problem with an XP quota. Like orienteering, it requires choosing a subset of visits. Here travel and reward both depend on prior decisions. Even $n$ independent visits admit $n!$ orders before counting interleaved pickups or partial objectives.

The [beam search](optimizer/search.py) ranks prefixes within XP bands using elapsed seconds, progress, pending rewards and future equipment and travel value. It proposes nearby quest bundles, partial visits, services and camps, merges equivalent labels and reserves space for different locations and loadouts. [Local search](optimizer/refine.py) edits complete routes. A [directed pathfinder](optimizer/navigation.py) prices movement. The planning score is a deterministic approximation. [Monte Carlo evaluation](optimizer/robust.py) then tests guarded action sequences under uncertain conditions. [Checkpoint replanning](optimizer/rolling.py) can reconsider the remaining horizon offline. Only [small deterministic test problems](optimizer/exact.py) use exhaustive shortest-path search. The campaign has no optimality certificate.

### Why a quest has no fixed XP per minute

Suppose one quest asks for 12 wolves, another for eight pelts with independent drop probability 0.5, and a third asks you to inspect a nearby cart. Separate hunts cost $12+8/0.5=28$ expected kills. With both quests active, let $N_8$ count the kills through the eighth pelt.

$$
T=\max(12,N_8),\qquad
\mathbb{E}[T]=\sum_{n\geq 0}\Pr(T>n)=16.19140625.
$$

The cart adds its detour and interaction. The trip to the wolves is already paid for. The [stopping-time calculation](optimizer/drops.py) extends to several independent counters by multiplying their completion probabilities conditional on the same number of eligible kills. [Worked example and distribution](docs/results.md#why-shared-work-matters).

## Solo difficulty

Generated routes defer orange and red quests using a two-level limit. Ready hand-ins stay available. Dwarf Warrior routes also avoid Rockjaw Bonesnappers as both quest targets and fallback grinds. The [difficulty checks](docs/addon.md#difficulty-checks-on-generated-routes) explain how the addon responds if your actual level differs from the plan.

During refinement, the planner can bring a nearby quest forward if completing it before a grind saves time through the target level. For routes with [configured flight masters](docs/inputs.md#flight-master-discovery), it also compares when to visit each master. The [addon](docs/addon.md#flight-master-stops) can prompt you on an earlier close pass and remembers confirmed flight points for your character.

## Simulation and measurement

The simulator tracks fight and recovery time, weapon upgrades, learned abilities, loot, money, consumables, deaths and travel. Kills occupy finite spawn slots until respawn. Revisiting a depleted camp too soon can erase the advantage of high nominal XP per kill. Population sizes, competition, risk and much of high-level combat remain assumed.

The opt-in recorder saves local events. Offline analysis reconstructs active time, checks predicted versus observed movement and fights, and distinguishes eligible loot misses from missing observations. Regularized duration estimates and beta updates inform subsequent forecasts. Event randomness within a fixed world is **aleatoric**. Uncertainty about persistent parameters is **epistemic**. The scenario draws also represent genuine differences between players and sessions, so the estimated between-world spread mixes both sources. [Calibration, diagnostics and assumptions](docs/methods.md) describe what can transfer to a new route.

## What the experiments show

**Matched level 1–20 simulations.** Each row uses the same XP target and revised simulator. Fixed inputs use 1,024 gameplay draws. Varying inputs use 200 worlds with five repeats each. Times are mean active minutes. XP/h, turn-ins, explicit grind kills and travel describe the fixed runs.

| Strategy | Fixed | Varying | XP/h | Turn-ins | Grind kills | Travel min |
|---|---:|---:|---:|---:|---:|---:|
| Authored guide | 719.7 | 906.7 | 13,942 | 123.1 | 12.0 | 398.9 |
| Nearest objective | 754.4 | 938.3 | 13,302 | 120.4 | 17.8 | 394.9 |
| Greedy XP/min | 710.6 | 849.8 | 14,137 | 21.0 | 1,083.4 | 178.1 |
| Earlier optimized route | 570.2 | 696.8 | 17,595 | 44.0 | 838.9 | 179.0 |
| Fresh beam search | 575.9 | 697.7 | 17,422 | 50.0 | 658.0 | 198.8 |
| Selected for uncertain mean | 578.5 | 700.4 | 17,342 | 44.0 | 870.6 | 182.6 |
| Selected for P90 | 577.5 | 723.4 | 17,400 | 43.0 | 881.3 | 184.4 |
| Selected for worst-decile mean | 656.2 | 800.5 | 15,289 | 95.9 | 208.3 | 350.5 |

The earlier optimized route saved 149.5 simulated minutes over the authored guide under fixed parameters. It also relied heavily on grinding, and 16.8% of replays missed at least one action. The fresh search reduced that share to 6.6%. In a separate width sweep, going from 50 to 500 took 35.0 to 325.0 seconds and 218 to 1,174 MiB peak memory. The mean improved by only 0.8 minutes. Wider beams sometimes did worse.

![One measured run against original predictive ranges and a separate forecast from the checkpoint](docs/figures/progression.svg)

**Calibration checkpoint.** The recorded level 6 split was 44m40s. The original varying-input median was 49m10s, with a 42m29s–61m37s central 90% range. The single observation fell inside it, after arriving earlier than predicted at levels 3–5. On the selected level 6–20 continuation, calibration changed the fixed-input forecast from 528.9 to 525.7 mean minutes. This change in the forecast alone cannot establish improved accuracy.

**Longer horizon.** From the same level 6 checkpoint, replanning through 30 saved an estimated 64.6 minutes over locking the prior route through 20 and extending it. The 95% Monte Carlo interval was 63.6–65.6 minutes on 12,288 paired simulations. A separate **fresh level 1–30** forecast averaged **27h01m** with a **21h15m–36h25m** central 90% model range. Sampling error in a mean and variability across runs answer different questions.

A [later experiment with public Questie data](docs/results.md#matched-questie-overlay) gave both calibrated models the same local search budget. The estimated change was −1.23 seconds over roughly 27 hours, with a 95% Monte Carlo interval of −2.57 to +0.11 seconds. Both searches chose the same edits.

See the [benchmark record](docs/results.md) for failure rates, intervals, negative results and all nine figures. The [study summaries](studies/results.json) are the inputs for those plots.

## Limitations

A missing prerequisite can invalidate an entire quest chain. A false terrain connection can make every route through a pass look fast. A single player's kills cannot identify spawn density, respawn time and competition separately. Drop rates and the transfer of early combat pace to higher levels remain uncertain.

## License and data

QuestTempo code and documentation use the [MIT license](LICENSE.md). Game data and libraries retain their own licenses.

Data from [Efficient Games](https://efficient.games), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Data from the [Forever guide's players](https://guide.wow4ever.se/api/v1/licenses), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [Coldridge guide](docs/addon.md#evidence-and-tests) uses selected quest facts and rounded locations. Bell Valley and [its recording](examples/session.lua) are fictional.
