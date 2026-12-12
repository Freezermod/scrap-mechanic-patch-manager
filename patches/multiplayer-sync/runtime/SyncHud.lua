local updatePlayer = BasePlayer.cl_localPlayerUpdate
local statusFile = "$GAME_DATA/MultiplayerSync/status.json"
local layout = "$GAME_DATA/Gui/Layouts/Hud/MultiplayerSync.layout"

local function milliseconds(value)
    if type(value) ~= "number" or value < 0 then return "--" end
    return tostring(value) .. " ms"
end

local function updateHud(state, dt)
    state.frames = state.frames + 1
    state.elapsed = state.elapsed + dt
    state.stale = state.stale + dt
    if state.elapsed < 0.2 then return end
    state.elapsed = 0
    if state.stale > 3 and state.gui and state.gui:isActive() then state.gui:close() end
    if not sm.json.fileExists(statusFile) then return end
    local ok, sample = pcall(sm.json.open, statusFile)
    if not ok or type(sample) ~= "table" or type(sample.sample) ~= "number"
        or type(sample.tick) ~= "number" or sample.sample == state.time then return end

    local elapsed = (sample.sample - (state.time or sample.sample)) / 1000
    local ticks = sample.tick - (state.tick or sample.tick)
    local frames = state.frames
    state.time, state.tick = sample.sample, sample.tick
    state.frames, state.stale = 0, 0
    if not sample.visible then
        if state.gui and state.gui:isActive() then state.gui:close() end
        return
    end
    -- Ignore stale samples from earlier sessions and partial windows after opening the HUD.
    if elapsed < 0.8 or elapsed > 3 or ticks < 0 or ticks > 100 * elapsed then return end
    if not state.gui then
        state.gui = sm.gui.createGuiFromLayout(layout, true,
            { isHud = true, isInteractive = false, needsCursor = false })
    end
    local quality = "--"
    if type(sample.quality) == "number" and sample.quality >= 0 then
        quality = string.format("%.1f%%", sample.quality / 10)
    end
    state.gui:setText("Network", "Ping " .. milliseconds(sample.ping)
        .. "   Queue " .. milliseconds(sample.queue) .. "   In order " .. quality)
    state.gui:setText("Simulation", string.format("Local %.1f ticks/s    ~%.0f FPS    F6",
        ticks / elapsed, frames / elapsed))
    if not state.gui:isActive() then state.gui:open() end
end

function BasePlayer.cl_localPlayerUpdate(self, dt)
    updatePlayer(self, dt)
    if sm.isHost or self.player ~= sm.localPlayer.getPlayer() then return end
    if not self.syncHud then self.syncHud = { frames = 0, elapsed = 0, stale = 0 } end
    if self.syncHud.failed then return end
    local ok, err = pcall(updateHud, self.syncHud, dt)
    if not ok then
        self.syncHud.failed = true
        print("Multiplayer Sync HUD: " .. tostring(err))
    end
end
