# Reviewing QuestTempo

The most useful review is a small case where a route, forecast or eligibility rule can be shown to fail. While the owner reviews the [license](LICENSE.md), please keep feedback to technical discussion and reproducible examples you are authorized to share. Do not send private game files or third-party datasets.

## Where to start

| Question | Code | Useful test |
|---|---|---|
| Why did the search skip an offer? | [Inputs](optimizer/inputs.py), [actions](optimizer/model.py), [beam](optimizer/search.py), [refinement](optimizer/refine.py) | Compare an exact finite instance with a narrow beam. Report feasibility and cost separately. |
| Does a shared kill count twice? | [Stopping times](optimizer/drops.py), [renewals](optimizer/population.py) | Compare to an analytic distribution and split a hunt across two actions. |
| Why is travel short? | [Walk edges](optimizer/navigation.py), [transport](optimizer/travel.py), [surface tool](tools/grid_paths.cpp) | Add a directed detour, blocked return or fare constraint on fictional geometry. |
| Which source of uncertainty matters? | [World draws](optimizer/robust.py), [bootstrap](optimizer/paired.py) | Preserve all repeats of each world. Report paired differences on fresh seeds. |
| Is a player-specific change justified? | [Recording](optimizer/recording.py), [reconstruction](optimizer/observations.py), [calibration](optimizer/sequential.py), [rolling search](optimizer/rolling.py) | Use invented timestamps, missing windows and a forecast frozen before the test batch. |
| Will the guide advance? | [Client](addon/QuestTempo/), [builder](tools/build_addon.py), [Lua mock](tests/addon/mock.lua) | Reproduce quest state before and after a page transition, including a delayed update or a missing API. |

## Local checks

Use the [setup instructions](README.md#five-minute-example). Run the following from the root.

```sh
python -m unittest discover -s tests -v
python -m optimizer demo
python tools/build_addon.py --out build/check
python tools/figures.py --check
python tools/build_site.py --check
python tools/check_docs.py
git diff --check
```

Use a fresh destination for each addon build. Verify that Lua and C++ tests ran. CI has no game client, credentials or imported data. Rebuild plots or HTML from their generators after changing inputs. Keep published aggregates fixed unless correcting their transcription or documenting a separate experiment.

## Reporting a result

Include the commit, interpreter version, profile, exact command, seeds, target, expected behavior and observed output. State which quantities are measured, configured or simulated. For a comparison, specify the candidate pool, screening rule, evaluation sample, action failures, compute budget and interval construction. Share negative results alongside improvements. A stronger claim about empirical accuracy requires independent observations.

Review every staged path and its contents. Keep source URLs, revision, license, transformations and uncertainty with newly proposed data. Remove real names, account and character information, timestamps, identifiers, raw routes and personal directory paths. For a possible exposure, notify the owner privately with the affected path and revision, without repeating any sensitive value.
