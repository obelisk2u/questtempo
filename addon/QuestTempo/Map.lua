-- One click-through pickup marker on the existing map canvas. Its open
-- center leaves the game's icons and other addons' pins visible.
local _, ns = ...
local read = ns.read
local pin, plaque, quest, giver, focus
local originX, originY, scale, left, top, right, bottom

local function clear()
    if pin then pin:Hide() end
    focus = nil
end

local function circle(layer, thickness, r, g, b)
    local radius = 22
    local x, y = radius, 0
    for i=1, 24 do
        local angle = i * math.pi / 12
        local dx, dy = radius * math.cos(angle), radius * math.sin(angle)
        local line = pin:CreateLine(nil, layer)
        line:SetThickness(thickness)
        line:SetColorTexture(r, g, b, 1)
        line:SetStartPoint("CENTER", pin, x, y)
        line:SetEndPoint("CENTER", pin, dx, dy)
        x, y = dx, dy
    end
end

local function create(canvas)
    pin = CreateFrame("Frame", nil, canvas)
    pin:EnableMouse(false)
    pin:SetSize(52, 52)
    circle("ARTWORK", 7, .12, .06, .01)
    circle("OVERLAY", 3, 1, .82, .12)

    plaque = CreateFrame("Frame", nil, pin, "BackdropTemplate")
    plaque:EnableMouse(false)
    plaque:SetBackdrop({bgFile="Interface\\Buttons\\WHITE8X8", edgeFile="Interface\\Buttons\\WHITE8X8",
        edgeSize=1, insets={left=1,right=1,top=1,bottom=1}})
    plaque:SetBackdropColor(.035, .044, .065, .90)
    plaque:SetBackdropBorderColor(1, .78, .14)
    local symbol = plaque:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    symbol:SetPoint("LEFT", plaque, "LEFT", 11, 0)
    symbol:SetTextColor(1, .85, .10)
    symbol:SetText("!")
    quest = plaque:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    quest:SetPoint("TOPLEFT", plaque, "TOPLEFT", 29, -7)
    quest:SetTextColor(1, .86, .39)
    giver = plaque:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    giver:SetPoint("TOPLEFT", quest, "BOTTOMLEFT", 0, -3)
    for _, field in ipairs({quest, giver}) do
        field:SetJustifyH("LEFT")
        field:SetWordWrap(true)
    end
end

local function positive(n)
    return type(n) == "number" and n > 0 and n < 100000
end

-- Convert the scroll viewport into the same unscaled units as the label.
-- When the client has no scroll geometry, use the map edges instead.
local function bounds(map, canvas, w, h, z)
    local view = read(map.GetScrollContainer, map) or ns.safe(map.ScrollContainer)
    if view then
        local a, b = read(view.GetEffectiveScale,view), read(canvas.GetEffectiveScale,canvas)
        local x, y = read(view.GetLeft,view), read(view.GetTop,view)
        local cx, cy = read(canvas.GetLeft,canvas), read(canvas.GetTop,canvas)
        local vw, vh = read(view.GetWidth,view), read(view.GetHeight,view)
        if positive(a) and positive(b) and positive(vw) and positive(vh)
            and type(x) == "number" and type(y) == "number"
            and type(cx) == "number" and type(cy) == "number" then
            local u = (x*a/b - cx)*z
            local v = (cy - y*a/b)*z
            return math.max(0,u), math.max(0,v), math.min(w,u+vw*a/b*z), math.min(h,v+vh*a/b*z)
        end
    end
    return 0, 0, w, h
end

function ns.updateMap()
    local map, step = WorldMapFrame, ns.current
    if not map or not step or step.kind ~= "accept" or not step.quest or ns.review or not ns.ready
        or ns.ineligible or ns.db.ui.hidden or ns.blocked() or ns.mapMode() == "off"
        or not read(map.IsVisible,map) or read(map.GetMapID,map) ~= step.map then
        return clear()
    end
    local f = ns.facts[step.quest]
    if f and (f.active or f.done) then return clear() end
    local canvas = read(map.GetCanvas,map)
    if not canvas or not ns.zoneMap(step.map) or type(step.x) ~= "number" or type(step.y) ~= "number"
        or step.x < 0 or step.x > 1 or step.y < 0 or step.y > 1 then return clear() end
    local w, h, z = read(canvas.GetWidth,canvas), read(canvas.GetHeight,canvas), read(map.GetCanvasScale,map)
    if not positive(w) or not positive(h) or not positive(z) then return clear() end
    local x, y = step.x*w*z, step.y*h*z
    local l, t, r, b = bounds(map, canvas, w*z, h*z, z)
    if x < l or x > r or y < t or y > b then return clear() end
    if focus == step and pin:GetParent() == canvas and x == originX and y == originY and z == scale
        and l == left and t == top and r == right and b == bottom then return end

    if not pin then create(canvas)
    elseif pin:GetParent() ~= canvas then pin:SetParent(canvas) end
    local manager = read(map.GetPinFrameLevelsManager,map)
    local layer = manager and read(manager.GetValidFrameLevel,manager,"PIN_FRAME_LEVEL_WAYPOINT_LOCATION")
    pin:SetFrameLevel(positive(layer) and layer or 2000)
    pin:SetScale(1/z)
    pin:ClearAllPoints()
    pin:SetPoint("CENTER", canvas, "TOPLEFT", x, -y)

    -- Put the caption on the roomier side, away from the actual quest pin.
    local east = r-x >= x-l
    local room = math.max(r-x,x-l)-38
    local narrow = room < 108
    local width = math.min(216, math.max(82, narrow and r-l-10 or room))
    quest:SetWidth(width-38)
    giver:SetWidth(width-38)
    quest:SetText(step.title)
    giver:SetText(step.name or "Quest giver")
    local height = math.max(43, quest:GetStringHeight()+giver:GetStringHeight()+17)
    plaque:SetSize(width,height)
    plaque:ClearAllPoints()
    if narrow then
        local dx = math.max(l+5,math.min(r-width-5,x-width/2))-x
        local below = b-y >= y-t
        plaque:SetPoint(below and "TOPLEFT" or "BOTTOMLEFT", pin, "CENTER", dx, below and -30 or 30)
    else
        local dy = y-math.max(t+5,math.min(b-height-5,y-height/2))
        plaque:SetPoint(east and "TOPLEFT" or "TOPRIGHT", pin, "CENTER", east and 30 or -30, dy)
    end
    focus, originX, originY, scale = step, x, y, z
    left, top, right, bottom = l, t, r, b
    pin:Show()
end
