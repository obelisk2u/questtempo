-- Local append-only stream. A new recording requires an explicit /qt start.
-- All game values are sanitized at the API boundary. Never persist raw events,
-- frame objects, chat strings, player names, unit tokens, GUIDs or Lua errors.
local addon, ns = ...
local read, safe = ns.read, ns.safe
local cfg = {id="QT", route="r001", key=ns.program.key, checkpoints={}}
for level=2,ns.cap-1 do cfg.checkpoints[#cfg.checkpoints+1]=level end
local P = {cfg=cfg, registered={}, missing={}, version="0.2.0"}
ns.play=P

function P.target() return ns.cap end

local header="|cffffce76QuestTempo|r  "
function P.say(message) print(header..message) end
function P.num(x)
    x=safe(x)
    if type(x)=="number" and x==x and x>-1e12 and x<1e12 then return x end
end
function P.str(x)
    x=safe(x)
    if type(x)=="string" and #x<256 then return x end
end
function P.bool(x)
    x=safe(x)
    if type(x)=="boolean" then return x end
end
function P.table(x)
    x=safe(x)
    if type(x)=="table" then return x end
end
local num,str=P.num,P.str
function P.round(v,scale)
    if num(v) then return math.floor(v*scale+.5)/scale end
end
function P.protect(label,fn,...)
    if type(fn)~="function" then return end
    local ok,v=pcall(fn,...)
    if ok then return v end
    local d=P.db
    if d then
        d.faults=(d.faults or 0)+1
        d.lastFault=label
        if d.faults==1 then P.say("Recording warning • "..label.." • use /qt preflight.") end
    end
end

local clock,offset,last,lastStatus,lastClockJump
function P.now()
    local raw=num(read(clock))
    if not raw then return end
    if last and raw+offset<last then
        offset=last-raw
        P.db.clockResets=(P.db.clockResets or 0)+1
        lastClockJump=true
    end
    last=raw+offset
    return P.round(last,100000)
end
function P.active()
    return P.db and (P.db.status=="running" or P.db.status=="paused")
end
function P.push(kind,r,at)
    local d=P.db
    if not d then return end
    at=at or P.now()
    if not at then d.clockErrors=(d.clockErrors or 0)+1 return end
    at=math.max(at,d.lastAt or at)
    d.lastAt=at
    local i=d.seq+1
    if d.events[i]~=nil then
        -- Never overwrite a malformed tail. Stop this session and preserve it.
        P.db=nil
        P.error="Sequence collision. Back up QuestTempo.lua before continuing."
        P.say(P.error)
        return
    end
    r=r or {}
    r.kind,r.at,r.session,r.seq,r.route=kind,at,d.session,i,d.route
    local s=ns.current
    if s then r.step,r.decision,r.group=s.id,s.decision,s.group end
    if lastClockJump then r.clockReset=true lastClockJump=nil end
    if P.encounter and not r.encounter then r.encounter=P.encounter.id end
    d.events[i],d.seq=r,i
    return r
end

local M=C_Map or {}
function P.world(row,unit)
    if type(UnitPosition)~="function" then return end
    local ok,x,y,z,id=pcall(UnitPosition,unit)
    if not ok then return end
    row.wx,row.wy=P.round(x,100),P.round(y,100)
    row.wz,row.instance=P.round(z,100),num(id)
end
function P.position(r)
    local map=num(read(M.GetBestMapForUnit,"player"))
    if map and map>0 then
        r.map=map
        local p=P.table(read(M.GetPlayerMapPosition,map,"player"))
        if p then
            local x,y=num(p.x),num(p.y)
            if x and y and x>=0 and x<=1 and y>=0 and y<=1 and (x>0 or y>0) then
                r.x,r.y=P.round(x,1e7),P.round(y,1e7)
            end
        end
    end
    P.world(r,"player")
    return r
end
local function bit(v)
    if v==true then return 1 elseif v==false then return 0 end
    return ""
end
local sample,previous,parts={},{},{}
function P.motion(at,force)
    local d=P.db
    if not d or not at then return end
    local speed=num(read(GetUnitSpeed,"player"))
    local taxi,swim,fall=read(UnitOnTaxi,"player"),read(IsSwimming),read(IsFalling)
    local mounted,indoor=read(IsMounted),read(IsIndoors)
    local dead,afk=read(UnitIsDeadOrGhost,"player"),read(UnitIsAFK,"player")
    local combat=read(UnitAffectingCombat,"player")
    local facing=P.round(read(GetPlayerFacing),10000)
    local mode=taxi and "taxi" or mounted and "mounted" or swim and "swim" or fall and "fall"
        or speed==0 and "idle"
        or speed and speed>0 and taxi==false and swim==false and fall==false and mounted==false and "foot"
        or "unknown"
    local p=previous
    if not force and p.at and mode=="idle" and p.mode==mode and at-p.at<4 and
        indoor==p.indoor and dead==p.dead and combat==p.combat and afk==p.afk and
        (not facing or not p.facing or math.abs(facing-p.facing)<.35) then return end
    if p.mode and p.mode~=mode and (mode=="taxi" or p.mode=="taxi") then
        P.push(mode=="taxi" and "takeoff" or "land",nil,at)
    end
    sample.map,sample.x,sample.y,sample.wx,sample.wy,sample.wz,sample.instance=nil,nil,nil,nil,nil,nil,nil
    P.position(sample)
    if p.map~=sample.map or p.indoor~=indoor or not p.at then
        P.zone(at)
    end
    p.map,p.indoor,p.dead,p.combat,p.afk=sample.map,indoor,dead,combat,afk
    p.at,p.mode,p.facing=at,mode,facing
    if not sample.x then d.missingPosition=d.missingPosition+1 end
    d.samples=d.samples+1
    at=math.max(at,d.lastAt or at)
    local s=ns.current
    parts[1],parts[2],parts[3],parts[4]="M",d.session,at,d.route
    parts[5],parts[6],parts[7]=s and s.id or "",s and s.decision or "",s and s.group or ""
    parts[8],parts[9],parts[10]=sample.map or "",sample.x or "",sample.y or ""
    parts[11],parts[12],parts[13],parts[14]=sample.wx or "",sample.wy or "",sample.wz or "",sample.instance or ""
    parts[15],parts[16],parts[17]=P.round(speed,100) or "",facing or "",mode
    parts[18],parts[19],parts[20]=bit(combat),bit(dead),bit(afk)
    parts[21],parts[22],parts[23],parts[24],parts[25]=bit(indoor),bit(swim),bit(fall),bit(mounted),bit(taxi)
    parts[26],parts[27],parts[28]=num(read(UnitHealth,"player")) or "",num(read(UnitPower,"player",1)) or "",
        P.encounter and P.encounter.id or ""
    at=math.max(at,d.lastAt or at)
    d.lastAt=at
    local i=d.seq+1
    if d.events[i]~=nil then P.push("collision",{},at) return end
    d.events[i],d.seq=table.concat(parts,"|"),i
end
function P.zone(at)
    P.push("zone",{map=num(read(M.GetBestMapForUnit,"player")),zone=str(read(GetRealZoneText)),
        subzone=str(read(GetSubZoneText)),indoor=P.bool(read(IsIndoors))},at)
end
local function destination(s)
    if not s then return end
    return {map=s.map,x=s.x,y=s.y}
end
function P.step(action,s,extra)
    if not P.active() or not s then return end
    local at=P.now()
    local row={action=action,task=s.kind,quest=s.quest,index=s.index,map=s.map,x=s.x,y=s.y,
        seconds=extra.seconds,reason=extra.reason,destination=destination(s),partial=s.partial,
        level=s.level,unverified=s.unverified}
    local r=P.push("step",row,at)
    if r then r.step,r.decision,r.group=s.id,s.decision,s.group end
    P.motion(at,true)
end

local function elapsed(at)
    if not at then return end
    local d=P.db
    if lastStatus and d.status=="running" then
        d.elapsed=d.elapsed+math.max(0,at-lastStatus)
    end
    lastStatus=at
end
P.elapsed=elapsed

function P.memory(force)
    if not P.db then return end
    local a=C_AddOns or {}
    if force then read(a.UpdateAddOnMemoryUsage or UpdateAddOnMemoryUsage) end
    P.kib=num(read(a.GetAddOnMemoryUsage or GetAddOnMemoryUsage,addon))
    if P.kib then P.db.peakKiB=math.max(P.db.peakKiB or 0,P.kib) end
end

local function newRun(at)
    return {schema=3,id=cfg.id,route=cfg.route,key=cfg.key,seq=0,session=0,status="running",
        run=("%s-%s-%s"):format(cfg.id,num(read(GetServerTime)) or "local",math.floor(at*1000)),
        events={},checkpoints={},elapsed=0,samples=0,missingPosition=0,kills=0,marks={},archives={}}
end

local function valid(d)
    if type(d)~="table" or d.schema~=3 or d.id~=cfg.id or not str(d.run) or not str(d.route)
        or not str(d.key) or type(d.events)~="table" or not num(d.seq) or d.seq<1 or d.seq%1~=0
        or not num(d.session) or d.session<1 or d.session%1~=0 or not d.events[d.seq] or d.events[d.seq+1]
        or (d.status~="running" and d.status~="paused" and d.status~="ended" and d.status~="complete") then return false end
    for _,k in ipairs({"elapsed","samples","missingPosition","kills","clockErrors","clockResets","faults",
        "peakKiB","maxLevel","archivedThrough","nearestUnavailable","closedAt"}) do
        if d[k]~=nil and (not num(d[k]) or d[k]<0) then return false end
    end
    for _,k in ipairs({"marks","archives","checkpoints","levels","nodes","verifiedNodes","thresholds"}) do
        if d[k]~=nil and type(d[k])~="table" then return false end
    end
    for _,list in ipairs({d.archives or {},d.checkpoints or {}}) do
        for index,row in pairs(list) do
            if not num(index) or index<1 or index>#list or type(row)~="table" then return false end
        end
    end
    for l,i in pairs(d.marks or {}) do if not num(l) or not num(i) or i>d.seq then return false end end
    for _,n in ipairs(d.levels or {}) do if not num(n) then return false end end
    for _,key in ipairs({"nodes","verifiedNodes"}) do
        for id,name in pairs(d[key] or {}) do if not num(id) or not str(name) then return false end end
    end
    return true
end

local function setup(manual)
    if not ns.db or ns.ineligible then return "Dwarf Warrior only." end
    if P.db then return end
    if P.loadFailure then return "SavedVariables failed to load. Preserve the on-disk save." end
    local old=ns.db.playtest
    if not old then
        if not manual then return end
        if not ns.ready or ns.blocked() or read(UnitLevel,"player")~=1 or read(UnitXP,"player")~=0 then
            return "Start outside combat on a fresh level 1 character before earning XP."
        end
    elseif not valid(old) or old.key~=cfg.key or old.route~=cfg.route then
        return "Recording mismatch. Existing recording left untouched. Back up QuestTempo.lua."
    elseif old.status=="complete" or old.status=="ended" then
        return
    end
    local start=num(read(GetTimePreciseSec))
    clock=start and GetTimePreciseSec or GetTime
    start=start or num(read(clock))
    if not start then return "Game clock unavailable." end
    offset,last=0,nil
    local d=old or newRun(start)
    for _,k in ipairs({"elapsed","samples","missingPosition","kills"}) do d[k]=d[k] or 0 end
    for _,k in ipairs({"marks","archives","checkpoints"}) do d[k]=d[k] or {} end
    ns.db.playtest,P.db=d,d
    d.session=d.session+1
    d.lastAt=nil
    d.route,d.key=cfg.route,cfg.key
    local server=num(read(GetServerTime))
    if d.status=="running" and server and d.closedAt then
        d.elapsed=d.elapsed+math.max(0,server-d.closedAt)
    end
    d.closedAt=nil
    local _,build=read(GetBuildInfo)
    local at=P.now()
    P.push("session",{build=str(build) or num(build),version=P.version,key=d.key,
        server=num(read(GetServerTime)),clock=clock==GetTime and "GetTime" or "GetTimePreciseSec",
        resume=old~=nil,pauseReason=d.pauseReason,status=d.status,
        locale=str(read(GetLocale)),registration=P.missing},at)
    P.enable()
    if ns.ready then
        P.enter(at)
        ns.since=nil
        ns.refresh()
        P.ui()
    end
    ns.assistLog("settings")
    P.say(cfg.id.." • "..cfg.route.." • "..d.status..". /qt preflight checks recording.")
end
function P.login(manual)
    P.error=setup(manual)
    if P.error then P.say(P.error) end
end

local function mark(issue)
    local at=P.now()
    P.motion(at,true)
    local r=P.position({issue=issue,destination=destination(ns.current),
        waypoint=ns.current and {map=ns.current.map,x=ns.current.x,y=ns.current.y},
        level=num(read(UnitLevel,"player")),combat=P.bool(read(UnitAffectingCombat,"player"))})
    P.push("flag",r,at)
    return "Recorded "..issue.." locally."
end
function P.command(cmd,arg)
    local d=P.db
    if cmd=="start" then
        P.login(true)
        if not P.error then P.status() end
    elseif cmd=="preflight" then P.preflight()
    elseif cmd=="experiment" then
        if d and (arg=="show" or arg=="hide") then d.hide=arg=="hide" P.ui() end
        P.status()
    elseif not d or not P.active() then return false
    elseif cmd=="status" then P.status() return false
    elseif cmd=="pause" or (cmd=="resume" and d.status=="paused") then
        if d.status==(cmd=="pause" and "running" or "paused") then
            local at=P.now()
            elapsed(at)
            local reason=cmd=="pause" and (arg=="calibration" and "calibration" or "interruption") or d.pauseReason
            d.status=cmd=="pause" and "paused" or "running"
            d.pauseReason=cmd=="pause" and reason or nil
            P.push(cmd,{server=num(read(GetServerTime)),reason=reason},at)
            P.motion(at,true)
            local message=reason=="calibration" and "Calibration marked." or "Interruption marked."
            P.say(cmd=="pause" and (message.." Events still recorded. Use /qt resume.") or "Gameplay timer resumed.")
            ns.cancelQuestHelper()
            P.ui()
        end
    elseif cmd=="checkpoint" then P.checkpoint(nil,true,P.now())
    elseif cmd=="checkpoints" then
        if arg=="off" then d.levels={}
        elseif arg=="on" then d.levels=nil
        elseif arg~="" then
            local levels={}
            for tok in arg:gmatch("[^,%s]+") do
                local n=tonumber(tok)
                if not n or n%1~=0 or n<=1 or n>=P.target() then
                    P.say("Use checkpoint levels 2 through "..(P.target()-1)..".")
                    return true
                end
                levels[#levels+1]=n
            end
            if #levels>0 then d.levels=levels end
        end
        local levels=d.levels or cfg.checkpoints
        P.say("Checkpoints • "..(#levels>0 and table.concat(levels,", ") or "off").." • final endpoint "..P.target()..".")
    elseif cmd=="flag" then
        if arg=="obstacle" or arg=="quest" or arg=="crowd" or arg=="guide" then
            P.say(mark(arg))
        else P.say("Use /qt flag obstacle, quest, crowd or guide.") end
    elseif cmd=="end" then
        if P.active() then
            local at=P.now()
            elapsed(at)
            P.snapshot("end")
            P.push("stop",{server=num(read(GetServerTime))})
            d.status="ended"
            P.close()
            ns.refresh()
            P.say("Experiment ended. Log out normally and back up QuestTempo.lua.")
        end
    else return false end
    return true
end
