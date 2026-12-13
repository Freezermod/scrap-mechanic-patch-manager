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

local function body(id,z)
    return {
        id=id,worldRotation=sm.quat.new(0,0,0,1),
        isDynamic=function() return true end, isOnLift=noop, isLiftable=function() return true end,
        getMass=function() return 10 end,
        getCenterOfMassPosition=function() return vec(100,0,z) end,
        getVelocity=function() return vec(0,0,0) end, getAngularVelocity=function() return vec(0,0,0) end,
        getLocalAabb=function() return vec(0,0,0),vec(10,2,2) end,
        getCreationId=function() return 42 end,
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

-- Exercise client feedback with the camera and sound engine stubbed out.
updateFpAnimations, updateTpAnimations = noop, noop
t.hold, t.equipped, t.aperture, t.phase = nil, true, 0, 0
t.network.sendToServer = noop
t.tool.isLocal = function() return true end
t.tool.isInFirstPersonView = t.tool.isLocal
sm.camera.getPosition = sm.localPlayer.getRaycastStart
sm.camera.getDirection = sm.localPlayer.getDirection
sm.localPlayer.getPlayer = function() return owner end
sm.gui.displayAlertText = noop
sm.physics.raycast = function() return false end
local fpPose, tpPose, cues, live = nil, nil, {}, {}
t.tool.updateFpAnimation = function(_,name,time)
    assert(name=="gravity_claws_fp")
    fpPose=time
end
t.tool.updateAnimation = function(_,name,time)
    assert(name=="gravity_claws_tp")
    tpPose=time
end
sm.effect = {
    playEffect=function(name) cues[#cues+1]=name end,
    createEffect=function(name)
        return {
            setPosition=noop,
            setParameter=function(e,key,value) assert(key=="rpm"); e.rpm=value end,
            start=function(e) assert(not live[name]); live[name]=e end,
            stop=function(e) assert(name=="GravityTool - Miss"); e.stopped=true end,
            stopImmediate=function(e) assert(name=="GravityTool - Field"); e.stopped=true end,
            destroy=function(e) assert(e.stopped and live[name]==e); live[name]=nil end
        }
    end
}
t:client_onEquippedUpdate(1,0)
t:client_onUpdate(0.1)
assert(live["GravityTool - Miss"] and fpPose>0 and fpPose<0.4 and tpPose==fpPose)
for i=1,20 do t:client_onUpdate(0.02) end
assert(not next(live) and fpPose==0 and tpPose==0)
t.hold={}
t:cl_notice({stop=true})
assert(t.missSound and not t.hold)
t.hold={}
t:cl_beam({body=frame})
assert(not t.missSound and t.hold.confirmed and cues[1]=="GravityTool - Engage")
local draw=t.cl_drawBeam
t.cl_drawBeam=noop
t:client_onUpdate(0.2)
local open,rpm=fpPose,t.fieldSound.rpm
t:client_onUpdate(0.08)
assert(open>0.75 and fpPose>0.75 and open~=fpPose and tpPose==fpPose and t.fieldSound.rpm~=rpm)
t:cl_beam({})
t:cl_notice({stop=true})
assert(not next(live) and #cues==2 and cues[2]=="GravityTool - Release")
t:cl_beam({playerTarget=target})
t:client_onUnequip()
assert(not next(live) and #cues==3)
t:cl_beam({body=frame})
assert(not next(live))
t.equipped=true
t:client_onEquippedUpdate(1,0)
t:client_onDestroy()
assert(not next(live))
-- A remote grab should drive only the third-person track and stop on target loss.
t.cl_drawBeam=draw
t.equipped=true
t.tool.isLocal=function() return false end
t.tool.getTpBonePos=sm.camera.getPosition
t.tool.updateFpAnimation=function() error("Remote tool changed local claw pose") end
t:cl_beam({body={gone=true}})
t:client_onUpdate(0.2)
assert(not next(live) and not t.beam and tpPose==0)
print("Claw motion and sound on miss, rejection, grab, drop, unequip, destruction and lost target passed")
