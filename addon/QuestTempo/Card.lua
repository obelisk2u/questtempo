local _, ns = ...
local safe = ns.safe
local card, label, title, body, detail, tip, nextText, rule, report
local function number(n) return type(n) == "number" and n > -1e8 and n < 1e8 end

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
    card:SetSize(356, 110)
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
    label = makeText(card, "GameFontNormalSmall", 15, -13, 222)
    label:SetTextColor(.98, .77, .35)
    title = makeText(card, "GameFontNormalLarge", 15, -36, 326)
    body = makeText(card, "GameFontHighlight", 15, -56, 326)
    detail = makeText(card, "GameFontHighlightSmall", 15, -76, 326)
    detail:SetTextColor(.75, .88, 1)
    tip = makeText(card, "GameFontHighlight", 15, -96, 326)
    tip:SetTextColor(.57, .95, .71)
    nextText = makeText(card, "GameFontHighlightSmall", 15, -116, 326)
    nextText:SetTextColor(.86, .86, .86)
    rule = card:CreateTexture(nil, "ARTWORK")
    rule:SetColorTexture(.80, .67, .42, .42)
    rule:SetSize(326, 1)
    rule:SetPoint("BOTTOMLEFT", nextText, "TOPLEFT", 0, 6)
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
end

function ns.place()
    if not card then return end
    local a = ns.db.ui.anchor or {"LEFT", "LEFT", 30, 64}
    card:ClearAllPoints()
    card:SetPoint(a[1], UIParent, a[2], a[3], a[4])
end

local actions = {accept="Pick up", objective="Objectives", turnin="Turn in"}
local function name(step)
    local f = ns.facts[step.quest]
    return (f and f.info and f.info.title) or step.title
end

local function contact(step)
    return (step.object and "Use " or "Talk to ") .. (step.name or "the quest giver")
end

local function preview(step)
    if not step or (step.kind ~= "accept" and step.kind ~= "turnin") then return end
    return actions[step.kind].." "..name(step)..(step.name and "  •  "..step.name or "")
end

-- Keep same-contact follow-ups visible while the quest window is open.
local function nextAction(step)
    if ns.review then return "Review only. Type /qt resume to return." end
    if step.kind == "objective" then return end
    local visit = ns.sameContactSteps and ns.sameContactSteps()
    if visit then
        local lines = {}
        for _, s in ipairs(visit) do
            local action = s.kind == "turnin" and "Turn in " or "Accept "
            local warning = (s.timeLimit or s.manual) and s.warning
            lines[#lines+1] = "|cffffce76Same NPC   |r"..action..name(s)..(warning and "  "..warning or "")
        end
        return table.concat(lines, "\n")
    end
    if not ns.questView() then
        local line = preview(ns.next)
        if line then return "|cffffce76Next   |r"..line end
    end
end

local function counter(step, row)
    local catalog = ns.catalog[step.quest]
    local spec = catalog and catalog.objectives and catalog.objectives[step.index]
    local need = row and row.numRequired
    if not number(need) or need <= 0 then need = spec and spec[3] end
    local have = row and row.numFulfilled
    local text = row and type(row.text) == "string" and row.text or ""
    local count = text:match("%d+%s*/%s*%d+")
    text = text:gsub("%d+%s*/%s*%d+", ""):gsub("^%s+", ""):gsub("[%s:]+$", "")
    local goal = step.mapLabel
    if not goal or goal == step.title then goal = text ~= "" and text or "Objective "..step.index end
    if step.mobName and step.mobName ~= "" and not goal:find(step.mobName, 1, true) then
        goal = goal .. "  •  " .. step.mobName
    end
    if number(need) and need > 0 and (number(have) or not count) then
        count = (number(have) and tostring(have) or "?") .. "/" .. need
    end
    return count and ("|cff97e5c5"..count.."|r   "..goal) or goal
end

-- The engine chooses the eligible set. Preserve its order within each quest
-- while keeping a quest's counters together, even for interleaved actions.
local function objectives(step)
    local list = not ns.review and ns.objectiveGroup
    if not list or #list == 0 then list = {step} end
    local groups, order, count = {}, {}, 0
    for _, s in ipairs(list) do
        local f = ns.facts[s.quest]
        local row = f and f.objectives and f.objectives[s.index]
        if ns.review or not (f and (f.ready or f.done or f.failed) or ns.finishedRow(row)) then
            local group = groups[s.quest]
            if not group then
                group = {heading=name(s)}
                groups[s.quest] = group
                order[#order+1] = group
            end
            group[#group+1] = counter(s,row)
            count = count + 1
        end
    end
    if not order[1] then return name(step), "Check your quest log." end
    local lines = {}
    for i, group in ipairs(order) do
        if i > 1 then lines[#lines+1] = "\n|cffffce76"..group.heading.."|r" end
        lines[#lines+1] = table.concat(group, "\n")
    end
    return order[1].heading, table.concat(lines, "\n"), count
end

local function content(step)
    if not step then
        local heading = ns.finished and "Quest plan complete" or "No available quest"
        return "QUESTTEMPO", heading, ns.emptyReason or "Check your quest log."
    end
    local action = actions[step.kind]
    if not action then return "QUESTTEMPO", "Check your quest log." end
    local area = step.area or ns.maps[step.map]
    local header = ns.review and "REVIEW" or action:upper()
    if step.timeLimit or step.urgent then header = header.."   •   Timed"
    elseif step.manual then header = header.."   •   Manual" end
    local summary, text = name(step)
    local note = not ns.review and (ns.note or step.warning)
    local f = ns.facts[step.quest]
    if not ns.review and f and f.failed then
        return header, summary, "Quest failed. Check your log or use /qt skip."
    elseif step.kind == "objective" then
        local count
        summary, text, count = objectives(step)
        if count and count > 1 then header = header.."   •   Any order" end
    else
        text = contact(step)
        if step.kind == "accept" and ns.logFull and not ns.review then
            note = "Quest log full. Free a slot first."
        end
    end
    if not ns.questView() and area then header = header.."   •   "..area end
    return header, summary, text, note
end

local function below(field, offset, gap, value)
    field:SetText(value or "")
    if not value or value == "" then return offset end
    field:ClearAllPoints()
    field:SetPoint("TOPLEFT", card, "TOPLEFT", 15, -offset-gap)
    return offset + gap + field:GetStringHeight()
end

function ns.render()
    if not card then makeCard() ns.place() ns.appearance() end
    if ns.plan and ns.plan:IsShown() then ns.refreshPlan() end
    local step = ns.review and ns.route[ns.review] or ns.current
    local header, summary, text, note = content(step)
    report:SetShown(ns.play.active() and step ~= nil and not ns.review or false)
    label:SetText(header)
    local gap = ns.questView() and 4 or 7
    local h = below(title, math.max(29, 13+label:GetStringHeight()), gap, summary)
    h = below(body, h, gap, text)
    h = below(detail, h, gap, note)
    h = below(tip, h, gap, ns.rewardGearHint and ns.rewardGearHint())
    local following = step and nextAction(step)
    rule:SetShown(following ~= nil)
    h = below(nextText, h, 13, following)
    card:SetHeight(h + 14)
end

-- Only quest actions belong in the paged plan. Keep the original program
-- indices for focus and review even when non-quest rows are interleaved.
local rows = {}
for i, s in ipairs(ns.route) do
    if s.quest and actions[s.kind] then rows[#rows+1] = i end
end
local offset, pageSize = 1, 5
local lines, footer, back, forward
local function button(parent, caption, x, y, width, click)
    local b = CreateFrame("Button", nil, parent)
    b:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
    b:SetSize(width, 23)
    b:SetNormalFontObject("GameFontHighlightSmall")
    b:SetHighlightFontObject("GameFontNormal")
    b:SetText(caption)
    b:SetScript("OnClick", click)
    return b
end

local function planRow(s)
    local f = ns.facts[s.quest]
    local color = s == ns.current and "|cffffd147" or "|cfff6f2e7"
    local done = f and (f.done or (f.active and (s.kind == "accept" or
        (s.kind == "objective" and (f.ready or ns.finishedRow(f.objectives and f.objectives[s.index]))))))
    if done or ns.progressDB().skipped[ns.skipKey(s)] then color = "|cff8b9a9e" end
    local hint = s.kind == "objective" and (s.mapLabel or "Check your quest log") or contact(s)
    if not done and s.safeLevel then
        local needed = ns.requiredLevel(s,f)
        if ns.level < needed then hint = "Wait until level "..needed.." before starting this quest." end
    end
    return color..actions[s.kind].."   •   "..name(s).."|r\n|cff9fcbe5"..hint.."|r"
end

function ns.refreshPlan(center)
    if not ns.plan or ns.blocked() then return end
    local count = math.max(1, #rows)
    if center then
        local here = ns.current and (ns.byId[ns.current.id] or ns.baseIndex) or #ns.route
        local focus = count
        for j, i in ipairs(rows) do
            if i >= here then focus=j break end
        end
        offset = math.floor((focus-1)/pageSize)*pageSize + 1
    end
    local text = {}
    for j=offset, math.min(offset+pageSize-1, #rows) do
        text[#text+1] = planRow(ns.route[rows[j]])
    end
    lines:SetText(#text > 0 and table.concat(text, "\n\n") or "No quests in this plan.")
    ns.plan:SetHeight(math.max(140, lines:GetStringHeight()+100))
    footer:SetText(("%d / %d"):format(math.ceil(offset/pageSize), math.ceil(count/pageSize)))
    back:SetShown(offset > 1)
    forward:SetShown(offset+pageSize <= count)
end

local function makePlan()
    local panel = CreateFrame("Frame", "QuestTempoPlan", UIParent, "BackdropTemplate")
    ns.plan = panel
    panel:SetSize(430, 320)
    panel:SetPoint("CENTER", UIParent, "CENTER")
    panel:SetClampedToScreen(true)
    panel:SetMovable(true)
    panel:EnableMouse(true)
    panel:RegisterForDrag("LeftButton")
    panel:SetScript("OnDragStart", function(self) if not ns.blocked() then self:StartMoving() end end)
    panel:SetScript("OnDragStop", function(self) self:StopMovingOrSizing() end)
    panel:SetBackdrop({bgFile="Interface\\Buttons\\WHITE8X8", edgeFile="Interface\\Tooltips\\UI-Tooltip-Border",
        edgeSize=14, insets={left=3,right=3,top=3,bottom=3}})
    panel:SetBackdropColor(.036,.048,.064,.97)
    panel:SetBackdropBorderColor(.77,.64,.4)
    makeText(panel, "GameFontNormalLarge", 18, -17, 326):SetText("Quest plan")
    lines = makeText(panel, "GameFontHighlightSmall", 20, -52, 390)
    footer = panel:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    footer:SetPoint("BOTTOM", panel, "BOTTOM", 0, 16)
    button(panel, "Close", 354, -10, 62, function() panel:Hide() end)
    back = button(panel, "Previous", 14, -10, 85, function() offset=offset-pageSize ns.refreshPlan() end)
    forward = button(panel, "Next", 330, -10, 85, function() offset=offset+pageSize ns.refreshPlan() end)
    back:ClearAllPoints()
    forward:ClearAllPoints()
    back:SetPoint("BOTTOMLEFT", panel, "BOTTOMLEFT", 12, 10)
    forward:SetPoint("BOTTOMRIGHT", panel, "BOTTOMRIGHT", -12, 10)
end

function ns.togglePlan(id)
    if ns.blocked() or ns.ineligible or not ns.ready or ns.db.ui.hidden then return end
    if ns.plan and ns.plan:IsShown() and (not id or id == "") then ns.plan:Hide() return end
    if not ns.plan then makePlan() end
    ns.plan:SetScale(ns.db.ui.scale or 1)
    ns.plan:Show()
    ns.refreshPlan(true)
end

function ns.addPlanButton(owner)
    button(owner, "Plan", 245, -6, 45, function() ns.togglePlan() end)
end
