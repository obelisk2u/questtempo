-- Click-through hints on the existing map canvas. Never replace a user pin.
local _,ns=...
local read=ns.read
local pins,visible={},0
local canvas,zone,width,height,scale,mode,focus,facts

local function clear()
    for i=1,visible do pins[i]:Hide() end
    visible,focus=0,nil
end

local function mark(x,y,caption,primary,layer)
    if visible>=64 then return end
    visible=visible+1
    local pin=pins[visible]
    if not pin then
        pin=CreateFrame("Frame",nil,canvas)
        pin:EnableMouse(false)
        pin:SetSize(18,18)
        pin.symbol=pin:CreateFontString(nil,"OVERLAY","GameFontNormalLarge")
        pin.symbol:SetPoint("CENTER",pin,"CENTER",0,0)
        pins[visible]=pin
    elseif pin:GetParent()~=canvas then
        pin:SetParent(canvas)
    end
    pin:ClearAllPoints()
    pin:SetFrameLevel(layer+(primary and 1 or 0))
    pin:SetScale(1/scale)
    pin:SetPoint("CENTER",canvas,"TOPLEFT",x*width*scale,-y*height*scale)
    pin.symbol:SetText(caption)
    if primary then pin.symbol:SetTextColor(1,.8,.1)
    else pin.symbol:SetTextColor(.45,.92,.95) end
    pin:Show()
end

local function positive(n)
    return type(n)=="number" and n>0 and n<100000
end

function ns.updateMap()
    local map=WorldMapFrame
    local setting=ns.mapMode()
    if not map or setting=="off" or not ns.current or ns.current.levelCheck or ns.review or not ns.ready
        or ns.ineligible or ns.db.ui.hidden or ns.blocked() or not read(map.IsVisible,map) then
        clear()
        return
    end
    local id=read(map.GetMapID,map)
    local child=read(map.GetCanvas,map)
    if not child or not ns.zoneMap(id) then clear() return end
    local w,h,z=read(child.GetWidth,child),read(child.GetHeight,child),read(map.GetCanvasScale,map)
    if not positive(w) or not positive(h) or not positive(z) then clear() return end
    if focus==ns.current and canvas==child and zone==id and width==w and height==h
        and scale==z and mode==setting and facts==ns.facts then return end
    clear()
    canvas,zone,width,height,scale,mode,focus,facts=child,id,w,h,z,setting,ns.current,ns.facts
    local manager=read(map.GetPinFrameLevelsManager,map)
    local level=manager and read(manager.GetValidFrameLevel,manager,"PIN_FRAME_LEVEL_WAYPOINT_LOCATION")
    local layer=positive(level) and level or 2000
    if focus.map==zone then
        local caption=focus.kind=="accept" and "!" or focus.kind=="turnin" and "?" or "+"
        mark(focus.x,focus.y,caption,true,layer)
    end
    for _,s in ipairs(ns.route) do
        if s.map==zone and s.kind=="objective" and (s==focus or mode=="all") then
            local f=ns.facts[s.quest]
            if f and f.active and not f.ready and not f.failed and not ns.progressDB().skipped[ns.skipKey(s)]
                and not ns.metTarget(s,f.objectives[s.index]) and ns.level>=ns.requiredLevel(s,f) then
                if s~=focus then mark(s.x,s.y,"+",false,layer) end
                for _,p in ipairs(s.spots or {}) do mark(p[1],p[2],"•",false,layer) end
            end
        end
    end
end
