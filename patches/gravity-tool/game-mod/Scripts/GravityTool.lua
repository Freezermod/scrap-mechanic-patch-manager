dofile("$GAME_DATA/Scripts/game/AnimationUtil.lua")
GravityTool = class()

local vec, axis = sm.vec3.new, sm.quat.angleAxis
local UP, RIGHT = vec(0,0,1), vec(1,0,0)
local RANGE = 30
local function conjugate(q)
    return sm.quat.new(-q.x, -q.y, -q.z, q.w)
end
local model = "$CONTENT_DATA/Objects/GravityTool/GravityTool.rend"
local function rig(view)
    return { "$SURVIVAL_DATA/Character/Char_Male/Animations/char_male_" .. view .. "_fertilizer.rend",
             "$SURVIVAL_DATA/Character/Char_Tools/Char_fertilizer/char_fertilizer_" .. view .. "_animlist.rend", model }
end
local fp, tp = rig("fp"), rig("tp")
sm.tool.preloadRenderables(fp)
sm.tool.preloadRenderables(tp)

function GravityTool.client_onEquip(self)
    self.equipped = true
    self.tool:setTpRenderables(tp)
    if self.tool:isLocal() then self.tool:setFpRenderables(fp) end
    for _, name in ipairs({"idle","idleRelaxed","runFwd","runBwd","sprint","jump","jumpUp","jumpDown",
                           "land","landFwd","landBwd","crouchIdle","crouchFwd","crouchBwd"}) do
        self.tool:setMovementAnimation(name, "fertilizer_" .. name:gsub("%u", "_%0"):lower())
    end
    local animations = {
        idle = {"fertilizer_idle", {looping = true}},
        equip = {"fertilizer_pickup", {nextAnimation = "idle"}},
        unequip = {"fertilizer_putdown"}
    }
    self.tp = createTpAnimations(self.tool, animations)
    setTpAnimation(self.tp, "equip", 0)
    if self.tool:isLocal() then
        self.fp = createFpAnimations(self.tool, animations)
        setFpAnimation(self.fp, "equip", 0)
    end
end

function GravityTool.client_onUpdate(self, dt)
    updateTpAnimations(self.tp, self.equipped, dt)
    updateFpAnimations(self.fp, self.equipped, dt)
    if self.beam then self:cl_drawBeam(dt) end
end

function GravityTool.client_onUnequip(self)
    self.equipped = false
    if self.tp then setTpAnimation(self.tp, "unequip", 0.15) end
    if self.fp then setFpAnimation(self.fp, "unequip", 0.15) end
    if self.hold then self:cl_release(false) end
    self:cl_stopBeam()
end

function GravityTool.client_onDestroy(self)
    if self.hold and sm.localPlayer.gravityInput then sm.localPlayer.gravityInput(false, false) end
    self:cl_stopBeam()
end

function GravityTool.cl_stopBeam(self)
    self.beam = nil
    if self.lines then
        for _, e in ipairs(self.lines) do e:destroy() end
        self.lines = nil
    end
end

function GravityTool.cl_beam(self, data)
    self:cl_stopBeam()
    if data.body or data.playerTarget then self.beam = data end
end

local function line(self, i, a, b, width, color)
    local e = self.lines[i]
    if not e then
        e = sm.effect.createEffect("ShapeRenderable")
        e:setParameter("uuid", sm.uuid.new("073f92af-f37e-4aff-96b3-d66284d5081c"))
        e:setParameter("color", sm.color.new(color))
        self.lines[i] = e
    end
    local delta = b - a
    local size = delta:length()
    if size < 0.0001 then e:stop(); return end
    e:setPosition((a + b) * 0.5)
    e:setScale(vec(width, width, size))
    e:setRotation(sm.vec3.getRotation(UP, delta / size))
    if not e:isPlaying() then e:start() end
end

local function emitter(tool)
    if tool:isLocal() and tool:isInFirstPersonView() then
        -- Project the animated attachment onto the viewmodel's field of view.
        -- Start inside the lens so a moving grip cannot expose a gap.
        local camera = sm.camera.getPosition()
        local forward, right, up = sm.camera.getDirection(), sm.camera.getRight(), sm.camera.getUp()
        local bone = tool:getFpBonePos("jnt_fertilizer") - camera
        local scale = math.tan(math.rad(sm.camera.getFov()) * 0.5)
        local x = 0.91 + (bone:dot(right) - 0.075) * 7
        local y = -0.41 + (bone:dot(up) + 0.069) * 7
        return camera + (forward + (right*x + up*y)*scale) * 0.68
    end
    return tool:getTpBonePos("jnt_fertilizer") + tool:getDirection()*0.14 + UP*0.04
end

local function curve(a, b, bend, t)
    return a + (b-a)*t + bend*(4*t*(1-t))
end

function GravityTool.cl_drawBeam(self, dt)
    local beam = self.beam
    local target = beam.body or beam.playerTarget
    if not self.equipped or not target or not sm.exists(target) then self:cl_stopBeam(); return end
    if beam.playerTarget and target == sm.localPlayer.getPlayer().character then
        local tick = sm.game.getCurrentTick()
        if tick >= (beam.poll or 0) then
            beam.poll = tick + 2
            if sm.localPlayer.gravityEscape and sm.localPlayer.gravityEscape() then
                self.network:sendToServer("sv_escape", {})
            end
        end
    end
    local finish = beam.body and target:getCenterOfMassPosition() + target.worldRotation * beam.offset
        or target.worldPosition + beam.offset
    local start = emitter(self.tool)
    local span = finish - start
    local length = span:length()
    if length < 0.01 then return end
    local direction = span / length
    local aim = self.tool:getDirection()
    if self.tool:isLocal() then aim = self.hold and self.hold.direction or sm.localPlayer.getDirection() end
    -- The tangent leads the held object during a flick. Remove the along-ray
    -- error and ease out the remaining deflection as the actual hit catches up.
    local lead = aim * length - span
    if self.tool:isLocal() then
        lead = sm.localPlayer.getRaycastStart() + aim * beam.distance - finish
    end
    local bend = lead - direction * lead:dot(direction)
    bend = bend * math.min(0.36, 0.16 * length / math.max(0.001, bend:length()))
    beam.bend = sm.vec3.lerp(beam.bend or vec(0,0,0), bend, 1 - math.exp(-25*dt))
    beam.t = ((beam.t or 0) + dt*1.6) % 1
    self.lines = self.lines or {}
    local prev = start
    for i = 1, 10 do
        local p = curve(start, finish, beam.bend, i/10)
        line(self, i, prev, p, 0.021, "23e8ffff")
        prev = p
    end
    local pulse = curve(start, finish, beam.bend, beam.t)
    line(self, 11, pulse - direction*0.045, pulse + direction*0.045, 0.035, "c0ffffff")
    line(self, 12, finish - UP*0.035, finish + UP*0.035, 0.07, "90ffffff")
end

-- A grab is tied to the point under the cursor. Store its offset in the
-- body's frame so the point stays under the beam when the body turns.
local function aim()
    return sm.localPlayer.getRaycastStart(), sm.localPlayer.getDirection()
end

local function rayMessage(action)
    local p, d = aim()
    return {action = action, x=p.x, y=p.y, z=p.z, dx=d.x, dy=d.y, dz=d.z}
end

local function clamp(n, low, high)
    return math.max(low, math.min(high, n))
end

local function beginRotation(h)
    h.direction = sm.localPlayer.getDirection()
    h.right = sm.localPlayer.getRight()
    h.base, h.snapped = h.rotation, nil
    h.yaw, h.pitch = 0, 0
end

local function snapAngle(a)
    local step = math.pi / 4
    return math.floor(a / step + 0.5) * step
end

-- Choose a nearby 45 degree grid orientation only on entry. Rounding
-- directly to 90 degrees on every drag would discard the last half-step.
local function nearestSnap(q, right)
    local best, score = nil, -1
    for yaw = 0, 3 do
        for pitch = 0, 1 do
            local turn = axis(yaw * math.pi/4, UP) * axis(pitch * math.pi/4, right)
            local r = turn * sm.quat.round90(conjugate(turn) * q)
            local dot = math.abs(q.x*r.x + q.y*r.y + q.z*r.z + q.w*r.w)
            if dot > score then best, score = r, dot end
        end
    end
    return best
end

local function updateRotation(h)
    local dx, dy = sm.localPlayer.getMouseDelta()
    h.yaw = h.yaw - dx
    h.pitch = h.pitch + dy
    local yaw, pitch, base, right = h.yaw, h.pitch, h.base, h.right
    if h.shift then
        yaw, pitch = snapAngle(yaw), snapAngle(pitch)
        right = math.abs(right.x) > math.abs(right.y)
            and RIGHT * (right.x > 0 and 1 or -1) or vec(0, right.y > 0 and 1 or -1, 0)
        h.snapped = h.snapped or nearestSnap(base, right)
        base = h.snapped
    end
    h.rotation = axis(yaw, UP) * axis(pitch, right) * base
end

-- The standard ToolClass API only delivers primary, secondary, toggle and
-- reload. The local input extension supplies Use + mouse without changing
-- the player's camera, and diverts the wheel only during an active grab.
local function dragInput(h)
    if not sm.localPlayer.gravityInput then return end
    local rotate, shift, wheel = sm.localPlayer.gravityInput(true, not h.player)
    h.depth = clamp((h.depth or 0) + (wheel or 0), -8, 8)
    if rotate then
        if not h.direction or (h.shift and not shift) then beginRotation(h) end
        h.shift = shift
        updateRotation(h)
    else
        h.direction, h.shift = nil, nil
    end
end

-- A client with only the world mod can still turn a creation in steps.
function GravityTool.client_onToggle(self)
    local h = self.hold
    if h and not h.player and not sm.localPlayer.gravityInput then
        h.rotation = axis(math.pi / 4, UP) * h.rotation
    end
    return true
end

local function clearHold(self)
    self.tool:setInteractionTextSuppressed(false)
    if self.hold and sm.localPlayer.gravityInput then sm.localPlayer.gravityInput(false, false) end
    self.hold = nil
    self:cl_stopBeam()
end

function GravityTool.cl_release(self, freeze)
    clearHold(self)
    self.network:sendToServer("sv_action", { action = freeze and "freeze" or "drop" })
end

function GravityTool.cl_notice(self, msg)
    if msg.stop then clearHold(self) end
    if msg.text then sm.gui.displayAlertText(msg.text, 1.5) end
end

function GravityTool.client_onEquippedUpdate(self, primary, secondary)
    local state = sm.tool.interactState
    if primary == state.start and not self.hold then
        local origin, dir = aim()
        local ok, result = sm.physics.raycast(origin, origin + dir * RANGE, sm.localPlayer.getPlayer().character)
        if ok and result.type == "body" and result:getBody():isDynamic() then
            self.hold = { rotation = result:getBody().worldRotation, nextUpdate = 0 }
            self.network:sendToServer("sv_action", rayMessage("grab"))
        elseif ok and result.type == "character" and result:getCharacter():isPlayer() then
            self.hold = {player = true, rotation = sm.quat.identity(), nextUpdate = 0}
            self.network:sendToServer("sv_action", rayMessage("player"))
        else
            sm.gui.displayAlertText("Aim at a loose creation or another player", 1)
        end
    end
    local h = self.hold
    if h then
        if secondary == state.start then
            self:cl_release(not h.player)
        elseif primary ~= state.start and primary ~= state.hold or (sm.gui.hasActiveGui and sm.gui.hasActiveGui()) then
            self:cl_release(false)
        else
            local tick = sm.game.getCurrentTick()
            if not h.player and sm.localPlayer.gravityInput then self.tool:setInteractionTextSuppressed(true) end
            dragInput(h)
            if tick >= h.nextUpdate then
                h.nextUpdate = tick + 2
                local msg = rayMessage("aim")
                local q = h.rotation
                msg.qx, msg.qy, msg.qz, msg.qw = q.x, q.y, q.z, q.w
                msg.depth = h.depth or 0
                h.depth = 0
                if self.beam then
                    self.beam.distance = clamp(self.beam.distance + msg.depth * 0.5, 1.5, RANGE)
                end
                self.network:sendToServer("sv_action", msg)
            end
            local label = sm.localPlayer.gravityInput and "E  Rotate    Shift  Snap 45°" or "Q  Turn 45°"
            sm.gui.setInteractionText("", h.player and "Release to let go" or label .. "    RMB  Freeze")
        end
    end
    return true, true
end

-- Server. Apply impulses at each body's centre of mass. Drive every body of
-- an assembly towards its original pose relative to the selected point.
local function limited(v, max)
    local length = v:length()
    if length > max then return v * (max / length) end
    return v
end

local function movable(body)
    return sm.exists(body) and body:isDynamic() and not body:isOnLift() and body:isLiftable()
end

local function member(body, pivot, inverse)
    local lo, hi = body:getLocalAabb()
    local s = (hi - lo) * 0.25
    local x, y, z = s.x*s.x, s.y*s.y, s.z*s.z
    return {body = body, offset = inverse * (body:getCenterOfMassPosition() - pivot),
        relative = inverse * body.worldRotation, size = vec(y+z,x+z,x+y) / 12,
        mass = body:getMass()}
end

local function steer(part, pos, rotation, gravity)
    local b = part.body
    local delta = pos - b:getCenterOfMassPosition()
    if delta:length() > 45 then return false end
    local linear = limited(delta * 10, 24) - b:getVelocity()
    sm.physics.applyImpulse(b, (limited(linear * 0.43, 4) + gravity) * part.mass, true)
    local inv = conjugate(b.worldRotation)
    local errorQ = inv * rotation
    local angular = vec(errorQ.x, errorQ.y, errorQ.z) * (errorQ.w < 0 and -20 or 20)
    local dv = limited(limited(angular, 5) - inv * b:getAngularVelocity(), 6)
    local i = part.size
    local torque = vec(dv.x*i.x, dv.y*i.y, dv.z*i.z) * (part.mass * 0.32)
    sm.physics.applyTorque(b, b.worldRotation * torque, true)
    return true
end

local function number(v, limit)
    return type(v) == "number" and v >= -limit and v <= limit
end

local function validRay(msg, char)
    if not (number(msg.x, 100000) and number(msg.y, 100000) and number(msg.z, 100000)
        and number(msg.dx, 1.001) and number(msg.dy, 1.001) and number(msg.dz, 1.001)) then return end
    local p, dir = vec(msg.x,msg.y,msg.z), vec(msg.dx,msg.dy,msg.dz)
    if (p - char.worldPosition):length() > 3 or math.abs(dir:length() - 1) > 0.01 then return end
    return p, dir
end

function GravityTool.server_onCreate(self)
    self.pins, self.count = {}, 0
end

function GravityTool.sv_end(self, text)
    self.grab = nil
    self.network:sendToClients("cl_beam", {})
    local player = self.tool:getOwner()
    if text and player and sm.exists(player) then
        self.network:sendToClient(player, "cl_notice", {stop=true, text=text})
    end
end

local function freePlayer(target, owner)
    return target and sm.exists(target) and target ~= owner and target:isPlayer()
        and target:getPlayer() and sm.exists(target:getPlayer())
        and target:getWorld() == owner:getWorld() and not target:isDowned()
        and not target:isTumbling() and not target:getLockingInteractable()
        and not target:isCrouching()
end

function GravityTool.sv_escape(self, _, player)
    local target = self.grab and self.grab.playerTarget
    if target and sm.exists(target) and target:getPlayer() == player then
        self:sv_end("Player released")
    end
end

function GravityTool.sv_action(self, msg, player)
    if player ~= self.tool:getOwner() or type(msg) ~= "table" then return end
    local h = self.grab
    if msg.action == "drop" then self:sv_end(); return end
    local char = player.character
    if not char or not sm.exists(char) then self:sv_end("Released"); return end
    if msg.action == "freeze" then
        if not h or h.playerTarget then self:sv_end(); return end
        if self.count >= 16 then
            self:sv_end("Grab and release a frozen creation first")
            return
        end
        -- Freeze what is visible now, even half way through a fast drag.
        for _, part in ipairs(h.parts) do
            local b = part.body
            if not movable(b) or b:getCreationId() ~= h.id then self:sv_end("Released"); return end
            part.offset = b:getCenterOfMassPosition()
            part.relative = b.worldRotation
        end
        h.position, h.rotation = vec(0,0,0), sm.quat.identity()
        h.character = nil
        self.pins[h.id] = h
        self.count = self.count + 1
        self:sv_end("Frozen")
        return
    end
    local origin, direction = validRay(msg, char)
    if not origin then
        if msg.action == "player" or msg.action == "grab" then self:sv_end("Out of reach") end
        return
    end
    if msg.action == "aim" and h then
        if h.character ~= char then self:sv_end(); return end
        if not (number(msg.qx,1.001) and number(msg.qy,1.001) and number(msg.qz,1.001)
                and number(msg.qw,1.001) and number(msg.depth,8)) then return end
        local len = msg.qx^2 + msg.qy^2 + msg.qz^2 + msg.qw^2
        if math.abs(len - 1) > 0.01 then return end
        local n = math.sqrt(len)
        h.rotation = sm.quat.new(msg.qx/n,msg.qy/n,msg.qz/n,msg.qw/n)
        h.tick = sm.game.getCurrentTick()
        h.distance = clamp(h.distance + msg.depth * 0.5, 1.5, RANGE)
        h.position = origin + direction * h.distance
        return
    end
    if msg.action ~= "grab" and msg.action ~= "player" then return end
    if h then self:sv_end() end
    local hit, result = sm.physics.raycast(origin, origin + direction * RANGE, char)
    if msg.action == "player" then
        local target = hit and result.type == "character" and result:getCharacter()
        if not freePlayer(target, char) or direction:dot(char.direction) < 0.8 then
            self:sv_end("Player unavailable")
            return
        end
        local distance = (result.pointWorld-origin):length()
        local offset = result.pointWorld-target.worldPosition
        self.grab = {playerTarget=target, character=char, position=result.pointWorld,
            offset=offset, distance=distance, tick=sm.game.getCurrentTick()}
        self.network:sendToClients("cl_beam", {playerTarget=target, offset=offset, distance=distance})
        self.network:sendToClient(target:getPlayer(), "cl_notice", {text="Gravity Tool • Crouch to break free"})
        return
    end
    if not hit or result.type ~= "body" then self:sv_end("Aim at a loose creation"); return end
    local body = result:getBody()
    local id = body:getCreationId()
    local bodies = body:getCreationBodies()
    if #bodies > 256 then self:sv_end("Creation too large"); return end
    local pivot = result.pointWorld
    local inverse = conjugate(body.worldRotation)
    local parts = {}
    for _, b in ipairs(bodies) do
        if not movable(b) then self:sv_end("Remove the lift or detach from the ground first"); return end
        parts[#parts+1] = member(b, pivot, inverse)
    end
    if self.pins[id] then
        self.pins[id] = nil
        self.count = self.count - 1
    end
    self.grab = {parts=parts, id=id, tick=sm.game.getCurrentTick(), character=char,
        distance=(pivot-origin):length(), position=pivot, rotation=body.worldRotation}
    self.network:sendToClients("cl_beam", {body=body, distance=self.grab.distance, offset=inverse*(pivot-body:getCenterOfMassPosition())})
end

local function drive(h, gravity)
    if h.playerTarget then
        local target = h.playerTarget
        if not freePlayer(target, h.character) then return false end
        local delta = h.position - h.offset - target.worldPosition
        if delta:length() > 12 then return false end
        local velocity = limited(delta * 8, 12)
        local impulse = limited((velocity - target:getVelocity()) * 0.40, 2.5) + gravity
        sm.physics.applyImpulse(target, impulse * target:getMass(), true)
        return true
    end
    for _, part in ipairs(h.parts) do
        local b = part.body
        if not movable(b) or b:getCreationId() ~= h.id or b:getMass() ~= part.mass then return false end
        if not steer(part, h.position + h.rotation * part.offset, h.rotation * part.relative, gravity) then return false end
    end
    return true
end

function GravityTool.server_onFixedUpdate(self, dt)
    local h = self.grab
    if not h and not next(self.pins) then return end
    local gravity = UP * (sm.physics.getGravity() * dt)
    local owner = self.tool:getOwner()
    if h and (sm.game.getCurrentTick() - h.tick > 20 or not sm.exists(h.character)
            or not owner or not sm.exists(owner) or owner.character ~= h.character
            or h.character:getLockingInteractable() or h.character:isDowned()
            or (h.position - h.character.worldPosition):length() > RANGE+4 or not drive(h,gravity)) then
        self:sv_end("Released")
    end
    for id, pin in pairs(self.pins) do
        if not drive(pin, gravity) then
            self.pins[id] = nil
            self.count = self.count - 1
        end
    end
end
