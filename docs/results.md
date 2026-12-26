# QuestTempo benchmark record

**QuestTempo is configured for levels 1–30.** The tables separate a recorded calibration segment from simulated route comparisons and forecasts. The original 512-draw forecast for a fresh start at zero XP averages **27 hours 1 minute**. Its model-based central 90% interval stretches from 21 hours 15 minutes to 36 hours 25 minutes.

| Question | Evidence | Appropriate comparison |
|---|---|---|
| [Which strategy worked best?](#matched-strategies) | Level 1–20 simulation | Compare rows within a fixed simulator and parameter regime |
| [What did additional computation buy?](#search-budget) | Search and evaluation on one host | Compare widths at the same horizon |
| [How well did forecasts match play?](#one-recorded-opening) | A single prospective check | Compare the original forecasts to early milestones |
| [What changed after fitting?](#replanning-at-level-6) | Level 6–20 simulation | Compare alternatives from a shared checkpoint |
| [Does the planning horizon matter?](#extending-to-level-30) | Paired level 6–30 simulation | Replan the full suffix or lock the previous segment |
| [What happens from zero XP?](#fresh-start) | A separate level 1–30 simulation | Describe one generated policy and its uncertainty |
| [Did Questie improve the route?](#matched-questie-overlay) | Offline level 1–30 data experiment | Hold the route fixed, then repeat the search with both catalogs |

The results below describe the original policies. The current [solo difficulty rules](methods.md#solo-difficulty) change which actions are available to a new search. Historical times are preserved for comparison.

## Reading the results

All tables use **active minutes** unless another unit appears. Lower completion times are better. Quest counts are turn-ins. Grind counts measure kills assigned to explicit level gates, a subset of combat. XP/h is the mean of the per-run rates. Rounding occurs after aggregation. No schedule includes ordinary real-world breaks.

* **P05–P95** is the central 90% of modeled outcomes. The slowest tenth contributes to **CVaR90**, with fractional weight at the boundary. The tail matters when an otherwise fast route depends heavily on one camp.
* **SE** measures sampling error in an estimated mean, conditional on the model. Narrow simulation intervals cannot diagnose a missing prerequisite, a wall or an incorrect drop rule.
* **Failed action** means at least one action was missed during a replay, for example an unaffordable rank. Its fraction is labeled **Miss**. The replay retains elapsed cost, withholds the unavailable benefit and still requires the full XP target. A high miss rate warrants inspection even when the mean is attractive.

![QuestTempo architecture linking simulation, search, evaluation, player action and later calibration](figures/architecture.svg)

## Matched strategies

These historical experiments target 167,200 XP from level 1. The authored comparison preserves the historical guide order and service plan, including one omitted quest. The nearest and greedy baselines were regenerated with the revised model. The incumbent is the earlier optimized policy. The fresh search did not start from its actions. The robust policies were selected for mean, P90 or CVaR under varying conditions. Each policy fixes an action order. Transit choices, required kills and recovery can vary during replay.

![Fixed and varying mean minutes for the eight 1–20 policies](figures/strategies.svg)

### Fixed parameters

Each policy received 1,024 validation runs with event randomness and shared starting seeds. The incumbent averaged **149.5 fewer minutes** than the authored guide in this simulator. It used roughly 839 dedicated grind kills against the authored guide's 12. That dependence on available mobs makes the comparison sensitive to camp assumptions.

| Policy | Mean | SE | P95 | CVaR90 | XP/h | Quests | Grind | Travel | Miss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Authored guide | 719.7 | 0.32 | 736.4 | 737.5 | 13,942 | 123.1 | 12.0 | 398.9 | 57.5% |
| Nearest objective | 754.4 | 0.42 | 775.7 | 777.8 | 13,302 | 120.4 | 17.8 | 394.9 | 74.6% |
| Greedy XP/min | 710.6 | 0.91 | 718.0 | 762.0 | 14,137 | 21.0 | 1,083.4 | 178.1 | 28.5% |
| Incumbent | 570.2 | 0.14 | 578.1 | 578.7 | 17,595 | 44.0 | 838.9 | 179.0 | 16.8% |
| Fresh search | 575.9 | 0.15 | 583.8 | 584.4 | 17,422 | 50.0 | 658.0 | 198.8 | 6.6% |
| Robust mean | 578.5 | 0.16 | 586.5 | 587.4 | 17,342 | 44.0 | 870.6 | 182.6 | 67.3% |
| Robust P90 | 577.5 | 0.74 | 630.9 | 631.7 | 17,400 | 43.0 | 881.3 | 184.4 | 26.4% |
| Robust CVaR | 656.2 | 0.17 | 665.5 | 666.3 | 15,289 | 95.9 | 208.3 | 350.5 | 56.8% |

![Paired horizontal bars show the time budgets for authored and incumbent policies](figures/allocation.svg)

### Varying parameters

For each policy, 200 persistent worlds each received five gameplay replicates. [World sampling](../optimizer/robust.py) uses correlated scenario draws for player pace and camp pressure plus uncertain loot rates. The rates and scenario ranges are modeling assumptions of differing evidential strength. This experiment predates the recorded run. Its worlds do not represent 200 observed players.

| Policy | Mean | SE | P95 | CVaR90 | XP/h | Quests | Grind | Travel | Miss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Authored guide | 906.7 | 8.11 | 1,127.4 | 1,155.0 | 11,229 | 117.1 | 5.6 | 488.2 | 57.2% |
| Nearest objective | 938.3 | 8.66 | 1,176.6 | 1,208.6 | 10,863 | 113.4 | 9.1 | 470.4 | 77.8% |
| Greedy XP/min | 849.8 | 8.77 | 1,100.3 | 1,131.5 | 12,048 | 21.0 | 1,044.2 | 209.5 | 45.1% |
| Incumbent | 696.8 | 8.88 | 956.0 | 977.1 | 14,802 | 44.0 | 787.5 | 212.3 | 53.5% |
| Fresh search | 697.7 | 8.49 | 938.5 | 965.1 | 14,748 | 50.0 | 574.2 | 238.7 | 10.5% |
| Robust mean | 700.4 | 9.00 | 961.7 | 987.9 | 14,729 | 44.0 | 814.1 | 217.6 | 68.5% |
| Robust P90 | 723.4 | 8.34 | 955.5 | 985.0 | 14,201 | 43.0 | 841.8 | 221.9 | 59.6% |
| Robust CVaR | 800.5 | 5.62 | 938.9 | 964.1 | 12,646 | 95.7 | 177.2 | 443.2 | 63.3% |

For the incumbent, the within-world SD was 10.9 minutes. The estimated between-world SD was 125.4 minutes. The within-world variance estimate averages the sample variances across worlds. The between-world estimate subtracts one fifth of that value from the variance of world means, with a lower bound of zero. The SE column uses the SD of **world means** divided by the square root of 200. Treating all 1,000 replicates as independent would overstate precision.

### How much does the choice matter?

Generate candidates on separate seeds, then freeze the selection. The historical sweep selected on 256 fixed runs and 80 worlds with five replicates. An independent comparison of these candidates used the validation runs above. The table reports **alternative minus incumbent** in minutes, with paired 95% percentile bootstrap intervals from 1,000 resamples. Common indices preserve pairing across strategies. A varying-world resample keeps all five replicates of a world together. Intervals are pointwise across these comparisons.

| Alternative | Fixed mean | Varying mean | Varying P90 | Varying CVaR90 |
|---|---:|---:|---:|---:|
| Fresh search | +5.7 [+5.3, +6.0] | +0.9 [-1.7, +3.6] | -3.4 [-15.2, +10.3] | -12.0 [-22.2, -2.1] |
| Robust mean | +8.3 [+7.9, +8.7] | +3.6 [-0.1, +8.0] | +10.4 [-3.2, +33.9] | +10.8 [-9.3, +42.4] |
| Robust P90 | +7.3 [+5.8, +8.8] | +26.6 [+21.3, +32.2] | +15.3 [-8.7, +33.0] | +7.9 [-15.2, +39.6] |
| Robust CVaR | +86.0 [+85.6, +86.4] | +103.7 [+93.1, +113.2] | +40.8 [+2.9, +65.9] | -12.9 [-42.9, +21.0] |

The fresh and incumbent means are close under varying conditions. The nominal P90 winner did worse than the incumbent on validation P90. The CVaR candidate reduced the estimated tail mean but its interval includes zero and its overall mean rose substantially. A selection criterion does not guarantee a win on unseen draws.

A separate model comparison replays the **same incumbent**. The earlier simulator gave 504.1 minutes. The revised one gave 570.2. Changing travel alone gave 505.5 and changing camps alone gave 569.3 on the first 256 seeds. The full models use 1,024 seeds. These comparisons describe a change in assumptions. They cannot establish a new route's improvement or the accuracy of either simulator.

## Search budget

![Width, expanded states, runtime and memory against held-out mean completion time](figures/convergence.svg)

[Beam search](../optimizer/search.py) discards labels before the final evaluation. Extra width can change which prefixes survive and which local optimum is reached. Each width screened raw versus locally improved candidates on 96 seeds and used 256 separate runs for the reported estimate. Counts distinguish expanded states from generated proposals, including repeated or rejected ones. Wall time includes setup and evaluation. Peak resident memory covers one process. Historical timings used Python 3.14.2 on macOS and depend on host load.

| Width | Expanded | Proposals | Seconds | Peak MiB | Mean minutes | SE |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 3,279 | 112,354 | 10.2 | 136 | 585.1 | 0.38 |
| 24 | 7,835 | 249,450 | 16.4 | 160 | 584.1 | 0.30 |
| 50 | 16,259 | 533,199 | 35.0 | 218 | 575.2 | 0.29 |
| 100 | 32,459 | 1,094,120 | 65.6 | 316 | 597.6 | 2.20 |
| 250 | 80,973 | 2,796,940 | 168.3 | 663 | 574.8 | 1.18 |
| 500 | 161,723 | 5,532,426 | 325.0 | 1,174 | 574.4 | 1.17 |

At width 100, completion time rose by about 22 minutes relative to width 50. Width 500 cost almost twice as many seconds as 250 for an estimated 0.3-minute gain. The error bars show simulation noise conditional on each candidate. They exclude variability from repeating the search itself. There is no optimality certificate.

Two additional checks yielded modest or negative results.

* A separate **1–6** sweep reached width 2,000. Means ranged from 39.66 minutes at width 10 to 38.53 at width 2,000. The largest run expanded 141,442 states in 229.3 seconds and peaked at 1,838 MiB. This shorter horizon has its own XP quota.
* At widths 10 and 24, an experimental adaptive neighborhood method and ordinary local search received equal edit budgets of 1,518 and 1,487 respectively. Under 512 fresh evaluations the adaptive means were 588.9 and 594.0 minutes, against 585.6 and 584.3 for ordinary refinement. The adaptive method missed the preselected 1% improvement threshold at both widths.

## One recorded opening

![First five level gains compared with frozen predictions, followed by the separate calibrated continuation forecast](figures/progression.svg)

The top panel shows one prospective observation against 1,024 simulations per forecast. Fixed inputs leave event randomness active. Varying inputs add uncertainty in the parameters. **The observed run reached levels 3, 4 and 5 faster than the lower bound of the varying forecasts** before returning inside the interval at 6. Adjacent crossings share the same run. They are correlated and cannot measure population coverage. Connecting lines interpolate milestones.

| Reached | Fixed median | Varying median | Varying P05–P95 | Observed |
|---|---:|---:|---:|---:|
| 2 | 2.43 | 2.63 | 2.31–4.62 | 2.53 |
| 3 | 10.44 | 11.99 | 9.96–16.65 | 9.78 |
| 4 | 17.79 | 20.32 | 16.73–28.06 | 15.48 |
| 5 | 25.90 | 30.20 | 25.57–39.92 | 24.47 |
| 6 | 41.71 | 49.17 | 42.48–61.62 | 44.67 |

The recorded segment continued about 15 seconds after level 6. At the **44m55s checkpoint** it had accumulated 10 turn-ins, 72 kills including 16 at level gates, and about 10,243 XP/h. The reconstruction classified 20.8 minutes as navigation and 16.3 as combat. It excludes an explicit calibration pause and retains ordinary idle time. Missing classifications make fine-grained activity attribution uncertain.

### Navigation error

![Recorded walking deviations summarized by distance traveled with an interquartile band](figures/navigation.svg)

Of 62 movement windows, 31 had walking as the dominant mode, a complete instruction, at least two usable samples, no detected gaps and at least 90% temporal coverage. The plot compares these observed trajectories with the planned lines while keeping individual paths private. For each walk, interpolate along cumulative distance at 11 equally spaced fractions. Project each interpolated location to its nearest planned segment in the same map frame. Report the median, quartiles and 90th percentile in yards across walks. Each walk contributes once per fraction. A stationary sample burst cannot dominate this summary.

The median offset fell from 19.3 yards at the start to 2.8 at the end. The strong finish partly reflects the arrival rule. Three walks differed from their predicted lengths by more than 50 yards. Five had at least one sample over 50 yards off the planned path. A different initial location, an unmodeled detour or a mismatched instruction could all contribute. Confirm start and end alignment and repeat the walk before revising a terrain edge. These are 31 windows from one run, with no independent validation of a navigation correction.

## Replanning at level 6

[Rolling optimization](../optimizer/rolling.py) compared continuing the current route against eight alternative ways to finish level 20. Each candidate received 512 common draws. The table reports minutes remaining from the same checkpoint. Except for the fixed mean, the columns use varying inputs. Positive gains favor switching. The lower bound uses the paired sample SD and a normal quantile adjusted for eight comparisons at 95% familywise confidence.

| Candidate | Fixed mean | Mean | P95 | Travel | Quests | Grind | Gain | Lower bound |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Continue | 528.2 | 650.0 | 909.1 | 190.1 | 34.0 | 774.2 | 0.00 | 0.00 |
| New beam | 536.7 | 656.3 | 906.4 | 187.8 | 33.0 | 786.9 | -6.35 | -8.63 |
| Refine current plan | 525.8 | 644.9 | 903.2 | 186.6 | 33.0 | 804.5 | 5.04 | 3.00 |
| Refine new beam | 534.0 | 652.1 | 897.4 | 186.3 | 33.0 | 776.1 | -2.13 | -4.82 |
| Prioritize ready tasks | 528.9 | 651.1 | 909.9 | 191.2 | 34.0 | 771.0 | -1.10 | -2.63 |
| Share credit | 527.9 | 649.3 | 908.7 | 189.5 | 34.0 | 774.5 | 0.65 | -1.54 |
| Ready and shared | 528.0 | 649.7 | 899.6 | 190.0 | 34.0 | 776.4 | 0.28 | -2.02 |
| Omit meat collection | 530.7 | 653.0 | 903.1 | 189.8 | 33.0 | 778.7 | -2.98 | -5.35 |
| Omit rib collection | 529.7 | 651.8 | 897.0 | 189.0 | 33.0 | 786.9 | -1.79 | -4.32 |

The lower bound for refining the current route exceeded the estimated 110.3-second interruption cost. On the selected continuation, a **separate** 512-draw forecast with fixed inputs averaged 528.9 minutes before calibration and 525.7 after. Allowing parameter variation produced a mean of 655.5 minutes. This is a change in forecast for the same selected actions. Judging forecast accuracy requires an independent validation sample.

The longer-horizon model also estimated a transferable combat pace using 62 linked fights across six species. For each species, take the median log ratio of observed duration to the original conditional prediction. Use a zero-centered prior with log SD 0.18 and approximate species variance $0.18^2 + 0.42^2 / \min(n,6)$. Weight the medians and prior mean by their precisions. This gave a pooled duration multiplier of 1.080 with log SD 0.100. The variance constants and effective sample cap are assumptions. Higher-level combat and recovery receive additional uncertainty as extrapolation increases.

## Extending to level 30

This comparison changes the planning horizon, world and character models. Both rows use the same expanded model, calibrated checkpoint and 491,333 remaining XP target. The first locks 105 prior actions through 20 and uses the best screened extension among four. The second reconsiders every remaining action. Neither route received free travel or credited speedups from addon interactions.

| Policy from level 6 | Mean | Median | P05–P95 | XP/h | Quests | Grind | Travel |
|---|---:|---:|---:|---:|---:|---:|---:|
| Retain through 20, then extend | 1,625.1 | 1,560.2 | 1,261.4–2,223.5 | 18,687 | 59.0 | 2,375.0 | 445.3 |
| Replan from level 6 | 1,560.4 | 1,502.1 | 1,230.1–2,105.4 | 19,405 | 76.0 | 2,039.9 | 448.8 |

The shorter segment through 20 fell from 656.0 to 648.4 minutes. By 30 the mean paired saving reached **64.6 minutes**, with a 95% Monte Carlo interval of **63.6–65.6 minutes**. Replanning won in 98.0% of 12,288 new paired worlds. Each pair shares an environment and an event seed. Different actions can consume draws in different orders. The interval uses the SD of paired differences divided by the square root of the number of pairs, with the usual normal critical value. It describes uncertainty in the simulated mean difference alone.

Nineteen searches expanded 740,047 states and priced or rejected 29,360,500 proposals. Width 512 alone took 588.9 seconds. The [screening records](../studies/results.json) include the 768-draw comparison of candidates. Subsequent refinements included human-suggested visit permutations and affordability checks. Six finalists were evaluated on 3,072 draws before the independent comparison. The release policy is a screened heuristic with human review. The historical report lacks a comparable peak-memory figure for this stage.

### What drives the remaining time?

| Levels | Mean | P05–P95 | XP/h | Quests | Grind | Travel | Fight | Recover | Wait | Other |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6–10 | 89.0 | 74.9–110.3 | 13,631 | 18.0 | 46.4 | 35.0 | 26.0 | 7.2 | 11.5 | 9.3 |
| 10–15 | 229.1 | 185.5–301.0 | 13,603 | 12.4 | 77.0 | 81.1 | 74.1 | 22.8 | 39.6 | 11.5 |
| 15–20 | 330.3 | 262.3–444.0 | 16,546 | 14.6 | 416.4 | 95.0 | 124.7 | 40.7 | 54.7 | 15.3 |
| 20–25 | 426.5 | 333.5–578.6 | 19,805 | 9.0 | 669.3 | 120.2 | 151.8 | 51.4 | 85.9 | 17.3 |
| 25–30 | 485.6 | 366.7–676.2 | 24,937 | 22.0 | 830.8 | 117.6 | 180.8 | 59.6 | 106.3 | 21.2 |

Travel includes movement between pulls. Waiting includes finding a target and waiting for a respawn. Other time covers looting, gathering, interactions and death recovery. Segment quantiles generally do not add. There were 45 unaffordable weapon attempts on the replanned policy. Failed purchases received no benefit. Both routes completed the simulated horizon in every held-out draw.

With fixed parameters and 3,072 event draws, the replanned mean was **21h14m**. With varying parameters it was **26h00m**. Persistent world and player variation includes correlated pressure, pace and uncertain combat effectiveness. The response to congestion can be asymmetric, so changing the distribution of inputs can move the mean itself.

### Sensitivity to the model

![Paired changes in expected minutes after perturbing eight assumptions separately](figures/sensitivity.svg)

For each of 1,024 new environments, replay the selected continuation with one change and compare it to the unchanged reference in that same draw. Keep the policy fixed. The reference in this experiment averaged 1552.1 minutes. Use the paired differences and a two-sided normal interval, allocating the family error probability of 0.05 across eight comparisons by Bonferroni correction.

| Perturbation | Mean minutes added | 95% familywise MC interval |
|---|---:|---:|
| Cash per kill −20% | +18.0 | +13.8 to +22.2 |
| Fight time ×1.2 at level 20+ | +38.7 | +36.9 to +40.5 |
| Density −20% for level 20+ mobs | +156.7 | +149.3 to +164.0 |
| Respawn time −20% | -123.7 | -131.6 to -115.8 |
| Boar drop rates halved | +3.2 | +1.9 to +4.5 |
| No Arms or Rush benefit | +28.9 | +27.3 to +30.4 |
| Flagged offers unavailable | +7.7 | +6.4 to +9.0 |
| Travel scale +20% | +48.1 | +47.5 to +48.7 |

Density changes apply to enemies of level 20 or above, even if visited earlier. The fight multiplier applies from player level 20. The two boar collection rates change together. The tested ranges and affected portions of the route differ. These contrasts show the consequences of specified changes and cannot rank standardized parameter importance. No uncertainty band covers an omitted mechanic such as an impassable shortcut.

## Fresh start

The zero-XP schedule joins the earlier opening to the longer policy before the first meat hunt. It requires earning every item on the new run. The 261 decisions generated 1,214 guide cards, including waypoints and contingencies. A nominal planning replay contained 86 turn-ins, 2,129 pulls assigned to grinding and 401.7 travel minutes. These counts describe one planning replay. The independent schedule below summarizes 512 simulations with varying parameters.

| Level | Mean cumulative minutes | Median | P05–P95 |
|---|---:|---:|---:|
| 6 | 53.4 | 52.4 | 45.3–64.6 |
| 10 | 143.8 | 140.3 | 122.1–179.3 |
| 15 | 374.2 | 362.4 | 307.8–482.1 |
| 20 | 705.6 | 679.6 | 569.8–930.0 |
| 25 | 1,133.5 | 1,089.3 | 900.9–1,503.2 |
| 30 | 1,620.7 | 1,556.3 | 1,275.0–2,185.1 |

![First 24 decisions of the fresh generated policy with coarsened stops and illustrative waypoints](figures/route.svg)

This [opening replay](../studies/route.json) preserves the decision order, labels the tasks in plain English and coalesces nearby counters. The diagram uses a coarse local layout and hand-drawn bends between approximate sites. Its lines illustrate visits and returns. They are unsuitable for in-game navigation or estimating distance. Simulated times come from the original replay, independently of line length in the diagram.

### Matched Questie overlay

**The later data experiment found no clear extra time saving from the overlay.** The original 512-draw schedule above predates this experiment. A separate test used the same 261-decision policy with changes from [QuestieDB](https://github.com/Questie/QuestieDB/commit/f310acfb7b5ab4b07231596264d84e75794ecbc8) and [Questie](https://github.com/Questie/Questie/commit/9d2308f9df6f054f1dae917751a795c50588474d). Five additions and four holds took the practical catalog from 346 to 347 quests. The overlay also changed eligibility checks and XP calculations. Only aggregate results are included here.

**Unfitted** removes the player adjustments learned through level 6. **Calibrated** restores them. All four zero-XP conditions used the same rebuilt navigation graph. The frozen calibrated control reproduced the corresponding times on the earlier graph. The first comparison used the unchanged route. The second allowed two passes of local edits under the same screening rules. Each pass used 96 paired pilot draws to select among centrally feasible delivery insertions, removals and changes of work site. Each had its own separate block of 1,024 matched evaluation draws.

| Test from level 1 | Player model | Control mean | Overlay mean | Overlay − control, seconds | 95% MC interval, seconds |
|---|---|---:|---:|---:|---:|
| Frozen route, first block | Unfitted | 26h53m29s | 26h53m29s | −0.51 | −1.46 to +0.44 |
| Frozen route, first block | Calibrated | 27h05m06s | 27h05m07s | +0.22 | −0.77 to +1.20 |
| Two edits, second block | Unfitted | 26h45m50s | 26h46m33s | +42.39 | −20.34 to +105.12 |
| Two edits, second block | Calibrated | 26h55m15s | 26h55m14s | −1.23 | −2.57 to +0.11 |

Compute the difference within each matched draw before rounding. Intervals are the mean difference ±1.96 paired standard errors. The calibrated searches chose the same two deliveries, both already present in the control catalog. The overlay was faster in 74 draws, tied in 901 and slower in 49. The unfitted searches chose different second edits, so their comparison combines a change in data with a change in itinerary.

**Search itself helped both catalogs.** Replaying the frozen routes again on the second block isolates that effect. With calibration, the two edits saved 181.58 seconds in the control (95% MC interval 115.95–247.20) and 182.55 seconds with the overlay (116.90–248.20). Without calibration, the estimated savings were 223.77 and 180.48 seconds respectively. Subtracting the two blocks' independent means would mix in different simulation draws.

In a separate replay of the frozen **level 6 continuation**, the fitted overlay reduced remaining time by 0.88 seconds on average (95% MC interval 0.01–1.74 seconds saved). That comparison also changed the graph. An effect this small cannot establish meaningful improvement given the uncertainty in combat, camp availability and quest access. The more useful finding was an ordering conflict between two quests that deserves a live check.

### Why shared work matters

![Synthetic joint wolf and pelt objective with the exact distribution of kills required](figures/overlap.svg)

This worked example is **synthetic**. Assume an independent pelt chance of one half, one pelt per success and both tasks active. Let $N$ be the number of wolves killed to obtain eight pelts. The shared visit costs $T=\max(12,N)$ kills. For any integer $n$ below 12, completion probability is zero. From 12 onward it equals the probability that a binomial draw with $n$ trials and success rate 0.5 reaches eight. The mean follows directly.

$$
\mathbb E[T] = 16 + \sum_{n=8}^{11} \Pr(N \le n) = 16.19140625.
$$

Separate hunts would require 12 plus 16 expected kills. A third nearby objective can share the journey but still adds its own incremental work. In real routes, partial inventory, source eligibility and quest completion order determine when credit can be shared.

## Reproducing the figures

[Study aggregates](../studies/results.json) are a curated transcript of historical benchmark summaries. The [plotting script](../tools/figures.py) checks the scenario populations, time accounting, paired gains, route continuity, SVG syntax and generated bytes. Run from the repository root with only the standard library.

```sh
python tools/figures.py
python tools/figures.py --check
```

The figures can be regenerated without a game installation. Rerunning the original experiments requires earlier solver versions, source snapshots, policies and a player checkpoint. Those runs used terrain and transit data derived from [Shortest Path Forever](https://github.com/cjber/shortest-path-forever/blob/f88d047750f59e987f0d601faa60bdb7fca61142/THIRD_PARTY.md). The [offline example](inputs.md#offline-example) uses fictional inputs and produces different timings.

| Fields in `results.json` | Source and processing |
|---|---|
| `strategies`, `paired` | Frozen level 1–20 validation. Fixed seeds start at 410000, varying worlds at 510000. Block-bootstrap seed 721700. Earlier and partial-model means are stored separately. |
| `convergence`, `shortSweep`, `adaptive` | Per-process search summaries. Width screening and reporting seeds start at 201000 and 202000. Adaptive comparison starts at 221000. |
| `progression`, `checkpoint`, `navigation` | Original forecasts, rounded level crossings, pooled segment counts and geometry quantiles from one recorded opening. Individual paths, event records and identifiers are excluded. |
| `calibration`, `refit` | Candidate screening after the checkpoint and a separate forecast of the selected policy before and after fitting. |
| `horizon`, `sensitivity` | Expanded level 30 comparison from the checkpoint, held-out world seeds starting at 610000. Perturbations use new draws starting at 700000. |
| `fresh` | Zero-XP schedule with world seeds starting at 810000 and gameplay seeds at 910000. Nominal replay totals appear separately. |
| `questieOverlay` | Later matched comparisons in seconds. World and event seeds start at 1210000 and 2210000. Pilot offsets are 0 and 30000. Evaluation offsets are 10000 and 50000. |

Key unresolved questions include camp supply under competition, missed prerequisite and offer conditions, higher-level combat transfer and route feasibility on ambiguous terrain. Future calibration should be judged on new observations with forecasts frozen in advance.
