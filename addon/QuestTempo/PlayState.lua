-- Snapshot raw, accessible values. An unreadable field is absent, never zero.
local _,ns=...
local P=ns.play
if not P then return end
local read,safe,num,str,boolean,tab=ns.read,ns.safe,P.num,P.str,P.bool,P.table
local Q,B,I,S=C_QuestLog or {},C_Container or {},C_Item or {},C_SpellBook or {}
local cached,lastQuests={},{}
local function equal(a,b)
    if type(a)~="table" or type(b)~="table" then return a==b end
    for k,v in pairs(a) do if not equal(v,b[k]) then return false end end
    for k in pairs(b) do if a[k]==nil then return false end end
    return true
end
local function copy(t)
    local r={}
    for k,v in pairs(t) do r[k]=v end
    return r
end

function P.xp()
    local l,xp=num(read(UnitLevel,"player")),num(read(UnitXP,"player"))
    -- Infer cumulative thresholds only from successive readable levels.
    local total=num(read(UnitXPMax,"player"))
    local db=P.db
    local base
    if db and l then
        db.thresholds=db.thresholds or {[1]=0}
        base=num(db.thresholds[l])
        if base and total and total>0 and l<ns.cap then db.thresholds[l+1]=base+total end
    end
    return {level=l,xp=xp,maxXP=total,rested=num(read(GetXPExhaustion)),
        cumulative=base and xp and base+xp or nil,resting=boolean(read(IsResting))}
end
function P.vitals(r)
    r.health,r.maxHealth=num(read(UnitHealth,"player")),num(read(UnitHealthMax,"player"))
    r.rage,r.maxRage=num(read(UnitPower,"player",1)),num(read(UnitPowerMax,"player",1))
    r.sitting=boolean(read(IsPlayerSitting))
    r.dead=boolean(read(UnitIsDeadOrGhost,"player"))
    return r
end
local function condition(slot)
    local n,m=read(GetInventoryItemDurability,slot)
    if num(n) and num(m) and m>0 then return {current=n,max=m} end
end
local function equipment(r)
    local items,wear={},{}
    if type(GetInventoryItemID)~="function" then return end
    for slot=1,19 do
        local ok,id=pcall(GetInventoryItemID,"player",slot)
        if not ok or issecretvalue(id) or (canaccessvalue and not canaccessvalue(id)) then return end
        if num(id) then items[slot]=id wear[slot]=condition(slot) end
    end
    r.equipped,r.condition=items,wear
end
local function stat(i)
    local _,effective=read(UnitStat,"player",i)
    return num(effective)
end
function P.stats(r)
    local _,class=read(UnitClass,"player")
    local _,race=read(UnitRace,"player")
    r.race,r.class=str(race),str(class)
    r.weapon=num(read(GetInventoryItemID,"player",16))
    local dur=condition(16)
    if dur then r.durability=100*dur.current/dur.max end
    local link=str(read(GetInventoryItemLink,"player",16))
    local data=link and tab(read(I.GetItemStats,link))
    if data then r.weaponDps=num(data.ITEM_MOD_DAMAGE_PER_SECOND_SHORT) end
    r.swing=num(read(UnitAttackSpeed,"player"))
    r.minDamage,r.maxDamage=read(UnitDamage,"player")
    r.strength,r.agility,r.stamina=stat(1),stat(2),stat(3)
    local _,armor=read(UnitArmor,"player")
    r.armor=num(armor)
    local ap,pos,neg=read(UnitAttackPower,"player")
    if num(ap) and num(pos) and num(neg) then r.attackPower=ap+pos+neg end
    r.grouped=boolean(read(IsInGroup))
end
local function bags(r)
    local c=Constants and Constants.InventoryConstants
    local regular=num(c and c.NumBagSlots) or num(NUM_BAG_SLOTS)
    local reagent=num(c and c.NumReagentBagSlots) or num(NUM_REAGENTBAG_SLOTS)
    if not regular then regular=4 r.bagRangeEstimated=true end
    if not reagent then reagent=0 r.reagentRangeUnknown=true end
    local inv,capacity,free={},0,0
    for bag=0,regular+reagent do
        local n=num(read(B.GetContainerNumSlots,bag))
        if not n or n<0 or n>200 or (bag==0 and n==0) then return end
        capacity=capacity+n
        for slot=1,n do
            local has=boolean(read(B.HasContainerItem,bag,slot))
            local row=tab(read(B.GetContainerItemInfo,bag,slot))
            if row and num(row.itemID) and num(row.stackCount) then
                local id=num(row.itemID)
                inv[id]=(inv[id] or 0)+num(row.stackCount)
            elseif has==false then free=free+1
            else return end
        end
    end
    r.inventory,r.slots,r.free=inv,capacity,free
end
-- Forever 1.60.1.71619 SkillLine IDs, keyed by ItemWeaponSubclass.
local mainHandSkill={[0]=44,[1]=172,[4]=54,[5]=160,[6]=229,[7]=43,[8]=55,[10]=136,[13]=162,[15]=173}
local function proficiency(r)
    local weapon=num(read(GetInventoryItemID,"player",16))
    if not weapon or type(I.GetItemInfoInstant)~="function" then return end
    local ok,_,_,_,_,_,class,sub=pcall(I.GetItemInfoInstant,weapon)
    if not ok or num(class)~=2 or not num(sub) then return end
    local line=mainHandSkill[sub]
    if not line then return end
    r.weaponSkillID=line
    local row=tab(read(C_SkillInfo and C_SkillInfo.GetSkillLineInfoByID,line))
    if row and num(row.skillID)==line and num(row.rank) then
        r.weaponSkill=num(row.rank)
        r.weaponSkillMax=num(row.maxRank)
        r.weaponSkillModifier=num(row.modifier)
    end
end
P.proficiency=proficiency
local function skills(r)
    proficiency(r)
    local api=C_SkillInfo or {}
    local n=num(read(api.GetNumSkillLines))
    if n and n>0 and n<500 then
        local rows={}
        for i=1,n do
            local t=tab(read(api.GetSkillLineInfo,i))
            if t and safe(t.isHeader)==false and num(t.skillID) then
                rows[num(t.skillID)]={rank=num(t.rank),max=num(t.maxRank),modifier=num(t.modifier),
                    temp=num(t.tempPoints),name=str(t.name)}
            end
        end
        if next(rows) then
            r.skills=rows
            local current=r.weaponSkillID and rows[r.weaponSkillID]
            if current and not r.weaponSkill then
                r.weaponSkill,r.weaponSkillMax,r.weaponSkillModifier=current.rank,current.max,current.modifier
            end
        end
    end
end
-- Index modeled spells once. Each combat snapshot then reads one value
-- per known training target, independent of the number of waypoints.
local modeledSpells={[78]=true,[71]=true,[7386]=true,[355]=true}
for _,step in ipairs(ns.route) do
    if step.mode=="train" then
        for _,id in ipairs(step.spells or {}) do modeledSpells[id]=true end
    end
end

local function abilities(r)
    if type(S.IsSpellKnown)~="function" then return end
    local learned={}
    for id in pairs(modeledSpells) do
        local known=boolean(read(S.IsSpellKnown,id))
        if known==nil then return end
        if known then learned[#learned+1]=id end
    end
    table.sort(learned)
    r.abilities=learned
end
P.abilities=abilities
local function spells(r)
    abilities(r)
    local bank=Enum and Enum.SpellBookSpellBank and Enum.SpellBookSpellBank.Player
    local n=num(read(S.GetNumSpellBookSkillLines))
    if not bank or not n or n<1 or n>100 then return end
    local rows={}
    for line=1,n do
        local t=tab(read(S.GetSpellBookSkillLineInfo,line))
        local offset,count=t and num(t.itemIndexOffset),t and num(t.numSpellBookItems)
        if offset and count and count<=500 then
            for i=offset+1,offset+count do
                local a=tab(read(S.GetSpellBookItemInfo,i,bank))
                if a and num(a.spellID) then rows[num(a.spellID)]={rank=str(a.subName),passive=boolean(a.isPassive)} end
            end
        end
    end
    if next(rows) then r.spells=rows end
end
local function aura(filter)
    local api=C_UnitAuras and C_UnitAuras.GetAuraDataByIndex
    if type(api)~="function" then return end
    local ids,info={},{}
    for i=1,80 do
        local ok,a=pcall(api,"player",i,filter)
        if not ok or issecretvalue(a) or (canaccessvalue and not canaccessvalue(a)) then return end
        if a==nil then return ids,info end
        a=tab(a)
        if not a or not num(a.spellId) then return end
        local id=num(a.spellId)
        ids[#ids+1]=id
        info[id]={count=num(a.applications),duration=num(a.duration),expires=num(a.expirationTime)}
    end
end
local function auras(r)
    r.buffs,r.buffInfo=aura("HELPFUL")
    r.debuffs,r.debuffInfo=aura("HARMFUL")
end

local function tree(config,id)
    local api=C_Traits or {}
    if not num(config) or not num(id) then return end
    local nodes=tab(read(api.GetTreeNodes,id))
    if not nodes or not next(nodes) or #nodes>1000 then return end
    local out={}
    for _,k in ipairs(nodes) do
        local t=num(k) and tab(read(api.GetNodeInfo,config,k))
        if not t or not num(t.activeRank) then return end
        local entry=tab(t.activeEntry)
        if num(t.activeRank)>0 then out[k]={rank=num(t.activeRank),entry=entry and num(entry.entryID)} end
    end
    return out
end
local function talents(r)
    local api=C_Traits or {}
    local const=Constants and Constants.LegacyConsts
    if const then
        local rows={}
        for _,name in ipairs({"ADVENTURE","PROFESSIONS","PROGRESSION"}) do
            local id=const["LEGACY_TREE_"..name.."_ID"]
            if num(id) then rows[id]=tree(read(api.GetConfigIDByTreeID,id),id) end
        end
        if next(rows) then r.legacy=rows end
    end
    local config=num(read(C_ClassTalents and C_ClassTalents.GetActiveConfigID))
    local info=config and tab(read(api.GetConfigInfo,config))
    local ids=info and tab(info.treeIDs)
    if ids then
        local rows={}
        for _,id in ipairs(ids) do if num(id) then rows[id]=tree(config,id) end end
        if next(rows) then r.talents=rows end
    end
    -- Legacy client talent tabs are optional. Never open, change or reset them.
    local n=num(read(GetNumTalentTabs))
    if not n or n<1 or n>10 or type(GetTalentInfo)~="function" then return end
    local rows={}
    for t=1,n do
        local m=num(read(GetNumTalents,t))
        if not m or m>100 then return end
        for i=1,m do
            local ok,_,_,_,_,rank=pcall(GetTalentInfo,t,i)
            if not ok or not num(rank) then return end
            if rank>0 then rows[#rows+1]={tab=t,index=i,rank=rank} end
        end
    end
    r.talentTabs=rows
end

local function quest(id)
    local r={active=true,quest=id,ready=boolean(read(Q.ReadyForTurnIn,id)),
        complete=boolean(read(Q.IsComplete,id)),failed=boolean(read(Q.IsFailed,id))}
    local raw=tab(read(Q.GetQuestObjectives,id))
    if raw then
        r.goals={}
        for j=1,32 do
            local g=tab(raw[j])
            if g then
                r.goals[j]={count=num(g.numFulfilled),required=num(g.numRequired),
                    finished=boolean(g.finished),type=str(g.type),objectiveType=num(g.objectiveType)}
            end
        end
    end
    return r
end
function P.logbook(r)
    local n=num(read(Q.GetNumQuestLogEntries))
    if not n or n<0 or n>200 then return end
    local active={}
    for i=1,n do
        local t=tab(read(Q.GetInfo,i))
        if not t or boolean(t.isHeader)==nil then return end
        local id=num(t.questID)
        if not safe(t.isHeader) then
            if not id or id<=0 then return end
            active[id]=quest(id)
            active[id].hidden=boolean(t.isHidden)
        end
    end
    local timers=tab(read(Q.GetQuestTimers))
    if timers then
        for _,timer in pairs(timers) do
            timer=tab(timer)
            local id=timer and num(timer.questID)
            if id and active[id] then active[id].deadline=num(timer.questTimer) end
        end
    end
    r.active=active
end
function P.progress(at)
    local r={}
    P.logbook(r)
    if not r.active then return end
    local batch=P.db.seq+1
    for id,v in pairs(r.active) do
        v.deadline=nil
        if not equal(v,lastQuests[id]) then
            local row=copy(v)
            row.batch=batch
            P.push("progress",row,at)
        end
    end
    for id in pairs(lastQuests) do
        if not r.active[id] then P.push("progress",{quest=id,active=false,batch=batch},at) end
    end
    lastQuests=r.active
end

local function completed(r)
    local ids=tab(read(Q.GetAllCompletedQuestIDs))
    if ids then
        local rows={}
        for _,id in pairs(ids) do if num(id) then rows[#rows+1]=id end end
        table.sort(rows)
        r.completed=rows
    else
        local rows={}
        for id in pairs(ns.known or {}) do
            if read(Q.IsQuestFlaggedCompleted,id)==true then rows[#rows+1]=id end
        end
        if next(rows) then r.completed=rows r.completedPartial=true end
    end
end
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

function P.observeFlights()
    ns.taxiSlots(function(id,name)
        if str(name) then
            P.db.verifiedNodes=P.db.verifiedNodes or {}
            P.db.verifiedNodes[id]=name
        end
    end)
end

local function transport(r)
    r.bind=str(read(GetBindLocation))
    local a,d,e=read(I.GetItemCooldown or B.GetItemCooldown,6948)
    local clock=num(read(GetTime))
    local count=num(read(I.GetItemCount,6948,false))
    if count==nil and r.inventory then count=r.inventory[6948] or 0 end
    if clock and count and count>0 and num(a) and num(d) and (e==true or e==1) then
        r.hearth=math.max(0,a+d-clock)
    end
    -- Only count routes verified at an open flight master.
    if P.db.verifiedNodes then
        r.flightNodes=copy(P.db.verifiedNodes)
        r.flightEvidence="flightMaster"
        r.flights={}
        for _,name in pairs(r.flightNodes) do r.flights[#r.flights+1]=name end
        table.sort(r.flights)
    end
end

local groups={gear=equipment,bags=bags,stats=P.stats,skills=skills,spells=spells,auras=auras,
    talents=talents,transport=transport,vitals=P.vitals}
function P.component(kind,at)
    local r={}
    groups[kind](r)
    if not next(r) or equal(cached[kind],r) then return end
    if kind=="bags" then
        local prev=cached.bags and cached.bags.inventory
        if prev then
            for id,n in pairs(r.inventory) do
                if (prev[id] or 0)~=n then P.push("item",{item=id,count=n,before=prev[id] or 0},at) end
            end
            for id,n in pairs(prev) do
                if not r.inventory[id] then P.push("item",{item=id,count=0,before=n},at) end
            end
            if cached.bags.slots~=r.slots then P.push("capacity",{slots=r.slots,free=r.free},at) end
        else P.push("bags",copy(r),at) end
    else P.push(kind,copy(r),at) end
    cached[kind]=r
end
function P.snapshot(reason,trigger)
    local at=P.now()
    local r=P.position(P.xp())
    if (reason=="logout" or reason=="leave") and r.maxXP==0 and not r.x then
        -- The character has already unloaded. Preserve the settled checkpoint.
        P.push("unloaded",{reason=reason},at)
        return
    end
    r.reason,r.trigger,r.money=reason,trigger,num(read(GetMoney))
    r.server,r.gameClock=num(read(GetServerTime)),num(read(GetTime))
    r.zone,r.subzone=str(read(GetRealZoneText)),str(read(GetSubZoneText))
    r.afk,r.combat=boolean(read(UnitIsAFK,"player")),boolean(read(UnitAffectingCombat,"player"))
    for _,kind in ipairs({"vitals","gear","bags","stats","skills","spells","auras","talents","transport"}) do
        local fields={}
        P.protect(kind,groups[kind],fields)
        if next(fields) then
            for k,v in pairs(fields) do r[k]=v end
            cached[kind]=fields
        end
    end
    P.protect("quests",P.logbook,r)
    P.protect("completed",completed,r)
    return P.push("state",r,at)
end

-- Verified services only. Do not complete a purchase just because a shop
-- opened, or a training stop if only one of several skills was learned.
