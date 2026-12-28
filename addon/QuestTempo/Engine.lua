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
    for _,id in ipairs(step.exclusive or {}) do quests[id] = true end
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
    return "q" .. step.quest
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
-- it or block a ready reward.
local function questLevel(n)
    if type(n)=="number" and n>=1 and n<1000 and n%1==0 then return n end
    return 0
end
function ns.requiredLevel(s,f)
    if not s.safeLevel then return 1 end
    local info=f and f.info
    local nominal=math.max(s.questLevel or 0,questLevel(read(Q.GetQuestDifficultyLevel,s.quest)),
        questLevel(info and info.level),questLevel(info and info.difficulty))
    return math.max(s.level,s.safeLevel,nominal-2)
end

-- A turn-in is available for a delivery with no counters, after every
-- required counter has been seen, or on a positive ready signal.
local function canReturn(s,f)
    if not f.active or f.failed then return false end
    if f.ready then return true end
    if s.readyOnly then return false end
    local q = ns.catalog[s.quest]
    for i in pairs(q and q.objectives or {}) do
        if not ns.finishedRow(f.objectives[i]) then return false end
    end
    return true
end

local function available(s,f,facts,bypass)
    if not f or f.failed or f.done or bypass[s.quest] then return false end
    if s.kind=="accept" then
        if f.active then return false end
        for _,id in ipairs(s.requires or {}) do
            if not (facts[id] and facts[id].done) and not bypass[id] then return false end
        end
        for _,id in ipairs(s.exclusive or {}) do
            local conflict=facts[id]
            if conflict and (conflict.active or conflict.done) then return false end
        end
        return true
    elseif s.kind=="objective" then
        return f.active and not f.ready and not ns.metTarget(s,f.objectives[s.index])
    elseif s.kind=="turnin" then
        return canReturn(s,f)
    end
    return false
end

function ns.zoneMap(id)
    return maps[id] ~= nil
end

local function position()
    local map = C_Map or {}
    local zone = read(map.GetBestMapForUnit,"player")
    if not ns.zoneMap(zone) then return end
    local p = read(map.GetPlayerMapPosition,zone,"player")
    if type(p) ~= "table" then return end
    local x,y = safe(p.x),safe(p.y)
    if type(x)=="number" and type(y)=="number" and x>0 and x<1 and y>0 and y<1 then
        return {map=zone,x=x,y=y}
    end
end
ns.position = position

-- Coordinates are used for choosing and grouping work, never for steering.
-- Use a rough zone scale while the client's size API is unavailable.
local sizes = {}
local function yards(a,b)
    if not a or not b or a.map~=b.map then return math.huge end
    local size=sizes[a.map]
    if not size then
        local w,h=read(C_Map and C_Map.GetMapWorldSize,a.map)
        if type(w)=="number" and type(h)=="number" and w>0 and h>0 then
            size={w,h}
            sizes[a.map]=size
        else size={5000,3300} end
    end
    return math.sqrt(((a.x-b.x)*size[1])^2 + ((a.y-b.y)*size[2])^2)
end
ns.yards=yards

local function near(a,b)
    if a.map~=b.map then return false end
    if a.group and a.group==b.group or yards(a,b)<=250 then return true end
    if yards(ns.location,a)<=300 and yards(ns.location,b)<=300 then return true end
    -- Credited spawns can overlap even when two representative pins don't.
    for _,p in ipairs(a.spots or {}) do
        local pin={map=a.map,x=p[1],y=p[2]}
        if yards(pin,b)<=125 then return true end
        for _,q in ipairs(b.spots or {}) do
            if yards(pin,{map=b.map,x=q[1],y=q[2]})<=125 then return true end
        end
    end
    for _,p in ipairs(b.spots or {}) do
        if yards(a,{map=b.map,x=p[1],y=p[2]})<=125 then return true end
    end
    return false
end

local function groupWork(first,work)
    if not first or first.kind~="objective" then return end
    local result={first}
    -- Anchor every comparison to the chosen stop. A chain of overlapping
    -- camps must not turn the entire zone into one list.
    for _,s in ipairs(work) do
        if s~=first and near(first,s) and (not first.urgent or first.quest==s.quest)
            and (not s.urgent or first.quest==s.quest) then
            result[#result+1]=s
        end
    end
    return result
end

-- Handwritten introductions and imported fixed itineraries preserve their
-- reviewed order. A catalog build ranks available work in the current zone
-- and uses the compiled order to resolve ties and missing position data.
local function rank(s,i,origin,level)
    if not program.localOrder or not origin then return i end
    local d=yards(origin,s)
    local active=s.kind~="accept"
    if s.urgent and active then return -100000+i end
    if d==math.huge then
        return 100000+(active and 0 or 2000)+i
    end
    local score=d
    if s.kind=="turnin" then score=score-110
    elseif not active then
        score=score+(d<=160 and -60 or 280)
        if s.questLevel then score=score+math.max(0,level-s.questLevel-1)*50 end
    end
    -- A small preference keeps the current card stable after a log refresh.
    -- Manual undo ends the old selection and must rerank without that bias.
    if s==ns.current and ns.since then score=score-75 end
    return score+i*.001
end

local function generated(facts,level,after,bypass)
    local db=ns.progressDB()
    local chosen,best,locked,full,failed
    local work,seen={},{}
    local space=ns.freeSlots
    if after and space then
        if after.kind=="accept" then space=space-1 end
        if after.kind=="turnin" then space=space+1 end
    end
    for i,s in ipairs(ns.route) do
        local f=facts[s.quest]
        if f and f.failed and f.active and not db.skipped[ns.skipKey(s)] then failed=true end
        if s~=after and not db.skipped[ns.skipKey(s)] and available(s,f,facts,bypass) then
            local required=ns.requiredLevel(s,f)
            local old=program.localOrder and s.kind=="accept" and s.questLevel
                and s.questLevel<level-5 and (s.unlockLevel or 0)<level-5
            if required>level then
                locked=math.min(locked or required,required)
            elseif s.kind=="accept" and space and space<=0 then
                full=true
            elseif not old then
                local duplicate=false
                if s.kind=="objective" then
                    local key=s.quest.."."..s.index
                    duplicate=seen[key]
                    if not duplicate then
                        work[#work+1]=s
                        seen[key]=true
                    end
                end
                if not duplicate then
                    local score=rank(s,i,after or ns.location,level)
                    if not best or score<best then
                        chosen,best=s,score
                    end
                end
            end
        end
    end
    if not after then
        ns.objectiveGroup=groupWork(chosen,work)
        ns.baseIndex=chosen and byId[chosen.id]
        ns.emptyReason=nil
        if not chosen then
            if full then ns.emptyReason="Quest log full. Turn in a completed quest to open a slot."
            elseif failed then ns.emptyReason="Check your quest log for failed quests."
            elseif locked and locked<cap then
                ns.emptyReason="No eligible quests here yet. More quests unlock at level "..locked..". Check Questie for other offers."
            else ns.emptyReason="No more eligible quests in this guide. Check Questie for other offers." end
        end
    end
    return chosen,chosen and chosen.warning
end

-- No projected action writes to a live fact or to SavedVariables.
local function project(facts, after)
    if after and after.quest then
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
    if level >= cap then
        if not after then ns.objectiveGroup,ns.emptyReason=nil,nil end
        return nil
    end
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
        ns.freeSlots = type(used)=="number" and type(capacity)=="number" and capacity>0 and capacity-used or nil
        ns.logFull = ns.freeSlots and ns.freeSlots<=0
    end
    ns.location=moved or position()
    local step, note = ns.choose(facts, level)
    local unchanged=step and ns.current and step.id==ns.current.id
    if unchanged then
        ns.current=step
    elseif step ~= ns.current then
        if ns.since and ns.current then
            local old = ns.current
            local f = facts[old.quest] or {}
            local goal = old.index and f.objectives and f.objectives[old.index]
            local done = f.done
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
    ns.next = step and not ns.objectiveGroup and ns.choose(facts, level, step) or nil
    ns.note, ns.finished = note, level >= cap
    ns.render()
    ns.updateMap()
end
