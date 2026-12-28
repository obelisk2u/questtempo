-- Character state is reconciled by quest ID. A saved step number is never evidence
-- that a quest was accepted or completed.
local _, ns = ...
local Q = C_QuestLog or {}

local function safe(v)
    if not issecretvalue or issecretvalue(v) or (canaccessvalue and not canaccessvalue(v)) then return nil end
    if type(v) == "table" and ((canaccesstable and not canaccesstable(v))
        or (issecrettable and issecrettable(v))) then return nil end
    return v
end

local function read(fn, ...)
    if type(fn) ~= "function" then return nil end
    local ok, a, b, c = pcall(fn, ...)
    if not ok then return nil end
    return safe(a), safe(b), safe(c)
end
ns.safe, ns.read = safe, read

local function blocked()
    return not issecretvalue or ns.combat or (InCombatLockdown and InCombatLockdown())
end
ns.blocked = blocked

-- Only the matching guide can request a quest interaction or persist a step.
local program = ns.program
local quests, parents, byId, maps = {}, {}, {}, {}
local accepted, turnedIn, removed = {}, {}, {}
local cap = program.target
ns.route, ns.catalog = program.route, program.catalog
ns.cap, ns.known, ns.byId, ns.facts = cap, quests, byId, {}
for index, step in ipairs(ns.route) do
    byId[step.id] = index
    maps[step.map] = step.area
    if step.quest then
        quests[step.quest] = true
        if step.kind == "accept" then parents[step.quest] = step.requires end
    end
    for _,id in ipairs(step.requires or {}) do quests[id] = true end
end
ns.maps = maps

function ns.progressDB()
    return ns.progress
end

function ns.guidedHelpers()
    local p = ns.play
    return ns.ready and not ns.ineligible and not ns.finished and ns.db
        and ns.progressDB().key == program.key and not p.loadFailure and not p.error
        and (not p.db or p.db.status ~= "paused")
end

-- A requested operation is distinct from the corresponding game event.
function ns.assistLog(action,result,id,reward,npc)
    local p = ns.play
    if not p.active() then return end
    local row = {action=action, result=result, quest=id, npc=npc}
    if reward then
        row.item, row.index, row.count = reward.itemID, reward.index, reward.count
    elseif action=="settings" then
        row.quests, row.rewards = ns.progressDB().autoQuests==true, ns.progressDB().autoRewards==true
    end
    p.protect("assist",p.push,"assist",row)
end

function ns.Record(action,step,extra)
    if ns.play.active() then ns.play.protect("step",ns.play.step,action,step,extra) end
end

function ns.observe(event, id)
    id = safe(id)
    if not id or not quests[id] then return end
    if event == "QUEST_ACCEPTED" then
        accepted[id],removed[id] = true,nil
        ns.progressDB().skipped["q" .. id] = nil
    elseif event == "QUEST_TURNED_IN" then
        accepted[id], turnedIn[id] = nil, true
    elseif event == "QUEST_REMOVED" then
        accepted[id],removed[id] = nil,true -- removal also fires after payment
    end
end

local function objectives(id)
    local raw, list = read(Q.GetQuestObjectives, id), {}
    if type(raw) == "table" then
        -- Some objectives start after an omitted delivery or supplied item.
        -- Lua 5.1's length operator stops unpredictably on a sparse array.
        for i = 1, 32 do
            local o = safe(raw[i])
            if type(o) == "table" then
                list[i] = { text = safe(o.text), type = safe(o.type), finished = safe(o.finished),
                    numFulfilled = safe(o.numFulfilled), numRequired = safe(o.numRequired) }
            end
        end
    end
    return list
end

local function query(id)
    if turnedIn[id] then return {done=true,active=false} end
    local done = read(Q.IsQuestFlaggedCompleted, id)
    local on = read(Q.IsOnQuest, id)
    local index = read(Q.GetLogIndexForQuestID, id)
    local entry = type(index) == "number" and index > 0 and read(Q.GetInfo, index)
    local info
    if type(entry) == "table" and safe(entry.questID) == id and not safe(entry.isHeader) then
        info = {questID = id, title = safe(entry.title), level = safe(entry.level),
            difficulty = safe(entry.difficultyLevel)}
    end
    if on == true or info then accepted[id],removed[id] = nil,nil end
    local active = on == true or info ~= nil or accepted[id] == true
    if done == nil and ns.facts[id] then done = ns.facts[id].done end
    if on == nil and not active and not removed[id] and ns.facts[id] then active = ns.facts[id].active end
    local fact = { done = done == true, active = active and not done, info = info }
    if fact.active then
        fact.objectives = objectives(id)
        fact.failed = read(Q.IsFailed, id) == true
        fact.ready = read(Q.ReadyForTurnIn, id) == true or read(Q.IsComplete, id) == true
    end
    return fact
end

function ns.skipKey(step)
    if step.quest and step.kind ~= "travel" then return "q" .. step.quest end
    return "s" .. step.id
end

-- Accepting a child is sufficient to bypass its ancestors in this route.
-- Keep this inference out of the character's actual completed-quest history.
local function bypassed(facts)
    local result = {}
    local function visit(id)
        for _, parent in ipairs(parents[id] or {}) do
            if not result[parent] then
                result[parent] = true
                visit(parent)
            end
        end
    end
    for id, f in pairs(facts) do if f.active or f.done then visit(id) end end
    return result
end

function ns.finishedRow(goal)
    return goal and (goal.finished==true or (type(goal.numRequired)=="number" and goal.numRequired>0
        and type(goal.numFulfilled)=="number" and goal.numFulfilled>=goal.numRequired))
end

function ns.metTarget(step, goal)
    return ns.finishedRow(goal) or (step.partial and goal
        and type(goal.numFulfilled)=="number" and goal.numFulfilled>=step.partial)
end

-- A public client reading can raise the generated solo floor, never lower
-- it or block a ready reward. Explicit hunts only need their mob's floor.
local function questLevel(n)
    if type(n)=="number" and n>=1 and n<1000 and n%1==0 then return n end
    return 0
end
function ns.requiredLevel(s,f)
    if not s.safeLevel then return 1 end
    if s.kind=="level" then return math.min(s.level,s.safeLevel) end
    local info=f and f.info
    local nominal=math.max(s.questLevel or 0,questLevel(read(Q.GetQuestDifficultyLevel,s.quest)),
        questLevel(info and info.level),questLevel(info and info.difficulty))
    return math.max(s.level,s.safeLevel,nominal-2)
end

local function eligible(step, f, facts, bypass, level)
    if f and (f.done or bypass[step.quest]) then return false end
    if not (f and f.active) then
        for _, id in ipairs(step.requires or {}) do
            if not (facts[id] and facts[id].done) and not bypass[id] then return false end
        end
    end
    if step.kind == "level" then return level < step.level end
    if step.kind == "travel" or step.kind == "service" then return not (f and f.active) end
    if not f then return false end
    if step.kind == "accept" then
        return not f.active and (step.safeLevel~=nil or level >= (step.level or 1))
    end
    if not f.active then return false end
    if step.kind == "objective" then
        local goal = step.index and f.objectives and f.objectives[step.index]
        return not f.ready and not ns.metTarget(step,goal)
    end
    -- Delivery quests can lack explicit objectives. The corresponding turn-in
    -- doubles as directions to the destination for these quests.
    return step.kind == "turnin" and (not step.readyOnly or f.ready)
end

-- A temporary step keeps the underlying route and forecast IDs intact.
-- There is deliberately no destination, target creature or NPC interaction.
local function levelCheck(s,required)
    local goal=math.min(required,cap)
    local wait=required>=cap and "Leave this quest for after the guide." or
        "Wait on "..s.title.." until level "..goal.."."
    if s.kind=="level" then wait="Avoid this camp for now." end
    return {id="wait-"..s.id.."-"..goal,group=s.group,decision=s.decision,
        kind="level",level=goal,levelCheck=true,area="Quest safety",title="Reach level "..goal,
        text=wait.." Hunt lower-level enemies one at a time. If there is no escape route, leave and earn XP elsewhere."}
end

function ns.zoneMap(id)
    return maps[id] ~= nil
end
local function position()
    local map = C_Map or {}
    local zone=read(map.GetBestMapForUnit,"player")
    if not ns.zoneMap(zone) then return end
    local p = read(map.GetPlayerMapPosition,zone,"player")
    if type(p) ~= "table" then return end
    local x,y = safe(p.x),safe(p.y)
    if type(x)=="number" and type(y)=="number" and x>0 and x<1 and y>0 and y<1 then
        return {map=zone,x=x,y=y}
    end
end
local function yards(p, step)
    if not p or not step or p.map~=step.map then return math.huge end
    -- Derive dimensions in the running client. No external map-size table.
    local m = C_Map or {}
    local width,height = read(m.GetMapWorldSize,p.map)
    if type(width)~="number" or type(height)~="number" or width<=0 or height<=0 then
        return math.huge
    end
    return math.sqrt(((p.x-step.x)*width)^2 + ((p.y-step.y)*height)^2)
end
ns.position, ns.yards = position, yards

-- Combat freezes the card. Remember only an ordered run of travel points
-- actually entered on foot, with one fresh, readable position per point.
-- Applying these crossings to saved progress waits until lockdown ends.
function ns.sampleCombatTravel()
    local current=ns.current
    if not ns.ready or ns.review or not current or current.kind~="travel" then return end
    local pending=ns.crossedTravel
    local i=pending and pending.last+1 or byId[current.id]
    local target=ns.route[i]
    if not target or target.kind~="travel" or not target.x or not target.y then return end
    if yards(position(),target)>(target.radius or 12) then return end
    if (UnitOnTaxi and read(UnitOnTaxi,"player")~=false)
        or (UnitIsDeadOrGhost and read(UnitIsDeadOrGhost,"player")~=false) then return end
    ns.crossedTravel={first=pending and pending.first or i,last=i}
end

-- Reconcile through normal step selection and END/START logging. Never
-- apply a leftover crossing to a different card after a resync or switch.
local function resolveTravel()
    local pending=ns.crossedTravel
    if not pending or ns.review then return end
    if ns.current~=ns.route[pending.first] then ns.crossedTravel=nil return end
    if not ns.location then return end
    if ns.location.map~=ns.current.map then ns.crossedTravel=nil return end
    ns.progressDB().arrived[ns.current.id]=true
    pending.first=pending.first+1
end

-- Hold travel until the following action still needs doing. One shared stop
-- can span any number of independent quest rows, including partial goals.
local function generated(facts,level,after,bypass)
    local db=ns.progressDB()
    local leg,group
    for i,s in ipairs(ns.route) do
        if group and group~=s.group then leg,group=nil,nil end
        local pending=s~=after and not db.arrived[s.id] and not db.skipped[ns.skipKey(s)]
        if s.kind=="travel" then
            if pending and not leg then leg=s end
        else
            group=s.group
            if pending and after and s.flightNode and ns.flightKnown(s.flightNode) then
                pending=false
            elseif pending and not after and s.kind=="service" and ns.play and ns.play.service(s) then
                db.arrived[s.id]=true
                ns.Record("SKIP",s,{seconds=0,reason="already satisfied"})
                pending=false
            end
            if pending and eligible(s,facts[s.quest],facts,bypass,level) then
                local step=leg or s
                if not after then ns.baseIndex=byId[step.id] end
                -- A shared hunt's text may mention all its counters. Check
                -- them together before suggesting even its first waypoint.
                local needed,waitFor=ns.requiredLevel(s,facts[s.quest]),s
                local notes={}
                if s.kind=="objective" then
                    if s.warning then notes[1]=s.warning end
                    if s.partial then notes[#notes+1]="Stop at "..s.partial.." for now." end
                    for j=i+1,#ns.route do
                        local other=ns.route[j]
                        if other.group~=group then break end
                        if not db.skipped[ns.skipKey(other)] and
                            eligible(other,facts[other.quest],facts,bypass,level) then
                            local floor=ns.requiredLevel(other,facts[other.quest])
                            if floor>needed then needed,waitFor=floor,other end
                            notes[#notes+1]="Also • "..other.mapLabel
                        end
                    end
                end
                if level<needed then return levelCheck(waitFor,needed) end
                if leg then
                    if not after then
                        local name=s.name or s.mapLabel or s.title
                        local number=byId[leg.id]
                        local first,last=number,number
                        while first>1 and ns.route[first-1].kind=="travel" do first=first-1 end
                        while last<#ns.route and ns.route[last+1].kind=="travel" do last=last+1 end
                        return leg,("Waypoint %d/%d to %s. Unverified. Use /qt done if past this point."):format(
                            number-first+1,last-first+1,name)
                    end
                    return leg,"Use /qt done if already there."
                end
                if s.kind=="service" then return s,"After this stop type /qt done, or /qt skip." end
                if #notes>0 then return s,table.concat(notes,"  ") end
                return s,s.warning
            end
        end
    end
end

-- No projected action writes to a live fact or to SavedVariables.
local function project(facts, after)
    if after and after.quest and after.kind ~= "travel" then
        local projected = {}
        for k, v in pairs(facts) do projected[k] = v end
        local id = after.quest
        local f = {active = true, objectives = {}}
        if after.kind == "turnin" then
            f.done, f.active = true, false
        elseif after.kind == "objective" then
            if after.index then
                for i, v in pairs(facts[id].objectives or {}) do f.objectives[i] = v end
                f.objectives[after.index] = after.partial and {numFulfilled=after.partial} or {finished=true}
                local rows = ns.catalog and ns.catalog[id] and ns.catalog[id].objectives
                if after.lastObjective then f.ready=true
                elseif rows and next(rows) then
                    f.ready = true
                    for i in pairs(rows) do
                        if not ns.finishedRow(f.objectives[i]) then f.ready=false break end
                    end
                end
            else f.ready = true end
        end
        projected[id] = f
        return projected
    end
    return facts
end

function ns.choose(facts, level, after)
    if after and after.kind == "level" then level = after.level end
    if level >= cap then return nil end
    facts = project(facts, after)
    local bypass = bypassed(facts)
    return generated(facts,level,after,bypass)
end

-- Match a conversation by actor, never by proximity or a shared quest title.
local function contact(s)
    if not s or s.object or (s.kind~="turnin" and s.kind~="accept") then return end
    local id=s.npc
    if type(id)=="number" and id>0 then return id end
end

-- Preview the rest of this conversation before the quest window covers the
-- card. Reuse the route chooser so prerequisites, skips and live log state
-- apply to each offer, including a second pickup after the first.
function ns.sameContactSteps()
    local step,nextStep=ns.current,ns.next
    local npc=contact(step)
    if not npc or ns.review or contact(nextStep)~=npc then return end
    if not ns.facts[step.quest] or ns.facts[step.quest].failed then return end
    local seen,steps,facts={[step.quest]=true},{},ns.facts
    while contact(nextStep)==npc and nextStep.map==step.map and not seen[nextStep.quest] do
        local f=ns.facts[nextStep.quest]
        if not f or f.failed or (nextStep.kind=="turnin" and not f.ready) then break end
        steps[#steps+1]=nextStep
        seen[nextStep.quest]=true
        facts=project(facts,step)
        step=nextStep
        nextStep=ns.choose(facts,ns.level,step)
    end
    if #steps>0 then return steps end
end

local function now() return read(GetTime) or 0 end

function ns.log(action, reason)
    local step = ns.current
    if not step then return end
    local seconds = ns.since and math.max(0, now() - ns.since) or 0
    ns.Record(action, step, {seconds = seconds, reason = reason})
    ns.since = nil
end

function ns.refresh(moved)
    if not ns.db or blocked() or not ns.ready then return end
    local level = moved and ns.level or read(UnitLevel, "player")
    if type(level) ~= "number" or level < 1 then return end
    ns.level = level
    local facts = ns.facts
    if not moved then
        facts = {}
        for id in pairs(quests) do
            local before = ns.facts[id]
            -- A confirmed, non-repeatable turn-in is final for this session.
            -- Keep the live snapshot for bag, money and XP-only updates.
            local f
            if before and (ns.reuseLog or before.done) and not accepted[id] and not turnedIn[id] then f=before
            else f=query(id) end
            facts[id] = f
        end
        ns.facts = facts
        local _,used = read(Q.GetNumQuestLogEntries)
        local capacity = read(Q.GetMaxNumQuestsCanAccept)
        ns.logFull = type(used)=="number" and type(capacity)=="number" and used>=capacity
    end
    ns.location=moved or position()
    resolveTravel()
    local step, note = ns.choose(facts, level)
    local following
    if step and ns.nearbyMaster then
        local stop = ns.nearbyMaster(step,ns.location)
        if stop then following,step=step,stop end
    end
    if step and step.flightNode then
        note="Open the flight map. No purchase needed. Already learned? Use /qt done."
    end
    local unchanged=step and ns.current and step.id==ns.current.id
    if unchanged then
        ns.current=step
    elseif step ~= ns.current then
        if ns.since and ns.current then
            local old = ns.current
            local f = facts[old.quest] or {}
            local goal = old.index and f.objectives and f.objectives[old.index]
            local done = f.done or (old.kind == "level" and level >= old.level)
                or ((old.kind=="travel" or old.kind=="service") and ns.progressDB().arrived[old.id])
                or (old.kind == "accept" and f.active)
                or (old.kind == "objective" and (f.ready or ns.metTarget(old,goal)))
            if done then ns.log("END", "progress") else ns.log("PAUSE", moved and "nearby" or "resync") end
        end
        ns.review, ns.current = nil, step
        ns.progressDB().current = step and step.id
    end
    if ns.current and not ns.since and not ns.afk then
        ns.since = now()
        ns.Record("START", step, {seconds = 0})
    end
    ns.next = following or (step and not step.levelCheck and ns.choose(facts, level, step) or nil)
    ns.note, ns.finished = note, level >= cap
    ns.render()
    -- Keep the navigation guard through rendering, including the final
    -- crossing. A new card may also happen to be inside its own radius.
    local pending=ns.crossedTravel
    if pending and (pending.first>pending.last or ns.current~=ns.route[pending.first]) then
        ns.crossedTravel=nil
    end
    ns.updateMap()
end
