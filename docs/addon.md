# QuestTempo in World of Warcraft Forever

The [addon](../addon/QuestTempo/) runs independently of Python. It targets the **Forever 1.60.1 client, interface 16001**, on a Dwarf Warrior. QuestTempo is set up for generated routes through level 30. The included guide is a handwritten, 15-card Coldridge Valley introduction for a new character through level 4. For a longer guide, build a route using a matching game catalog and replay.

## Install and play

1. Exit the game. Copy the entire [QuestTempo folder](../addon/QuestTempo/) under the Forever client's `Interface/AddOns`. The resulting path ends in `Interface/AddOns/QuestTempo/QuestTempo.toc`. Avoid nesting two QuestTempo directories.
2. Enable QuestTempo on the character selection screen. Log in as a Dwarf Warrior in Coldridge Valley. Type `/qt status` to verify the loaded route and card count. The long command is `/questtempo`.
3. Look for Sten by the road and pick up Dwarven Outfitters. Check that the card changes to the hunt. Loot the wolves and watch the live meat counter. Return to Sten for the first mail delivery.
4. The card advances on observed quest state. Carry the second letter while hunting boars, then deliver it at Grelin's camp. The guide waits for level 3 before recommending the troll hunt. At level 4 it stops, even if a reward remains outstanding. Check the quest log.

The amber question mark labels approximate directions. The arrow gives a bearing. Follow the terrain and use the quest log if a point is inaccessible or the offer differs. Live map dimensions and positions can be unavailable, especially during loading. The card stays usable without a bearing.

In full mode, the arrow follows your turns between position samples. It eases small course corrections over 80 milliseconds. New destinations and turns over 60° take effect immediately. The arrow points to the next supplied waypoint. It cannot detect a new obstacle or a change of floor.

## Flight master stops

On a [route with flight node IDs](inputs.md#flight-master-discovery), follow the travel cards to the flight master. Passing within 45 yards can bring a later stop forward. Speak to the master and open the flight map. The guide checks which points are current or reachable and resumes the underlying task. You do not need to buy a flight. Paid travel has its own instructions.

If the game cannot confirm a point you have already learned, use `/qt done` on that service card. Use `/qt skip` to pass it or `/qt undo` to restore a skipped stop. Passing nearby and dismissing the card leave the point unconfirmed. A later planned flight may require a point you skipped.

Confirmed node IDs for the route are saved per character even with recording off. The included Coldridge introduction has no flight master stops.

## Controls

| Command | Behavior |
|---|---|
| `/qt plan`, `/qt plan stops` | Inspect the itinerary or just its travel and service instructions. Page through the list without changing progress. |
| `/qt mode quests`, `/qt mode full` | Switch between a compact quest card and a larger card with bearing and next action. |
| `/qt map focus`, `/qt map all`, `/qt map off` | Mark the current destination, add active objective locations, or clear the overlay. Each card mode remembers its own setting. |
| `/qt back`, `/qt resume` | Review earlier cards and return to live guidance. Resume also restarts a paused recording timer. |
| `/qt skip`, `/qt undo` | Skip a whole quest or an individual non-quest instruction. Undo restores a recent skip. Neither command changes the game log. Level checks remain in force. |
| `/qt done` | Acknowledge a travel or service stop. Travel markers also advance on arrival. |
| `/qt hide`, `/qt show`, `/qt lock`, `/qt unlock` | Control visibility and dragging. Hiding the card suspends quest helpers. Recording continues if enabled. |
| `/qt scale 1`, `/qt opacity 1`, `/qt reset` | Adjust the layout or reset it. Progress and recordings stay intact. |

### Difficulty checks on generated routes

The guide waits until a quest is at most two levels above you and its pickup minimum is met. For example, a level 11 quest that allows pickup at 6 waits until level 9. A stricter forecast or a higher [client difficulty reading](https://github.com/Gethe/wow-ui-source/blob/2b3f09328bec9bc7ccc08aa3a15090d0307d86ac/Interface/AddOns/Blizzard_APIDocumentationGenerated/QuestLogDocumentation.lua) can delay the step further. This applies before travel, pickup and unfinished objectives, even for a quest already in your log. Ready hand-ins are allowed.

If **Quest safety** appears, earn XP wherever you can pull one lower-level enemy at a time. Leave if you have no clear escape route. The card clears its bearing and map pins until you reach the displayed level. QuestTempo then checks your log again. Level checks cannot guarantee safe terrain, enemy strength or a clear retreat.

Generated solo routes exclude The Public Servant (433) and Rockjaw Bonesnappers (1117), except for a hand-in already marked ready by the game. Known enemy levels also constrain hunt suggestions. For older inputs missing quest levels the builder retains the minimum, warns you to check the color and leaves pickup manual. Older hunt steps without a creature ID cannot receive a creature-level check.

### Optional interactions

The default is manual play. `/qt quests on` permits one matching quest request per game page you open. The current card, NPC ID, quest ID, live page and quest state must agree. Hold Shift **before** opening a conversation for manual control. Timed, costly, repeatable and object interactions stay manual. Keep other quest automation disabled to avoid competing requests.

A quest with an item choice stays manual unless you also enable `/qt rewards on`. This can commit an irreversible reward selection. [QuestAssist.lua](../addon/QuestTempo/QuestAssist.lua) evaluates live equipment, usable slots, weapon damage and vendor value. It requires consistent observations across deferred reads and defers ambiguous choices to the player. `/qt rewards off` disables item choices. `/qt quests off` disables all interaction requests. [RewardGear.lua](../addon/QuestTempo/RewardGear.lua) can suggest an upgrade after an observed receipt and a matching bag scan. Movement, combat, equipping, vendors and training always remain under player control.

## Record locally

Recording starts only after **`/qt start`** on a level 1 character with zero XP, outside combat. Use it before accepting the first quest. The guide works without it.

* Check `/qt preflight`, then `/reload` and repeat the check. Look for a new session number and readable position, XP, active quests and inventory. An in-memory check alone cannot establish disk persistence.
* `/qt checkpoint` takes a state snapshot. Intermediate levels trigger checkpoints by default. Select levels with `/qt checkpoints 2,3`, or use `/qt checkpoints off`.
* `/qt flag obstacle`, `quest`, `crowd` or `guide` mark a category with the current position and step. Free text is discarded. `/qt experiment hide` hides the recording panel.
* `/qt pause` excludes an interruption from the gameplay clock. Use `/qt pause calibration` for analysis breaks. **Both continue collecting events.** A running timer includes time away between sessions when server clock anchors are available. Pause before logging out for an extended break. Use `/qt resume` when ready.
* `/qt end` permanently stops the run. Reaching the target also closes it after a short reconciliation window. QuestTempo resumes an open recording after reload only for the same program key. It preserves a closed or mismatched recording and refuses to replace it.

After logging out normally, back up this character's `SavedVariables/QuestTempo.lua` somewhere private. Back up regularly on long runs. The event stream grows during play and the game may reject oversized saves. The package has no automatic upload, rotation or deletion feature. Use a separate fresh character for another trial.

**Treat the entire file and its directory path as private.** The recorder stores timestamps, detailed movement, encounter data, quest state, group status, inventory, equipment, abilities, game build and locale. A path or timing pattern can identify someone even without a name. There are no chat listeners or player-name fields. Creature GUIDs are converted to temporary unit numbers before storage. No raw GUIDs or arbitrary error messages are saved. The normal guide also saves UI preferences, helper settings, gear reminders, skips and acknowledgments per character.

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

For the packaged introduction alone, run `python tools/build_addon.py --out build/intro`. To generate an alternative from public quest facts, follow the [input guide](inputs.md). The following commands stage a separate folder. The fetch step requests external data.

```sh
python tools/coldridge.py --fetch
python -m optimizer generate --profile build/coldridge/profile.json --out build/guide
python tools/build_addon.py --steps build/guide/route.json \
  --catalog build/coldridge/catalog.json --target 4 --out build/game
```

Review the cards before copying `build/game/QuestTempo` into the client. Use a new output directory for another build. The [builder](../tools/build_addon.py) refuses an existing destination and inputs marked `synthetic: true`. Check that the quest IDs and objective indices match your game build.

For a larger itinerary, supply a matching catalog and replay. Pass the replay's final player level as `--target`. The preferred input is the optimizer's `route.json`, which includes expanded cards. Raw replay steps also work. In the latter case, each record carries a decision number, action kind, instruction and `[uiMapID, xPercent, yPercent]`. A quest pickup or turn-in references a numeric quest ID. An objective contains one or more `[questID, logIndex, targetCount]` triples. The log index starts at one and the target count is cumulative. The last step must be a fallback hunt to the target level. The builder reads catalog requirements, titles, contacts, counters and optional hunt locations. It excludes unrelated metadata and escapes Lua and UI delimiters.

[Engine.lua](../addon/QuestTempo/Engine.lua) reconciles shared goals independently. If one quest is already done, the next remaining counter at the same stop still applies. If the entire stop is satisfied, its preceding travel instructions disappear. Skips and helper permissions are keyed to the program. Forecast card IDs keep their `opt-{decision}-{ordinal}` form for later analysis. Temporary level checks use `wait-{card ID}-{level}` so the recorder can separate unplanned leveling from the original task.

## Evidence and tests

The card UI, commands, recording logic, introduction sequence and instructions are project code. The [package credits](../addon/QuestTempo/Credits.txt) include the [MIT license](../LICENSE.md) and separate data notices.

* Data from [Efficient Games](https://efficient.games/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The guide uses a subset of quest identifiers, titles and counts from [Forever build 71346](https://raw.githubusercontent.com/JIVESCORP/eg-link-output-wowf/ae3e0bd6a490924fc550dc2e6e4ec3224945d630/data/wowf/1.60.1.71346/quests.enUS.json). The two mail deliveries are separate quests with the same title.
* Data from the [Forever guide's players](https://guide.wow4ever.se/api/v1/licenses) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The guide rounds coordinates to whole percentages for search areas around [Sten](https://guide.wow4ever.se/en/npc/658), [Talin](https://guide.wow4ever.se/en/npc/714), [Grelin](https://guide.wow4ever.se/en/npc/786), [young wolves](https://guide.wow4ever.se/en/npc/705), [boars](https://guide.wow4ever.se/en/npc/708) and [troll whelps](https://guide.wow4ever.se/en/npc/706). These hints carry no claim of exact spawn coordinates.
* [Public Forever relationship notes](https://github.com/Questie/QuestieDB/blob/f310acfb7b5ab4b07231596264d84e75794ecbc8/src/corrections/Forever/traces/foreverQuestRelationTraces.lua) corroborate the planning order 179 → 233 → 234. They cannot establish every hidden server condition. The boar and troll hunts share the trip to Grelin’s camp.
* Game terms and identifiers refer to Blizzard Entertainment's World of Warcraft. The client supplies fonts and UI textures at runtime. The overlay draws its own markers and uses [client map functions](https://github.com/Gethe/wow-ui-source/blob/2b3f09328bec9bc7ccc08aa3a15090d0307d86ac/Interface/AddOns/Blizzard_APIDocumentationGenerated/MapDocumentation.lua). No external art or map files are bundled.

Run `python -m unittest -v tests.test_addon` from the repository root. Install `lupa==2.9` for the Lua 5.1 tests. The [test harness](../tests/test_addon.py) loads the manifest in order against a [mock client](../tests/addon/mock.lua), checks the generated-card contract and transfers a synthetic save between isolated VMs before decoding it in Python. Python and Lupa are unnecessary in the game.
