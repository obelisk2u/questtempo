-- No combat-log registration or chat parsing. Use accessible target, tap, swing,
-- power, health, spell, PARTY_KILL and UNIT_DIED observations independently.
local _,ns=...
local P=ns.play
if not P then return end
local num,str,tab,bool,read,safe=P.num,P.str,P.table,P.bool,ns.read,ns.safe
local units,serial,window,lastKill,regen,died={},0
local function creature(guid)
    guid=str(guid)
    local id=guid and guid:match("^Creature%-%d+%-%d+%-%d+%-%d+%-(%d+)%-")
    return id and tonumber(id)
end
P.creature=creature
local function reference(guid,at)
    local mob=creature(guid)
    if not mob then return end
    local u=units[guid]
    if not u then
        serial=serial+1
        u={mob=mob,unit=serial}
        units[guid]=u
    end
    u.seen=at
    return u
end
local function sight(token,at)
    local guid=read(UnitGUID,token)
    local u=reference(guid,at)
    if not u then return end
    local r={unit=u.unit,mob=u.mob,mobLevel=num(read(UnitLevel,token)),
        hp=num(read(UnitHealth,token)),maxHP=num(read(UnitHealthMax,token)),
        classification=str(read(UnitClassification,token)),dead=bool(read(UnitIsDead,token)),
        denied=bool(read(UnitIsTapDenied,token)),combat=bool(read(UnitAffectingCombat,token)),
        hostile=bool(read(UnitCanAttack,"player",token)),targetsPlayer=bool(read(UnitIsUnit,token.."target","player"))}
    P.world(r,token)
    u.info=r
    return u,r
end
-- ClosestUnitPosition has SecretReturns on Forever. Accept only a fully
-- public tuple. Missing or redacted values carry no evidence of absence.
function P.nearest(at)
    local s=ns.current
    if not s or not s.mob or not (s.kind=="level" or s.kind=="objective")
        or type(ClosestUnitPosition)~="function" then return end
    local x,y,distance=read(ClosestUnitPosition,s.mob)
    if num(x) and num(y) and num(distance) and distance>=0 then
        P.push("sighting",P.position({event="nearest",mob=s.mob,nearestX=x,nearestY=y,distance=distance}),at)
    else P.db.nearestUnavailable=(P.db.nearestUnavailable or 0)+1 end
end
local function activeItems()
    local r={}
    P.logbook(r)
    if not r.active then return end
    local result={}
    for id,data in pairs(r.active) do
        local spec=ns.catalog[id]
        if spec and data.failed==false and data.complete==false and data.ready~=true and
            read(C_QuestLog.IsOnQuest,id)~=false then
            for j,goal in pairs(spec.objectives or {}) do
                local g=data.goals and data.goals[j]
                if goal[1]=="item" and num(goal[2]) and g and g.type=="item" and g.finished==false
                    and g.required==goal[3] and g.count and g.count>=0 and g.count<g.required then
                    result[id.."."..j]={item=goal[2],before=g.count,required=g.required}
                end
            end
        end
    end
    return result
end
local function admit(u,at)
    local e=P.encounter
    if not u or not e or e.members[u.unit] or u.kill or not u.info or u.info.dead~=false then return end
    if u.info.hostile==false then return end
    if next(e.members) then e.multi=true end
    e.members[u.unit]=true
    u.encounter=e
    u.eligible=e.solo and u.info.denied==false and activeItems() or nil
    u.engaged=at
end
local function kill(u,at,source)
    if not u or u.kill or not u.encounter then return end
    local e=u.encounter
    if e.stop and at-e.stop>2 then return end
    local info=u.info or {}
    local solo=e.solo and read(IsInGroup)==false
    if source~="PARTY_KILL" and (not solo or info.denied~=false or info.dead~=true
        or read(UnitIsDeadOrGhost,"player")~=false) then return end
    if info.denied==true then return end
    local r=P.position({start=e.id,encounter=e.id,mob=u.mob,mobLevel=info.mobLevel,
        unit=u.unit,elapsed=at-e.start,engaged=u.engaged,interval=lastKill and at-lastKill,
        eligible=solo and u.eligible or nil,solo=solo,multi=e.multi,source=source,firstTarget=u.targeted})
    P.push("kill",r,at)
    lastKill=at
    P.db.kills=P.db.kills+1
    u.kill,u.deadAt=r.seq,at
    P.motion(at,true)
end
local function observeTarget(at)
    local u,r=sight("target",at)
    if not u then return end
    if r.dead then kill(u,at,"target") elseif r.targetsPlayer then admit(u,at) end
    return u,r
end
function P.startFight(at)
    if P.encounter then P.push("PLAYER_REGEN_DISABLED",{duplicate=true},at) return end
    regen=nil
    local u,info=sight("target",at)
    local r=P.vitals(P.position(P.xp()))
    P.stats(r)
    P.proficiency(r)
    P.abilities(r)
    r.money=num(read(GetMoney))
    r.solo=bool(read(IsInGroup))==false
    if u then
        r.mob,r.unit,r.mobLevel,r.firstTarget=u.mob,u.unit,info.mobLevel,u.targeted
        r.classification,r.hp,r.maxHP=info.classification,info.hp,info.maxHP
        r.denied=info.denied
    end
    r.encounter=P.db.seq+1
    P.push("combat",r,at)
    P.encounter={id=r.seq,start=at,members={},solo=r.solo,multi=false}
    admit(u,at)
    P.motion(at,true)
end
function P.peace(at)
    local e=P.encounter
    observeTarget(at)
    local r=P.vitals(P.position(P.xp()))
    if e then
        e.stop=at
        r.start,r.duration,r.elapsed,r.multi=e.id,at-e.start,at-e.start,e.multi
    end
    P.push("peace",r,at)
    if r.health and r.health>0 and r.maxHealth and r.health<r.maxHealth then
        regen={at=at,max=r.maxHealth}
    end
    P.encounter=nil
    P.motion(at,true)
end
function P.health(at)
    if P.encounter then observeTarget(at) end
    if regen then
        local hp=num(read(UnitHealth,"player"))
        if hp and hp>=regen.max then
            P.push("recovered",{duration=at-regen.at},at)
            regen=nil
        end
    end
    if died and read(UnitIsDeadOrGhost,"player")==false then
        P.push("revived",P.position({duration=at-died}),at)
        died=nil
    end
end
function P.expire(at)
    for guid,u in pairs(units) do
        if at-u.seen>90 and (not P.encounter or u.encounter~=P.encounter) then units[guid]=nil end
    end
end
function P.resetFight()
    units,P.encounter,regen,lastKill,window={},nil,nil,nil,nil
end
local function loot(at)
    observeTarget(at)
    local n=num(read(GetNumLootItems))
    if window then P.push("LOOT_READY",{duplicate=true,slots=n},at) return end
    local row={slots=n,items={},details={}}
    local ok=n and n>0 and n<=64 and type(GetLootSourceInfo)=="function"
    local source
    if n and n<=64 then
        for i=1,n do
            local success,guid,amount,other=pcall(GetLootSourceInfo,i)
            local u=success and reference(safe(guid),at)
            local link=str(read(GetLootSlotLink,i))
            local id=link and tonumber(link:match("item:(%d+)"))
            local slotType=num(read(GetLootSlotType,i))
            local multiple=issecretvalue(other) or (canaccessvalue and not canaccessvalue(other)) or safe(other)~=nil
            local slot={item=id,type=slotType,quantity=num(amount),unit=u and u.unit or nil,
                mob=u and u.mob or nil,multiple=multiple}
            row.details[i]=slot
            if not u or (source and source~=u) or multiple or not num(amount) or amount<1 then ok=false end
            source=source or u
            if id and num(amount) then row.items[id]=(row.items[id] or 0)+amount
            elseif not (Enum and Enum.LootSlotType and slotType and slotType==Enum.LootSlotType.Money) then ok=false end
        end
    end
    if source and source.kill and not source.inspected and at-source.deadAt<=30 and ok then
        source.inspected=true
        row.kill,row.encounter,row.unit,row.mob=source.kill,source.encounter.id,source.unit,source.mob
        local live=activeItems()
        if live and source.eligible and source.encounter.solo and read(IsInGroup)==false then
            local results={}
            for key,g in pairs(source.eligible) do
                local v=live[key]
                if v and v.item==g.item and v.required==g.required and v.before==g.before then
                    results[key]=row.items[g.item]~=nil
                end
            end
            if next(results) then row.results=results end
        end
    end
    row.completeWindow=ok==true
    window=P.push("loot",row,at)
    P.motion(at,true)
end
local function action(e,at,a,b,c,d,f)
    local r={event=e}
    if e=="PLAYER_SWING" then
        r.swingDuration,r.swingType=num(a),num(b)
    elseif e=="UNIT_COMBAT" then
        if a~="player" and a~="target" then return end
        r.incoming=a=="player"
        r.event,r.flag,r.amount,r.school=str(b),str(c),num(d),num(f)
        if r.flag then r.critical=r.flag=="CRITICAL" end
        if r.event=="DODGE" or r.event=="PARRY" or r.event=="MISS" or r.event=="BLOCK" then r.miss=r.event end
    end
    local u=reference(read(UnitGUID,"target"),at)
    if u then
        if not r.incoming then r.unit,r.mob=u.unit,u.mob end
        if e=="PLAYER_SWING" then admit(u,at) end
    elseif a=="target" then return end
    P.push("action",r,at)
end
function P.combatEvent(e,at,a,b,c,d,f)
    if e=="PLAYER_REGEN_DISABLED" then P.startFight(at)
    elseif e=="PLAYER_REGEN_ENABLED" then P.peace(at)
    elseif e=="PLAYER_DEAD" then
        if not died then died=at end
        P.push("death",P.position({}),at)
        P.motion(at,true)
        P.resetFight()
    elseif e=="PLAYER_ALIVE" or e=="PLAYER_UNGHOST" then P.push(e,nil,at) P.health(at) P.motion(at,true)
    elseif e=="GROUP_ROSTER_UPDATE" then
        if P.encounter then P.encounter.solo=false end
        P.push(e,{grouped=bool(read(IsInGroup))},at)
    elseif e=="PLAYER_TARGET_CHANGED" then
        local u,r=sight("target",at)
        if u then
            if not u.targeted or not u.encounter or u.encounter~=P.encounter then u.targeted=at end
            if r.dead then kill(u,at,"target") else admit(u,at) end
        end
        P.push("target",r or {},at)
    elseif e=="NAME_PLATE_UNIT_ADDED" or e=="NAME_PLATE_UNIT_REMOVED" then
        if not str(a) then return end
        local u,r=sight(a,at)
        if u and (r.hostile or u.encounter or r.dead) then
            r.event=e
            P.push("sighting",r,at)
            if r.targetsPlayer and r.combat then admit(u,at) end
        end
    elseif e=="PARTY_KILL" or e=="UNIT_DIED" then
        local guid=e=="PARTY_KILL" and b or a
        local u=reference(guid,at)
        if not u then return end
        local mine
        local me=read(UnitGUID,"player")
        if e=="PARTY_KILL" and a and me then mine=a==me end
        P.push("sighting",{event=e,unit=u.unit,mob=u.mob,dead=true,mine=mine},at)
        if mine then
            if not u.encounter and P.encounter then
                u.encounter=P.encounter
                if next(P.encounter.members) then P.encounter.multi=true end
                P.encounter.members[u.unit]=true
            end
            kill(u,at,e)
        elseif e=="UNIT_DIED" then observeTarget(at) end
    elseif e=="PLAYER_SWING" or e=="UNIT_COMBAT" then action(e,at,a,b,c,d,f)
    elseif e=="LOOT_READY" then loot(at)
    elseif e=="LOOT_OPENED" then P.push(e,{window=window and window.seq},at)
    elseif e=="LOOT_SLOT_CLEARED" then
        local slot=num(a)
        local data=window and slot and window.details[slot]
        P.push(e,{window=window and window.seq,slot=slot,item=data and data.item,quantity=data and data.quantity},at)
    elseif e=="LOOT_CLOSED" then
        P.push(e,{window=window and window.seq},at)
        window=nil
        P.motion(at,true)
    elseif e=="UNIT_HEALTH" and a=="target" then
        local u,r=observeTarget(at)
        if u then P.push("mobHealth",{mob=u.mob,unit=u.unit,hp=r.hp,dead=r.dead,denied=r.denied},at) end
    end
end
