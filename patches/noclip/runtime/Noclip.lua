local inputFile = "$GAME_DATA/ScrapNoclip/input.json"
local settingsFile = "$GAME_DATA/ScrapNoclip/binding.json"
local speedLayout = "$GAME_DATA/Gui/Layouts/Interactable/ScrapNoclipSettings.layout"
local storageKey = "scrap_mechanic_patch_manager_noclip"
local minSpeed, defaultSpeed, maxSpeed = 2, 10, 500
local settingsKey, alternateSettingsKey = 118, 119
local api = {
    forward = { "Forward", 87 }, back = { "Backward", 83 },
    left = { "StrafeLeft", 65 }, right = { "StrafeRight", 68 },
    up = { "Jump", 32 }, slow = { "Crawl", 17 }, sprint = { "Sprint", 16 }
}
local keyNames = {
    SPACE = 32, SHIFT = 16, CTRL = 17, CONTROL = 17, ALT = 18, TAB = 9,
    UP = 38, DOWN = 40, LEFT = 37, RIGHT = 39, ["ARROW UP"] = 38,
    ["ARROW DOWN"] = 40, ["ARROW LEFT"] = 37, ["ARROW RIGHT"] = 39,
    ["LEFT SHIFT"] = 16, ["RIGHT SHIFT"] = 16, ["LEFT CTRL"] = 17, ["RIGHT CTRL"] = 17
}
local azertyLetters = { ["65"] = 81, ["81"] = 65, ["87"] = 90, ["90"] = 87 }
local viewUpdate = BasePlayer.cl_localPlayerUpdate
local serverUpdate = BasePlayer.server_onFixedUpdate

local function boundKey(action, fallback)
    local label = sm.gui.getKeyBinding(action)
    if type(label) ~= "string" then return fallback end
    local key = label:upper():match("^%s*(.-)%s*$")
    if key:match("^[A-Z0-9]$") then return key:byte() end
    return keyNames[key] or fallback
end

local function readJson(path)
    if not sm.json.fileExists(path) then return nil end
    local ok, data = pcall(sm.json.open, path)
    if ok and type(data) == "table" then return data end
end

local function validToggleKey(key)
    return type(key) == "number" and key % 1 == 0
        and ((key >= 65 and key <= 90) or (key >= 112 and key <= 123))
end

local function keyName(key)
    return key < 112 and string.char(key) or ("F" .. (key - 111))
end

local function numberInRange(value, min, max)
    return type(value) == "number" and value >= min and value <= max
end

local function usableCharacter(character)
    return character and sm.exists(character) and not character:isDowned()
        and not character:getLockingInteractable() and not character:isTumbling()
end

local function controlsAvailable(self, state, input)
    local menuOpen = input.cursor_visible or (state.menu and state.menu:isActive())
    if sm.gui.hasActiveGui then menuOpen = menuOpen or sm.gui.hasActiveGui() end
    return input.focused and not menuOpen and usableCharacter(self.player.character)
end

local function updateMenu(state)
    state.menu:setText("Speed", "Base speed: " .. state.baseSpeed .. " m/s")
    state.menu:setText("SprintSpeed", "Sprint speed: " .. state.sprintSpeed .. " m/s")
    state.menu:setText("ToggleKey", state.captureKeys and "Press a letter or F-key" or
                       ("Toggle key: " .. keyName(state.toggle)))
    state.menu:setText("KeyboardLayout", state.azerty and "Movement keys: AZERTY" or "Movement keys: Auto")
end

local function toggleMenu(self, state)
    if not state.menu then
        state.menu = sm.gui.createGuiFromLayout(speedLayout)
        state.menu:createHorizontalSlider("Slider", maxSpeed - minSpeed + 1,
                                            state.baseSpeed - minSpeed, "cl_noclipSpeedChanged")
        state.menu:createHorizontalSlider("SprintSlider", maxSpeed - minSpeed + 1,
                                            state.sprintSpeed - minSpeed, "cl_noclipSprintSpeedChanged")
        state.menu:setButtonCallback("ToggleKey", "cl_noclipCaptureKey")
        state.menu:setButtonCallback("KeyboardLayout", "cl_noclipKeyboardLayout")
        state.menu:setButtonCallback("Close", "cl_noclipCloseSettings")
    end
    state.captureKeys = nil
    if state.menu:isActive() then
        state.menu:close()
    else
        updateMenu(state)
        state.menu:open()
    end
end

local function saveSettings(state)
    state.globalSettings = true
    local ok, saved = pcall(sm.localPlayer.saveNoclipSettings,
        state.baseSpeed, state.sprintSpeed, state.toggle, state.azerty == true)
    if not (ok and saved) and not state.saveFailed then
        sm.gui.displayAlertText("Could not save global Noclip settings", 4)
    end
    state.saveFailed = not (ok and saved)
    if state.menu then updateMenu(state) end
end

function BasePlayer.cl_noclipKeyboardLayout(self)
    local state = self.scrapNoclipClient
    state.azerty = not state.azerty
    saveSettings(state)
end

function BasePlayer.cl_noclipSpeedChanged(self, position)
    local state = self.scrapNoclipClient
    state.baseSpeed = minSpeed + position
    saveSettings(state)
end

function BasePlayer.cl_noclipSprintSpeedChanged(self, position)
    local state = self.scrapNoclipClient
    state.sprintSpeed = minSpeed + position
    saveSettings(state)
end

function BasePlayer.cl_noclipCaptureKey(self)
    local state = self.scrapNoclipClient
    state.captureKeys = state.input.keys
    updateMenu(state)
end

function BasePlayer.cl_noclipCloseSettings(self)
    local state = self.scrapNoclipClient
    state.captureKeys = nil
    state.menu:close()
end

function BasePlayer.sv_noclipSettings(self, request, player)
    if player ~= self.player or type(request) ~= "table" then return end
    -- Flight still needs host acknowledgement. Only migration needs world data.
    local response = { multiplayer = true }
    if request.importSettings then
        local saved = self.sv.saved[storageKey]
        if type(saved) ~= "table" and request.legacyHost then
            saved = sm.storage.load(storageKey)
        end
        if type(saved) == "table" then
            response.speed, response.sprintSpeed = saved.speed, saved.sprintSpeed
            response.toggle, response.azerty = saved.toggle, saved.azerty
        end
    end
    self.network:sendToClient(player, "cl_noclipSettings", response)
end

local function loadSettings(state, saved)
    state.azerty = saved.azerty == true
    if numberInRange(saved.speed, minSpeed, maxSpeed) then
        state.baseSpeed = math.floor(saved.speed)
    end
    if numberInRange(saved.sprintSpeed, minSpeed, maxSpeed) then
        state.sprintSpeed = math.floor(saved.sprintSpeed)
    else
        state.sprintSpeed = math.min(2 * state.baseSpeed, maxSpeed)
    end
    local key = saved.virtual_key or saved.toggle
    if validToggleKey(key) then state.toggle = key end
end

function BasePlayer.cl_noclipSettings(self, saved)
    local state = self.scrapNoclipClient
    if not state then return end
    state.hostReady = saved.multiplayer == true
    if state.globalSettings or not state.hostReady then return end
    loadSettings(state, saved)
    saveSettings(state)
    if state.menu then
        state.menu:setSliderPosition("Slider", state.baseSpeed - minSpeed)
        state.menu:setSliderPosition("SprintSlider", state.sprintSpeed - minSpeed)
    end
end

local function pressed(input, previous, keyCode)
    local key = tostring(keyCode)
    local current = input.keys[key]
    local before = previous and previous[key]
    return current and current[1] > (before and before[1] or 0)
end

local function captureKey(self, state, input)
    if not state.menu:isActive() then
        state.captureKeys = nil
        return false
    end
    for code = 65, 123 do
        if validToggleKey(code) and pressed(input, state.captureKeys, code) then
            state.toggle = code
            state.captureKeys = nil
            saveSettings(state)
            return true
        end
    end
    return true
end

local function stopFlight(self, state)
    state.flying = false
    if state.confirmed and not sm.isHost and sm.exists(state.character) then
        pcall(function() state.character:predictNoclipVelocity(false) end)
    end
    state.confirmed = false
    self.network:sendToServer("sv_noclipMove", { enabled = false })
end

local function flightVelocity(state, available)
    if not available then return sm.vec3.new(0, 0, 0) end

    local function down(action)
        local binding = tostring(state.bindings[action])
        local key = state.input.keys[binding]
        if key and key[2] then return 1 end
        local alternate = state.azerty and azertyLetters[binding]
            or (state.input.physical_letters and state.input.physical_letters[binding])
        if alternate and not state.boundKeys[alternate] then
            local physical = state.input.keys[tostring(alternate)]
            if physical and physical[2] then return 1 end
        end
        return 0
    end
    local up = sm.vec3.new(0, 0, 1)
    local forward = sm.localPlayer.getDirection()
    local right = forward:cross(up)
    if right:length() > 0.001 then right = right:normalize() end
    local motion = forward * (down("forward") - down("back"))
        + right * (down("right") - down("left")) + up * down("up")
    if motion:length() <= 0.001 then return sm.vec3.new(0, 0, 0) end

    local speed = down("sprint") == 1 and state.sprintSpeed or state.baseSpeed
    if down("slow") == 1 then speed = state.baseSpeed * 0.35 end
    return motion:normalize() * speed
end

function BasePlayer.cl_localPlayerUpdate(self, dt)
    viewUpdate(self, dt)
    if sm.localPlayer.getPlayer() ~= self.player then return end

    local state = self.scrapNoclipClient
    if not state then
        state = { bindings = {}, elapsed = 0, nextPoll = 0, nextBindings = 0,
                  baseSpeed = defaultSpeed, sprintSpeed = 2 * defaultSpeed, toggle = 86 }
        self.scrapNoclipClient = state
        local settings = readJson(settingsFile) or {}
        loadSettings(state, settings)
        -- Older Patch Manager files only contained the key binding.
        state.globalSettings = numberInRange(settings.speed, minSpeed, maxSpeed)
        self.network:sendToServer("sv_noclipSettings", {
            importSettings = not state.globalSettings, legacyHost = sm.isHost
        })
    end
    -- Input polls follow the local frame clock, including when playing as a guest.
    state.elapsed = state.elapsed + dt
    local character = self.player.character
    if state.flying and (state.character ~= character or not usableCharacter(character)) then
        stopFlight(self, state)
    end
    state.character = character

    if state.elapsed >= state.nextBindings then
        state.boundKeys = {}
        for action, pair in pairs(api) do
            local key = boundKey(pair[1], pair[2])
            state.bindings[action] = key
            state.boundKeys[key] = true
        end
        local binding = state.nextBindings > 0 and readJson(settingsFile)
        local key = binding and binding.virtual_key
        if not state.saveFailed and validToggleKey(key) and key ~= state.toggle then
            state.toggle = key
            if state.menu then updateMenu(state) end
        end
        state.nextBindings = state.elapsed + 1
    end

    local poll = state.elapsed >= state.nextPoll
    if poll then
        state.nextPoll = state.elapsed + 0.05
        local input = readJson(inputFile)
        if input and type(input.keys) == "table" then
            local previous = state.input
            state.input = input
            if input.focused and previous and previous.generation == input.generation then
                local menuKey = state.toggle == settingsKey and alternateSettingsKey or settingsKey
                local available = controlsAvailable(self, state, input)
                local menuOpen = state.menu and state.menu:isActive()
                if state.captureKeys and captureKey(self, state, input) then
                    -- Captured keys belong to the settings dialog.
                elseif pressed(input, previous.keys, menuKey) and (available or menuOpen) then
                    toggleMenu(self, state)
                elseif pressed(input, previous.keys, state.toggle) and available then
                    if state.flying then
                        stopFlight(self, state)
                        sm.gui.displayAlertText("Noclip off", 2)
                    elseif state.hostReady then
                        state.flying = true
                    else
                        sm.gui.displayAlertText("The host needs the updated Noclip patch enabled", 3)
                    end
                end
            end
        end
    end

    if poll and state.flying then
        local velocity = flightVelocity(state, state.input and controlsAvailable(self, state, state.input))
        -- The host is authoritative. A guest mirrors acknowledged flight on its local controller.
        if state.confirmed and not sm.isHost then
            pcall(function() character:predictNoclipVelocity(velocity.x, velocity.y, velocity.z) end)
        end
        self.network:sendToServer("sv_noclipMove", {
            enabled = true, x = velocity.x, y = velocity.y, z = velocity.z
        })
    end
end

local function setFlightVelocity(character, ...)
    return character:setNoclipVelocity(...)
end

local function clearServerFlight(self)
    local state = self.scrapNoclipServer
    if state and sm.exists(state.character) then
        setFlightVelocity(state.character, false)
    end
    self.scrapNoclipServer = nil
end

function BasePlayer.cl_noclipResult(self, enabled)
    local state = self.scrapNoclipClient
    if not state or not state.flying then return end
    if enabled then
        state.confirmed = true
        sm.gui.displayAlertText("Noclip on", 2)
    else
        if state.confirmed and not sm.isHost and sm.exists(state.character) then
            pcall(function() state.character:predictNoclipVelocity(false) end)
        end
        state.confirmed = false
        state.flying = false
        sm.gui.displayAlertText("Noclip movement is unavailable for this character or game build", 3)
    end
end

function BasePlayer.sv_noclipMove(self, data, player)
    if player ~= self.player or type(data) ~= "table" then return end
    if not data.enabled then
        clearServerFlight(self)
        return
    end

    local character = self.player.character
    local limit = maxSpeed + 0.01
    if not usableCharacter(character) or not (numberInRange(data.x, -limit, limit)
        and numberInRange(data.y, -limit, limit) and numberInRange(data.z, -limit, limit)) then return end

    if self.scrapNoclipServer and self.scrapNoclipServer.character ~= character then
        clearServerFlight(self)
    end
    local ok, enabled = pcall(setFlightVelocity, character, data.x, data.y, data.z)
    if not ok or not enabled then
        clearServerFlight(self)
        self.network:sendToClient(player, "cl_noclipResult", false)
        return
    end
    if not self.scrapNoclipServer then
        self.network:sendToClient(player, "cl_noclipResult", true)
    end
    self.scrapNoclipServer = { character = character, lastTick = sm.game.getCurrentTick() }
end

function BasePlayer.server_onFixedUpdate(self, dt)
    serverUpdate(self, dt)
    local state = self.scrapNoclipServer
    if state and (sm.game.getCurrentTick() - state.lastTick >= 20
        or self.player.character ~= state.character or not usableCharacter(state.character)) then
        clearServerFlight(self)
    end
end
