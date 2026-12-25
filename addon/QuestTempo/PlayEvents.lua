-- Session boundaries, checkpoints and event collection. Register only during
-- a live experiment. No secure hooks, UI manipulation or simulated input.
local _,ns=...
local P=ns.play
if not P then return end
local num,str,tab,bool,read=P.num,P.str,P.table,P.bool,ns.read
local frame=CreateFrame("Frame")
local tick,hud,cleanup,checkpoint,settle,lastMotion,lastTurn,lastSearch=0,0,0
local dirty={}
local function request(...)
    for i=1,select("#",...) do dirty[select(i,...)]=true end
end

local function capture(reason)
    local row=P.snapshot(reason,checkpoint and checkpoint.seq)
    if row and checkpoint then
        checkpoint.state=row.seq
        if reason=="settled" then checkpoint.settled=true end
    end
end
function P.checkpoint(trigger,manual,at)
    if not P.active() then return end
    local d=P.db
    local l=trigger and trigger.level or num(read(UnitLevel,"player"))
    local r=P.position({level=l,manual=manual,trigger=trigger and trigger.seq,
        server=num(read(GetServerTime)),combat=bool(read(UnitAffectingCombat,"player"))})
    P.push("checkpoint",r,at)
    checkpoint={at=at,session=d.session,seq=r.seq,level=l,manual=manual}
    d.checkpoints[#d.checkpoints+1]=checkpoint
    P.motion(at,true)
    P.protect("checkpoint",capture,"checkpoint")
    settle=at+1
    P.say("Checkpoint "..#d.checkpoints.." • level "..(l or "?")..
        ". Keep playing or log out safely, then copy this character's QuestTempo.lua. /reload also saves.")
end
local function level(at,l,source)
    if not l or l<1 or l>P.target() then return end
    local d=P.db
    local r=P.xp()
    if r.level~=l then
        -- A synchronous level event can precede UnitLevel/UnitXP by a frame.
        r.observedLevel,r.observedXP=r.level,r.xp
        r.maxXP,r.xp,r.cumulative=nil,nil,nil
    end
    r.level,r.event=l,source
    if d.marks[l] then
        r.duplicate=d.marks[l]
        P.push("level",r,at)
        return
    end
    P.push("level",r,at)
    d.marks[l]=r.seq
    d.maxLevel=math.max(l,d.maxLevel or l)
    if l==P.target() then
        P.elapsed(at)
        d.finish=r.seq
        P.push("finish",{level=l,trigger=r.seq,server=num(read(GetServerTime)),event=source},at)
        P.motion(at,true)
        P.protect("finish",P.snapshot,"finish",r.seq)
        d.status="complete"
        P.say("Level "..l.." • endpoint recorded. Log out normally and back up QuestTempo.lua.")
        -- Keep a short reconciliation window because PLAYER_LEVEL_UP can
        -- arrive before UnitXP updates. Never move the experimental endpoint.
        P.finalAt=at
        ns.cancelQuestHelper()
        P.protect("panel",P.ui)
        return
    end
    for _,n in ipairs(d.levels or P.cfg.checkpoints) do
        if l==n then P.checkpoint(r,false,at) break end
    end
    settle=at+1
end
function P.enter(at)
    P.elapsed(at)
    P.inWorld=true
    P.push("enter",{server=num(read(GetServerTime))},at)
    P.motion(at,true)
    P.protect("initial",P.snapshot,"enter")
    P.progress(P.now())
    local l=num(read(UnitLevel,"player"))
    if l then P.db.maxLevel=math.max(l,P.db.maxLevel or 0) end
    settle=at+1.5
end
local function leave(at,logout)
    P.elapsed(at)
    if P.inWorld then P.motion(at,true) end
    if logout or P.inWorld then
        if checkpoint and checkpoint.settled then checkpoint=nil end
        P.protect("departure",capture,logout and "logout" or "leave")
    end
    P.push(logout and "logout" or "leave",{server=num(read(GetServerTime))})
    P.inWorld=false
    P.resetFight()
    if logout then P.db.closedAt=num(read(GetServerTime)) P.close() end
end
local function advance(dt)
    if P.finalAt then
        local now=P.now()
        if now and now-P.finalAt>=1.5 and (not ns.blocked() or now-P.finalAt>=15) then
            P.protect("settled",P.snapshot,"settled",P.db.finish)
            P.finalAt=nil
            P.close()
        end
        return
    end
    tick,hud,cleanup=tick+dt,hud+dt,cleanup+dt
    if not P.active() or not P.inWorld then return end
    if tick<.125 then return end
    tick=0
    local at=P.now()
    if not at then P.db.clockErrors=(P.db.clockErrors or 0)+1 return end
    local facing=num(read(GetPlayerFacing))
    local turning=facing and lastTurn and math.abs(facing-lastTurn)>.45
    if not lastMotion or at-lastMotion>=.245 or turning then
        lastMotion,lastTurn=at,facing
        P.motion(at,turning)
        P.health(at)
    end
    for k in pairs(dirty) do
        P.protect(k,P.component,k,at)
        dirty[k]=nil
    end
    if settle and at>=settle and not ns.blocked() then
        P.protect("settling",capture,"settled")
        P.progress(P.now())
        checkpoint,settle=nil,nil
    end
    if not lastSearch or at-lastSearch>=3 then
        lastSearch=at
        P.nearest(at)
    end
    if hud>=1 then
        P.elapsed(at)
        P.protect("panel",P.ui)
        hud=0
    end
    if cleanup>=30 then
        P.expire(at)
        P.memory(false)
        cleanup=0
    end
end
local function update(_,dt)
    P.protect("sampling",advance,dt)
end

local function speaker()
    return P.creature(read(UnitGUID,"npc")) or P.creature(read(UnitGUID,"questnpc"))
end
local function linkID(link)
    if str(link) then return tonumber(link:match("item:(%d+)")) end
end
local function quests(e,at,a,b,c)
    if e=="QUEST_LOG_UPDATE" or e=="QUEST_WATCH_UPDATE" or e=="QUEST_LOG_CRITERIA_UPDATE" then
        if e~="QUEST_LOG_UPDATE" then P.push(e,{quest=num(a)},at) end
        P.progress(at)
        return
    end
    local who=speaker()
    local r=P.position({npc=who})
    if e=="QUEST_ACCEPTED" or e=="QUEST_REMOVED" or e=="QUEST_TURNED_IN" or e=="QUEST_AUTOCOMPLETE" then
        r.quest=num(a)
        if e=="QUEST_TURNED_IN" then r.xp,r.money=num(b),num(c) end
    elseif e=="QUEST_LOOT_RECEIVED" then
        r.quest,r.item,r.quantity=num(a),linkID(b),num(c)
    elseif e=="QUEST_DETAIL" or e=="QUEST_PROGRESS" or e=="QUEST_COMPLETE" then
        r.quest=num(read(GetQuestID))
        if e=="QUEST_COMPLETE" then
            local function rewards(kind,fn)
                local n=num(read(fn))
                if not n or n<0 or n>32 then return end
                local result={}
                for i=1,n do
                    local ok,_,_,quantity,_,_,id=pcall(GetQuestItemInfo,kind,i)
                    if ok and num(id) then result[i]={item=id,quantity=num(quantity)} end
                end
                return result
            end
            r.choices=rewards("choice",GetNumQuestChoices)
            r.rewards=rewards("reward",GetNumQuestRewards)
            r.xp,r.money=num(read(GetRewardXP)),num(read(GetRewardMoney))
        end
    end
    P.push(e,r,at)
    if e=="GOSSIP_SHOW" or e=="QUEST_GREETING" then
        local menu=tab(read(C_GossipInfo and C_GossipInfo.GetAvailableQuests))
        local n=num(read(GetNumAvailableQuests))
        for i=1,math.min(64,menu and #menu or n or 0) do
            local entry=menu and tab(menu[i])
            local id=entry and num(entry.questID)
            if not id and not menu then
                local ok,_,_,_,_,qid=pcall(GetAvailableQuestInfo,i)
                if ok then id=num(qid) end
            end
            if id then P.push("availability",{npc=who,quest=id,map=r.map,x=r.x,y=r.y},at) end
        end
    end
    P.motion(at,true)
    P.progress(at)
end
local function shop(e,at)
    local merchant=e=="MERCHANT_SHOW" or e=="MERCHANT_CLOSED"
    local open=e=="MERCHANT_SHOW" or e=="TRAINER_SHOW"
    local r=P.position({event=e,open=open,npc=speaker(),money=num(read(GetMoney))})
    if open and merchant then
        r.repair=num(read(GetRepairAllCost))
        local n=num(read(GetMerchantNumItems))
        if n then
            r.goods={}
            for i=1,math.min(n,150) do
                local row=tab(read(C_MerchantFrame and C_MerchantFrame.GetItemInfo,i))
                local item=num(read(GetMerchantItemID,i)) or linkID(read(GetMerchantItemLink,i))
                if row and item then
                    r.goods[i]={item=item,price=num(row.price),stack=num(row.stackCount),
                        available=num(row.numAvailable),purchasable=bool(row.isPurchasable)}
                end
            end
        end
    elseif open then
        local n=num(read(GetNumTrainerServices))
        if n then
            r.services={}
            for i=1,math.min(n,160) do
                local _,_,state=read(GetTrainerServiceInfo,i)
                local link=str(read(GetTrainerServiceItemLink,i))
                r.services[i]={cost=num(read(GetTrainerServiceCost,i)),state=str(state),
                    spell=link and tonumber(link:match("spell:(%d+)"))}
            end
        end
    end
    P.push(merchant and "merchant" or "trainer",r,at)
    P.motion(at,true)
    request("bags","gear","stats","spells")
end

local function routeEvent(e,at,a,b,c,d,f)
    if e=="PLAYER_ENTERING_WORLD" then P.enter(at)
    elseif e=="PLAYER_LOGOUT" or e=="PLAYER_LEAVING_WORLD" then leave(at,e=="PLAYER_LOGOUT")
    elseif e=="PLAYER_LEVEL_UP" then level(at,num(a),"PLAYER_LEVEL_UP")
    elseif e=="PLAYER_XP_UPDATE" or e=="UPDATE_EXHAUSTION" then
        P.health(at)
        local r=P.xp()
        r.event=e
        P.push("xp",r,at)
        if r.level and P.db.maxLevel and r.level>P.db.maxLevel and e=="PLAYER_XP_UPDATE" then
            level(at,r.level,e)
        end
    elseif e=="MAP_EXPLORATION_UPDATED" then P.push("exploration",P.position({event=e}),at)
    elseif e:find("^QUEST_") or e=="GOSSIP_SHOW" or e=="GOSSIP_CLOSED" then quests(e,at,a,b,c)
    elseif e=="MERCHANT_SHOW" or e=="MERCHANT_CLOSED" or e=="TRAINER_SHOW" or e=="TRAINER_CLOSED" then
        shop(e,at)
    elseif e=="PLAYER_MONEY" then P.push("money",{money=num(read(GetMoney))},at)
    elseif e=="UI_ERROR_MESSAGE" then
        -- Numeric client error only. Localized text can contain a name.
        P.push(e,{code=num(a),money=num(read(GetMoney)),quest=ns.current and ns.current.quest},at)
    elseif e=="BANKFRAME_OPENED" or e=="BANKFRAME_CLOSED" or e=="MAIL_SHOW" or e=="MAIL_CLOSED"
        or e=="TRADE_SHOW" or e=="TRADE_CLOSED" then P.push(e,nil,at)
    elseif e=="BAG_UPDATE_DELAYED" then P.component("bags",at)
    elseif e=="PLAYER_EQUIPMENT_CHANGED" then
        P.push(e,{slot=num(a),added=bool(b),item=num(a) and num(read(GetInventoryItemID,"player",a))},at)
        P.component("gear",at)
        P.component("stats",at)
    elseif e=="UPDATE_INVENTORY_DURABILITY" then request("gear")
    elseif e=="SKILL_LINES_CHANGED" then request("skills")
    elseif e=="SPELLS_CHANGED" or e=="LEARNED_SPELL_IN_SKILL_LINE" then
        P.push(e,{spell=num(a)},at)
        request("spells","stats")
    elseif e=="TRAIT_CONFIG_UPDATED" or e=="PLAYER_TALENT_UPDATE" then request("talents","stats")
    elseif e=="UNIT_AURA" then if a=="player" then request("auras","stats") end
    elseif e=="UNIT_HEALTH" and a=="player" or
        (e=="UNIT_POWER_UPDATE" or e=="UNIT_POWER_FREQUENT" or e=="UNIT_MAXPOWER" or e=="UNIT_MAXHEALTH") and a=="player" then
        P.component("vitals",at)
        P.health(at)
    elseif e:find("^UNIT_SPELLCAST_") then
        if a=="player" then
            local spell=num(c)
            local cd=spell and tab(read(C_Spell and C_Spell.GetSpellCooldown,spell))
            P.push("cast",{event=e,spell=spell,cooldown=cd and num(cd.duration),
                startTime=cd and num(cd.startTime),rage=num(read(UnitPower,"player",1))},at)
        end
    elseif e:find("^ZONE_CHANGED") or e=="NEW_WMO_CHUNK" or e=="PLAYER_MAP_CHANGED" or
        e=="PLAYER_STARTED_MOVING" or e=="PLAYER_STOPPED_MOVING" or e=="PLAYER_FLAGS_CHANGED"
        or e=="TAXIMAP_OPENED" or e=="TAXIMAP_CLOSED" or e=="TAXI_NODE_STATUS_CHANGED"
        or e=="HEARTHSTONE_BOUND" or e=="PLAYER_CONTROL_LOST" or e=="PLAYER_CONTROL_GAINED" then
        if e=="PLAYER_FLAGS_CHANGED" and a~="player" then return end
        P.push(e,nil,at)
        if e:find("^ZONE_CHANGED") or e=="NEW_WMO_CHUNK" then P.zone(at) end
        if e=="TAXIMAP_OPENED" or e=="TAXI_NODE_STATUS_CHANGED" then P.observeFlights() end
        if e:find("^TAXI") or e=="HEARTHSTONE_BOUND" then P.component("transport",at) end
        P.motion(at,true)
    else
        P.combatEvent(e,at,a,b,c,d,f)
    end
end
local function receive(_,e,a,b,c,d,f)
    if P.finalAt then
        if e=="PLAYER_XP_UPDATE" then
            local r=P.xp()
            r.event=e
            P.push("xp",r)
        elseif e=="PLAYER_LOGOUT" then
            P.protect("settled",P.snapshot,"logout",P.db.finish)
            P.finalAt=nil
            P.close()
        end
        return
    end
    if not P.active() then return end
    local at=P.now()
    if not at then P.db.clockErrors=(P.db.clockErrors or 0)+1 return end
    P.protect(e,routeEvent,e,at,ns.safe(a),ns.safe(b),ns.safe(c),ns.safe(d),ns.safe(f))
end
function P.enable()
    frame:SetScript("OnEvent",receive)
    frame:SetScript("OnUpdate",update)
    for e in ([[
        PLAYER_ENTERING_WORLD PLAYER_LEAVING_WORLD PLAYER_LOGOUT PLAYER_LEVEL_UP PLAYER_XP_UPDATE
        MAP_EXPLORATION_UPDATED UPDATE_EXHAUSTION PLAYER_FLAGS_CHANGED PLAYER_EQUIPMENT_CHANGED
        BAG_UPDATE_DELAYED PLAYER_MONEY UPDATE_INVENTORY_DURABILITY SKILL_LINES_CHANGED
        SPELLS_CHANGED LEARNED_SPELL_IN_SKILL_LINE TRAIT_CONFIG_UPDATED PLAYER_TALENT_UPDATE
        PLAYER_REGEN_DISABLED PLAYER_REGEN_ENABLED PLAYER_TARGET_CHANGED PLAYER_SWING UNIT_COMBAT
        PLAYER_DEAD PLAYER_ALIVE PLAYER_UNGHOST UNIT_HEALTH UNIT_MAXHEALTH UNIT_DIED PARTY_KILL
        UNIT_AURA UNIT_POWER_FREQUENT UNIT_POWER_UPDATE UNIT_MAXPOWER GROUP_ROSTER_UPDATE
        NAME_PLATE_UNIT_ADDED NAME_PLATE_UNIT_REMOVED UNIT_SPELLCAST_START UNIT_SPELLCAST_STOP
        UNIT_SPELLCAST_FAILED UNIT_SPELLCAST_SUCCEEDED UNIT_SPELLCAST_INTERRUPTED
        UNIT_SPELLCAST_CHANNEL_START UNIT_SPELLCAST_CHANNEL_STOP
        LOOT_READY LOOT_OPENED LOOT_SLOT_CLEARED LOOT_CLOSED QUEST_LOOT_RECEIVED
        GOSSIP_SHOW GOSSIP_CLOSED QUEST_DETAIL QUEST_PROGRESS QUEST_COMPLETE QUEST_FINISHED
        QUEST_ACCEPTED QUEST_REMOVED QUEST_TURNED_IN QUEST_GREETING QUEST_AUTOCOMPLETE
        QUEST_LOG_UPDATE QUEST_WATCH_UPDATE QUEST_LOG_CRITERIA_UPDATE
        MERCHANT_SHOW MERCHANT_CLOSED TRAINER_SHOW TRAINER_CLOSED UI_ERROR_MESSAGE
        BANKFRAME_OPENED BANKFRAME_CLOSED MAIL_SHOW MAIL_CLOSED TRADE_SHOW TRADE_CLOSED
        PLAYER_STARTED_MOVING PLAYER_STOPPED_MOVING ZONE_CHANGED_NEW_AREA ZONE_CHANGED_INDOORS
        ZONE_CHANGED NEW_WMO_CHUNK PLAYER_MAP_CHANGED TAXIMAP_OPENED TAXIMAP_CLOSED TAXI_NODE_STATUS_CHANGED
        PLAYER_CONTROL_LOST PLAYER_CONTROL_GAINED HEARTHSTONE_BOUND
    ]]):gmatch("%S+") do
        local ok,registered=pcall(frame.RegisterEvent,frame,e)
        if ok and registered~=false then P.registered[e]=true
        else P.missing[#P.missing+1]=e end
    end
end
function P.close()
    frame:SetScript("OnUpdate",nil)
    if frame.UnregisterAllEvents then frame:UnregisterAllEvents() end
    P.protect("panel",P.ui)
end
