# Quest ordering and offline simulation

## Quest-only guide

The [catalog planner](../optimizer/quest_order.py) builds priorities for pickups, objectives and hand-ins. It uses the reviewed eligibility flag, prerequisite graph and individual counter locations. It excludes repeatable, unsafe, group and highest-risk work (3 on a 0–3 scale). Missing or excluded prerequisites block dependent offers. The planner separates the pickup minimum from the maximum known enemy level for each counter. It only schedules quests workable before the target level.

At each decision the planner considers the lowest available solo level and one level above it. Nearby pickups, objectives and hand-ins are batched within an estimated 18 seconds on the same map. Other choices are ranked by travel time with a 90-second penalty for the higher band. Timed and immediate quests keep their work together. These are ordering heuristics. No XP forecast or search for a fastest completion time runs on this path.

The [live selector](../addon/QuestTempo/Engine.lua) checks eligibility against the quest log. For a catalog build it uses local distance and favors available hand-ins, nearby pickups and the current task. Reviewed imports keep their eligible quest order. Both modes [group pending counters](addon.md#reading-the-quest-card) around the selected objective. Grouping never grants progress.

## Offline route studies

![System architecture, including the offline path from recorded play to a new policy](figures/architecture.svg)

The rest of this document describes the simulator behind the [historical studies](results.md). A **label** is a simulated state and the prefix that reached it. A **policy** is a sequence of actions with guards for remaining work and required levels. One decision can produce several forecast cards. The addon importer retains only quest actions.

## State and transitions

In [model.py](../optimizer/model.py), the state $s$ contains position, cumulative XP and derived level, quest sets, per-objective progress and deadlines, main hand, skills, abilities, currency, wear, food, bandages, home, transport unlocks and cooldowns. When enabled, a finite population model also tracks the next available time of depleted slots. The inventory model covers relevant counters and supplies. It does not solve general bag packing or model an auction house.

Write $s_{t+1}=F(s_t,a_t,\theta,\xi_t)$, where $\theta$ is drawn for a run and $\xi_t$ supplies event randomness. Elapsed time increases by $c_t$. The target is the first crossing of the cumulative XP quota.

$$
J(\pi)=\mathbb{E}\left[\sum_{t=0}^{\tau_L-1} c_t\right],\quad
\tau_L=\inf\{t:X(s_t)\geq X_L\},\quad a_t\in A(s_t).
$$

The action set imposes offer level, prerequisites, eligibility, log capacity, timers, source locations, affordability and gear requirements. An acceptance can unlock work while occupying scarce log space. A completed objective earns no hand-in XP until delivery. Kills award XP along the way, sometimes reaching the target before the next delivery. Every subsequent cost then drops out.

This is a sequential stochastic shortest-path problem. Optional reward selection connects it to [stochastic orienteering](https://proceedings.mlr.press/r10/lau12a.html), with a different stopping rule. A restricted deterministic version containing one mandatory visit per reward site, identical rewards and a quota requiring all rewards already contains the shortest open tour from a given start. There are factorially many orders. Quest interleavings, partial counts, deadlines and inventories further enlarge the label space. QuestTempo uses simulation to compare a restricted set of policies. An exact Bellman recursion over every possible observation history would be intractable at this scale.

## Search and repair

1. **Generate proposals.** [search.py](../optimizer/search.py) builds a focused accept/work/turn-in sequence, bundles nearby actions, exposes some partial prefixes, and adds compatible grind and service alternatives. Proximity and rank limits restrict the branching factor. `attempt` forks the deterministic state, rechecks prerequisites at each action, skips already credited work and stops at the XP quota.
2. **Compare like progress.** By default each level has six XP bands and up to three rounds within a band for low-XP moves. Each pruning pass keeps at most eight labels in the example. States with identical `State.label()` retain the earlier time. Relative cooldowns, unexpired population delays and remaining deadlines are part of the key. Diversity is a second operation. After half the budget, repeated combinations of position, weapon, active set and number of abilities are deferred to fill leftover slots.
3. **Price the prefix.** Let $t$ be elapsed seconds, $x$ XP since the start of the level and $P$ the pending-turn-in heuristic. Let $R$ be the next-block estimate of the cost of gear and wear, minus credit for unlocks and available travel options. The implemented nonterminal ranking score is

$$
h(s)=t-0.16x-0.8\min(500,P)+\lambda R,\qquad \lambda=0.75.
$$

For each open quest, $P$ adds the positive part of $0.16$ times reward XP times a smoothed completion fraction, less ten seconds and 0.65 times the estimated return cost. Equipment value uses up to $60+4\ell$ future pulls at level $\ell$. The exact coefficients are in `potential`. This is a ranking rule in seconds, with no lower-bound guarantee. The solver orders terminal states by elapsed time.

4. **Edit the whole policy.** [refine.py](../optimizer/refine.py) removes redundant work and explores changes such as dropping a quest, inserting a chain or sharing an existing camp. Each pass keeps the best strict replay that improves total time, including downstream grinding. The CLI selects the central winner before sampling. [baselines.py](../optimizer/baselines.py) implements authored-order, nearest and greedy comparisons. The synthetic CLI uses the latter two.

   For an explicit grind, refinement looks up to 16 decisions ahead for a nearby scheduled quest. It moves the remaining pickup, work and hand-in together in a trial. A map change, service, timed job or immediate return ends the scan. The search checks reward eligibility and compares the entire remaining route, so a faster level-up alone cannot justify a slower finish.

5. **Schedule requested flight masters.** [discovery.py](../optimizer/discovery.py) compares complete replays with a discovery action at each eligible decision boundary on the first feasible visit to that map. It accounts for service time, directed travel, later fares and cooldowns. It can bring an existing discovery earlier and leaves unreachable stops out. Each configured master is considered in name order, so several stops are a greedy joint choice. The final policy, time and cards include these visits. The refinement history precedes them.
6. **Stress the result.** [replay.py](../optimizer/replay.py) inserts level gates, checks completion before hand-ins, and charges for failures without crediting unavailable rewards. Failed actions remain visible even if a fallback grind reaches the target. A missing feasible fallback can invalidate the run. Inspect failures alongside time.

[exact.py](../optimizer/exact.py) uses a priority queue to check finite deterministic microinstances whose default action alphabet excludes repeatable grinds and services. This is a reference for tests. [neighborhood.py](../optimizer/neighborhood.py) contains experimental adaptive removal and repair, level-boundary crossovers and budget-aware edits. A cooling acceptance probability can temporarily retain a worse proposal. Operator weights reward feasible improvements. The [equal-budget comparison](results.md#search-budget) did not justify making this the default. Crossing a level is insufficient to guarantee compatibility of two suffixes. Recheck each candidate by strict replay.

### Solo difficulty

The server minimum and the nominal quest level have different meanings. For generated solo plans, let $m$ be the minimum, $q$ the nominal level, and $d$ the configured `maxQuestDelta`. The earliest recommended pickup is $\max(1,m,q-\min(2,d))$. This keeps quests three or more levels above the player out of the plan until later. It approximates orange and red difficulty. Work on an already held quest gets the same check. A complete quest can be turned in immediately. Higher-level counters can still receive incidental credit without extending an easier hunt.

The planner uses the highest listed enemy level to check both quest targets and fallback camps. A modeled average alone can hide stronger spawns. In the game Dwarf Warrior profile, The Public Servant and Rockjaw Bonesnappers are excluded from new assignments because nearby enemies can join the fight and cut off retreat. This is a conservative route choice. It does not estimate a population death rate. The historical benchmarks predate this change.

## Joint work at a camp

For a shared source, let $k$ be the maximum remaining mandatory kill count. Each distinct item $j$ needs $r_j$ additional successes with per-kill probability $p_j$. Repeated objectives needing the same item share a count where the model permits credit. With independent Bernoulli streams and all counters eligible throughout, the conditional completion probability after $n$ kills is

$$
\Pr(T\le n)=\mathbf{1}_{n\ge k}\prod_j \Pr\{\operatorname{Bin}(n,p_j)\ge r_j\}, \qquad
\mathbb E[T]=\sum_{n=0}^{\infty}(1-\Pr(T\le n)).
$$

[drops.py](../optimizer/drops.py) propagates only probability mass below each required count. It stops when the sum of residual expected waits is below $10^{-8}$ pulls. Planning rounds the resulting mean. Stochastic replay sums independent geometric waits for each item and uses the largest requirement. This preserves shared kills. Rounding a mean before applying a nonlinear camp cost can bias the search score. Exclusive loot groups, changing eligibility or shared party credit would require a different transition law.

![The synthetic 12-wolf and eight-pelt problem](figures/overlap.svg)

Partial work targets one required counter while giving incidental credit to compatible active objectives. A third task near the wolves changes travel and interaction costs. It does not automatically earn credit for an inspection or collection just because the player passed the location.

## Combat, camps and money

[population.py](../optimizer/population.py) keeps one sorted renewal schedule for each map and population ID. The population ID defaults to the species ID. Multiple quests referencing that species draw on the same supply. A slot taken by another player may be unavailable for another renewal. With independent denial probability $q$ and mean respawn duration $r$, the central return time is $r/(1-q)$. Replays randomize delay and lost tags. When all slots are unavailable the player waits. Movement and acquisition tend to cost more as the camp empties. Travel elsewhere allows slots to recover.

Fight time uses level, relative enemy health, weapon DPS and speed, training and a pace multiplier. Optional character data enable skill progression, talents and short-lived ability effects. Pulls add approach time, fighting, possible extra enemies, looting, health recovery and a chance of death with corpse time. Food, bandages, durability and repairs affect later pulls. Purchases and training consume earned copper. A rejected purchase confers no upgrade. These formulas approximate time costs. Actual rotations, positioning, gear choices and other players are only partially observed.

## Directed navigation

[navigation.py](../optimizer/navigation.py) projects zone percentages into world coordinates and searches directed walk edges by Dijkstra's algorithm. A base edge uses $(d+0.48w+0.12r)/v$, where $d$ includes access offsets, $w$ is wet distance, $r$ is exposure distance and $v$ is walking speed. Ambiguous links receive an additional factor. Empirical corridors can overlay the graph. A point near two surfaces can be unsafe to attach. Record that uncertainty instead of assuming both floors connect.

[travel.py](../optimizer/travel.py) compares direct walking with transport chains. A label arriving later at a terminal can still matter if it has spent less copper. Unlocks and the fare budget constrain usable rides. The world also compares a ready hearth and its onward journey. For new geography, record directed links, transfer times and observed fares in the [input bundle](inputs.md). Only reuse samples for the same direction, build and mode. The example uses landmark links. The [optional C++ terrain tool](paths.md) can prepare paths on a supplied surface graph.

## Evaluation and uncertainty

The basic experiment in [robust.py](../optimizer/robust.py) has $B$ world draws and $R$ event draws per world. For a fixed policy, let $Y_{br}$ be duration and $\bar Y_b$ its mean in world $b$. For $R>1$ the estimates are

$$
\hat V_{\rm within}=\frac{1}{B}\sum_b s_b^2,\quad
\hat V_{\rm between}=\max\left(0,s^2_{\bar Y}-\frac{\hat V_{\rm within}}{R}\right),\quad
\operatorname{SE}(\bar Y)=\frac{s_{\bar Y}}{\sqrt{B}}.
$$

Within-world variability describes gameplay randomness. Between-world differences include uncertainty about the parameters and persistent heterogeneity. These quantities depend on [scenario assumptions](../optimizer/scenarios.json). Gaussian factors induce dependence among triangular marginals. A shared pace factor loads on combat, recovery and death. Another increases competition while reducing density. Uncertain edge penalties take three settings and can change the path. Drop probabilities use beta draws. With `rep=1`, the API keeps parameters fixed and varies only gameplay.

[paired.py](../optimizer/paired.py) resamples whole worlds with replacement, using the same indices for every policy. It reports pointwise 95% percentile intervals for differences in means, P90 and slowest-decile means. The latter include fractional boundary weight. A common starting seed couples replays only up to divergence in random-number consumption. Keep evaluation draws separate from candidate selection. Multiple comparisons, model error and uncertainty in what a new search would select remain outside these intervals.

## From events to a new forecast

* [recording.py](../optimizer/recording.py) reads a restricted Lua literal format without running the save. [observations.py](../optimizer/observations.py) reconciles sessions, pauses, step boundaries, combat and loot. Missing windows, disagreements and ambiguous sources need explicit accounting. [trajectory.py](../optimizer/trajectory.py) measures movement and deviations in a common map frame. A large cross-track error is a reason to review an edge. It does not identify a wall by itself.
* [forecast.py](../optimizer/forecast.py) freezes step-level and cumulative predictions under fixed and varying assumptions. [sequential.py](../optimizer/sequential.py) compares them with subsequent observations. [conditional.py](../optimizer/conditional.py) also prices a card from the state observed at its start. This diagnostic separates arrival-state mismatch from action cost. Report it separately from a prospective forecast.
* For accepted source and item matches with $h$ hits and $m$ misses, update a beta prior $(ap,a(1-p))$ to $(ap+h,a(1-p)+m)$. Strength $a$ comes from supplied evidence or a capped source-class default. Estimated certainty at one is softened to 0.95 when fitting. The sequential patch requires a readable trial and withholds the entire affected rate when recorded eligible trials are ambiguous or unobserved. This cannot remove bias from kills the recorder never saw.
* Speed and interaction estimates shrink the sample median toward the prior with weight 12. A scaled median absolute deviation and a floor of 8% of the prior limit apparent precision. Clean solo fight durations are normalized against conditional predictions. [calibrate.py](../optimizer/calibrate.py) shrinks species ratios toward peer ratios within map, class, mob level band and competition stratum, then toward one. Each stage uses eight equivalent observations. At least five usable observations are needed to patch each timing estimate. These are regularized working intervals.
* The longer study separately transfers pace by pooling median log ratios across species with a zero-centered normal prior. `shared_pace` caps the effective count at six per species. The [fitted example](results.md#replanning-at-level-6) reports the variance assumptions. This is a distinct experiment from the CLI's per-species patch. Spawn supply, density, competition, death probability and kill XP scaling stay fixed in the automatic fit.

[continuation.py](../optimizer/continuation.py) reconstructs a checkpoint and records assumptions about missing values. [rolling.py](../optimizer/rolling.py) repairs the current policy, searches alternatives and evaluates paired remaining times. Switch only if the lower normal bound on expected savings, Bonferroni-adjusted across alternatives, exceeds computation, forecast and interruption costs. Among qualifiers choose the smallest varying-world mean. Keep the current policy if none qualifies. The budget controls search width and sample count heuristically. This is an offline research interface, with no automatic rewriting of the installed guide.

## Interpretation

The [studies](results.md) use several historical model versions. Compare strategies within one table and horizon. Use a prediction interval for a future replay, a Monte Carlo interval for an estimated contrast, and independent sessions to assess real-world coverage. Neither repeated simulation nor multiple milestones from one run create additional independent players.
