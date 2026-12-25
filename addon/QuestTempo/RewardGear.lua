-- A reward request isn't proof of ownership. Remember only confirmed item
-- IDs, then compare actual bag links with live equipment outside combat.
local _,ns=...
local read,safe=ns.read,ns.safe
local bags=C_Container or {}
local dirty,waiting,hint=true,false,nil

local function pending()
    local db=ns.progressDB()
    if not db.rewardGear then
        db.rewardGear={}
    end
    return db.rewardGear
end

function ns.rewardGearEvent(event,a,b)
    if not ns.guidedHelpers() then return end
    if event=="QUEST_LOOT_RECEIVED" then
        local quest,link=safe(a),safe(b)
        local id=type(link)=="string" and tonumber(link:match("item:(%d+)"))
        if type(quest)~="number" or not ns.known[quest] or not id or id<1 then return end
        -- The receipt can precede BAG_UPDATE_DELAYED or QUEST_TURNED_IN.
        pending()[id]=false
    elseif event=="ITEM_DATA_LOAD_RESULT" then
        local id=safe(a)
        if not waiting or type(id)~="number" then return end
        if pending()[id]==nil then
            local equipped=false
            for slot=1,19 do
                if read(GetInventoryItemID,"player",slot)==id then equipped=true break end
            end
            if not equipped then return end
        end
    elseif event~="PLAYER_ENTERING_WORLD" and event~="BAG_UPDATE_DELAYED"
        and event~="PLAYER_EQUIPMENT_CHANGED" and event~="PLAYER_LEVEL_UP"
        and event~="PLAYER_REGEN_ENABLED" and event~="SPELLS_CHANGED" then return end
    dirty=true
    return true
end

local function inspect()
    local ids=pending()
    if not next(ids) then return end
    for slot=1,19 do
        local id=read(GetInventoryItemID,"player",slot)
        if id then ids[id]=nil end
    end
    if not next(ids) then return end
    local found,upgrades={},{}
    local constants=Constants and Constants.InventoryConstants
    local last=constants and constants.NumBagSlots or NUM_BAG_SLOTS or 4
    for bag=0,last do
        local count=read(bags.GetContainerNumSlots,bag)
        if type(count)~="number" or count<0 or count>200 or (bag==0 and count==0) then return end
        for slot=1,count do
            local row=read(bags.GetContainerItemInfo,bag,slot)
            local id=type(row)=="table" and safe(row.itemID)
            if id and ids[id]~=nil then
                found[id],ids[id]=true,true
                local link=safe(row.hyperlink) or read(bags.GetContainerItemLink,bag,slot)
                local item=ns.rewardUpgrade(id,link)
                if item then upgrades[#upgrades+1]=item
                elseif item==nil then waiting=true end
            end
        end
    end
    for id,seen in pairs(ids) do
        -- A missing link or unreadable bag is never enough to discard it.
        if seen and not found[id] and read(C_Item and C_Item.GetItemCount,id,false)==0 then ids[id]=nil end
    end
    -- Show one actionable change at a time. Recheck everything after it.
    table.sort(upgrades,function(a,b)
        if a.slot~=b.slot then return a.slot==16 or (b.slot~=16 and a.slot<b.slot) end
        return a.id<b.id
    end)
    for _,candidate in ipairs(upgrades) do
        local best=true
        for _,other in ipairs(upgrades) do
            if other.slot==candidate.slot and other.id~=candidate.id
                and not ns.betterReward(candidate.stats,other.stats) then best=false break end
        end
        if best then return candidate end
    end
end

function ns.rewardGearHint()
    if not ns.guidedHelpers() or ns.review or ns.blocked() then return end
    if dirty then
        dirty,waiting=false,false
        hint=inspect()
    end
    if not hint then return end
    local note="Equip "..hint.name
    if hint.slot==16 and hint.stats.dps>hint.previousDps then
        note=note..("   •   +%.2f DPS"):format(hint.stats.dps-hint.previousDps)
    end
    return note,hint.id
end
