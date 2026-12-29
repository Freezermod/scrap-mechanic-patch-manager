
-- Standalone sensor fixture for the isolated flat pilebase world.
local oldFixed = CreativeBaseWorld.server_onFixedUpdate
local tick, failed, groundZ = 0, false, nil
local colors = {"D02525","DF7F00","19E753","2CE6E6","E2DB13"}
local sensorUuid = "20dcd41c-0a11-4668-9b00-97f278ce21af"
local blockUuid = "df953d9c-234f-4ac2-af5e-f0490b223e71"
local sensors, targets, before = {}, {}, {}
local function spawn(self)
    for _, b in ipairs(sm.body.getAllBodies()) do before[b.id]=true end
    local parts = {
        '{"bounds":{"x":25,"y":5,"z":1},"color":"EEEEEE","pos":{"x":0,"y":0,"z":0},"shapeId":"'..blockUuid..'","xaxis":1,"zaxis":3}'
    }
    for i=1,6 do
        local color = colors[i] or "EEEEEE"
        parts[#parts+1] = string.format('{"color":"%s","controller":{"audioEnabled":false,"buttonMode":true,"color":"%s","colorMode":%s,"controllers":null,"id":%d,"joints":null,"range":6},"pos":{"x":%d,"y":2,"z":1},"shapeId":"%s","xaxis":1,"zaxis":3}',color,color,tostring(i<=5),i,2+4*(i-1),sensorUuid)
    end
    local json = '{"bodies":[{"childs":['..table.concat(parts,",")..']}],"joints":[],"version":4}'
    sm.creation.importFromString(self.world, json, sm.vec3.new(10,3,groundZ+0.05), sm.quat.identity())
end
local function collect()
    for _, b in ipairs(sm.body.getAllBodies()) do
        if not before[b.id] then
            for _, s in ipairs(b:getShapes()) do
                if tostring(s.uuid)==sensorUuid then sensors[#sensors+1]=s end
            end
        end
    end
    sm.log.info("PILESPAWN",tick,#sensors)
    assert(#sensors==6,"Expected 6 sensors")
    table.sort(sensors,function(a,b) return a.worldPosition.x<b.worldPosition.x end)
    for i,s in ipairs(sensors) do sm.log.info("COLORSENSOR",i,s.worldPosition,s.color,s.up) end
end
local function populate(moving)
    for i,s in ipairs(sensors) do
        local origin = s.worldPosition+sm.vec3.new(0,moving and -1.5 or 0,0.95)-sm.vec3.new(0.125,0.125,0.125)
        local b = assert(sm.body.createBody(origin,sm.quat.identity(),moving))
        local t = assert(b:createBlock(sm.uuid.new(blockUuid),sm.vec3.new(1,1,1),sm.vec3.zero(),true))
        targets[i]=t
    end
end
local function paint(mask)
    for i,t in ipairs(targets) do
        local match = math.floor(mask / (2^(i-1)))%2==1
        local color = match and colors[i] or colors[i%5+1]
        t:setColor(sm.color.new(string.lower(color).."ff"))
    end
    sm.log.info("COLORPAINT",tick,mask,targets[1].color,targets[1].worldPosition)
end
local function clear()
    for _,t in ipairs(targets) do if sm.exists(t) then t:destroyShape() end end
    targets={}
end
local function update(self)
    if tick==80 then
        local players=sm.player.getAllPlayers()
        assert(#players==1 and players[1].character,"Expected single player")
        players[1].character:setWorldPosition(sm.vec3.new(8,-10,1.5))
        local hit, ground = sm.physics.raycast(sm.vec3.new(10,3,0.2),sm.vec3.new(10,3,-20))
        assert(hit,"No flat ground")
        groundZ=ground.pointWorld.z
        sm.log.info("PILESETUP",6,groundZ)
    elseif tick==140 then spawn(self)
    elseif tick==144 then collect()
    elseif tick==200 then populate(false) paint(31)
    elseif tick==240 then paint(0)
    elseif tick==280 then paint(21)
    elseif tick==320 then paint(10)
    elseif tick>=360 and tick<400 then paint(tick%2==0 and 31 or 0)
    elseif tick==400 then clear()
    elseif tick>=440 and tick<840 then
        local pass=math.floor((tick-440)/25)
        local age=(tick-440)%25
        if age==0 then
            populate(true)
            paint(({31,0,21,10})[math.floor(pass/4)+1])
        elseif age==1 then
            local speed=({5,7.5,10,20})[pass%4+1]
            for _,t in ipairs(targets) do
                local b=t.body
                sm.physics.applyImpulse(b,sm.vec3.new(0,speed*b:getMass(),0),true)
            end
            sm.log.info("COLORPASS",tick,pass,speed)
        elseif age==19 then clear() end
    end
    if tick>=180 and tick<=900 then
        local mask=0
        for i,s in ipairs(sensors) do
            if s.interactable:isActive() then mask=mask+2^(i-1) end
        end
        local p=targets[1] and targets[1].worldPosition-sensors[1].worldPosition or sm.vec3.zero()
        sm.log.info(string.format("COLORSTATE %d %d %.5f %.5f %.5f",tick,mask,p.x,p.y,p.z))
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
