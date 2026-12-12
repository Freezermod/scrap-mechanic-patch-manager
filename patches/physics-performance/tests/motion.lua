-- Optional offline diagnostic for a disposable Creative world.
-- Append once to the test copy of CreativeBaseWorld.lua.
local function snapshot(tick)
    local samples, count = {}, 0
    for _, body in ipairs(sm.body.getAllBodies()) do
        if body:isDynamic() then
            count = count + 1
            local p = body:getCenterOfMassPosition()
            local v, w, q = body.velocity, body.angularVelocity, body.worldRotation
            samples[#samples + 1] = string.format(
                "%d %.9g %.9g %.9g %.9g %.9g %.9g %.9g %.9g %.9g %.9g %.9g %.9g %.9g",
                body.id or body:getId(), p.x, p.y, p.z, v.x, v.y, v.z, w.x, w.y, w.z, q.x, q.y, q.z, q.w
            )
            if #samples == 6 then
                sm.log.info("PTDATA " .. tick .. " " .. table.concat(samples, "|"))
                samples = {}
            end
        end
    end
    if #samples > 0 then
        sm.log.info("PTDATA " .. tick .. " " .. table.concat(samples, "|"))
    end
    sm.log.info("PTTOTAL " .. tick .. " " .. count)
end

local fixed = CreativeBaseWorld.server_onFixedUpdate
function CreativeBaseWorld.server_onFixedUpdate(self)
    fixed(self)
    self.physicsTraceTick = (self.physicsTraceTick or 0) + 1
    local tick = self.physicsTraceTick
    if tick == 40 or tick == 80 or tick % 200 == 0 then
        local ok, err = pcall(snapshot, tick)
        if not ok then sm.log.info("PTERROR " .. tostring(err)) end
    end
end
