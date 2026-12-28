-- A stop at a flight master is independent of taking a paid flight.
local _, ns = ...
local read, safe = ns.read, ns.safe

-- Only call while handling TAXIMAP_OPENED. A directory entry alone says
-- nothing about whether this character has learned the destination.
function ns.taxiSlots(visit)
    local slots = type(TaxiNodeGetType)=="function" and type(NumTaxiNodes)=="function"
    local map = read(GetTaxiMapID) or read(C_Map and C_Map.GetBestMapForUnit,"player")
    if type(map)~="number" then return end
    local nodes = read(C_TaxiMap and C_TaxiMap.GetAllTaxiNodes,map)
    if type(nodes)~="table" then return end
    local count = slots and read(NumTaxiNodes)
    local states = Enum and Enum.FlightPathState
    for _,row in ipairs(nodes) do
        local node = safe(row)
        if type(node)=="table" then
            local id, slot = safe(node.nodeID), safe(node.slotIndex)
            local known
            if slots then
                if type(count)=="number" and count<=1000 and type(slot)=="number"
                    and slot>=1 and slot<=count and slot%1==0 then
                    local state = read(TaxiNodeGetType,slot)
                    known = state=="CURRENT" or state=="REACHABLE"
                end
            elseif states then
                local state = safe(node.state)
                known = type(state)=="number" and (state==states.Current or state==states.Reachable)
            end
            if known and type(id)=="number" and id>0 and id<2^31 and id%1==0 then
                visit(id,safe(node.name))
            end
        end
    end
end

local masters, byZone = {}, {}
for _,step in ipairs(ns.route) do
    if step.flightNode then
        masters[step.flightNode] = true
        local zone = step.map
        byZone[zone] = byZone[zone] or {}
        table.insert(byZone[zone],step)
    end
end

function ns.flightKnown(id)
    local saved = ns.db.learnedFlights
    local recorded = ns.play.db and ns.play.db.verifiedNodes
    return (type(saved)=="table" and saved[id]==true)
        or (type(recorded)=="table" and type(recorded[id])=="string")
end

if not next(masters) then return end

function ns.observeMaster()
    if not ns.ready or ns.blocked() then return end
    ns.taxiSlots(function(id)
        if not masters[id] then return end
        if type(ns.db.learnedFlights)~="table" then ns.db.learnedFlights={} end
        ns.db.learnedFlights[id]=true
        if ns.current and ns.current.flightNode==id then
            ns.progressDB().arrived[ns.current.id]=true
        end
    end)
end

-- A close pass can move a planned stop forward. Keep its original ID and
-- hold the card through small movements until the player handles it.
function ns.nearbyMaster(step,p)
    if not p or not byZone[p.map] or step.flightNode or step.levelCheck or step.timeLimit
        or step.urgent or ns.crossedTravel or ns.afk or ns.blocked()
        or read(UnitOnTaxi,"player") or read(UnitIsDeadOrGhost,"player") then return end
    local timers = read(C_QuestLog and C_QuestLog.GetQuestTimers)
    if type(timers)=="table" and next(timers) then return end
    local db = ns.progressDB()
    for _,stop in ipairs(byZone[p.map]) do
        if not db.arrived[stop.id] and not db.skipped[ns.skipKey(stop)]
            and not ns.flightKnown(stop.flightNode)
            and (stop==ns.current or (not ns.review and ns.yards(p,stop)<=45)) then return stop end
    end
end

local nextCheck = 0
function ns.checkMaster()
    if not ns.ready or not ns.current or ns.current.flightNode or ns.review or ns.blocked() then return end
    local now = read(GetTime)
    if not now or now<nextCheck then return end
    nextCheck = now+.5
    local p = ns.position()
    if ns.nearbyMaster(ns.current,p) then ns.refresh(p) end
end
