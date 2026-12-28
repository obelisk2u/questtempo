# Development and testing

## Finding the relevant code

| Question | Code | Useful test |
|---|---|---|
| How are pickups and objectives ordered? | [Quest planner](optimizer/quest_order.py), [live selector](addon/QuestTempo/Engine.lua), [quest card](addon/QuestTempo/Card.lua) | Use [synthetic catalogs](tests/test_quest_order.py) and a mock log with two nearby quests. Finish one counter and check that only pending work remains. |
| Why did the offline search skip an offer? | [Inputs](optimizer/inputs.py), [actions](optimizer/model.py), [beam](optimizer/search.py), [refinement](optimizer/refine.py) | Compare an exact finite instance with a narrow beam. Report feasibility and cost separately. |
| Does a shared kill count twice? | [Stopping times](optimizer/drops.py), [renewals](optimizer/population.py) | Compare to an analytic distribution and split a hunt across two actions. |
| Why is travel short? | [Walk edges](optimizer/navigation.py), [transport](optimizer/travel.py), [surface tool](tools/grid_paths.cpp) | Add a directed detour, blocked return or fare constraint on fictional geometry. |
| Which source of uncertainty matters? | [World draws](optimizer/robust.py), [bootstrap](optimizer/paired.py) | Preserve all repeats of each world. Report paired differences on fresh seeds. |
| Is a player-specific change justified? | [Recording](optimizer/recording.py), [reconstruction](optimizer/observations.py), [calibration](optimizer/sequential.py), [rolling search](optimizer/rolling.py) | Use invented timestamps, missing windows and a forecast frozen before the test batch. |
| Will the guide advance? | [Client](addon/QuestTempo/), [builder](tools/build_addon.py), [Lua mock](tests/addon/mock.lua) | Reproduce quest state before and after a page transition, including a delayed update or a missing API. |

## Running the tests

Use Python 3.12–3.14 and a C++17 compiler. The addon tests run in Lua 5.1 via [Lupa](https://pypi.org/project/lupa/2.9/). Run these commands from the project root.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: -r requirements-dev.txt
python -m unittest discover -s tests -v
python -m optimizer demo
python tools/build_addon.py --out build/check
python tools/figures.py --check
python tools/build_site.py --check
python tools/check_docs.py
```

The addon accepts quest actions only. Keep simulated travel, services and grinding in offline reports. Use a fresh output directory for each addon build. Check the test output for skipped Lua and C++ tests. The [mock client](tests/addon/mock.lua) supplies quest state and events, so the suite runs without a game installation.

If you change the figures or demo, edit [the generator](tools/figures.py) or [the site templates](tools/site/) and [rebuild the files](docs/inputs.md#rebuild-the-figures-and-demo).

## Reporting a bug

Include the command, Python version, profile, seed and the difference between expected and actual behavior. For addon bugs, include the game build, card ID and quest state. Use a small example such as [Bell Valley](examples/valley/) or a synthetic event sequence. Keep SavedVariables and player details out of issues and pull requests.
