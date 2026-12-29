-- Run the real patched client with a minimal fixture. No game files are modified.
local function noop() end
local vector = {}
local function vec(x,y,z) return setmetatable({x=x,y=y,z=z}, vector) end
vector.__mul = function(v,k) return vec(v.x*k,v.y*k,v.z*k) end
vector.__add = function(a,b) return vec(a.x+b.x,a.y+b.y,a.z+b.z) end

local clock, scans, collisions, placements, valid = 100, 0, 0, 0, true
local shape = {liftable=true}
local root = {live=true, isOnLift=noop, isDynamic=function() return true end, isLiftable=function() return true end}
function root:getCreationBodies() scans = scans+1 return {root} end
function root:getShapes() return {shape} end
dofile = noop
class = function() return {} end
sm = {
    vec3 = {new=vec},
    game = {getCurrentTick=function() return clock end},
    exists = function(body) return body.live end,
    tool = {
        interactState={null=0,start=1}, forceTool=noop,
        checkLiftCollision=function() collisions=collisions+1 return valid, 2 end
    },
    visualization = setmetatable({}, {__index=function() return noop end}),
    gui = {getKeyBinding=noop,setInteractionText=noop},
    localPlayer = {getPlayer=noop}
}
assert(loadfile(arg[1]))()
local tool = setmetatable({
    network = {sendToServer=function(_, name, data)
        assert(name=="server_placeLift" and data.liftLevel==2)
        assert(data.selectedBodies[1]==root)
        placements=placements+1
    end}
}, {__index=Lift})
local body = {valid=true, type="body", getBody=function() return root end, pointWorld=vec(1,1,1)}
local ground = {valid=true, type="terrainSurface", pointWorld=vec(4,5,0)}
tool:client_init()
tool:client_interact(0,0,body)
local initial=scans
assert(initial>0 and tool.hoverBodies[1]==root)
tool:client_interact(0,0,body)
assert(scans==initial)
shape.liftable=false
tool:client_interact(1,0,body)
assert(not tool.selectedBodies[1] and scans>initial)
shape.liftable=true
tool:client_interact(1,0,body)
assert(tool.selectedBodies[1]==root)
tool:client_interact(0,0,ground)
local before=collisions
tool:client_interact(0,0,ground)
assert(collisions==before)
tool:client_onToggle(false)
tool:client_interact(0,0,ground)
ground.pointWorld=vec(5,5,0)
tool:client_interact(0,0,ground)
clock=clock+1
tool:client_interact(0,0,ground)
assert(collisions==before+3)
valid=false
tool:client_interact(1,0,ground)
assert(placements==0 and collisions==before+4)
valid=true
tool:client_interact(1,0,ground)
assert(placements==1)
tool:client_interact(1,0,body)
tool:client_interact(0,0,ground)
root.live=false
tool:client_interact(0,0,ground)
assert(not tool.selectedBodies[1])
root.live=true
tool:client_onForceTool({root})
tool:client_interact(0,0,ground)
assert(tool.forced and not tool.liftPreviewMemo)
tool:client_interact(0,1,ground)
assert(not tool.forced and not tool.selectedBodies[1])
