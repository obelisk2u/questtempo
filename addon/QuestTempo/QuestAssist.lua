-- One public quest operation per NPC page the player has opened. No targeting,
-- generic gossip options, popup clicks, equipment changes or synthetic input.
local _, ns = ...
local Q, G = C_QuestLog or {}, C_GossipInfo or {}
local read, safe = ns.read, ns.safe
local frame = CreateFrame("Frame")
local function allowed()
    return ns.guidedHelpers() and ns.progressDB().autoQuests==true and
        not ns.review and not ns.db.ui.hidden and not ns.afk and not ns.blocked() and
        read(IsShiftKeyDown)==false
end

local function speaker(unit)
    if read(UnitIsPlayer,unit)~=false then return end
    local guid=read(UnitGUID,unit)
    if type(guid)=="string" then
        local id=guid:match("^Creature%-[^-]+%-[^-]+%-[^-]+%-[^-]+%-(%d+)%-")
        return tonumber(id)
    end
end

local function eligible(id, npc, taking)
    -- Only act on the current instruction. A preview is never authorization.
    local step=ns.current
    if not step or step.quest~=id or step.kind~=(taking and "accept" or "turnin")
        or ns.route[ns.byId[step.id]]~=step or step.object or step.urgent or step.timeLimit
        or read(Q.IsRepeatableQuest,id)~=false then return false end
    if step.manual or not npc or step.npc~=npc or ns.progressDB().skipped[ns.skipKey(step)] then return false end
    local level=read(UnitLevel,"player")
    if type(level)~="number" or level<1 or level>=ns.cap or read(Q.IsQuestFlaggedCompleted,id)~=false then return false end
    if taking then
        -- A quest's native difficulty may only have loaded with this page.
        if level<(step.level or 1) or level<ns.requiredLevel(step,ns.facts[id]) then
            ns.refresh()
            return false
        end
        if read(Q.IsOnQuest,id)~=false then return false end
        local _,used=read(Q.GetNumQuestLogEntries)
        local max=read(Q.GetMaxNumQuestsCanAccept)
        return type(used)=="number" and used>=0 and type(max)=="number" and used<max
    end
    return read(Q.IsOnQuest,id)==true and read(Q.IsFailed,id)==false and
        (read(Q.ReadyForTurnIn,id)==true or read(Q.IsComplete,id)==true)
end

local page, actions = nil, {}
function ns.cancelQuestHelper() page=nil end
local function send(p,fn,...)
    if page~=p or p.sent or type(fn)~="function" then return end
    local now=read(GetTime)
    if type(now)~="number" then return end
    while actions[1] and now-actions[1]>=10 do table.remove(actions,1) end
    if #actions>=8 then return end
    p.sent=true
    actions[#actions+1]=now
    local ok=pcall(fn,...) -- a rejected operation ends this page, with no retries
    ns.assistLog(p.event,ok and "requested" or "unavailable",p.id or p.selected,p.reward,p.npc)
end

local function menu(p)
    if p.event=="GOSSIP_SHOW" then
        for _,taking in ipairs({false,true}) do
            local query,selectQuest=G.GetActiveQuests,G.SelectActiveQuest
            if taking then query,selectQuest=G.GetAvailableQuests,G.SelectAvailableQuest end
            local rows=read(query)
            if type(rows)~="table" then return end
            for i=1,math.min(32,#rows) do
                local r=safe(rows[i])
                if type(r)=="table" and safe(r.isIgnored)==false then
                    local id=safe(r.questID)
                    -- GossipQuestUIInfo.repeatable is optional on Forever.
                    local valid
                    if taking then
                        valid=safe(r.repeatable)==false or
                            (not issecretvalue(r.repeatable) and r.repeatable==nil and
                            type(id)=="number" and read(Q.IsRepeatableQuest,id)==false)
                    else valid=safe(r.isComplete)==true end
                    if valid and eligible(id,p.npc,taking) then
                        p.selected=id
                        return send(p,selectQuest,id)
                    end
                end
            end
        end
    else
        local active=read(GetNumActiveQuests)
        if type(active)~="number" then return end
        for i=1,math.min(32,active) do
            local _,complete=read(GetActiveTitle,i)
            local id=read(GetActiveQuestID,i)
            if complete==true and eligible(id,p.npc,false) then
                p.selected=id
                return send(p,SelectActiveQuest,i)
            end
        end
        local available=read(GetNumAvailableQuests)
        if type(available)~="number" or type(GetAvailableQuestInfo)~="function" then return end
        for i=1,math.min(32,available) do
            local ok,_,_,repeatable,_,id=pcall(GetAvailableQuestInfo,i)
            if ok and safe(repeatable)==false and eligible(safe(id),p.npc,true) then
                p.selected=safe(id)
                return send(p,SelectAvailableQuest,i)
            end
        end
    end
end

-- Rank only the live item choices. Catalog entries may include fixed rewards
-- and do not encode the order in the current reward dialog.
local I=C_Item or {}
local function integer(n,low)
    return type(n)=="number" and n>=low and n<1e10 and n%1==0
end

-- A missing item in an empty slot is valid. An error or secret is not.
local function optional(fn,...)
    if type(fn)~="function" then return nil,false end
    local ok,v=pcall(fn,...)
    if not ok or issecretvalue(v) or (canaccessvalue and not canaccessvalue(v)) then return nil,false end
    return v,true
end

-- A bag update can fire several times for the same reward while its link or
-- stats are still loading. Avoid asking for that item again on every render.
local requestedAt={}
local function request(p,id)
    if p.requested then
        if p.requested[id] then return end
        p.requested[id]=true
    end
    local now=read(GetTime)
    if type(now)~="number" or (requestedAt[id] and now-requestedAt[id]<1) then return end
    requestedAt[id]=now
    read(I.RequestLoadItemDataByID,id)
end

local function item(p,id,link)
    if type(link)~="string" or link=="" then request(p,id) return end
    local linked=read(I.GetItemInfoInstant,link)
    if not linked then request(p,id) return end
    if linked~=id then return end
    local ok,name,_,quality,_,level,_,_,_,loc,_,price,class,sub,_,_,set=pcall(I.GetItemInfo,link)
    if not ok or not safe(name) then request(p,id) return end
    name,quality,level,loc,price,class,sub=safe(name),safe(quality),safe(level),safe(loc),safe(price),safe(class),safe(sub)
    if type(name)~="string" or name=="" or not integer(quality,0) or not integer(level,0)
        or type(loc)~="string" or not integer(class,0) or not integer(sub,0) then return end
    if issecretvalue(set) or (canaccessvalue and not canaccessvalue(set)) or (set~=nil and set~=0) then return end
    return {id=id,link=link,name=name,quality=quality,level=level,loc=loc,price=price,class=class,sub=sub}
end

local function choice(p,i)
    if read(GetQuestItemInfoLootType,"choice",i)~=0 then return end
    local ok,_,_,n,quality,usable,id=pcall(GetQuestItemInfo,"choice",i)
    n,quality,usable,id=safe(n),safe(quality),safe(usable),safe(id)
    if not ok or not integer(id,1) then return end
    if not integer(n,1) or not integer(quality,0) or type(usable)~="boolean" then
        request(p,id)
        return
    end
    local loaded,_,_,count,q,use,key=pcall(GetQuestLogChoiceInfo,i,p.id)
    if not loaded or safe(key)~=id or safe(count)~=n or safe(q)~=quality or safe(use)~=usable then return end
    local r=item(p,id,read(GetQuestItemLink,"choice",i))
    if not r or quality~=r.quality then return end
    r.index,r.quantity,r.usable=i,n,usable
    if integer(r.price,0) then r.value=n*r.price end
    return r
end

local slots={
    INVTYPE_HEAD=1,INVTYPE_NECK=2,INVTYPE_SHOULDER=3,INVTYPE_CHEST=5,INVTYPE_ROBE=5,
    INVTYPE_WAIST=6,INVTYPE_LEGS=7,INVTYPE_FEET=8,INVTYPE_WRIST=9,INVTYPE_HAND=10,
    INVTYPE_FINGER=11,INVTYPE_CLOAK=15,INVTYPE_WEAPON=16,INVTYPE_WEAPONMAINHAND=16,
    INVTYPE_2HWEAPON=16,INVTYPE_SHIELD=17,
}
local attributes={
    RESISTANCE0_NAME="armor",ITEM_MOD_DAMAGE_PER_SECOND_SHORT="dps",
    ITEM_MOD_STRENGTH_SHORT="strength",ITEM_MOD_AGILITY_SHORT="agility",
    ITEM_MOD_STAMINA_SHORT="stamina",ITEM_MOD_ATTACK_POWER_SHORT="attack",
    ITEM_MOD_SPIRIT_SHORT="spirit",ITEM_MOD_HEALTH_SHORT="health",
    ITEM_MOD_DEFENSE_SKILL_RATING_SHORT="defense",ITEM_MOD_DODGE_RATING_SHORT="dodge",
    ITEM_MOD_HIT_RATING_SHORT="hit",ITEM_MOD_CRIT_RATING_SHORT="crit",
    ITEM_MOD_PARRY_RATING_SHORT="parry",ITEM_MOD_BLOCK_VALUE_SHORT="block",
}

local function stats(p,r)
    if r.stats then return r.stats end
    local spell,known=optional(I.GetItemSpell,r.link)
    if not known or spell then return end
    local raw=read(I.GetItemStats,r.link)
    if type(raw)~="table" then request(p,r.id) return end
    local result={}
    for k,v in pairs(raw) do
        local field=attributes[safe(k)]
        local value=safe(v)
        if not field or type(value)~="number" or not (value>=0 and value<1e6) then return end
        if value>0 then result[field]=value end
    end
    if not next(result) or (r.class==2 and not result.dps)
        or (r.class==4 and r.loc~="INVTYPE_NECK" and r.loc~="INVTYPE_FINGER" and not result.armor) then return end
    r.stats=result
    return result
end

local function equipped(p,slot)
    if p.worn[slot]~=nil then return p.worn[slot] end
    local id,ok=optional(GetInventoryItemID,"player",slot)
    local link,readable=optional(GetInventoryItemLink,"player",slot)
    if not ok or not readable then return end
    if id==nil and link==nil then
        local texture,known=optional(GetInventoryItemTexture,"player",slot)
        if known and texture==nil then p.worn[slot]=false return false end
        return
    end
    if not integer(id,1) then return end
    local r=item(p,id,link)
    if r and (slots[r.loc]==slot or (slot==12 and r.loc=="INVTYPE_FINGER")) then
        p.worn[slot]=r
        return r
    end
end

-- No arbitrary conversion between damage, armor or attributes. A clear
-- upgrade improves at least one of these with no losses in the others.
local function better(a,b)
    local higher,lower=false,false
    for k,v in pairs(a) do if v>(b[k] or 0) then higher=true end end
    for k,v in pairs(b) do if v>(a[k] or 0) then lower=true end end
    if higher and lower then return nil end
    return higher
end
ns.betterReward=better

local function upgrade(p,r,level)
    if r.loc=="" then
        if (r.class==0 or r.class==7 or r.class==15) and read(I.IsEquippableItem,r.link)==false then return false end
        return
    end
    if (r.class~=2 and r.class~=4) or r.quantity~=1 or r.level>level then return end
    local usable=read(C_PlayerInfo and C_PlayerInfo.CanUseItem,r.id)
    if type(usable)~="boolean" or (r.usable~=nil and usable~=r.usable) then return end
    if not usable then return false end
    if read(I.IsEquippableItem,r.link)~=true or read(I.IsUsableItem,r.link)~=true then return end
    local slot=slots[r.loc]
    if not slot or (r.class==2)~=(slot==16) then return end
    if r.loc=="INVTYPE_2HWEAPON" and equipped(p,17)~=false then return end
    if slot==17 then
        local main=equipped(p,16)
        if main==nil or (main and main.loc=="INVTYPE_2HWEAPON") then return end
    end
    if not stats(p,r) then return end
    r.slot=slot
    if slot==11 then
        -- Both ring positions must be known. Never suggest a second copy
        -- of a ring the character already has equipped.
        local empty
        for s=11,12 do
            local worn=equipped(p,s)
            if worn==nil then return end
            if worn and worn.id==r.id then
                if p.advisory then return false end
                return
            end
            if not worn and not empty then empty=s end
        end
        if empty then r.slot=empty return true end
    end
    local mixed=false
    for s=slot,(slot==11 and 12 or slot) do
        local worn=equipped(p,s)
        if worn==nil then return end
        if worn==false then
            if slot==16 then r.previousDps=0 end
            r.slot=s
            return true
        end
        if worn.class~=r.class or not stats(p,worn) then return end
        if slot==16 then r.previousDps=worn.stats.dps end
        local up=better(r.stats,worn.stats)
        if up then r.slot=s return true end
        if up==nil then mixed=true end
    end
    if not mixed then return false end
end

-- Read-only bag reminder. Recompare the actual item link with the current
-- equipment each time. A nil result means the evidence is incomplete or mixed.
local function compareReward(id,link)
    local level=read(UnitLevel,"player")
    if not integer(id,1) or not integer(level,1) or ns.blocked() then return end
    local p={worn={},advisory=true}
    local r=item(p,id,link)
    if not r then return end
    r.quantity=1
    local up=upgrade(p,r,level)
    if up then return r end
    return up
end

function ns.rewardUpgrade(id,link)
    local ok,result=pcall(compareReward,safe(id),safe(link))
    if ok then return result end
end

local function preferred(r,other)
    if r.slot==other.slot then return better(r.stats,other.stats) end
    -- A strictly better main hand drives warrior leveling. Prefer it over
    -- plain armor only. Keep shields and attribute tradeoffs manual.
    if r.slot~=16 or r.stats.dps<=r.previousDps or other.slot==17 or not other.stats.armor then return false end
    for k in pairs(other.stats) do if k~="armor" then return false end end
    return true
end

-- Revalidate what was scored, including changes to prices, stats or worn
-- equipment that happen to leave the same item at the top.
local function fingerprint(r)
    if not r then return "empty" end
    local fields={}
    for k,v in pairs(r.stats or {}) do fields[#fields+1]=k.."="..v end
    table.sort(fields)
    return table.concat({r.id,r.link,r.quantity or 1,r.quality,r.level,r.class,r.sub,r.loc,tostring(r.usable),
        integer(r.price,0) and r.price or "?",table.concat(fields,",")},"#")
end

local function rank(p,count)
    local level=read(UnitLevel,"player")
    if not integer(level,1) then return end
    local upgrades,ids={},{}
    local high,tie,unknown,incomplete=nil,false,false,false
    p.worn={}
    for i=1,count do
        local r=choice(p,i)
        if not r then
            -- Warm every cold choice on this pass. Never rank a subset.
            incomplete=true
        elseif count==1 then return r,"Only choice",fingerprint(r)
        else
            local up=upgrade(p,r,level)
            if up==nil then incomplete=true end
            if up then upgrades[#upgrades+1]=r end
            if not r.value then unknown=true
            elseif not high or r.value>high.value then high,tie=r,false
            elseif r.value==high.value then tie=true end
            ids[i]=fingerprint(r)
        end
    end
    if incomplete then return end
    for slot=1,17 do
        if p.worn[slot]~=nil then ids[#ids+1]=slot.."="..fingerprint(p.worn[slot]) end
    end
    local signature=table.concat(ids,";")
    if #upgrades==0 then
        if not tie and not unknown and high and high.value>0 then return high,"Highest vendor value",signature end
        return
    end
    for _,r in ipairs(upgrades) do
        local best=true
        for _,other in ipairs(upgrades) do
            if other~=r and not preferred(r,other) then best=false break end
        end
        if best then return r,r.slot==16 and "Weapon upgrade" or "Armor upgrade",signature end
    end
end

local defer
local function reward(p,count)
    local now=read(GetTime)
    local info=safe(QuestInfoFrame)
    -- Blizzard clears chooseItems when just one item is offered.
    if ns.progressDB().autoRewards~=true or not p.expires or type(now)~="number" or now>p.expires
        or type(info)~="table" or safe(info.itemChoice)~=0 or (count>1 and safe(info.chooseItems)~=true)
        or issecretvalue(info.questLog) or safe(info.questLog)==true or read(QuestFlagsPVP)~=false then
        page=nil
        return
    end
    local ok,r,reason,signature=pcall(rank,p,count)
    if not ok or not r then
        if p.candidate then page=nil end
        return
    end
    if not p.candidate then
        p.candidate={signature=signature,index=r.index,reason=reason}
        defer(p)
        return
    end
    local c=p.candidate
    if signature~=c.signature or r.index~=c.index or reason~=c.reason then page=nil return end
    p.reward={index=r.index,itemID=r.id,name=r.name,count=r.quantity,value=r.value,reason=reason}
    send(p,GetQuestReward,r.index)
end

local function act(p)
    if page~=p or p.sent then return end
    p.queued=false
    if not allowed() or speaker(p.unit)~=p.npc then page=nil return end
    if (p.route~=ns.route or (p.step and p.step~=ns.current)) then page=nil return end
    -- Let QUEST_TURNED_IN / QUEST_ACCEPTED settle before binding the new
    -- page. A second reward check must still refer to that exact step.
    p.step=ns.current
    if not p.panel or read(p.panel.IsVisible,p.panel)~=true then page=nil return end
    if not p.id then return menu(p) end
    if read(GetQuestID)~=p.id or not eligible(p.id,p.npc,p.event=="QUEST_DETAIL") then page=nil return end
    if read(QuestFlagsPVP)~=false then page=nil return end
    if p.event=="QUEST_DETAIL" then
        if read(QuestFlagsPVP)==false and read(QuestGetAutoAccept)==false and read(QuestIsFromAdventureMap)==false and
            read(QuestIsFromAreaTrigger)==false then send(p,AcceptQuest) end
        return
    end
    local cost=read(GetQuestMoneyToGet)
    if type(cost)~="number" or cost~=0 or read(GetNumQuestCurrencies)~=0 then page=nil return end
    if p.event=="QUEST_PROGRESS" then
        if read(IsQuestCompletable)==true then send(p,CompleteQuest) end
    elseif p.event=="QUEST_COMPLETE" then
        local fixed,count=read(GetNumQuestRewards),read(GetNumQuestChoices)
        if read(HaveQuestRewardData,p.id)~=true or not integer(count,0) or count>10
            or read(GetNumQuestLogChoices,p.id,true)~=count or not integer(fixed,0)
            or read(GetNumQuestLogRewards,p.id)~=fixed then
            if p.candidate then page=nil end
            return
        end
        if p.count and (p.count~=count or p.fixed~=fixed) then page=nil return end
        p.count,p.fixed=count,fixed
        if count==0 then send(p,GetQuestReward,0) else reward(p,count) end
    end
end

defer=function(p)
    if not p.queued and not p.sent then
        p.queued=true
        C_Timer.After(0.28,function() act(p) end)
    end
end

local function onEvent(_,event,arg)
    if event=="GOSSIP_CLOSED" then
        if page and page.event=="GOSSIP_SHOW" then page=nil end
        return
    elseif event=="QUEST_FINISHED" then
        if page and page.event~="GOSSIP_SHOW" then page=nil end
        return
    elseif event=="QUEST_ACCEPT_CONFIRM" or event=="PLAYER_REGEN_DISABLED" or event=="PLAYER_LEAVING_WORLD" then
        page=nil
        return
    end
    if event=="ITEM_DATA_LOAD_RESULT" then
        local id=safe(arg)
        if page and not page.sent and page.requested and page.requested[id] then
            if allowed() then defer(page) else page=nil end
        end
        return
    end
    if not allowed() then page=nil return end
    if event=="QUEST_ITEM_UPDATE" then
        if page and page.event=="QUEST_COMPLETE" then defer(page) end
        return
    end
    local unit=event=="GOSSIP_SHOW" and "npc" or "questnpc"
    local npc=speaker(unit)
    local panel,id
    if event=="GOSSIP_SHOW" then panel=GossipFrame
    elseif event=="QUEST_GREETING" then panel=QuestFrameGreetingPanel
    else
        id=read(GetQuestID)
        if type(id)~="number" or id<=0 then page=nil return end
        if event=="QUEST_DETAIL" then
            if issecretvalue(arg) or (arg~=nil and arg~=0) then page=nil return end
            panel=QuestFrameDetailPanel
        elseif event=="QUEST_PROGRESS" then panel=QuestFrameProgressPanel
        elseif event=="QUEST_COMPLETE" then panel=QuestFrameRewardPanel end
    end
    if not panel or not npc then page=nil return end
    if page and page.event==event and page.npc==npc and page.id==id then return end
    page={event=event,npc=npc,unit=unit,id=id,panel=panel,route=ns.route}
    if event=="QUEST_COMPLETE" then
        local now=read(GetTime)
        page.expires=type(now)=="number" and now+3 or nil
        page.requested={}
    end
    defer(page)
end
frame:SetScript("OnEvent",onEvent)
for event in ([[
    GOSSIP_SHOW GOSSIP_CLOSED QUEST_GREETING QUEST_DETAIL QUEST_PROGRESS QUEST_COMPLETE
    QUEST_FINISHED QUEST_ITEM_UPDATE ITEM_DATA_LOAD_RESULT QUEST_ACCEPT_CONFIRM PLAYER_REGEN_DISABLED PLAYER_LEAVING_WORLD
]]):gmatch("%S+") do pcall(frame.RegisterEvent,frame,event) end
