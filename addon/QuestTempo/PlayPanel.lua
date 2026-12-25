-- A lightweight companion to the card. Buttons only add local annotations.
local _,ns=...
local P=ns.play
if not P then return end
local read,num=ns.read,P.num
local panel,label,details,toggle,buttons
local function build()
    panel=CreateFrame("Frame","QuestTempoExperiment",QuestTempoCard,"BackdropTemplate")
    panel:SetPoint("TOPLEFT",QuestTempoCard,"BOTTOMLEFT",0,-2)
    panel:SetSize(356,100)
    panel:SetClampedToScreen(true)
    panel:SetBackdrop({bgFile="Interface\\Buttons\\WHITE8X8",edgeFile="Interface\\Tooltips\\UI-Tooltip-Border",edgeSize=11})
    panel:SetBackdropColor(.025,.042,.057,.93)
    panel:SetBackdropBorderColor(.33,.56,.58,.95)
    local function line(y)
        local f=panel:CreateFontString(nil,"OVERLAY","GameFontHighlightSmall")
        f:SetWidth(312)
        f:SetJustifyH("LEFT")
        f:SetPoint("TOPLEFT",panel,"TOPLEFT",11,y)
        return f
    end
    local function button(x,y,w,text,click)
        local b=CreateFrame("Button",nil,panel)
        b:SetSize(w,20)
        b:SetPoint("TOPLEFT",panel,"TOPLEFT",x,y)
        b:SetNormalFontObject("GameFontNormalSmall")
        b:SetHighlightFontObject("GameFontHighlightSmall")
        b:SetText(text)
        b:SetScript("OnClick",click)
        return b
    end
    label,details=line(-8),line(-25)
    toggle=button(323,-4,25,"−",function() P.db.compact=not P.db.compact P.ui() end)
    buttons={}
    for i,kind in ipairs({"obstacle","quest","crowd","guide"}) do
        local cmd="flag "..kind
        buttons[i]=button(5+86*(i-1),-65,84,({"Obstacle","No quest","Crowded","Bad step"})[i],
            function() ns.command(cmd) end)
    end
end
local function clock(t)
    return ("%d:%02d:%02d"):format(math.floor(t/3600),math.floor(t/60)%60,math.floor(t)%60)
end
function P.ui()
    local d=P.db
    if not d or not QuestTempoCard or not ns.ready then return end
    if d.hide then if panel then panel:Hide() end return end
    if not panel then
        if ns.blocked() then return end
        build()
    end
    panel:Show()
    local compact=d.compact or not P.active()
    local x=P.xp()
    local tag=d.status=="running" and "|cff7df9caREC|r" or "|cffffca66"..d.status:upper().."|r"
    local issue=(d.faults or d.clockErrors) and " |cffff7744!|r" or ""
    local step=ns.current and ns.byId[ns.current.id]
    label:SetText(("%s%s  %s  L%s  •  %s/%d  •  %s"):format(tag,issue,d.id,x.level or "?",step or "?",#ns.route,clock(d.elapsed)))
    panel:SetHeight(compact and 29 or 90)
    toggle:SetText(compact and "+" or "−")
    toggle:SetShown(P.active())
    details:SetShown(not compact)
    for _,b in ipairs(buttons) do b:SetShown(not compact) end
    if compact then return end
    local xpHour=x.cumulative and d.elapsed>0 and ("%.0f XP/h"):format(x.cumulative*3600/d.elapsed) or "XP/h ?"
    local health=issue~="" and "Warning • /qt preflight" or
        (P.kib and P.kib>49152) and "Back up this segment" or
        d.samples>0 and d.missingPosition/d.samples>.1 and "Check map readings" or "Local"
    details:SetText(("%s  •  %d kills  •  %s\n%s  •  %d records  •  %s"):format(
        xpHour,d.kills,"L"..ns.cap.." target",health,d.seq-(d.archivedThrough or 0),d.route))
end
function P.status()
    local d=P.db or ns.db.playtest
    if type(d)~="table" or P.error then
        P.say(P.error or "No active run. Start on a new level 1 Dwarf Warrior with /qt start.")
        return
    end
    P.say(("%s • %s • %s • session %s • %s events • %s checkpoints."):format(
        d.id or "?",d.route or "?",d.status or "?",d.session or "?",d.seq or "?",#(d.checkpoints or {})))
end
local function ok(test) return test and "|cff7df9caOK|r" or "|cffffba58CHECK|r" end
function P.preflight()
    local c=P.cfg
    local d=P.db
    P.status()
    local valid=ns.program.key==c.key and d and d.route==c.route and d.id==c.id and d.key==c.key
    P.say(("%s package %s   %s/%s   key %s"):format(ok(valid),P.version,c.id,c.route,c.key))
    local p,x=P.position({}),P.xp()
    local haveXP=x.level and x.xp and x.maxXP and x.maxXP>0
    P.say(("%s map %s   %s     %s XP %s / %s   •   L%s"):format(ok(p.x),p.map or "?",
        p.x and ("%.2f, %.2f"):format(100*p.x,100*p.y) or "unknown",ok(haveXP),x.xp or "?",x.maxXP or "?",x.level or "?"))
    local essential={"PLAYER_ENTERING_WORLD","PLAYER_LOGOUT","PLAYER_LEVEL_UP","PLAYER_XP_UPDATE",
        "QUEST_LOG_UPDATE","PLAYER_REGEN_DISABLED","PLAYER_REGEN_ENABLED","LOOT_READY"}
    local registered=true
    for _,e in ipairs(essential) do if not P.registered[e] then registered=false end end
    local retained=d and d==QuestTempoDB.playtest and d.seq>0 and d.events[d.seq]~=nil
    P.say(("%s in-memory save   %s clock   %s events   %s recording"):format(
        ok(retained),ok(d and P.now()),ok(registered),ok(P.active() and not d.faults and not d.clockErrors)))
    if #P.missing>0 then P.say("Event gaps • "..table.concat(P.missing,", ")) end
    if not d then return end
    P.memory(true)
    local at=P.now()
    if P.active() then
        P.motion(at,true)
        local q=P.protect("preflight",P.snapshot,"preflight")
        if q then
            local function count(rows)
                if not rows then return "?" end
                local n=0
                for _ in pairs(rows) do n=n+1 end
                return tostring(n)
            end
            P.say(("%s weapon %s  %s copper %s  %s active %s  %s done %s"):format(
                ok(q.weapon),q.weapon or "?",ok(q.money),q.money or "?",ok(q.active),count(q.active),
                ok(q.completed and not q.completedPartial),count(q.completed)))
            P.say(("%s bag items %s  %s trained %s  %s Legacy trees %s"):format(
                ok(q.inventory),count(q.inventory),ok(q.abilities),count(q.abilities),ok(q.legacy),count(q.legacy)))
        end
    end
    local mem=P.kib and ("%.1f MiB"):format(P.kib/1024) or "memory API unavailable"
    P.say(("%s • %d positions, %d missing • %d faults%s"):format(mem,d.samples,d.missingPosition,
        d.faults or 0,d.lastFault and (" in "..d.lastFault) or ""))
    local apis={world=UnitPosition,speed=GetUnitSpeed,facing=GetPlayerFacing,loot=GetLootSourceInfo,
        skills=C_SkillInfo and C_SkillInfo.GetSkillLineInfo,spellbook=C_SpellBook and C_SpellBook.IsSpellKnown,
        bags=C_Container and C_Container.GetContainerItemInfo,log=C_QuestLog and C_QuestLog.GetQuestObjectives}
    local missing={}
    for _,name in ipairs({"speed","facing","world","loot","skills","spellbook","bags","log"}) do
        if type(apis[name])~="function" then missing[#missing+1]=name end
    end
    P.say(#missing>0 and ("Unavailable APIs • "..table.concat(missing,", ")) or
        "Core API functions present. Combat values can still be restricted.")
    P.say(d.session>1 and ("Reloaded prior session "..(d.session-1)..". Verify your step before continuing.") or
        "Use /reload and repeat /qt preflight to verify persistence before leaving the start.")
end
BINDING_NAME_QUESTTEMPO_OBSTACLE="Flag an obstacle"
BINDING_NAME_QUESTTEMPO_ISSUE="Flag a guide problem"
function QuestTempo_Flag(issue) if P.active() then ns.command("flag "..issue) end end
