local addon, ns = ...
local frame = CreateFrame("Frame")
local pending, elapsed = false, 0
local function say(msg) print("|cffffce76QuestTempo|r  " .. msg) end

function ns.questView()
    return ns.db.view ~= "full"
end

function ns.mapMode()
    if ns.questView() then return ns.db.questMap or "off" end
    return ns.db.hunts or "all"
end

local function viewStatus()
    say("Card  •  "..(ns.questView() and "quests" or "full").."   •   Guide map  •  "..ns.mapMode())
end

local function helperStatus()
    local d=ns.progressDB()
    local function state(key) return d[key]==true and "on" or "off" end
    say("Quest interactions "..state("autoQuests").."   •   Reward choices "..state("autoRewards")..
        "   •   Hold Shift before talking for manual control.")
end

local dirty=false
local function schedule(event)
    if event~="PLAYER_MONEY" and event~="PLAYER_EQUIPMENT_CHANGED" and event~="BAG_UPDATE_DELAYED"
        and event~="PLAYER_XP_UPDATE" and event~="SPELLS_CHANGED" then dirty=true end
    if pending or not ns.ready or ns.blocked() then return end
    pending = true
    C_Timer.After(0.18, function()
        pending = false
        ns.reuseLog=not dirty
        dirty=false
        ns.refresh()
        ns.reuseLog=nil
    end)
end

local function initialize()
    if type(QuestTempoDB)~="table" then QuestTempoDB={} end
    local db=QuestTempoDB
    ns.db=db
    db.ui=db.ui or {}
    db.view=db.view or "full"
    db.programs=db.programs or {}
    local key=ns.program.key
    local saved=db.programs[key] or {}
    saved.key=key
    saved.skipped,saved.undo,saved.arrived=saved.skipped or {},saved.undo or {},saved.arrived or {}
    db.programs[key]=saved
    ns.progress=saved
end

local function command(line)
    if not issecretvalue then say("Secret API unavailable. Guide disabled.") return end
    line = ns.safe(line)
    if not ns.db or type(line) ~= "string" then return end
    local cmd, arg = line:lower():match("^%s*(%S*)%s*(.-)%s*$")
    local db, ui = ns.db, ns.db.ui
    if ns.play.command(cmd,arg) then return end
    if cmd=="status" then
        local status = ns.current and ns.current.id or (ns.finished and "finished" or "waiting")
        if ns.ineligible then status="Dwarf Warrior through level "..ns.cap.." only" end
        say(("%s   •   %d steps   •   %s   •   %s"):format(ns.program.label,#ns.route,status,
            (ui.hidden or ns.ineligible) and "hidden" or "visible"))
        viewStatus()
        helperStatus()
    elseif cmd=="plan" then
        ns.togglePlan(arg)
    elseif cmd=="quests" or cmd=="rewards" then
        if arg=="on" or arg=="off" then
            if ns.blocked() or not ns.ready or ns.ineligible then
                say("Change helpers on your Dwarf Warrior outside combat.")
                return
            end
            local key=cmd=="quests" and "autoQuests" or "autoRewards"
            ns.progressDB()[key]=(arg=="on")
            ns.cancelQuestHelper()
            ns.assistLog("settings")
        elseif arg~="" then say("Use /qt "..cmd.." on or off.") return end
        helperStatus()
        if cmd=="rewards" then say("Reward choices require quest interactions to be on.") end
    elseif cmd == "mode" then
        if arg=="quests" or arg=="full" then
            if ns.blocked() or not ns.ready or ns.ineligible then
                say("Change the card on your Dwarf Warrior outside combat.")
                return
            end
            db.view=arg
            ns.render()
            ns.updateMap()
        elseif arg~="" then say("Use /qt mode quests or /qt mode full.") return end
        viewStatus()
    elseif cmd == "map" then
        if arg=="all" or arg=="focus" or arg=="off" then
            if ns.questView() then db.questMap=arg else db.hunts=arg end
            ns.updateMap()
        elseif arg~="" then
            say("Use /qt map all, /qt map focus or /qt map off.")
            return
        end
        viewStatus()
    elseif cmd == "hide" or cmd == "show" or cmd == "toggle" then
        ui.hidden = cmd == "hide" or (cmd == "toggle" and not ui.hidden)
        ns.cancelQuestHelper()
        ns.appearance()
        ns.updateMap()
    elseif ns.blocked() or not ns.ready then
        say("Use /qt status or try again outside combat.")
    elseif cmd == "lock" or cmd == "unlock" then
        ui.locked = cmd == "lock"
        say(ui.locked and "Position locked." or "Drag the card to move it.")
    elseif cmd == "opacity" or cmd == "scale" then
        local low, high = 0.25, 1
        if cmd == "scale" then low, high = 0.7, 1.5 end
        local value = tonumber(arg)
        if value and value >= low and value <= high then
            ui[cmd] = value
            ns.appearance()
        else say(("/qt %s  (%g to %g)"):format(cmd, low, high)) end
    elseif cmd == "reset" then
        db.ui = {}
        ns.place()
        ns.appearance()
    elseif cmd == "back" then
        local index = ns.review or (ns.current and (ns.byId[ns.current.id] or (ns.baseIndex or 1)+1)) or (#ns.route + 1)
        if index <= 1 then say("Already at the first step.") return end
        ns.review = index - 1
        ns.render()
        ns.updateMap()
    elseif cmd == "resume" or (cmd == "undo" and ns.review) then
        ns.review = nil
        ns.refresh()
    elseif ns.review then
        say("Use /qt resume to return to the live step.")
    elseif cmd=="done" then
        local s=ns.current
        if s and (s.kind=="service" or s.kind=="travel") then
            ns.progressDB().arrived[s.id]=true
            ns.refresh()
        else say("Use /qt done for service and travel steps only.") end
    elseif cmd == "skip" and ns.current then
        if ns.current.kind=="level" then
            say("Earn XP anywhere. The route continues at level "..ns.current.level..".")
            return
        end
        local key = ns.skipKey(ns.current)
        db=ns.progressDB()
        ns.log("SKIP", "manual")
        db.skipped[key] = true
        if #db.undo >= 64 then table.remove(db.undo, 1) end
        db.undo[#db.undo+1] = key
        ns.refresh()
        say("Skipped. Type /qt undo to restore.")
    elseif cmd == "undo" then
        db=ns.progressDB()
        while #db.undo > 0 do
            local key = table.remove(db.undo)
            if db.skipped[key] then
                db.skipped[key] = nil
                if ns.since then ns.log("PAUSE", "undo") end
                ns.refresh()
                return
            end
        end
        say("No skipped steps to restore.")
    else
        say("/qt status, plan, mode quests|full, map all|focus|off, skip, undo, done, back, resume, hide, show, lock, unlock, scale, opacity, reset")
        say("Optional • /qt quests on|off, rewards on|off. Hold Shift to pause helpers.")
        say("Local recording • /qt start, preflight, checkpoint, flag, pause, resume, end")
    end
end
ns.command = command
SLASH_QUESTTEMPO1, SLASH_QUESTTEMPO2 = "/qt", "/questtempo"
SlashCmdList.QUESTTEMPO = command
BINDING_HEADER_QUESTTEMPO = "QuestTempo"
BINDING_NAME_QUESTTEMPO_TOGGLE = "Toggle step card"
function QuestTempo_Toggle() command("toggle") end

local function reconcileAFK()
    local afk = ns.read(UnitIsAFK, "player")
    if afk == true and ns.since then ns.log("PAUSE", "afk") end
    if afk ~= nil then ns.afk = afk end
end

local function onEvent(_, event, arg, second)
    if event == "ADDON_LOADED" then
        if ns.safe(arg) == addon then
            initialize()
            frame:UnregisterEvent("ADDON_LOADED")
        end
        return
    end
    if event=="SAVED_VARIABLES_TOO_LARGE" and ns.play and ns.safe(arg)==addon then
        ns.play.loadFailure=true
        ns.play.error="SavedVariables failed to load. Preserve the on-disk save."
        say(ns.play.error)
        return
    end
    if not ns.db then return end
    if ns.rewardGearEvent then
        local changed=ns.rewardGearEvent(event,arg,second)
        if event=="ITEM_DATA_LOAD_RESULT" or event=="QUEST_LOOT_RECEIVED" then
            if changed then schedule("BAG_UPDATE_DELAYED") end
            return
        end
    end
    if event == "PLAYER_LOGIN" then
        local _, race = ns.read(UnitRace, "player")
        local _, class = ns.read(UnitClass, "player")
        local level = ns.read(UnitLevel, "player")
        ns.ineligible=race~="Dwarf" or class~="WARRIOR" or type(level)~="number" or level>ns.cap
        if not ns.ineligible then ns.play.login(false) end
        if not ns.ineligible then
            frame:SetScript("OnUpdate", function(_, dt)
                elapsed = elapsed + dt
                if elapsed < 0.125 then return end
                if ns.combat then
                    elapsed=0
                    ns.sampleCombatTravel()
                    return
                elseif ns.crossedTravel and ns.ready and not ns.review and not ns.blocked() then
                    elapsed=0
                    if pending then return end -- let the post-combat quest log refresh run first
                    local p=ns.position()
                    if p then ns.refresh(p) end
                    return
                end
                local maps = ns.mapMode() ~= "off"
                local quiet = ns.db.ui.hidden or (ns.questView() and not maps)
                if not quiet or elapsed >= 0.5 then
                    elapsed = 0
                    if ns.checkMaster and not pending then ns.checkMaster() end
                    if ns.updateDetour then ns.updateDetour() end
                    if not ns.questView() or (ns.current and ns.current.kind=="travel") then ns.navigate() end
                    if maps then ns.updateMap() end
                end
            end)
        end
    elseif not ns.ineligible then
        if event == "PLAYER_LOGOUT" then
            if ns.since then ns.log("PAUSE", "logout") end
            ns.crossedTravel=nil
            ns.ready = false
            ns.updateMap()
            return
        elseif event == "PLAYER_ENTERING_WORLD" then
            ns.ready = true
            ns.combat = ns.read(InCombatLockdown) == true
            if not ns.blocked() then reconcileAFK() end
            -- Early login can expose only a continent map before the zone
            -- and active quests settle. One bounded retry, never a login poll.
            C_Timer.After(1.5, function()
                if ns.ready and not ns.blocked() then ns.refresh() end
            end)
        elseif event == "PLAYER_REGEN_DISABLED" then
            ns.combat = true
            ns.sampleCombatTravel()
            ns.appearance()
            ns.updateMap()
            return
        elseif event == "PLAYER_REGEN_ENABLED" then
            if ns.combat then ns.sampleCombatTravel() end
            ns.combat = false
            ns.appearance()
            reconcileAFK()
        elseif event == "PLAYER_FLAGS_CHANGED" then
            if ns.blocked() or ns.safe(arg) ~= "player" then return end
            reconcileAFK()
        elseif event == "TAXIMAP_OPENED" then
            if not ns.observeMaster then return end
            ns.observeMaster()
        elseif event == "QUEST_ACCEPTED" or event == "QUEST_TURNED_IN" or event == "QUEST_REMOVED" then
            ns.observe(event, arg)
        end
        schedule(event)
    end
end

frame:SetScript("OnEvent", onEvent)
for event in ([[
    ADDON_LOADED PLAYER_LOGIN PLAYER_ENTERING_WORLD PLAYER_LOGOUT PLAYER_FLAGS_CHANGED SAVED_VARIABLES_TOO_LARGE
    PLAYER_REGEN_DISABLED PLAYER_REGEN_ENABLED QUEST_LOG_UPDATE QUEST_WATCH_UPDATE
    QUEST_ACCEPTED QUEST_REMOVED QUEST_TURNED_IN QUEST_POI_UPDATE QUEST_DATA_LOAD_RESULT
    QUEST_LOOT_RECEIVED ITEM_DATA_LOAD_RESULT
    PLAYER_XP_UPDATE PLAYER_LEVEL_UP ZONE_CHANGED_NEW_AREA ZONE_CHANGED ZONE_CHANGED_INDOORS
    PLAYER_MONEY PLAYER_EQUIPMENT_CHANGED SPELLS_CHANGED BAG_UPDATE_DELAYED
    TAXIMAP_OPENED
]]):gmatch("%S+") do
    pcall(frame.RegisterEvent, frame, event)
end
