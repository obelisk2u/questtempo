# QuestTempo in World of Warcraft Forever

The [QuestTempo 0.2.0 addon](../addon/QuestTempo/) is a quest guide for Dwarf Warriors targeting the **Forever 1.60.1 client, interface 16001**. The included Coldridge introduction has 13 steps across five quests, with a level 4 cutoff. The addon runs independently of Python and Questie. You can use Questie alongside it for objectives and other map information.

## Install and play

1. Exit the game. Copy the entire [QuestTempo folder](../addon/QuestTempo/) into the Forever client's `Interface/AddOns`. Check for `Interface/AddOns/QuestTempo/QuestTempo.toc` without another nested QuestTempo directory.
2. Enable QuestTempo and log in as a Dwarf Warrior in Coldridge Valley. Type `/qt status` to check the guide and step count. The long command is `/questtempo`.
3. Take **Dwarven Outfitters** from Sten by the road. Loot the wolves until the meat counter is complete, then return to Sten. At Talin, pick up the second mail delivery and the boar quest together. Carry the letter while finishing the boars, then deliver it to Grelin.
4. Check your log when the guide ends. The target level stops guidance even if you still have an outstanding reward. The included quests may leave you short of that level.

### Reading the quest card

**Pick up** names the current quest and giver. Open that zone's world map to see their label. QuestTempo marks only the current pickup, even if several nearby quests are available. The marker clears when the quest is active or complete. It also hides during review and combat. QuestTempo adds no objective or turn-in pins, steering arrow, travel instructions, flight stops, service visits or grinding tasks.

**Objectives** shows pending counters from active quests. If several appear under **Any order**, complete them in whichever order works best. Finished counters drop out independently. QuestTempo compares each task directly with the selected objective on the same map. It can group counters from a shared stop, pins within 250 yards, two pins both within 300 yards of you, or alternate locations within 125 yards of one another or the other pin. These are approximate distances. Terrain can separate nearby pins. Urgent objectives stay with their own quest.

**Turn in** names the recipient. A **Same NPC** preview can show another hand-in or pickup before you close the conversation.

The introduction and imported itineraries keep the reviewed order among eligible steps. A [catalog build](#build-a-local-itinerary) also weighs your location, ready hand-ins and nearby pickups. It favors active work over distant offers. It skips pickups more than five levels below you unless a follow-up falls within five levels of you or higher. If your position is unavailable, the guide uses the compiled order.

## Controls

| Command | Behavior |
|---|---|
| `/qt plan` | Inspect the itinerary without changing progress. |
| `/qt mode quests`, `/qt mode full` | Use the compact card or show the area and available next contact previews. |
| `/qt map focus`, `/qt map off` | Show the current pickup label or hide QuestTempo's overlay. |
| `/qt back`, `/qt resume` | Review earlier cards and return to live guidance. Resume also restarts a paused recording timer. |
| `/qt skip`, `/qt undo` | Skip a whole quest in the guide or restore a recent skip. The game log stays intact. |
| `/qt hide`, `/qt show`, `/qt lock`, `/qt unlock` | Control visibility and dragging. Hiding the card suspends quest helpers. Recording continues if enabled. |
| `/qt scale 1`, `/qt opacity 1`, `/qt reset` | Adjust the layout or reset it. Progress and recordings stay intact. |

### Difficulty checks on generated routes

The guide checks the pickup minimum and generally waits until a quest is at most two levels above you. A level 11 quest with a minimum of 6 first qualifies at level 9. Higher known enemy levels or a higher [client difficulty reading](https://github.com/Gethe/wow-ui-source/blob/2b3f09328bec9bc7ccc08aa3a15090d0307d86ac/Interface/AddOns/Blizzard_APIDocumentationGenerated/QuestLogDocumentation.lua) can delay unfinished work. Ready hand-ins stay available. Check the quest color manually if a nominal level is missing.

**No available quest** can mean the log is full, a quest failed, later offers require another level, or the guide has run out of eligible work. Check your log and other local offers. The guide checks again as your level and quest state change. No level check can guarantee a clear path or an isolated encounter.

### Optional interactions

The default is manual play. `/qt quests on` permits one matching quest request per game page you open. The current card, NPC ID, quest ID, live page and quest state must agree. Hold Shift **before** opening a conversation for manual control. Timed, costly, repeatable and object interactions stay manual. Keep other quest automation disabled to avoid competing requests.

A quest with an item choice stays manual unless you also enable `/qt rewards on`. This can commit an irreversible reward selection. [QuestAssist.lua](../addon/QuestTempo/QuestAssist.lua) evaluates live equipment, usable slots, weapon damage and vendor value. It requires consistent observations across deferred reads and defers ambiguous choices to the player. `/qt rewards off` disables item choices. `/qt quests off` disables all interaction requests. [RewardGear.lua](../addon/QuestTempo/RewardGear.lua) can suggest an upgrade after an observed receipt and a matching bag scan. Movement, combat, equipping, vendors and training always remain under player control.

## Record locally

Recording starts only after **`/qt start`** on a level 1 character with zero XP, outside combat. Start before accepting the first quest. The guide works without it.

* Check `/qt preflight`, then `/reload` and repeat the check. Look for a new session number and readable position, XP, active quests and inventory. An in-memory check alone cannot establish disk persistence.
* `/qt checkpoint` takes a state snapshot. Intermediate levels trigger checkpoints by default. Select levels with `/qt checkpoints 2,3`, or use `/qt checkpoints off`.
* `/qt flag obstacle`, `quest`, `crowd` or `guide` mark a category with the current position and step. Free text is discarded. `/qt experiment hide` hides the recording panel.
* `/qt pause` excludes an interruption from the gameplay clock. Use `/qt pause calibration` for analysis breaks. **Both continue collecting events.** A running timer includes time away between sessions when server clock anchors are available. Pause before logging out for an extended break. Use `/qt resume` when ready.
* `/qt end` permanently stops the run. Reaching the target also closes it after a short reconciliation window. QuestTempo resumes an open recording after reload only for the same program key. It preserves a closed or mismatched recording and refuses to replace it.

After logging out normally, back up this character's `SavedVariables/QuestTempo.lua` somewhere private. Back up regularly on long runs. The event stream grows during play and the game may reject oversized saves. The package has no automatic upload, rotation or deletion feature. Use a separate fresh character for another trial.

**Treat the entire file and its directory path as private.** The recorder stores timestamps, detailed movement, encounter data, quest state, group status, inventory, equipment, abilities, game build and locale. A path or timing pattern can identify someone even without a name. There are no chat listeners or player-name fields. Creature GUIDs are converted to temporary unit numbers before storage. No raw GUIDs or arbitrary error messages are saved. The normal guide also saves UI preferences, helper settings, gear reminders and skips per character.

### Measurement boundaries

The append-only stream lives at `QuestTempoDB.playtest`, schema 3. Each observation has an increasing sequence number. Session numbers delimit clock domains. [Recorder.lua](../addon/QuestTempo/Recorder.lua) writes typed tables plus compact position records. Movement is sampled at roughly four readings per second when moving, with additional event-triggered readings. Stable idle periods are thinned. [PlayState.lua](../addon/QuestTempo/PlayState.lua) and [PlayEvents.lua](../addon/QuestTempo/PlayEvents.lua) capture transitions and settled snapshots. Unreadable fields stay absent.

[PlayCombat.lua](../addon/QuestTempo/PlayCombat.lua) distinguishes a combat encounter, a confirmed or inferred kill and a loot inspection. A quest-item absence counts only in an attributable, readable single-source window with matching eligibility and unchanged progress. Empty or ambiguous windows, unlooted kills and inaccessible data leave the outcome unresolved. This screening can select a biased subset. Inspect coverage before interpreting any estimated drop probability. Restricted APIs can also censor encounter timings.

For a local parse, point the following snippet at a private **copy** of the file. The [reader](../optimizer/recording.py) accepts literal tables without executing Lua.

```python
from pathlib import Path
from optimizer.recording import read_recording

run = read_recording(Path("private/QuestTempo.lua"), experiment="QT")
print(run["status"], len(run["events"]), len(run["errors"]))
```

Use a matching real profile for calibration. The synthetic example has a different map, progression and quest catalog.

Pausing the timer still allows movement and exploration XP. The offline `reconstruct` result exposes the last linked `settledCheckpoint` separately from later observations. Check its `valid` flag before using the saved state. Its `after` field holds the latest observed position and XP since that checkpoint, if available. A valid historical snapshot does not clear any errors for the full recording.

## Build a local itinerary

Run `python tools/build_addon.py --out build/intro` to stage the included introduction. For a larger guide, choose one input mode. Both require a reviewed game catalog and a target level from 2 through 30.

**Plan from a catalog.** The [Coldridge example](inputs.md#optional-game-example) creates the files used below. Give the starting map ID and two percentages. The optional `--travel` file supplies map names and dimensions.

```sh
python tools/build_addon.py --catalog build/coldridge/catalog.json \
  --start 1426 30 71 --target 4 --travel build/coldridge/travel.json --out build/game
```

**Import a reviewed itinerary.** Use `--steps` to keep the quest sequence from a matching replay. The importer accepts `route.json`, expanded cards or raw steps. It drops travel, service and leveling rows while preserving each retained card's original `opt-{decision}-{ordinal}` ID. Gaps in numbering are expected.

```sh
python tools/build_addon.py --steps build/guide/route.json \
  --catalog build/coldridge/catalog.json --target 4 --out build/import
```

The [builder](../tools/build_addon.py) refuses an existing destination and synthetic inputs. Review the generated `QuestTempo/Route.lua` before copying the folder to the game. Check the quest IDs, log indices and locations against the intended build. Rebuilding the itinerary can change its saved guide key. Back up recordings before switching.

## Evidence and tests

The card UI, commands, recording logic, introduction sequence and instructions are project code. The [package credits](../addon/QuestTempo/Credits.txt) include the [MIT license](../LICENSE.md) and separate data notices.

* Data from [Efficient Games](https://efficient.games/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The guide uses a subset of quest identifiers, titles and counts from [Forever build 71346](https://raw.githubusercontent.com/JIVESCORP/eg-link-output-wowf/ae3e0bd6a490924fc550dc2e6e4ec3224945d630/data/wowf/1.60.1.71346/quests.enUS.json). The two mail deliveries are separate quests with the same title.
* Data from the [Forever guide's players](https://guide.wow4ever.se/api/v1/licenses) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The guide rounds coordinates to whole percentages for search areas around [Sten](https://guide.wow4ever.se/en/npc/658), [Talin](https://guide.wow4ever.se/en/npc/714), [Grelin](https://guide.wow4ever.se/en/npc/786), [young wolves](https://guide.wow4ever.se/en/npc/705), [boars](https://guide.wow4ever.se/en/npc/708) and [troll whelps](https://guide.wow4ever.se/en/npc/706). These hints carry no claim of exact spawn coordinates.
* [Public Forever relationship notes](https://github.com/Questie/QuestieDB/blob/f310acfb7b5ab4b07231596264d84e75794ecbc8/src/corrections/Forever/traces/foreverQuestRelationTraces.lua) corroborate the planning order 179 → 233 → 234. They cannot establish every hidden server condition. The boar and troll hunts share the trip to Grelin’s camp.
* Game terms and identifiers refer to Blizzard Entertainment's World of Warcraft. The client supplies fonts and UI textures at runtime. The overlay draws its own markers and uses [client map functions](https://github.com/Gethe/wow-ui-source/blob/2b3f09328bec9bc7ccc08aa3a15090d0307d86ac/Interface/AddOns/Blizzard_APIDocumentationGenerated/MapDocumentation.lua). No external art or map files are bundled.

Run `python -m unittest -v tests.test_addon` from the repository root. Install `lupa==2.9` for the Lua 5.1 tests. The [test harness](../tests/test_addon.py) loads the manifest in order against a [mock client](../tests/addon/mock.lua), checks the generated-card contract and transfers a synthetic save between isolated VMs before decoding it in Python. Python and Lupa are unnecessary in the game.
