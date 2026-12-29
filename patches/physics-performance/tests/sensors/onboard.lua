
-- Self-detection, toggle latches and occlusion on a single rigid body.
local mobile = false  -- Set to true for the mobile test.
local oldFixed = CreativeBaseWorld.server_onFixedUpdate
local tick, failed, groundZ = 0, false, nil
local colors = {"D02525","DF7F00","19E753","2CE6E6","E2DB13"}
local sensorUuid = "20dcd41c-0a11-4668-9b00-97f278ce21af"
local blockUuid = "df953d9c-234f-4ac2-af5e-f0490b223e71"
local targetUuid = "8aedf6c2-94e1-4506-89d4-a0227c552f1e"
local sensors, targets, foreground, before = {}, {}, {}, {}
local function spawn(self)
    for _, b in ipairs(sm.body.getAllBodies()) do before[b.id]=true end
    local parts = {}
    local function block(x,y,z,u,v,w,uuid,color)
        parts[#parts+1] = string.format('{"bounds":{"x":%d,"y":%d,"z":%d},"color":"%s","pos":{"x":%d,"y":%d,"z":%d},"shapeId":"%s","xaxis":1,"zaxis":3}',u,v,w,color or "EEEEEE",x,y,z,uuid or blockUuid)
    end
    block(0,0,0,49,5,1)
    for i=1,12 do
        local j=(i-1)%6+1
        local color=colors[j] or "EEEEEE"
        local x=2+4*(i-1)
        parts[#parts+1] = string.format('{"color":"%s","controller":{"audioEnabled":false,"buttonMode":%s,"color":"%s","colorMode":%s,"controllers":null,"id":%d,"joints":null,"range":6},"pos":{"x":%d,"y":2,"z":1},"shapeId":"%s","xaxis":1,"zaxis":3}',color,tostring(i<=6),color,tostring(j<=5),i,x,sensorUuid)
        block(x,0,1,1,1,5)
        block(x,1,5,1,1,1)
        block(x,2,5,1,1,1,targetUuid,colors[j%5+1])
    end
    local bodyType = mobile and '"type":0,' or ''
    local json = '{"bodies":[{'..bodyType..'"childs":['..table.concat(parts,",")..']}],"joints":[],"version":4}'
    sm.creation.importFromString(self.world, json, sm.vec3.new(10,3,groundZ+0.8), sm.quat.identity())
end
local function collect()
    for _, b in ipairs(sm.body.getAllBodies()) do
        if not before[b.id] then
            for _, s in ipairs(b:getShapes()) do
                if tostring(s.uuid)==sensorUuid then sensors[#sensors+1]=s end
                if tostring(s.uuid)==targetUuid then targets[#targets+1]=s end
            end
        end
    end
    sm.log.info("PILESPAWN",tick,#sensors,#targets)
    assert(#sensors==12 and #targets==12,"Expected 12 sensors and 12 targets")
    if mobile then assert(sensors[1].body:isDynamic(),"Expected a dynamic board") end
    local function less(a,b) return a.worldPosition.x<b.worldPosition.x end
    table.sort(sensors,less)
    table.sort(targets,less)
    for i,s in ipairs(sensors) do
        local t=targets[i]
        assert(s.body.id==sensors[1].body.id and t.body.id==s.body.id,"Detached target")
        assert((t.worldPosition-s.worldPosition-s.up):length()<0.01,"Misaligned target")
        sm.log.info("BOARDSENSOR",i,s.body.id,t.body.id,s.color,t.color)
    end
end
local function paint(group,mask)
    for i,t in ipairs(group) do
        local j=(i-1)%6+1
        local match=math.floor(mask/(2^(j-1)))%2==1
        local color=match and colors[j] or colors[j%5+1]
        t:setColor(sm.color.new(string.lower(color).."ff"))
    end
    sm.log.info("BOARDPAINT",tick,group==targets and "same" or "near",mask)
end
local function occlude()
    for i,s in ipairs(sensors) do
        local origin=s.worldPosition+sm.vec3.new(0,0,0.5)-sm.vec3.new(0.125,0.125,0.125)
        local b=assert(sm.body.createBody(origin,sm.quat.identity(),false))
        foreground[i]=assert(b:createBlock(sm.uuid.new(blockUuid),sm.vec3.new(1,1,1),sm.vec3.zero(),true))
    end
    paint(foreground,0)
end
local function clear(group)
    for _,t in ipairs(group) do t:destroyShape() end
end
local function update(self)
    if tick==80 then
        local players=sm.player.getAllPlayers()
        assert(#players==1 and players[1].character,"Expected single player")
        players[1].character:setWorldPosition(sm.vec3.new(8,-10,1.5))
        local hit, ground=sm.physics.raycast(sm.vec3.new(10,3,0.2),sm.vec3.new(10,3,-20))
        assert(hit,"No flat ground")
        groundZ=ground.pointWorld.z
        sm.log.info("PILESETUP",12,groundZ)
    elseif tick==140 then spawn(self)
    elseif tick==144 then collect()
    elseif tick==200 then paint(targets,31)
    elseif tick==240 then paint(targets,0)
    elseif tick==280 then paint(targets,21)
    elseif tick==320 then paint(targets,10)
    elseif tick>=360 and tick<400 then paint(targets,tick%2==0 and 31 or 0)
    elseif tick==400 then paint(targets,31)
    elseif tick==440 then occlude()
    elseif tick==480 then paint(foreground,10)
    elseif tick==520 then paint(targets,0)
    elseif tick==560 then paint(foreground,21)
    elseif tick==600 then clear(foreground)
    elseif tick>=640 and tick<800 then
        if tick%40==0 then
            local body=sensors[1].body
            sm.physics.applyImpulse(body,sm.vec3.new(0,4*body:getMass(),1*body:getMass()),true)
            sm.log.info("BOARDPUSH",tick,body.id,body:isDynamic(),body:getMass(),body.velocity)
        end
        if tick%8==0 then paint(targets,tick%16==0 and 31 or 0) end
    elseif tick==800 then paint(targets,31)
    elseif tick==840 then clear(targets)
    end
    if tick>=180 and tick<=900 then
        local push,latch=0,0
        for i,s in ipairs(sensors) do
            if s.interactable:isActive() then
                if i<=6 then push=push+2^(i-1) else latch=latch+2^(i-7) end
            end
        end
        local p=sensors[1].worldPosition
        sm.log.info(string.format("BOARDSTATE %d %d %d %.5f %.5f %.5f",tick,push,latch,p.x,p.y,p.z))
    end
end
function CreativeBaseWorld.server_onFixedUpdate(self)
    oldFixed(self)
    tick=tick+1
    if not failed and tick<=900 then
        local ok,err=pcall(update,self)
        if not ok then failed=true sm.log.info("PILEERROR",err) end
    end
    if tick%20==0 or tick==144 then sm.log.info("PILETICK "..tick) end
end
