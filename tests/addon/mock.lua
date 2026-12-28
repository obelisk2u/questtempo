-- Minimal synthetic Forever client for Lua 5.1. No game files are read.
local client={}
local xp,shift=0,false
local point, facing, level, clock, afk, combat, wrongClass, secretLog
local states, timers, frames, output = {}, {}, {}, {}
function print(...) output[#output+1] = {...} end
local restricted = setmetatable({}, {
    __index = function() error("indexed a secret") end,
    __tostring = function() error("formatted a secret") end,
})
local forbidden = setmetatable({}, getmetatable(restricted))
function issecretvalue(x) return rawequal(x, restricted) end
function canaccesstable(x) return not rawequal(x, forbidden) end
function InCombatLockdown() return combat end
function UnitClass() return "Warrior", wrongClass and "MAGE" or "WARRIOR" end
function UnitRace() return "Dwarf", "Dwarf" end
function UnitLevel() return level end
function UnitXP() return xp end
function UnitXPMax() return 400 end
function UnitIsAFK() return afk end
function GetTime() return clock end
function GetPlayerFacing() return facing end
function GetServerTime() return clock + 1000000 end
function GetBuildInfo() return "1.60.1", "71619", "mock", 16001 end
function GetLocale() return "enUS" end
WOW_PROJECT_ID = 18
C_Map = {
    GetMapWorldSize = function() return 1500,1000 end,
    GetBestMapForUnit = function() return 1426 end,
    GetPlayerMapPosition = function() return point end,
    GetWorldPosFromMapPos = function(map, p)
        return map == 1 and 1 or 0, {x = -p.y * 1000, y = -p.x * 1500}
    end,
}
local function fact(id)
    states[id] = states[id] or {}
    return states[id]
end
C_QuestLog = {
    IsOnQuest = function(id) if combat and not client.logInCombat then return nil end return fact(id).active or false end,
    IsQuestFlaggedCompleted = function(id) return fact(id).done or false end,
    GetNumQuestLogEntries = function()
        local n=0
        for _,q in pairs(states) do if q.active then n=n+1 end end
        return n,n
    end,
    GetMaxNumQuestsCanAccept=function() return 20 end,
    GetAllCompletedQuestIDs=function()
        local done={}
        for i,q in pairs(states) do if q.done then done[#done+1]=i end end
        return done
    end,
    IsRepeatableQuest=function() return false end,
    IsFailed=function() return false end,
    GetQuestDifficultyLevel=function(id)
        if secretLog then return restricted end
        return fact(id).difficulty
    end,
    GetLogIndexForQuestID = function(id)
        local n=0
        for i,q in pairs(states) do
            if q.active then n=n+1 if i==id then return n end end
        end
    end,
    GetInfo = function(i)
        if secretLog then return forbidden end
        for id,q in pairs(states) do
            if q.active and C_QuestLog.GetLogIndexForQuestID(id)==i then
                return {questID=id,title="Live "..id,isHeader=false,level=q.level or 2,
                    difficultyLevel=q.difficultyLevel}
            end
        end
    end,
    GetQuestObjectives = function(id)
        if combat and not client.logInCombat then return nil end
        if secretLog then return {restricted, {text=restricted, numRequired=restricted}} end
        local q = fact(id)
        return {{finished=q.done or q.ready or q.first or false, text="Mock item", type="item",
                 numFulfilled=q.count or 0, numRequired=8}}
    end,
    IsComplete = function(id) return fact(id).ready or false end,
    ReadyForTurnIn = function(id) return fact(id).ready or false end,
}
C_Timer = {After = function(_, f) timers[#timers+1] = f end}
local widget = {}
local function make(kind)
    local w = setmetatable({scripts={}, events={}, kind=kind, shown=true}, {__index=widget})
    frames[#frames+1] = w
    return w
end
function CreateFrame(kind, name, parent)
    local w=make(kind)
    w.parent=parent
    if name then _G[name]=w end
    return w
end
function widget:UnregisterAllEvents() self.events={} end
function widget:IsVisible() return self.shown end
function widget:GetParent() return self.parent end
function widget:SetParent(p) self.parent=p end
function widget:SetSize(w,h) self.width,self.height=w,h end
function widget:SetFrameLevel(level) self.frameLevel=level end
function widget:CreateTexture() return make("texture") end
function widget:CreateLine(name,layer)
    assert(name==nil and (layer=="ARTWORK" or layer=="OVERLAY"))
    local line=make("line")
    line.parent=self
    return line
end
function widget:CreateFontString()
    local text=make("text")
    text.parent=self
    return text
end
function widget:EnableMouse(enabled) self.mouse=enabled end
function widget:SetText(s) assert(type(s)=="string") self.text=s end
function widget:SetScript(k, fn) self.scripts[k]=fn end
function widget:RegisterEvent(e) self.events[e]=true end
function widget:UnregisterEvent(e) self.events[e]=nil end
function widget:SetShown(s) self.shown=s end
function widget:Show() self.shown=true end
function widget:Hide() self.shown=false end
function widget:IsShown() return self.shown end
function widget:SetAlpha(a) self.alpha=a end
function widget:SetScale(a) self.scale=a end
function widget:GetStringHeight() return 13 end
function widget:SetPoint(...) self.anchor={...} end
function widget:GetPoint() return unpack(self.anchor) end
for name in ([[
    SetTexture SetVertexColor SetMovable SetClampedToScreen RegisterForDrag StartMoving
    StopMovingOrSizing SetBackdrop SetBackdropColor SetBackdropBorderColor ClearAllPoints SetColorTexture
    SetJustifyH SetJustifyV SetWordWrap SetTextColor SetThickness SetStartPoint SetEndPoint SetNormalFontObject
    SetHighlightFontObject
]]):gmatch("%S+") do widget[name]=function() end end
function widget:SetWidth(w) self.width=w end
function widget:SetHeight(h) self.height=h end
UIParent = make("root")
local function flush()
    local queue = timers
    timers = {}
    for _, fn in ipairs(queue) do fn() end
end
local function emit(event, ...)
    for _, frame in ipairs(frames) do
        if frame.events[event] then frame.scripts.OnEvent(frame, event, ...) end
    end
    flush()
end
local function contains(s)
    for _, w in ipairs(frames) do if w.text and w.text:find(s,1,true) then return true end end
end
QuestFrameDetailPanel = make("frame")
WorldMapFrame=make("map")
local canvas=make("canvas")
function WorldMapFrame:GetCanvasScale() return 2 end
function WorldMapFrame:GetMapID() return 1426 end
function WorldMapFrame:GetCanvas() return canvas end
function canvas:GetWidth() return 850 end
function canvas:GetHeight() return 600 end
function client.visiblePins()
    local count=0
    for _,w in ipairs(frames) do
        if w.parent==canvas and w.shown then count=count+1 end
    end
    return count
end

function UnitIsPlayer() return false end
function UnitIsDeadOrGhost() return false end
function UnitOnTaxi() return false end
function GetUnitSpeed() return 7 end
function GetMoney() return 0 end
function IsShiftKeyDown() return shift end
function IsInGroup() return false end
function UnitAffectingCombat() return combat end
function UnitIsTapDenied() return false end
function UnitCanAttack() return true end
function UnitIsDead() return client.dead or false end
function UnitHealth() return 120 end
function UnitHealthMax() return 150 end
function UnitGUID(unit)
    if unit=="questnpc" and client.actor then return "Creature-0-0-0-0-"..client.actor.."-mock" end
    if unit=="target" and client.mob then return "Creature-0-0-0-0-"..client.mob.."-mock" end
end
function GetQuestID() return client.offer end
function QuestFlagsPVP() return false end
function QuestGetAutoAccept() return false end
function QuestIsFromAdventureMap() return false end
function QuestIsFromAreaTrigger() return false end
function AcceptQuest() client.requests=client.requests+1 end

-- A single, valid item choice. The client must still wait for permission.
QuestFrameRewardPanel=make("frame")
QuestInfoFrame={itemChoice=0,questLog=false}
function GetQuestMoneyToGet() return 0 end
function GetNumQuestCurrencies() return 0 end
function GetNumQuestRewards() return 0 end
function GetNumQuestLogRewards() return 0 end
function GetNumQuestChoices() return 1 end
function GetNumQuestLogChoices() return 1 end
function HaveQuestRewardData() return true end
function GetQuestItemInfoLootType() return 0 end
function GetQuestItemInfo() return "Mock reward",nil,1,1,true,1001 end
GetQuestLogChoiceInfo=GetQuestItemInfo
function GetQuestItemLink() return "item:1001" end
function GetQuestReward(index) client.reward=index end
C_Item={
    GetItemInfoInstant=function() return 1001 end,
    GetItemInfo=function()
        return "Mock reward",nil,1,1,1,nil,nil,1,"",nil,10,0,0
    end,
}

function GetNumLootItems() return 1 end
function GetLootSourceInfo()
    if client.ambiguous then return UnitGUID("target"),1,"other",1 end
    return UnitGUID("target"),1
end
function GetLootSlotLink() return "item:"..client.drop end
function GetLootSlotType() return 1 end

local function save(value)
    if type(value)=="string" then return string.format("%q",value) end
    if type(value)~="table" then return tostring(value) end
    local entries={}
    for k,v in pairs(value) do entries[#entries+1]="["..save(k).."]="..save(v) end
    return "{"..table.concat(entries,",").."}"
end

point,facing,level,clock,afk,combat={x=.3,y=.71},0,1,0,false,false
SlashCmdList={}
client.requests,client.frames=0,frames
client.emit,client.fact,client.contains=emit,fact,contains
function client.command(text) SlashCmdList.QUESTTEMPO(text) end
function client.start(otherClass)
    wrongClass=otherClass
    emit("ADDON_LOADED","OtherAddon")
    emit("ADDON_LOADED","QuestTempo")
    emit("PLAYER_LOGIN")
    emit("PLAYER_ENTERING_WORLD")
end
function client.tick(dt)
    clock=clock+dt
    for _,frame in ipairs(frames) do
        if frame.scripts.OnUpdate then frame.scripts.OnUpdate(frame,dt) end
    end
    flush()
end
function client.move(x,y) point={x=x,y=y} client.tick(.5) end
function client.detail(quest,npc,held)
    client.offer,client.actor,shift=quest,npc,held or false
    emit("QUEST_FINISHED")
    emit("QUEST_DETAIL")
end
function client.rewardPage()
    client.offer,client.actor,shift=179,658,false
    emit("QUEST_FINISHED")
    emit("QUEST_COMPLETE")
end
function client.accept(id)
    fact(id).active=true
    emit("QUEST_ACCEPTED",id)
end
function client.finish(id)
    fact(id).active,fact(id).done=false,true
    emit("QUEST_TURNED_IN",id,50,0)
end
function client.combat(on)
    combat=on
    emit(on and "PLAYER_REGEN_DISABLED" or "PLAYER_REGEN_ENABLED")
end
function client.level(n)
    level=n
    emit("PLAYER_LEVEL_UP",n)
end
function client.secret(on) secretLog=on emit("QUEST_LOG_UPDATE") end
function client.save() return "QuestTempoDB = "..save(QuestTempoDB) end
return client
