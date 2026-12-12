-- Optional frame counter for a disposable Creative world. Use separately
-- from motion.lua so its body snapshots do not affect frame timing.
local fixedForTiming = CreativeBaseWorld.server_onFixedUpdate
function CreativeBaseWorld.server_onFixedUpdate(self)
    fixedForTiming(self)
    self.physicsTimingTick = (self.physicsTimingTick or 0) + 1
    if self.physicsTimingTick % 40 == 0 then
        sm.log.info("TESTTICK " .. self.physicsTimingTick)
    end
end
