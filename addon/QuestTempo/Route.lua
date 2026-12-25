-- Handwritten introduction. The coordinates are approximate search areas.
-- A local build replaces only this file with solver output. See docs/addon.md.
local _, ns = ...
local route, catalog = {}, {}
local function step(kind, quest, x, y, text, extra)
    local i, row = #route + 1, extra or {}
    row.kind, row.quest, row.id, row.group, row.decision = kind, quest, "intro-"..i, i, i
    row.area, row.map, row.x, row.y = "Dun Morogh", 1426, x/100, y/100
    row.text, row.unverified = text, true
    if quest then
        local q = catalog[quest]
        row.title, row.requires, row.level = q.title, q.requires, 1
    else
        row.title = "Reach level "..row.level
    end
    route[i] = row
end

local function sten(kind, quest, instructions)
    step(kind, quest, 30, 71, instructions, {name="Sten Stoutarm", npc=658})
end
local function talin(kind, quest, instructions)
    step(kind, quest, 23, 71, instructions, {name="Talin Keeneye", npc=714})
end
local function grelin(kind, quest, instructions)
    step(kind, quest, 25, 76, instructions, {name="Grelin Whitebeard", npc=786})
end

catalog[179] = {title="Dwarven Outfitters", objectives={{"item",750,8}}}
catalog[233] = {title="Coldridge Valley Mail Delivery", requires={179}}
catalog[183] = {title="The Boar Hunter", objectives={{"monster",708,12}}}
catalog[234] = {title="Coldridge Valley Mail Delivery", requires={233}}
catalog[182] = {title="The Troll Cave", objectives={{"monster",706,14}}}

sten("accept", 179, "Start beside the road in Coldridge Valley. Take Sten's wolf hunt.")
step("objective", 179, 29, 73, "Circle south of Sten. Loot the young wolves until the log shows eight meat.",
    {index=1, item=750, mob=705, mapLabel="Wolf meat"})
sten("turnin", 179, "Return to Sten. Compare any offered gear with what you wear.")
sten("accept", 233, "Take the mail west across the valley.")
talin("turnin", 233, "Give Talin the first delivery. Check for two more offers.")
talin("accept", 234, "Take the next delivery. Keep it while hunting nearby.")
talin("accept", 183, "Pick up Talin's boar hunt before leaving.")
step("objective", 183, 21, 71, "Work west from Talin. Pull one small crag boar at a time.",
    {index=1, mob=708, mapLabel="Crag boars"})
talin("turnin", 183, "Double back to Talin for the boar reward.")
grelin("turnin", 234, "Head southeast to Grelin's camp and hand him the mail.")
grelin("accept", 182, "Take the troll hunt before heading south.")
step("level", nil, 25, 75, "If still below level 3, hunt nearby wolves or boars first.", {level=3})
step("objective", 182, 26, 79, "Pull isolated whelps outside the cave. Keep a clear path back to camp.",
    {index=1, mob=706, mapLabel="Troll whelps"})
grelin("turnin", 182, "Return to Grelin. Check weapon proficiency before choosing a reward.")
step("level", nil, 26, 79, "Hunt outside the cave until level 4. Rest between pulls as needed.", {level=4})

ns.program = {key="coldridge-1", route=route, catalog=catalog, target=4, label="Coldridge introduction"}
