-- Run from the project root with lua patches/gravity-tool/tests/gravity.lua.
-- Exercise the real server callbacks with simulated characters and rigid bodies.
local Vector = {}
Vector.__index = Vector
local function vec(x,y,z) return setmetatable({x=x,y=y,z=z}, Vector) end
function Vector.__add(a,b) return vec(a.x+b.x,a.y+b.y,a.z+b.z) end
function Vector.__sub(a,b) return vec(a.x-b.x,a.y-b.y,a.z-b.z) end
function Vector.__mul(a,n) return vec(a.x*n,a.y*n,a.z*n) end
function Vector:dot(b) return self.x*b.x+self.y*b.y+self.z*b.z end
function Vector:length() return math.sqrt(self:dot(self)) end
local function player(x)
    local p = {}
    p.character = {
        worldPosition=vec(x,0,0), direction=vec(1,0,0), world=1,
        isPlayer=function() return true end,
        getPlayer=function() return p end,
        getWorld=function(c) return c.world end,
        isDowned=function(c) return c.downed end,
        isTumbling=function(c) return c.tumbling end,
        getLockingInteractable=function(c) return c.seat end,
        isCrouching=function(c) return c.crouching end,
        getVelocity=function() return vec(0,0,0) end,
        getMass=function() return 75 end
    }
    return p
end

local owner, other, third = player(0), player(4), player(7)
local target, tick, impulses = other.character, 0, 0
local function noop() end
function class() return {} end
sm = {
    vec3={new=vec}, quat={new=noop}, tool={preloadRenderables=noop},
    exists=function(o) return o and not o.gone end,
    game={getCurrentTick=function() return tick end},
    physics={
        raycast=function(_,_,ignored)
            assert(ignored == owner.character)
            return true, {type="character", getCharacter=function() return target end,
                          pointWorld=target.worldPosition}
        end,
        getGravity=function() return 10 end,
        applyImpulse=function(c,i,world)
            assert(c==other.character and world and i:length() <= 75*2.75)
            impulses = impulses+1
        end
    }
}
function Vector:cross(b) return vec(self.y*b.z-self.z*b.y, self.z*b.x-self.x*b.z, self.x*b.y-self.y*b.x) end
function Vector.__div(a,n) return a*(1/n) end
local Q = {}
function sm.quat.new(x,y,z,w) return setmetatable({x=x,y=y,z=z,w=w},Q) end
function sm.quat.angleAxis(angle,axis)
    local v = axis*math.sin(angle/2)
    return sm.quat.new(v.x,v.y,v.z,math.cos(angle/2))
end
function Q.__mul(q,p)
    local v = vec(q.x,q.y,q.z)
    if getmetatable(p)==Vector then return p + v:cross(p*q.w+v:cross(p))*2 end
    local u = vec(p.x,p.y,p.z)
    local t = u*q.w + v*p.w + v:cross(u)
    return sm.quat.new(t.x,t.y,t.z,q.w*p.w-v:dot(u))
end
math.atan2 = math.atan2 or math.atan
local original = dofile
dofile = noop
original("patches/gravity-tool/game-mod/Scripts/GravityTool.lua")
dofile = original
local t = setmetatable({tool={getOwner=function() return owner end},
    network={sendToClients=noop,sendToClient=noop}}, {__index=GravityTool})
t:server_onCreate()
local grab = {action="player",x=0,y=0,z=0,dx=1,dy=0,dz=0}
local function start()
    t:sv_action(grab,owner)
    assert(t.grab and t.grab.playerTarget==target)
end
t:sv_action(grab,third)
assert(not t.grab)
target = owner.character
t:sv_action(grab,owner)
assert(not t.grab)
target = other.character
for _,key in ipairs({"seat","downed","tumbling","crouching","gone","world"}) do
    local old = target[key]
    target[key] = true
    t:sv_action(grab,owner)
    assert(not t.grab, key)
    target[key] = old
end
start()
t:sv_action({action="aim",x=0,y=0,z=0,dx=0,dy=0,dz=1,
             qx=0,qy=0,qz=0,qw=1,depth=1}, owner)
assert(t.grab.position.z==4.5)
t:server_onFixedUpdate(0.025)
assert(impulses==1)
t:sv_escape({},third)
assert(t.grab)
t:sv_escape({},other)
assert(not t.grab)
start()
t:sv_action({action="freeze"},owner)
assert(not t.grab and t.count==0 and not next(t.pins))
start()
target.crouching = true
t:server_onFixedUpdate(0.025)
assert(not t.grab)
target.crouching = false
start()
tick = tick + 21
t:server_onFixedUpdate(0.025)
assert(not t.grab and impulses==1)
start()
target.gone = true
t:server_onFixedUpdate(0.025)
assert(not t.grab and impulses==1)
print("Player grabs, impulse limits, escape, invalid targets and timeout passed")

local function shape(pos, size, mass)
    return {worldPosition=pos, getBoundingBox=function() return size end,
        getMass=function() return mass end,
        xAxis=vec(1,0,0), yAxis=vec(0,1,0), zAxis=vec(0,0,1)}
end

local function body(id,z)
    return {
        id=id,worldRotation=sm.quat.new(0,0,0,1),
        isDynamic=function() return true end, isOnLift=noop, isLiftable=function() return true end,
        getMass=function() return 10 end,
        getCenterOfMassPosition=function() return vec(100,0,z) end,
        getVelocity=function() return vec(0,0,0) end, getAngularVelocity=function() return vec(0,0,0) end,
        getShapes=function(b)
            return {shape(b:getCenterOfMassPosition(),vec(2.5,0.5,0.5),b:getMass())}
        end,
        getCreationId=function() return 42 end,
        getCreationJoints=function() return {} end,
        getCreationBodies=function(b) return b.group or {b} end
    }
end
local base,arm = body(1,0),body(2,1)
base.group={base,arm}
arm.group=base.group
local joint = {
    worldPosition=vec(99,0,0.5),
    getWorldRotation=function() return base.worldRotation end,
    getShapeA=function() return {body=base} end,
    getShapeB=function() return {body=arm} end,
    getType=function() return "bearing" end
}
function base:getCreationJoints() return {joint} end
arm.getCreationJoints=base.getCreationJoints
local hit = base
function sm.physics.raycast(a,b,c)
    assert((b-a):length()>100 and c==owner.character)
    return true, {type="body",pointWorld=hit:getCenterOfMassPosition(),getBody=function() return hit end}
end
local function record(b,impulse)
    assert(impulse:length()<b:getMass()*71)
    b.impulse=impulse
end
sm.physics.applyImpulse=record
sm.physics.applyTorque=noop
grab.action="grab"
local freeze = {action="freeze"}
local unfreezeAll = {action="unfreezeAll"}
local aim = {action="aim", x=0,y=0,z=0,dx=0,dy=1,dz=0,qx=0,qy=0,qz=0,qw=1,depth=-1}
t:sv_action(grab,owner)
t:sv_action(aim,owner)
assert(t.grab.distance<92)
t:server_onFixedUpdate(0.025)
assert(t.grab and base.impulse and not arm.impulse)
assert(base.impulse:length() > 40 * base:getMass())
local first = base.impulse:length()
t:server_onFixedUpdate(0.025)
t:server_onFixedUpdate(0.025)
assert(base.impulse:length() < first, "duplicate samples must not stack full impulses")
t:sv_action(freeze,owner)
assert(t.count==1 and t.pins[base.id])
hit=arm
t:sv_action(grab,owner)
assert(t.grab.link.kind=="bearing" and t.pins[base.id])
t:sv_action(aim,owner)
t:server_onFixedUpdate(0.025)
assert(arm.impulse.y>0 and t.count==1)
t:sv_action(freeze,owner)
assert(t.count==2 and t.pins[base.id] and t.pins[arm.id])
joint.getType=function() return "piston" end
t:sv_action(grab,owner)
assert(t.count==1 and t.pins[base.id] and not t.pins[arm.id])
t:sv_action(aim,owner)
t:server_onFixedUpdate(0.025)
assert(arm.impulse.x==0 and arm.impulse.y==0)
t:sv_action({action="drop"},owner)
assert(t.count==1 and not t.grab)
base.gone=true
t:server_onFixedUpdate(0.025)
assert(t.count==0)
print("Long reach, isolated impulses, independent freezes, bearing and piston checks passed")

-- R must leave the free end in hand when its former anchor is released.
base.gone=false
for _,kind in ipairs({"bearing","piston"}) do
    joint.getType=function() return kind end
    hit=base
    t:sv_action(grab,owner)
    t:sv_action(freeze,owner)
    hit=arm
    t:sv_action(grab,owner)
    local held=t.grab
    assert(held.link.kind==kind)
    t:sv_action(unfreezeAll,owner)
    assert(t.count==0 and not held.link)
    t:server_onFixedUpdate(0.025)
    assert(t.grab==held)
    t:sv_action({action="drop"},owner)
end

-- Apply the same 45-degree yaw and then pitch without releasing E.
-- The second rotation belongs to the view even with a rolled camera.
local identity = sm.quat.new(0,0,0,1)
local view = sm.quat.angleAxis(0.3,vec(0,1,0))
local right, up = view*vec(1,0,0), view*vec(0,0,1)
local shift, dx, dy
sm.camera={getRight=function() return right end, getUp=function() return up end}
sm.localPlayer={
    getRaycastStart=function() return vec(0,0,0) end,
    getDirection=function() return vec(0,1,0) end,
    getMouseDelta=function() return dx,dy end,
    gravityInput=function() return true,shift,0 end
}
sm.gui={setInteractionText=noop}
sm.tool.interactState={start=1,hold=2}
-- Stand in for the game's nearest axis-aligned orientation.
local square={}
for i=0,3 do
    for j=0,3 do
        for k=0,3 do
            square[#square+1]=sm.quat.angleAxis(i*math.pi/2,vec(0,0,1))*
                sm.quat.angleAxis(j*math.pi/2,vec(1,0,0))*sm.quat.angleAxis(k*math.pi/2,vec(0,1,0))
        end
    end
end
local function alignment(q,r)
    return math.abs(q.x*r.x+q.y*r.y+q.z*r.z+q.w*r.w)
end
function sm.quat.round90(q)
    local best=identity
    for _,r in ipairs(square) do
        if alignment(q,r)>alignment(q,best) then best=r end
    end
    return best
end
t.tool.setInteractionTextSuppressed=noop
local sent=0
t.network.sendToServer=function() sent=sent+1 end
for _,snap in ipairs({false,true}) do
    t.hold={rotation=identity,nextUpdate=0}
    local step=math.pi/4
    shift,dx,dy=snap,-step,0
    t:client_onEquippedUpdate(2,0)
    tick=tick+1
    dx,dy=0,-step
    t:client_onEquippedUpdate(2,0)
    local expected=sm.quat.angleAxis(step,snap and vec(1,0,0) or right)*
        sm.quat.angleAxis(step,snap and vec(0,0,1) or up)
    assert(alignment(t.hold.rotation,expected)>0.999999)
end
assert(sent==4)
-- A tilted view pointing across the other horizontal axis should pick
-- negative world Y for pitch. A full turn must return to the grid.
right,up=vec(0.1,-math.sqrt(0.99),0),vec(0.4,0.1,math.sqrt(0.83))
t.hold={rotation=sm.quat.angleAxis(0.1,up),nextUpdate=0}
for i=1,8 do
    t:client_onEquippedUpdate(2,0)
    local expected=sm.quat.angleAxis(i*math.pi/4,vec(0,-1,0))
    assert(alignment(t.hold.rotation,expected)>0.999999)
end
-- Enter Shift after a 40-degree free turn. Looking from opposite sides
-- reverses the world pitch sign, while mouse-up still pitches up on screen.
local z=vec(0,0,1)
for _,heading in ipairs({0.32,math.pi+0.32,math.pi/2+0.32,-math.pi/2+0.32}) do
    local camera=sm.quat.angleAxis(heading,z)*sm.quat.angleAxis(0.45,vec(1,0,0))
    right,up=camera*vec(1,0,0),camera*z
    local worldRight=math.abs(right.x)>math.abs(right.y)
        and vec(right.x>0 and 1 or -1,0,0) or vec(0,right.y>0 and 1 or -1,0)
    t.hold={rotation=sm.quat.angleAxis(math.rad(40),z),nextUpdate=0}
    dx,dy=0,-math.pi/4
    t:client_onEquippedUpdate(2,0)
    local expected=sm.quat.angleAxis(math.pi/4,worldRight)*sm.quat.angleAxis(math.pi/4,z)
    assert(alignment(t.hold.rotation,expected)>0.999999)
end
-- Looking down, screen up points mostly along world Y. On releasing
-- Shift, the next increment should use the exact camera axis again.
right,up=vec(1,0,0),vec(0,0.96,0.28)
t.hold={rotation=identity,nextUpdate=0}
dx,dy=-math.pi/4,0
t:client_onEquippedUpdate(2,0)
local overhead=sm.quat.angleAxis(math.pi/4,vec(0,1,0))
assert(alignment(t.hold.rotation,overhead)>0.999999)
shift,dx=false,-0.1
t:client_onEquippedUpdate(2,0)
assert(alignment(t.hold.rotation,sm.quat.angleAxis(0.1,up)*overhead)>0.999999)
print("Free rotation, world snapping from four sides and above, Shift release and per-tick aim passed")

-- Simulate the one-tick delay between a server impulse and world feedback.
local function sweep(distance,speed)
    local block=body(20,0)
    local origin=vec(distance,0,0)
    local pos,velocity,queued=origin,vec(0,0,0),vec(0,0,0)
    block.getCenterOfMassPosition=function() return pos end
    local dt,lag=1/40,nil
    hit=block
    t:server_onCreate()
    t:sv_action(grab,owner)
    for i=1,60 do
        t.grab.position=origin+vec(0,speed*dt*math.min(i,40),0)
        t.grab.tick=tick
        t:server_onFixedUpdate(dt)
        velocity=velocity+queued
        pos=pos+velocity*dt
        block.getVelocity=function() return velocity end
        queued=block.impulse/block:getMass()-vec(0,0,10*dt)
        tick=tick+1
        if i==39 then lag=(t.grab.position-pos).y/speed end
    end
    assert((pos-t.grab.position):length()<0.01, "did not settle after a fast pan")
    return lag
end
local near=sweep(8,5)
local far=sweep(100,68)
assert(math.abs(near-0.025)<0.001 and far>=0 and far<near*0.5)
assert(sweep(100,157)<0.01)
print("Close tracking, distant sweeps and stopping passed")

-- A sparse airframe must not behave like a solid box spanning both wings.
-- These offset tips also check the sign of the off-diagonal inertia terms.
do
    local plane = body(50,0)
    local reads = 0
    plane.getShapes = function(b)
        reads = reads + 1
        local center = b:getCenterOfMassPosition()
        local tip = b.worldRotation * vec(10,2,0)
        local size = vec(1,1,1)
        return {shape(center,size,9.8), shape(center+tip,size,0.1), shape(center-tip,size,0.1)}
    end
    plane.worldRotation = sm.quat.angleAxis(0.7,vec(0,1,0))
    hit = plane
    t:server_onCreate()
    t:sv_action(grab,owner)
    local part = t.grab.part
    assert((part.size - vec(0.08+1/6,2+1/6,2.08+1/6)):length()<1e-6)
    assert((part.cross - vec(-0.4,0,0)):length()<1e-6)
    local torque
    sm.physics.applyTorque=function(b,value,world)
        assert(b == plane and world)
        torque = value
    end
    t.grab.rotation = plane.worldRotation * sm.quat.angleAxis(0.02,vec(1,0,0))
    t:server_onFixedUpdate(0.025)
    local expected = plane.worldRotation * vec(part.size.x,-0.4,0) * (10*2*math.sin(0.01)*16*0.54)
    assert((torque-expected):length()<1e-6)
    t:server_onFixedUpdate(0.025)
    assert(reads==1)
    sm.physics.applyTorque=noop
end
print("Sparse airframe inertia, rotated axes and per-grab caching passed")

-- The spin of a light articulated part must not drive the whole airframe.
do
    local fuselage, wheel, tail = body(61,0), body(62,3), body(63,9)
    fuselage.getMass = function() return 1000 end
    wheel.group = {wheel, fuselage, tail}
    wheel.getAngularVelocity = function() return vec(8,0,0) end
    t:server_onCreate()
    hit = wheel
    t:sv_action(grab,owner)
    assert(t.grab.assist and t.grab.translationOnly)
    t.grab.position = t.grab.position + vec(0,1,0)
    t:server_onFixedUpdate(0.025)
    local dv = wheel.impulse / wheel:getMass()
    assert(dv.y > 0 and (fuselage.impulse / fuselage:getMass() - dv):length() < 1e-6)
    assert((tail.impulse / tail:getMass() - dv):length() < 1e-6)
    t:server_onCreate()
end
print("Light articulated parts share translation without transferring spin")

-- Test a heavy chassis. Its bogies should help carry the load, while
-- independently pinned, actively grabbed or detached bodies are excluded.
local frame,bogie,rear=body(3,0),body(4,1),body(5,2)
for _,b in ipairs({frame,bogie,rear}) do
    b.group={frame,bogie,rear}
    b.getCreationJoints=function() return {} end
end
hit=frame
t:sv_action(grab,owner)
assert(t.grab.assist)
t:sv_action(aim,owner)
t:server_onFixedUpdate(0.025)
assert(frame.impulse and bogie.impulse and rear.impulse)
t:sv_action(freeze,owner)
hit=bogie
t:sv_action(grab,owner)
assert(t.grab and not t.grab.assist)
local applied=0
sm.physics.applyImpulse=function(b,i)
    if b==bogie then applied=applied+1 end
    record(b,i)
end
rear.getCreationId=function() return 83 end
rear.impulse=nil
t:server_onFixedUpdate(0.025)
assert(applied==1 and not rear.impulse)
t:sv_action(freeze,owner)
applied=0
t:server_onFixedUpdate(0.025)
assert(t.count==2 and applied==1)
print("Chassis load assistance and separate active, frozen and detached sections passed")

-- A right click pins the first valid hit without ever starting a grab.
local direct={action="pin",x=0,y=0,z=0,dx=1,dy=0,dz=0}
local notice
t:server_onCreate()
t.network.sendToClient=function(_,p,name,data)
    assert(p==owner and name=="cl_notice")
    notice=data
end
t.network.sendToClients=function() error("Direct pin broadcast a beam") end
hit=body(6,0)
t:sv_action(direct,third)
t:sv_action({action="pin"},owner)
assert(t.count==0 and not notice)
hit.isOnLift=function() return true end
t:sv_action(direct,owner)
assert(t.count==0 and notice.missed)
hit.isOnLift=noop
local cast=sm.physics.raycast
sm.physics.raycast=function() return true,{type="character"} end
t:sv_action(direct,owner)
assert(t.count==0 and notice.missed)
sm.physics.raycast=cast
t:sv_action(direct,owner)
local saved=t.pins[hit.id]
assert(saved and saved.pinned and not t.grab and t.count==1 and notice.frozen and not hit.impulse)
assert((saved.position-hit:getCenterOfMassPosition()):length()==0)
t:server_onFixedUpdate(0.025)
assert(hit.impulse and hit.impulse.x==0 and hit.impulse.y==0)
t:sv_action(direct,owner)
assert(t.count==0 and not t.pins[hit.id] and not t.grab and notice.unfrozen)
hit.impulse=nil
t:server_onFixedUpdate(0.025)
assert(not hit.impulse)
t:sv_action(direct,owner)
assert(t.count==1 and t.pins[hit.id]~=saved and notice.frozen)
for id=7,22 do
    hit=body(id,0)
    t:sv_action(direct,owner)
end
assert(t.count==16 and not t.pins[22] and not notice.frozen)
local beam
t.network.sendToClients=function(_,name,data) assert(name=="cl_beam"); beam=data end
hit=saved.part.body
t:sv_action(direct,owner)
assert(t.count==15 and not t.pins[hit.id] and not t.grab)
t:sv_action(direct,owner)
assert(t.count==16 and t.pins[hit.id])
t:sv_action(grab,owner)
assert(t.grab and not t.pins[hit.id] and t.count==15 and beam.unfrozen)
t:sv_action(direct,owner)
assert(t.grab and t.count==15)
t:sv_action(freeze,owner)
assert(not t.grab and t.count==16 and notice.frozen)
notice=nil
t:sv_action(unfreezeAll,third)
assert(not notice and t.count==16)
t:sv_action(unfreezeAll,owner)
assert(not next(t.pins) and t.count==0 and notice.unfrozen)
notice=nil
t:sv_action(unfreezeAll,owner)
assert(not notice)
print("Freeze toggle, invalid hits, re-grab, owner-only release of 16 bodies and empty reload passed")

-- Exercise client feedback with the camera and sound engine stubbed out.
updateFpAnimations, updateTpAnimations = noop, noop
t.hold, t.equipped, t.aperture, t.phase, t.charge = nil, true, 0, 0, 0
local message
t.network.sendToServer=function(_,name,msg) assert(name=="sv_action"); message=msg end
t.tool.isLocal = function() return true end
local camera=vec(1,2,3)
sm.camera.getPosition = function() return camera end
sm.camera.getDirection = sm.localPlayer.getDirection
sm.localPlayer.getPlayer = function() return owner end
sm.gui.displayAlertText = noop
sm.physics.raycast = function() return false end
local fpPose,tpPose,fpGauge,tpGauge,live,accent
t.tool.updateFpAnimation = function(_,name,time)
    if name=="gravity_claws_fp" then fpPose=time
    elseif name=="gravity_gauge_fp" then fpGauge=time
    else error(name) end
end
t.tool.updateAnimation = function(_,name,time)
    if name=="gravity_claws_tp" then tpPose=time
    elseif name=="gravity_gauge_tp" then tpGauge=time
    else error(name) end
end
local function sound(name,localCue)
    return {
        name=name,localCue=localCue,
        setPosition=function(e,pos) e.pos=pos end,
        setVelocity=function(e,v) e.velocity=v end,
        start=function(e)
            assert(e.pos)
            if e.name=="GravityTool - Freeze" then
                assert(not accent and e.velocity.y==owner.character:getVelocity().y)
                accent=e
            else assert(not live); live=e end
        end,
        stopImmediate=function(e) e.stopped=true end,
        destroy=function(e)
            assert(e.stopped)
            if accent==e then accent=nil else assert(live==e); live=nil end
        end
    }
end
sm.effect = {
    createEffect2D=function(name) return sound(name,true) end,
    createEffect=function(name) return sound(name,false) end
}
assert(t:client_onReload() and message.action=="unfreezeAll" and not accent)
-- Both actions use the same event and the same fade, including the final 40 ms.
local function checkChime(notice)
    t:cl_notice(notice)
    assert(accent and accent.localCue and not live)
    t:client_onUpdate(0.26)
    assert(accent and accent.pos.y>camera.y)
    local fadePosition=accent.pos.y
    t:client_onUpdate(0.04)
    assert(not accent and fpGauge==0)
    return fadePosition
end
local releaseFade=checkChime({unfrozen=true})
t:client_onEquippedUpdate(0,1)
assert(message.action=="pin" and message.dy==1 and not t.hold and not live)
assert(checkChime({frozen=true})==releaseFade)
t:client_onEquippedUpdate(1,0)
camera=vec(50,60,70)
owner.character.getVelocity=function() return vec(0,20,0) end
t:client_onUpdate(0.08)
assert(live.localCue and live.name=="GravityTool - Miss" and live.pos.x==50 and live.velocity.y==20)
assert(fpPose>0 and fpPose<0.4 and tpPose==fpPose and fpGauge==0)
for i=1,20 do t:client_onUpdate(0.02) end
assert(not live and fpPose==0 and tpPose==0)
t.hold={}
t:cl_notice({stop=true})
assert(t.cue=="Miss" and not t.hold)
t.hold={}
t:cl_beam({body=frame,unfrozen=true})
assert(accent and not t.missTime and t.hold.confirmed and live.name=="GravityTool - Field" and live.localCue)
local draw=t.cl_drawBeam
t.cl_drawBeam=noop
t:client_onUpdate(0.12)
assert(fpGauge==0.5 and tpGauge==fpGauge)
t:client_onUpdate(0.08)
local open,loop=fpPose,live
camera=vec(120,50,-150)
t:client_onUpdate(0.08)
assert(open>0.75 and fpPose>0.75 and open~=fpPose and tpPose==fpPose and fpGauge>0.99)
assert((live.pos-camera):length()==0)
t:client_onReload()
t:cl_notice({unfrozen=true})
assert(accent and t.beam and live==loop and t.hold)
t:client_onUpdate(0.3)
assert(not accent and live==loop)
for i=1,10 do
    t:cl_release(false)
    t:client_onUpdate(0.07)
    assert(live==loop and live.pos.y>camera.y and live.pos.x==camera.x and fpGauge<0.51)
    t:cl_beam({})
    t.hold={}
    t:cl_beam({body=frame})
    t:client_onUpdate(0.25)
    assert(live==loop and not t.fade and (live.pos-camera):length()==0)
end
t:cl_beam({})
t:cl_notice({stop=true})
t:client_onUpdate(0.15)
assert(not live and tpGauge==0)
t:cl_beam({body=frame})
assert(not live, "Late confirmation started a released grab")
t.hold={player=true}
t:cl_beam({playerTarget=target})
t:cl_notice({unfrozen=true})
assert(live and accent)
t:client_onUnequip()
message=nil
t:client_onReload()
assert(not live and not accent and not message)
t:cl_beam({body=frame})
assert(not live)
t.equipped=true
t:client_onEquippedUpdate(1,0)
t:client_onDestroy()
assert(not live)
-- A remote grab drives only the third-person track and uses spatial sound.
t.cl_drawBeam=draw
t.equipped=true
t.tool.isLocal=function() return false end
t.tool.getTpBonePos=function() return vec(7,0,0) end
t.tool.updateFpAnimation=function() error("Remote tool changed local claw pose") end
t:client_onReload()
assert(not message)
t:cl_beam({body={gone=true},unfrozen=true})
assert(not live.localCue and live.pos.x==7 and not accent)
t:client_onUpdate(0.2)
assert(not live and not t.beam and tpPose==0)
print("Gauge, listener tracking, re-grabs, release cues during a grab, fade, misses and cleanup passed")
