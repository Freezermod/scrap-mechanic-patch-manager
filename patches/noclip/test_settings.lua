-- Run from patches/noclip with lua test_settings.lua. No game or save files are used.
local function noop() end
BasePlayer = { cl_localPlayerUpdate = noop }
dofile("runtime/Noclip.lua")

local settings = { virtual_key = 71 } -- old key-only Patch Manager file
local localPlayer, input
local menu = {
    isActive = function() return true end,
    setText = noop
}
sm = {
    isHost = true,
    gui = { getKeyBinding = noop, displayAlertText = error },
    json = {
        fileExists = function() return true end,
        open = function(path)
            if path:match("binding.json$") then return settings end
            return input
        end
    },
    localPlayer = {
        getPlayer = function() return localPlayer end,
        saveNoclipSettings = function(speed, sprint, key, azerty)
            settings = { speed = speed, sprintSpeed = sprint, virtual_key = key, azerty = azerty }
            return true
        end
    }
}

local function join(world, migrate)
    input = { focused = true, keys = {} }
    localPlayer = {}
    local obj = setmetatable({
        player = localPlayer, network = {}, sv = { saved = world }
    }, { __index = BasePlayer })
    function obj.network:sendToServer(method, request)
        assert(method == "sv_noclipSettings" and request.importSettings == migrate)
        obj[method](obj, request, localPlayer)
    end
    function obj.network:sendToClient(player, method, response)
        assert(player == localPlayer)
        obj[method](obj, response)
    end
    obj:cl_localPlayerUpdate(0.1)
    assert(obj.scrapNoclipClient.hostReady)
    return obj, obj.scrapNoclipClient
end

local legacy = { speed = 22, toggle = 90, azerty = false }
local obj, state = join({ scrap_mechanic_patch_manager_noclip = legacy }, true)
assert(settings.speed == 22 and settings.sprintSpeed == 44 and settings.virtual_key == 90)
obj:cl_noclipSpeedChanged(0)
obj:cl_noclipSprintSpeedChanged(498)
obj:cl_noclipKeyboardLayout()
state.menu = menu
obj:cl_noclipCaptureKey()
input = { focused = true, keys = { ["123"] = { 1, true } } }
obj:cl_localPlayerUpdate(0.1)
assert(settings.virtual_key == 123 and settings.azerty)
assert(legacy.speed == 22 and legacy.toggle == 90 and not legacy.azerty)

sm.isHost = false
local guest, global = join(setmetatable({}, { __index = function() error("read world settings") end }), false)
guest:cl_noclipSettings({ multiplayer = true, speed = 77, sprintSpeed = 100, toggle = 86 })
assert(global.baseSpeed == 2 and global.sprintSpeed == 500 and global.toggle == 123 and global.azerty)
assert(not global.flying)
settings.virtual_key = 88
guest:cl_localPlayerUpdate(1.1)
assert(global.toggle == 88 and global.sprintSpeed == 500)
print("Global Noclip settings passed")
