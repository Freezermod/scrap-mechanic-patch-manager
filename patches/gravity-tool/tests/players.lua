-- Run from the project root with lua patches/gravity-tool/tests/players.lua.
-- Exercise the real server callbacks with two simulated characters.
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
