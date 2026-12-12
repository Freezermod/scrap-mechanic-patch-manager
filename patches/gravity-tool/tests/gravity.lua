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
        getCreationBodies=function() error("A grab must never drive the whole train") end
    }
end
local base,arm = body(1,0),body(2,1)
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
    assert(impulse:length()<43)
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
