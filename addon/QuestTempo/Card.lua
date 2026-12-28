local _, ns = ...
local read, safe, M = ns.read, ns.safe, C_Map or {}
local card, arrow, strokes, label, title, body, progress, nextText, distance, coords, report
local displayed, target, rule
local nearby, nearbyStep, baseHeight, turnins, visitTurnins
local gearText, equipHint, equipId
local function number(n) return type(n) == "number" and n > -1e8 and n < 1e8 end
local function valid(p)
    return type(p) == "table" and number(p.map) and p.map > 0 and number(p.x) and number(p.y)
        and p.x >= 0 and p.x <= 1 and p.y >= 0 and p.y <= 1 and (p.x > 0 or p.y > 0)
end

local function world(map, x, y)
    local vector = read(CreateVector2D, x, y) or {x=x, y=y}
    local instance, point = read(M.GetWorldPosFromMapPos, map, vector)
    if number(instance) and type(point) == "table" then
        local north, west = safe(point.x), safe(point.y)
        if number(north) and number(west) then return instance, north, west end
    end
end

-- Keep a unit vector in world coordinates, where +x is north and +y west.
local function bearing(pin)
    if not valid(pin) or ns.blocked() then return end
    local map = read(M.GetBestMapForUnit, "player")
    if not number(map) or map <= 0 then return end
    local p = read(M.GetPlayerMapPosition, map, "player")
    if type(p) ~= "table" then return end
    local origin = {map=map, x=safe(p.x), y=safe(p.y)}
    if not valid(origin) then return end
    local a, north, west = world(map, origin.x, origin.y)
    local b, destN, destW = world(pin.map, pin.x, pin.y)
    if a ~= nil and a == b then
        north, west = destN - north, destW - west
    elseif pin.map == map and ns.zoneMap(map) and (not a or not b) then
        local w,h=read(M.GetMapWorldSize,map)
        if not number(w) or not number(h) or w<=0 or h<=0 then return end
        north, west = (origin.y - pin.y)*h, (origin.x - pin.x)*w
    else return end
    local d = math.sqrt(north * north + west * west)
    if d < 2 then return d end
    return d, north / d, west / d
end

local function rotate(north, west, facing)
    local sin, cos = math.sin(facing), math.cos(facing)
    return north * sin - west * cos, north * cos + west * sin
end

function ns.direction(pin)
    local d, north, west = bearing(pin)
    if not north then return d end
    local facing = read(GetPlayerFacing)
    if not number(facing) then return d end
    return d, rotate(north, west, facing)
end

local function stroke(i, x1, y1, x2, y2)
    strokes[i]:SetStartPoint("CENTER", arrow, x1, y1)
    strokes[i]:SetEndPoint("CENTER", arrow, x2, y2)
end

-- Sample position with the normal navigation tick. Only the arrow rotates
-- between samples, so turning in place never waits on the next map read.
local aim = {}
local function clearArrow()
    aim.pin = nil
    arrow:Hide()
end

local function draw(facing)
    local x, y = rotate(aim.n, aim.w, facing)
    stroke(1, -13*x, -13*y, 14*x, 14*y)
    stroke(2, 3*x - 10*y, 3*y + 10*x, 14*x, 14*y)
    stroke(3, 3*x + 10*y, 3*y - 10*x, 14*x, 14*y)
    aim.facing = facing
end

local function updateArrow(_, dt)
    if not aim.pin then return end
    if not ns.ready or ns.blocked() or ns.review or aim.pin ~= ns.current then return clearArrow() end
    local facing = read(GetPlayerFacing)
    if not number(facing) then return clearArrow() end
    if aim.t < 1 then
        aim.t = math.min(1, aim.t + dt / .08)
        local n = aim.fromN + (aim.toN - aim.fromN) * aim.t
        local w = aim.fromW + (aim.toW - aim.fromW) * aim.t
        local length = math.sqrt(n*n + w*w)
        aim.n, aim.w = n/length, w/length
    elseif facing == aim.facing then return end
    draw(facing)
end

local function steer(n, w)
    local facing = read(GetPlayerFacing)
    if not number(facing) then return clearArrow() end
    -- Ease only small changes to one pin. Turn immediately at new waypoints
    -- and on corrections over 60 degrees, including a full reversal.
    if target ~= aim.pin or target.map ~= aim.map or target.x ~= aim.x or target.y ~= aim.y
        or aim.n*n + aim.w*w < .5 then
        aim.n, aim.w, aim.t = n, w, 1
    elseif n ~= aim.toN or w ~= aim.toW then
        aim.fromN, aim.fromW, aim.t = aim.n, aim.w, 0
    end
    aim.pin, aim.map, aim.x, aim.y = target, target.map, target.x, target.y
    aim.toN, aim.toW = n, w
    draw(facing)
    arrow:Show()
end

-- Rendering calls navigate. Consume at most one waypoint per update so a
-- chain of overlapping radii never re-enters refresh through the new card.
local advancing=false
function ns.navigate()
    if advancing or not ns.ready or not ns.current or ns.blocked() then return end
    local travel = ns.current.kind == "travel"
    local visible = not ns.questView() and card:IsShown()
    if not visible and not travel then return end
    local d, n, w = bearing(target)
    local riding = read(UnitOnTaxi,"player")==true or read(UnitIsDeadOrGhost,"player")==true
    if travel and not riding and not ns.review and not ns.crossedTravel and d and d <= (ns.current.radius or 12) then
        clearArrow()
        ns.progressDB().arrived[ns.current.id] = true
        advancing=true
        ns.refresh()
        advancing=false
        return
    end
    if not visible then return end
    if d and d < 5 then distance:SetText("Here")
    elseif d then distance:SetText(("%d yd"):format(math.floor(d + 0.5)))
    else distance:SetText("—") end
    if n and w and d >= 5 and not riding and not ns.review then steer(n, w)
    else clearArrow() end
end

local function makeText(owner, font, x, y, width)
    local text = owner:CreateFontString(nil, "OVERLAY", font)
    text:SetPoint("TOPLEFT", owner, "TOPLEFT", x, y)
    text:SetWidth(width)
    text:SetJustifyH("LEFT")
    text:SetJustifyV("TOP")
    text:SetWordWrap(true)
    return text
end

local function makeCard()
    card = CreateFrame("Frame", "QuestTempoCard", UIParent, "BackdropTemplate")
    card:SetSize(356, 148)
    card:SetClampedToScreen(true)
    card:SetMovable(true)
    card:EnableMouse(true)
    card:RegisterForDrag("LeftButton")
    card:SetScript("OnDragStart", function(self)
        if not ns.db.ui.locked and not ns.blocked() then self:StartMoving() end
    end)
    card:SetScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        local point, _, relative, x, y = self:GetPoint(1)
        point, relative, x, y = safe(point), safe(relative), safe(x), safe(y)
        if point and relative and number(x) and number(y) then
            ns.db.ui.anchor = {point, relative, x, y}
        end
    end)
    card:SetBackdrop({
        bgFile = "Interface\\Buttons\\WHITE8X8", edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border",
        edgeSize = 14, insets = {left = 3, right = 3, top = 3, bottom = 3}
    })
    card:SetBackdropColor(0.037, 0.046, 0.066, 0.94)
    card:SetBackdropBorderColor(0.77, 0.64, 0.40)
    label = makeText(card, "GameFontNormalSmall", 14, -12, 226)
    title = makeText(card, "GameFontNormal", 79, -33, 263)
    body = makeText(card, "GameFontHighlight", 79, -54, 263)
    progress = makeText(card, "GameFontHighlightSmall", 79, -88, 263)
    progress:SetTextColor(0.67, 0.86, 0.94)
    nextText = makeText(card, "GameFontHighlightSmall", 14, -122, 328)
    nextText:SetTextColor(0.79, 0.79, 0.76)
    nearby = makeText(card, "GameFontHighlightSmall", 14, -122, 328)
    nearby:SetTextColor(1, 0.82, 0.46)
    gearText = makeText(card, "GameFontHighlight", 14, -122, 328)
    gearText:SetTextColor(0.56, 0.95, 0.69)
    distance = makeText(card, "GameFontNormalSmall", 8, -79, 66)
    coords = makeText(card, "GameFontHighlightSmall", 7, -95, 68)
    distance:SetJustifyH("CENTER")
    coords:SetJustifyH("CENTER")
    rule = card:CreateTexture(nil, "ARTWORK")
    rule:SetColorTexture(0.78, 0.62, 0.37, 0.36)
    rule:SetSize(326, 1)
    rule:SetPoint("BOTTOMLEFT", nextText, "TOPLEFT", 0, 6)
    arrow = CreateFrame("Frame", nil, card)
    arrow:SetScript("OnUpdate", updateArrow)
    arrow:SetPoint("TOPLEFT", card, "TOPLEFT", 19, -31)
    arrow:SetSize(44, 44)
    strokes = {}
    for i = 1, 3 do
        local line = arrow:CreateLine(nil, "ARTWORK")
        line:SetThickness(i == 1 and 4 or 3)
        line:SetColorTexture(1, 0.81, 0.34, 1)
        strokes[i] = line
    end
    report = CreateFrame("Button", nil, card)
    report:SetPoint("TOPRIGHT", card, "TOPRIGHT", -9, -6)
    report:SetSize(54, 24)
    report:SetNormalFontObject("GameFontHighlightSmall")
    report:SetHighlightFontObject("GameFontNormalSmall")
    report:SetText("Report")
    report:SetScript("OnClick", function() ns.command("flag guide") end)
    report:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText("This step is wrong")
        GameTooltip:AddLine("Flag this step and its current location in the local recording.", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    report:SetScript("OnLeave", function() GameTooltip:Hide() end)
    ns.addPlanButton(card)
end

function ns.appearance()
    if not card then return end
    local ui = ns.db.ui
    card:SetAlpha((ui.opacity or 1) * (ns.combat and 0.28 or 1))
    card:SetScale(ui.scale or 1)
    card:SetShown(not ui.hidden)
    if ns.plan then
        if ns.combat or ui.hidden then ns.plan:Hide() else ns.plan:SetScale(ui.scale or 1) end
    end
    if ns.combat or ui.hidden then clearArrow() end
end

function ns.place()
    if not card then return end
    local a = ns.db.ui.anchor or {"LEFT", "LEFT", 30, 64}
    card:ClearAllPoints()
    card:SetPoint(a[1], UIParent, a[2], a[3], a[4])
end

local actions = { accept="Quest pickup", objective="Objective", turnin="Turn in", travel="Travel", level="Level up", service="Service" }
local function name(step)
    local f = ns.facts[step.quest]
    return (f and f.info and f.info.title) or step.title
end

-- Show the whole exchange while the player can still see the card. Keep the
-- current instruction (including any reward advice) and its map pin intact.
local function visitPreview()
    visitTurnins=nil
    local steps=ns.sameContactSteps()
    if not steps then return end
    local lines,handedIn={},{}
    local function remember(s)
        handedIn[s.title]=true
        handedIn[name(s)]=true
    end
    if displayed.kind=="turnin" then remember(displayed) end
    for _,s in ipairs(steps) do
        local title=name(s)
        local action
        if s.kind=="turnin" then
            remember(s)
            visitTurnins=visitTurnins or {}
            visitTurnins[s.quest]=true
            action="Then turn in "..title
        else
            local follow=handedIn[s.title] or handedIn[title]
            action="Then accept "..title..(follow and " (follow-up)" or "")
            if s.timeLimit or s.manual then
                action=action.." when ready. "..(s.warning or s.text)
            end
        end
        lines[#lines+1]="|cffffce76Same NPC   |r"..action
    end
    return table.concat(lines,"\n")
end

-- A ready delivery may be scheduled well after we pass its recipient.
-- Keep the arrow, route cursor and normal instructions on the planned task.
function ns.updateDetour()
    if not turnins or ns.blocked() or not card:IsShown() then return end
    local p=ns.position()
    local best,limit=nil,30
    if p and (not UnitOnTaxi or read(UnitOnTaxi,"player")==false)
        and (not UnitIsDeadOrGhost or read(UnitIsDeadOrGhost,"player")==false) then
        for _,s in ipairs(turnins) do
            local d=ns.yards(p,s)
            if d<=limit and (not best or d<limit) then best,limit=s,d end
        end
    end
    if best==nearbyStep then return end
    nearbyStep=best
    nearby:ClearAllPoints()
    nearby:SetPoint("TOPLEFT",card,"TOPLEFT",14,-baseHeight+6)
    nearby:SetText(best and ("Optional nearby • Turn in "..name(best)..(best.name and " to "..best.name or "")..".") or "")
    card:SetHeight(baseHeight+(best and nearby:GetStringHeight()+6 or 0))
end

-- Rebuild candidates on quest/step refresh, never scan the route per tick.
local function fitCard(height)
    -- Keep an unhandled upgrade visible across steps and card layouts.
    -- A dedicated equip step already has the same instruction in its body.
    local dedicated=displayed and displayed.mode=="equip" and displayed.item==equipId
    gearText:SetText(not dedicated and equipHint or "")
    if equipHint and not dedicated then
        gearText:ClearAllPoints()
        gearText:SetPoint("TOPLEFT",card,"TOPLEFT",14,-height+6)
        height=height+gearText:GetStringHeight()+6
    end
    baseHeight,nearbyStep,turnins=height,nil,nil
    nearby:SetText("")
    card:SetHeight(height)
    local i=displayed and not ns.review and ns.byId[displayed.id]
    if not i then return end
    local db=ns.progressDB()
    for j=i+1,#ns.route do
        local s=ns.route[j]
        if s.kind=="turnin" and s.decision~=displayed.decision and not (visitTurnins and visitTurnins[s.quest]) then
            local f=ns.facts[s.quest]
            if f and f.active and f.ready and not f.failed and not f.done and not db.skipped[ns.skipKey(s)] then
                turnins=turnins or {}
                turnins[#turnins+1]=s
            end
        end
    end
    ns.updateDetour()
end

local function goal(step, fallback)
    if ns.review then return "Review only. Type /qt resume to return." end
    if step.kind == "level" then
        local xp, maxXP = read(UnitXP, "player"), read(UnitXPMax, "player")
        local p = number(xp) and number(maxXP) and maxXP > 0 and ("  •  %d / %d XP"):format(xp, maxXP) or ""
        return (ns.note and ns.note .. "  " or "") .. "Level " .. ns.level .. p
    end
    local f = ns.facts[step.quest]
    if not f then return fallback or "" end
    if f.failed then return "Quest failed. Abandon and retake, or /qt skip." end
    if step.kind == "accept" then
        if ns.logFull then return "Quest log full. Free a slot first." end
        return ns.note or ""
    end
    if step.urgent and ns.note then return ns.note end
    if f.ready then return "Ready to turn in" end
    if step.kind == "turnin" then return "In your quest log" end
    local goals = {}
    for i = step.index or 1, step.index or 32 do
        local o=f.objectives and f.objectives[i]
        if o and not o.finished then
            local line = o.text or ""
            if number(o.numRequired) and o.numRequired > 0 and number(o.numFulfilled) then
                if not line:find("%d+%s*/%s*%d+") then
                    line = ("%d/%d  %s"):format(o.numFulfilled, o.numRequired, line)
                end
                local need=math.max(0,math.min(step.partial or o.numRequired,o.numRequired)-o.numFulfilled)
                line=line..("  •  %d remaining"):format(need)
            end
            if line ~= "" then goals[#goals+1] = line end
            if #goals == 2 then break end
        end
    end
    if #goals > 0 then return table.concat(goals, "   •   ") end
    return fallback or "In progress"
end

local function preview(step)
    if not step then return "Reach level "..ns.cap end
    if step.kind=="accept" then
        return (step.object and "Use " or "Talk to ")..(step.name or "the quest giver")
    end
    if step.kind == "objective" then
        return step.text:match("^.-%.") or step.text
    end
    return actions[step.kind] .. "  •  " .. (step.name or name(step))
end

local function instructions(step)
    if equipHint and step.mode=="equip" and step.item==equipId then return equipHint end
    return step.text
end

local function below(text, offset, value)
    text:ClearAllPoints()
    local wide = text == nextText or ns.questView()
    text:SetWidth(wide and 328 or 263)
    text:SetPoint("TOPLEFT", card, "TOPLEFT", wide and 14 or 79, -offset)
    text:SetText(value)
    return offset + (value~="" and text:GetStringHeight() or 0)
end

-- Keep post-acceptance objectives off the short card until acceptance.
local verbs = {accept="Accept ", objective="Do ", turnin="Turn in "}
local function finishAdvice()
    return ns.program.label.." complete. Check your log for any outstanding hand-ins."
end
local function questCard(step,visit)
    target = nil
    distance:SetText("")
    coords:SetText("")
    nextText:SetText("")
    local heading, summary, detail, note
    if not step then
        heading = "QUESTTEMPO"
        summary = ns.finished and ("Level "..ns.cap.." reached") or "No available step"
        detail = ns.finished and "Use /qt hide to close this card." or "Use /qt undo to restore a skipped step."
        if ns.finished then note=finishAdvice() end
    else
        local f = ns.facts[step.quest]
        local timed = step.timeLimit or (step.kind=="accept" and ns.next and ns.next.quest==step.quest and ns.next.urgent)
        local zone = ns.maps[step.map]
        heading = ns.review and "REVIEW" or (zone and zone:upper()) or step.area or "QUESTTEMPO"
        if timed or step.urgent then heading=heading.."   •   Timed"
        elseif step.manual then heading=heading.."   •   Manual" end
        if step.unverified then heading=heading.."   |cffffbb66?|r" end
        summary = (verbs[step.kind] or "")..name(step)
        if not ns.review and f and f.failed then
            summary, detail = name(step), goal(step)
        elseif step.kind=="accept" then
            detail = preview(step)
            if ns.logFull then note=goal(step)
            elseif timed then note=step.warning or step.text end
        elseif step.kind=="turnin" then
            detail = step.text
        elseif step.kind=="objective" then
            local hint = instructions(step)
            detail = ns.review and hint or goal(step,hint)
            if hint~=detail then detail=hint.."\n"..detail end
            if hint~=step.text and hint~=detail then note=hint end
        else
            detail = instructions(step)
            if step.kind=="level" then note=goal(step) end
            if step.kind=="travel" then target=step end
        end
        if ns.review then note="Review only. Type /qt resume to return."
        elseif not (f and f.failed) then
            note = note or ns.note
        end
        if valid(step) then
            local xy=("%.1f, %.1f"):format(step.x*100,step.y*100)
            note=xy..(note and ("   •   "..note) or "")
        end
    end
    label:SetText(heading)
    local h=below(title,32,summary)
    h=below(body,h+5,detail)
    h=below(progress,h+(note and 5 or 0),note or "")
    if visit then h=below(nextText,h+8,visit) end
    fitCard(h+14)
    if target then ns.navigate() end
end

function ns.render()
    if not card then makeCard() ns.place() ns.appearance() end
    if ns.plan and ns.plan:IsShown() then ns.refreshPlan() end
    displayed = ns.review and ns.route[ns.review] or ns.current
    if ns.rewardGearHint then equipHint,equipId=ns.rewardGearHint() end
    if not displayed or ns.review or ns.questView() then clearArrow() end
    report:SetShown(ns.play.active() and displayed ~= nil and not ns.review or false)
    local full = not ns.questView()
    local visit = visitPreview()
    rule:SetShown(full)
    nextText:SetShown(full or visit~=nil)
    coords:SetShown(full)
    distance:SetShown(full)
    if not full then return questCard(displayed,visit) end
    if not displayed then
        target = nil
        label:SetText("QUESTTEMPO")
        below(title,33,ns.finished and ("Level "..ns.cap.." reached") or "No available step")
        local h=below(body,54,ns.finished and finishAdvice() or "Use /qt undo to restore a skipped step.")
        distance:SetText("")
        coords:SetText("")
        progress:SetText("")
        h=below(nextText, math.max(110,h+14), "Use /qt hide to close this card.")
        fitCard(h+14)
        return
    end
    local step = displayed
    local flag = step.unverified and "   |cffffbb66?|r" or ""
    label:SetText(("%s  •  %s%s"):format(ns.review and "REVIEW" or step.area,actions[step.kind],flag))
    local pickup=step.kind=="accept"
    local h = below(title, 32, pickup and preview(step) or name(step))
    h = below(body, h + 5, instructions(step))
    local line = goal(step)
    if not ns.review and ns.note and not step.urgent and step.kind~="level" and step.kind~="accept" then
        line = line.."\n"..ns.note
    end
    h = below(progress, h + 6, line)
    local following = ns.review and ns.current or ns.next
    -- Traveling to the giver and accepting are distinct instructions. Keep
    -- the planner's projected objective off the card until actual acceptance.
    local nextLine = pickup and not ns.review and ("Accept "..name(step)) or preview(following)
    if step.levelCheck then nextLine="Earn XP anywhere. The card updates automatically." end
    local footer=(ns.review and "|cffffce76Live   |r" or "|cffffce76Next   |r")..nextLine
    if visit then footer=pickup and (footer.."\n"..visit) or visit end
    h = below(nextText, math.max(118, h + 14), footer)
    fitCard(h + 13)
    target = step
    coords:SetText(valid(target) and ("%.1f, %.1f"):format(target.x * 100, target.y * 100) or "")
    distance:SetText("")
    ns.navigate()
end

-- One on-demand book. Paging limits visible text to a handful of rows even
-- when the route grows. Never attach scripts to protected Blizzard widgets.
local section,offset,heading,lines,footer,back,forward="route",1
local lastPage
local function button(parent,caption,x,y,width,click)
    local b=CreateFrame("Button",nil,parent)
    b:SetPoint("TOPLEFT",parent,"TOPLEFT",x,y)
    b:SetSize(width,23)
    b:SetNormalFontObject("GameFontHighlightSmall")
    b:SetHighlightFontObject("GameFontNormal")
    b:SetText(caption)
    b:SetScript("OnClick",click)
    return b
end

local function pageRows()
    local rows = ns.route
    if section=="stops" then
        rows={}
        for _,s in ipairs(ns.route) do
            if s.kind=="service" or s.kind=="travel" then rows[#rows+1]=s end
        end
        if #rows==0 then
            return 1,function() return {"No separate stops","Check the instructions on each quest card."} end,1
        end
    end
    local here=ns.current and (ns.byId[ns.current.id] or ns.baseIndex) or #ns.route
    local focus=#rows
    for i,s in ipairs(rows) do
        if ns.byId[s.id]>=here then focus=i break end
    end
    return #rows,function(i)
        local s=rows[i]
        local f=ns.facts[s.quest]
        local color= s==ns.current and "|cffffd147" or "|cfff6f2e7"
        local done=f and f.done or (s.kind=="level" and ns.level>=s.level)
            or (f and f.active and (s.kind=="accept" or
                 (s.kind=="objective" and (f.ready or ns.metTarget(s,f.objectives[s.index or 1])))))
        local state=ns.progressDB()
        if done or state.arrived[s.id] or state.skipped[ns.skipKey(s)] then color="|cff8b9a9e" end
        local line=("%03d   #%s   %s  •  %s"):format(ns.byId[s.id],s.decision,actions[s.kind],s.title)
        local details=("%s   %.1f, %.1f   %s"):format(s.area,s.x*100,s.y*100,s.name or s.text)
        if not done and s.safeLevel then
            local needed=ns.requiredLevel(s,f)
            if ns.level<needed then details="Wait until level "..needed.." before starting this step." end
        end
        return {color..line.."|r",details}
    end,focus
end

local pageSize=5
local titles={route=ns.program.label,stops="Travel and services"}
function ns.refreshPlan(center)
    if not ns.plan or ns.blocked() then return end
    local count,row,here=pageRows()
    if center then offset=here and (math.floor((here-1)/pageSize)*pageSize+1) or 1 end
    lastPage=math.floor((count-1)/pageSize)*pageSize+1
    offset=math.min(math.max(1,offset),lastPage)
    heading:SetText(titles[section])
    local body={}
    for i=offset,math.min(offset+pageSize-1,count) do
        local r=row(i)
        body[#body+1]=r[1].."\n|cff9fcbe5"..r[2].."|r"
    end
    lines:SetText(table.concat(body,"\n\n"))
    local height=math.max(155,lines:GetStringHeight()+126)
    ns.plan:SetHeight(height)
    footer:SetText(("%d / %d"):format(math.ceil(offset/pageSize),math.ceil(count/pageSize)))
    back:SetShown(offset>1)
    forward:SetShown(offset<lastPage)
end

local function selectPage(id)
    section=id
    ns.refreshPlan(true)
end

local function makePlan()
    local panel=CreateFrame("Frame","QuestTempoPlan",UIParent,"BackdropTemplate")
    ns.plan=panel
    panel:SetSize(436,444)
    panel:SetPoint("CENTER",UIParent,"CENTER")
    panel:SetClampedToScreen(true)
    panel:SetMovable(true)
    panel:EnableMouse(true)
    panel:RegisterForDrag("LeftButton")
    panel:SetScript("OnDragStart",function(self) if not ns.blocked() then self:StartMoving() end end)
    panel:SetScript("OnDragStop",function(self)self:StopMovingOrSizing() end)
    panel:SetBackdrop({bgFile="Interface\\Buttons\\WHITE8X8",edgeFile="Interface\\Tooltips\\UI-Tooltip-Border",
        edgeSize=14,insets={left=3,right=3,top=3,bottom=3}})
    panel:SetBackdropColor(.036,.048,.064,.97)
    panel:SetBackdropBorderColor(.77,.64,.4)
    heading=makeText(panel,"GameFontNormalLarge",18,-17,340)
    lines=makeText(panel,"GameFontHighlightSmall",20,-76,396)
    footer=panel:CreateFontString(nil,"OVERLAY","GameFontNormal")
    footer:SetPoint("BOTTOM",panel,"BOTTOM",0,16)
    button(panel,"Close",362,-10,62,function()panel:Hide() end)
    for i,key in ipairs({"route","stops"}) do
        local id=key
        button(panel,({"Route","Stops"})[i],10+(i-1)*104,-39,102,function()selectPage(id) end)
    end
    back=button(panel,"Previous",14,-10,85,function()offset=offset-pageSize ns.refreshPlan() end)
    forward=button(panel,"Next",330,-10,85,function()offset=offset+pageSize ns.refreshPlan() end)
    back:ClearAllPoints()
    forward:ClearAllPoints()
    back:SetPoint("BOTTOMLEFT",panel,"BOTTOMLEFT",12,10)
    forward:SetPoint("BOTTOMRIGHT",panel,"BOTTOMRIGHT",-12,10)
end

function ns.togglePlan(id)
    if ns.blocked() or ns.ineligible or not ns.ready or ns.db.ui.hidden then return end
    if ns.plan and ns.plan:IsShown() and not titles[id] then ns.plan:Hide() return end
    if not ns.plan then makePlan() end
    ns.plan:SetScale(ns.db.ui.scale or 1)
    ns.plan:Show()
    selectPage(titles[id] and id or "route")
end
function ns.addPlanButton(owner)
    button(owner,"Plan",245,-6,45,function()ns.togglePlan() end)
end
