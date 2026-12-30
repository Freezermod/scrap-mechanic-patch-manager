dofile("$GAME_DATA/Scripts/game/AnimationUtil.lua")
GravityTool = class()

local vec, axis = sm.vec3.new, sm.quat.angleAxis
local UP, RIGHT = vec(0,0,1), vec(1,0,0)
-- A physics ray needs a finite endpoint. Trace past the loaded world,
-- then let the first actual collision on the host determine reach.
local RANGE = 16384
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

-- The stock events still attenuate with distance even on a 2D effect.
-- Keep local audio centered on the listener in either camera mode. The
-- short release envelope uses the event's own rolloff along that axis.
local function placeSound(self, sound, fade)
    if self.tool:isLocal() then
        local distance = 36 * fade * fade
        sound:setPosition(sm.camera.getPosition() + sm.camera.getDirection()*distance)
        -- FMOD uses character velocity for the listener. Camera deltas
        -- include interpolation jitter and introduce a pitch wobble.
        local character = sm.localPlayer.getPlayer().character
        if character and sm.exists(character) then sound:setVelocity(character:getVelocity()) end
    else
        sound:setPosition(self.tool:getTpBonePos("jnt_fertilizer"))
    end
end

local function stopSound(self, slot)
    local sound = self[slot]
    if sound then
        sound:stopImmediate()
        sound:destroy()
        self[slot] = nil
    end
end

-- A single short cue can accompany the field without restarting its hum.
-- Re-grabbing during a drop reverses the fade on the existing loop.
local function playSound(self, cue)
    local field = cue == "Field"
    stopSound(self, "feedback")
    if field then
        self.fade = nil
        if self.field then
            placeSound(self, self.field, 0)
            return
        end
    else
        if not self.beam then stopSound(self, "field") end
        self.cue, self.soundAge = cue, 0
    end
    local create = self.tool:isLocal() and sm.effect.createEffect2D or sm.effect.createEffect
    local sound = create("GravityTool - " .. cue)
    self[field and "field" or "feedback"] = sound
    placeSound(self, sound, 0)
    sound:start()
end

local function updateSound(self, dt)
    if self.field then
        if self.fade then self.fade = self.fade + dt end
        local fade = (self.fade or 0) / 0.14
        if fade >= 1 then stopSound(self, "field") else placeSound(self, self.field, fade) end
    end
    if self.feedback then
        self.soundAge = self.soundAge + dt
        local fade = self.cue == "Miss" and (self.soundAge - 0.095) / 0.05
            or (self.soundAge - 0.195) / 0.09
        if fade >= 1 then stopSound(self, "feedback")
        else placeSound(self, self.feedback, math.max(0, fade)) end
    end
end

local function miss(self)
    if not self.equipped or self.beam or self.missTime then return end
    self.missTime = 0
    playSound(self, "Miss")
end

local function updateClaws(self, dt)
    local target = 0
    if self.beam then
        self.phase = (self.phase + dt * 2*math.pi*6.4) % (2*math.pi)
        local wave = math.sin(self.phase)
        target = 0.82 + 0.032*wave
    elseif self.missTime then
        self.missTime = self.missTime + dt
        if self.missTime < 0.13 then
            target = 0.36
        else
            self.missTime = nil
        end
    elseif self.hold then
        -- A slight preload while waiting for a remote host to confirm.
        target = 0.16
    end
    -- The clip is a pose dial. Ease the stroke independently of frame
    -- rate, with a small overtravel on capture and a softer return.
    local state = self.beam and "hold" or self.missTime and "miss" or self.hold and "pending" or "idle"
    if state ~= self.strokeState then
        self.strokeState, self.stroke, self.from = state, 0, self.aperture
    end
    local duration = self.beam and 0.14 or 0.18
    self.stroke = math.min(1, self.stroke + dt/duration)
    local u = self.stroke
    local blend = u*u*(3-2*u)
    local kick = self.beam and 0.12*math.sin(math.pi*u^3) or 0
    self.aperture = math.min(0.999, self.from + (target-self.from)*blend + kick)
    -- Keep the dial independent of vibration and partial strokes on misses.
    self.charge = self.beam and math.min(0.999, self.charge + dt/0.24)
        or math.max(0, self.charge - dt/0.14)
    if self.tool:isLocal() then
        self.tool:updateFpAnimation("gravity_gauge_fp", self.charge, 1, false)
        self.tool:updateFpAnimation("gravity_claws_fp", self.aperture, 1, false)
    end
    self.tool:updateAnimation("gravity_gauge_tp", self.charge, 1)
    self.tool:updateAnimation("gravity_claws_tp", self.aperture, 1)
end

function GravityTool.client_onEquip(self)
    self.equipped = true
    self.phase, self.aperture, self.charge, self.strokeState = 0, 0, 0, nil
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
    if self.equipped then
        updateClaws(self, dt)
        updateSound(self, dt)
    end
end

function GravityTool.client_onUnequip(self)
    self.equipped, self.missTime = false, nil
    stopSound(self, "field")
    stopSound(self, "feedback")
    if self.tp then setTpAnimation(self.tp, "unequip", 0.15) end
    if self.fp then setFpAnimation(self.fp, "unequip", 0.15) end
    if self.hold then self:cl_release(false) end
    self:cl_stopBeam()
end

function GravityTool.client_onDestroy(self)
    self.equipped, self.missTime = false, nil
    stopSound(self, "field")
    stopSound(self, "feedback")
    if self.hold and sm.localPlayer.gravityInput then sm.localPlayer.gravityInput(false, false) end
    self:cl_stopBeam()
end

function GravityTool.cl_stopBeam(self)
    if self.beam and self.field then
        if self.tool:isLocal() and self.equipped then self.fade = 0
        else stopSound(self, "field") end
    end
    self.beam = nil
    if self.lines then
        for _, e in ipairs(self.lines) do e:destroy() end
        self.lines = nil
    end
end

function GravityTool.cl_beam(self, data)
    self:cl_stopBeam()
    if not self.equipped or not (data.body or data.playerTarget) then return end
    -- A short click can be released before the host replies.
    if self.tool:isLocal() and not self.hold then return end
    self.missTime = nil
    self.beam, self.phase = data, 0
    if self.hold then self.hold.confirmed = true end
    playSound(self, "Field")
    if data.unfrozen and self.tool:isLocal() then playSound(self, "Freeze") end
end

-- Project a textured ribbon across the view like the Connect Tool's
-- wires. The Hologram material provides transparency and scene depth.
local function ribbon(self, i, a, b, camera, width)
    local e = self.lines[i]
    if not e then
        e = sm.effect.createEffect("GravityTool - Ribbon")
        e:setParameter("minColor", sm.color.new(0.0, 0.02, 0.3, 0.0))
        e:setParameter("maxColor", sm.color.new(0.03, 0.55, 1.0, 0.75))
        self.lines[i] = e
    end
    local delta = b - a
    local size = delta:length()
    if size < 0.0001 then e:stop(); return end
    local mid = (a+b)*0.5
    local toward = camera - mid
    local tangent = delta / size
    local side = tangent:cross(toward)
    local rot = sm.vec3.getRotation(UP, tangent)
    if side:length() > 0.0001 then
        local initial = rot * RIGHT
        if initial:dot(side) < 0 then side = side * -1 end
        rot = sm.vec3.getRotation(initial, side:normalize()) * rot
    end
    e:setPosition(mid)
    e:setRotation(rot)
    e:setScale(vec(width, 1, size * 1.015))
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
    if length < 0.01 then
        for _, e in ipairs(self.lines or {}) do e:stop() end
        return
    end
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
    local camera = sm.camera.getPosition()
    -- Space samples geometrically in depth. Uniform world steps put most
    -- of a distant beam into its first screen segment and create a kink.
    local near = math.max(0.5, (start-camera):length())
    local ratio = math.max(1, (finish-camera):length()/near)
    local prev = start
    for i = 1, 16 do
        local u = i / 16
        local t = ratio > 1.001 and (ratio^u - 1) / (ratio - 1) or u
        local weight = 4*t*(1-t) / (1 + t*(ratio-1))
        local p = start + span*t + beam.bend*(weight * 1.45)
        local width = math.max(0.032, ((p+prev)*0.5-camera):length() * 0.011)
        local pulse = math.exp(-((beam.t - u)*10)^2)
        ribbon(self, i, prev, p, camera, width * (1 + 0.4*pulse))
        prev = p
    end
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

-- Fine steps close to the player, geometric steps for distant objects.
-- Use the same reversible scale on both peers, including multi-notch events.
local function adjustDistance(distance, steps)
    if steps == 0 then return clamp(distance, 1.5, RANGE) end
    local unit = math.min(distance, 5) * 2 + math.log(math.max(1, distance / 5)) / math.log(1.1)
    unit = unit + steps
    return clamp(unit <= 10 and unit * 0.5 or 5 * 1.1^(unit - 10), 1.5, RANGE)
end

local function beginRotation(h)
    h.direction = sm.localPlayer.getDirection()
    h.yaw, h.pitch, h.gridRight, h.gridUp = 0, 0, nil, nil
end

local function snapAngle(a)
    local step = math.pi / 4
    return math.floor(a / step + 0.5) * step
end

-- The same world grid applies from every viewpoint. Include half steps
-- on either side of a turn, so yaw then pitch and pitch then yaw both
-- preserve their 45-degree corners. round90 supplies all quarter turns.
local FORWARD = vec(0,1,0)
local gridTurns = {}
for _, a in ipairs({UP, RIGHT, FORWARD}) do
    local turn = axis(math.pi/4, a)
    gridTurns[#gridTurns+1] = turn
    for _, b in ipairs({UP, RIGHT, FORWARD}) do
        if a ~= b then gridTurns[#gridTurns+1] = turn * axis(math.pi/4, b) end
    end
end

local function nearestSnap(q)
    local function alignment(r)
        return math.abs(q.x*r.x + q.y*r.y + q.z*r.z + q.w*r.w)
    end
    local best = sm.quat.round90(q)
    local score = alignment(best)
    for _, turn in ipairs(gridTurns) do
        local r = turn * sm.quat.round90(conjugate(turn) * q)
        local dot = alignment(r)
        if dot > score then best, score = r, dot end
    end
    return best
end

local function updateRotation(h)
    local dx, dy = sm.localPlayer.getMouseDelta()
    local right, up = sm.camera.getRight(), sm.camera.getUp()
    local yaw, pitch = -dx, -dy
    if h.shift then
        -- Use the closest signed world axes to screen right and up.
        -- At steep camera angles the second axis can also be horizontal.
        -- Lock the pair until Shift is released.
        if not h.gridRight then
            local xFirst = math.abs(right.x) >= math.abs(right.y)
            local horizontal = xFirst and FORWARD or RIGHT
            h.gridRight = xFirst and RIGHT * (right.x >= 0 and 1 or -1)
                or FORWARD * (right.y >= 0 and 1 or -1)
            local side = horizontal:dot(up)
            h.gridUp = math.abs(up.z) >= math.abs(side) and UP * (up.z >= 0 and 1 or -1)
                or horizontal * (side >= 0 and 1 or -1)
            h.rotation = nearestSnap(h.rotation)
        end
        right, up = h.gridRight, h.gridUp
        h.yaw, h.pitch = h.yaw + yaw, h.pitch + pitch
        yaw, pitch = snapAngle(h.yaw), snapAngle(h.pitch)
        h.yaw, h.pitch = h.yaw - yaw, h.pitch - pitch
    end
    if yaw == 0 and pitch == 0 then return end
    -- Compose in input order. Replaying total yaw after each pitch
    -- would turn the pitch axis with the object.
    local q = axis(pitch, right) * axis(yaw, up) * h.rotation
    if h.shift then q = nearestSnap(q) end
    local norm = math.sqrt(q.x*q.x + q.y*q.y + q.z*q.z + q.w*q.w)
    h.rotation = sm.quat.new(q.x/norm,q.y/norm,q.z/norm,q.w/norm)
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

function GravityTool.client_onReload(self)
    if self.equipped and self.tool:isLocal() then
        self.network:sendToServer("sv_action", {action="unfreezeAll"})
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
    local idle = not self.hold and not self.beam
    if self.equipped and (msg.unfrozen or (idle and msg.frozen)) then
        self.missTime = nil
        playSound(self, "Freeze")
    elseif self.equipped and idle and msg.missed then
        miss(self)
    end
    if msg.stop then
        if self.hold and not self.hold.confirmed then miss(self) end
        clearHold(self)
    end
    if msg.text then sm.gui.displayAlertText(msg.text, 1.5) end
end

function GravityTool.client_onEquippedUpdate(self, primary, secondary)
    local state = sm.tool.interactState
    if secondary == state.start and not self.hold then
        self.network:sendToServer("sv_action", rayMessage("pin"))
        return true, true
    end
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
            miss(self)
            sm.gui.displayAlertText("Aim at a movable body or another player", 1)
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
                h.nextUpdate = tick + (h.player and 2 or 1)
                local msg = rayMessage("aim")
                local q = h.rotation
                msg.qx, msg.qy, msg.qz, msg.qw = q.x, q.y, q.z, q.w
                msg.depth = h.depth or 0
                h.depth = 0
                if self.beam then
                    self.beam.distance = adjustDistance(self.beam.distance, msg.depth)
                end
                self.network:sendToServer("sv_action", msg)
            end
            local label = sm.localPlayer.gravityInput and "E  Rotate    Shift  Snap 45°" or "Q  Turn 45°"
            sm.gui.setInteractionText("", h.player and "Release to let go" or label .. "    RMB  Freeze")
        end
    end
    return true, true
end

-- The ray hit identifies a single rigid body. Bearings, pistons and
-- suspension transmit forces through the game's own solver.
local function limited(v, max)
    local length = v:length()
    if length > max then return v * (max / length) end
    return v
end

local function movable(body)
    return sm.exists(body) and body:isDynamic() and not body:isOnLift() and body:isLiftable()
end

local ZERO = vec(0,0,0)

-- Approximate each welded shape by its own box. A single box around the
-- entire body puts too much mass at the tips of wings and long outriggers.
-- Accumulate the inertia tensor once, in body coordinates, at grab time.
local function inertia(body, center, inv)
    local shapes = body:getShapes()
    local xx, yy, zz, xy, xz, yz, mass = 0,0,0,0,0,0,0
    for _, shape in ipairs(shapes) do
        local m = shape:getMass()
        local r = inv * (shape.worldPosition - center)
        local size = shape:getBoundingBox()
        local d = shape.xAxis * size.x + shape.yAxis * size.y + shape.zAxis * size.z
        xx = xx + m * (r.x*r.x + d.x*d.x/12)
        yy = yy + m * (r.y*r.y + d.y*d.y/12)
        zz = zz + m * (r.z*r.z + d.z*d.z/12)
        xy, xz, yz = xy - m*r.x*r.y, xz - m*r.x*r.z, yz - m*r.y*r.z
        mass = mass + m
    end
    if mass > 0 then
        return vec(yy+zz,xx+zz,xx+yy) / mass, vec(xy,xz,yz) / mass
    end
    return ZERO, ZERO
end

local function heldBody(body, pivot)
    local center, inv = body:getCenterOfMassPosition(), conjugate(body.worldRotation)
    local size, cross = inertia(body, center, inv)
    return {body = body, offset = inv * (pivot - center),
        size = size, cross = cross, mass = body:getMass()}
end

-- Only the selected section gets a target pose. On a heavy chassis, share
-- acceleration with the load so a long consist doesn't act as a lever.
-- Leave two-body joints and mechanisms with a pinned base alone.
local function loadAssist(h, pins)
    local part = h.part
    h.translationOnly, h.neighbour = false, nil
    local bodies = part.body:getCreationBodies()
    if #bodies == 2 then
        local other = bodies[1] == part.body and bodies[2] or bodies[1]
        h.neighbour = other
    end
    if #bodies < 3 then return end
    local mass, largest = 0, 0
    for _, other in ipairs(bodies) do
        if pins[other.id] or not other:isDynamic() then return end
        local m = other:getMass()
        largest = math.max(largest, m)
        mass = mass + m
    end
    if largest > 4 * part.mass then
        -- A small part cannot lift a dominant chassis through a joint.
        -- Share translation, but never use a wheel's spin to turn the chassis.
        if largest < mass * 0.8 then return end
        h.translationOnly = true
    end
    return bodies
end

local STEP = 1 / 40

local function supportLoad(h, center, acceleration, angular, spin, pins, grabbed)
    local body = h.part.body
    local id = body:getCreationId()
    local v, w = body:getVelocity(), body:getAngularVelocity()
    local omega = limited(spin + angular, 7)
    for _, other in ipairs(h.assist) do
        if other ~= body and sm.exists(other) and not pins[other.id] and other ~= grabbed
                and other:getCreationId() == id and other:isDynamic() then
            local dv = acceleration
            if not h.translationOnly then
                local arm = other:getCenterOfMassPosition() - center
                -- Include the tangential and inward acceleration of the turn.
                local turn = angular:cross(arm) + omega:cross(omega:cross(arm)) * STEP
                local slip = other:getVelocity() - v - w:cross(arm)
                dv = dv + limited(turn - slip * 0.18, 20)
            end
            sm.physics.applyImpulse(other, dv * other:getMass(), true)
        end
    end
end

local function steer(h, pos, rotation, gravity, pins, grabbed)
    local part = h.part
    local b = part.body
    local center = b:getCenterOfMassPosition()
    local delta = pos - center
    local v = b:getVelocity()
    local w = b:getAngularVelocity()
    local inv = conjugate(b.worldRotation)
    local errorQ = rotation * inv
    local angle = vec(errorQ.x,errorQ.y,errorQ.z) * (errorQ.w < 0 and -2 or 2)
    -- Cancel persistent sag from attached loads, learning only while
    -- nearly stationary. A collision must not wind up the correction.
    if h.pinned then
        if v:length() < 0.5 and delta:length() < 0.12 then
            part.trim = limited((part.trim or ZERO) + delta * 0.075, 0.12)
        end
        if w:length() < 0.2 and angle:length() < 0.15 then
            part.twist = limited((part.twist or ZERO) + angle * 0.05, 0.15)
        end
        delta = delta + (part.trim or ZERO)
        angle = angle + (part.twist or ZERO)
    end
    -- The same angular sweep covers more metres at long range. Keep the
    -- close grip and constrained joints unchanged, then raise the speed ceiling.
    local far = (h.pinned or h.link) and 0 or clamp((h.distance - 12) / 48, 0, 1)
    local ceiling = (h.pinned or h.assist) and (55 + 40 * far) or (136 + 54 * far)
    local speed = math.min(ceiling, 34 + h.distance * (2 + far))
    -- An impulse takes one simulation step to show up. At low frame
    -- rates several callbacks can also see the exact same body sample.
    -- Advance the prediction instead of stacking identical impulses.
    local same = part.lastV and (part.lastV - v):length() == 0
        and (part.lastW - w):length() == 0 and (part.lastCenter - center):length() == 0
    part.lastV, part.lastW, part.lastCenter = v, w, center
    if same and part.nextV then
        v, w = part.nextV, part.nextW
        delta = delta - v * STEP
        angle = angle - w * STEP
    end
    local predictedV = v + (part.pendingV or ZERO)
    local predictedW = w + (part.pendingW or ZERO)
    -- At distance compensate for most of another tick during a
    -- steady pan. Cut the lead immediately on a stop or reversal.
    if not h.pinned and not h.link then
        local travel = pos - (part.lastTarget or pos)
        if part.travel and travel:dot(part.travel) > 0 then
            local lead = limited(travel, math.min(part.travel:length(), speed * STEP))
            delta = delta + lead * (1 + 0.8 * far)
        end
        part.lastTarget, part.travel = pos, travel
    end
    local targetV = limited((delta - predictedV * STEP) * 20, speed)
    local linear = limited(targetV - predictedV, speed * 0.52) * 0.70
    local targetW = limited((angle - predictedW * STEP) * 16, h.assist and 4.5 or 11)
    -- Let a long train build angular speed over a few ticks. A sudden
    -- angular impulse would demand extreme speed at the far end.
    local angular = limited(targetW - predictedW, h.assist and 1.65 or 7) * 0.54
    if h.pinned and not part.braked then
        -- Brake the momentum already in flight when the click arrived.
        -- Then correct any remaining displacement with the normal spring.
        local momentum = part.lastV + (part.pendingV or ZERO)
        linear = limited(momentum * -1, 68)
        part.braked = true
    end
    part.nextV, part.nextW = predictedV, predictedW
    part.pendingV, part.pendingW = linear, angular
    -- On a two-piece mechanism support the weight and lever arm at
    -- the frozen base only. The free side can still swing on its joint.
    local lift, moment = ZERO, ZERO
    local other = h.neighbour
    if h.pinned and other and sm.exists(other) and other ~= grabbed and not pins[other.id]
            and other:getCreationId() == b:getCreationId() and other:isDynamic() then
        lift = gravity * math.min(other:getMass(), part.mass * 3)
        moment = (other:getCenterOfMassPosition() - center):cross(lift)
    end
    sm.physics.applyImpulse(b, (linear + gravity) * part.mass + lift, true)
    if h.assist then
        supportLoad(h, center, linear + gravity, angular, predictedW, pins, grabbed)
    end
    local i = part.size
    local turn = inv * angular
    local c = part.cross
    local torque = vec(turn.x*i.x + turn.y*c.x + turn.z*c.y,
                       turn.x*c.x + turn.y*i.y + turn.z*c.z,
                       turn.x*c.y + turn.y*c.z + turn.z*i.z) * part.mass
    sm.physics.applyTorque(b, b.worldRotation * torque + moment, true)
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

-- A body with a pinned neighbour has fewer degrees of freedom. Find the
-- direct link once on pickup. Body:getJoints() only lists the A side.
local function pinnedLink(self, body, point)
    if self.count == 0 then return end
    for _, joint in ipairs(body:getCreationJoints()) do
        local a, b = joint:getShapeA(), joint:getShapeB()
        if a and b and sm.exists(a) and sm.exists(b) then
            local other = a.body == body and b.body or (b.body == body and a.body)
            local pin = other and self.pins[other.id]
            local kind = joint:getType()
            if pin and (kind == "bearing" or kind == "piston") then
                return {joint=joint, pin=pin, kind=kind, normal=joint:getWorldRotation()*UP,
                    anchor=joint.worldPosition, point=point, rotation=body.worldRotation,
                    center=body:getCenterOfMassPosition()}
            end
        end
    end
end

local function hingedPose(h)
    local link = h.link
    local n = link.normal
    -- Discard the swing around blocked axes. Keep the twist around the
    -- bearing, plus the signed angle swept by dragging its free end.
    local delta = h.rotation * conjugate(link.rotation)
    local sine = vec(delta.x,delta.y,delta.z):dot(n)
    local angle = 0
    if sine*sine + delta.w*delta.w > 1e-6 then
        angle = 2 * math.atan2(sine, delta.w)
    end
    local a, b = link.point - link.anchor, h.position - link.anchor
    a, b = a - n*a:dot(n), b - n*b:dot(n)
    if a:length() > 0.05 and b:length() > 0.05 then
        angle = angle + math.atan2(n:dot(a:cross(b)), a:dot(b))
    end
    -- Slew a large snap around the arc. Jumping straight to its end
    -- would pull the hinge across the chord and displace the base.
    local remaining = angle - (link.last or 0)
    local diff = math.atan2(math.sin(remaining), math.cos(remaining))
    angle = (link.last or 0) + clamp(diff, -0.12, 0.12)
    link.last = angle
    local turn = axis(angle, n)
    return link.anchor + turn * (link.center - link.anchor), turn * link.rotation
end

local function unpin(self, body)
    if not self.pins[body.id] then return false end
    self.pins[body.id] = nil
    self.count = self.count - 1
    return true
end

-- Both freeze paths pin the host's current pose. A direct pin never
-- starts a grab, broadcasts a beam or pulls the body toward the player.
local function freezeBody(self, player, h)
    local body = h.part.body
    local text, frozen
    if self.count >= 16 then
        text = "Unfreeze a body first, or use Reload to unfreeze all"
    else
        h.position, h.rotation = body:getCenterOfMassPosition(), body.worldRotation
        h.part.offset = ZERO
        h.character, h.link, h.pinned = nil, nil, true
        self.pins[body.id] = h
        self.count = self.count + 1
        text, frozen = "Frozen", true
    end
    if self.grab == h then self:sv_end() end
    self.network:sendToClient(player, "cl_notice", {text=text, frozen=frozen})
end

function GravityTool.sv_action(self, msg, player)
    if player ~= self.tool:getOwner() or type(msg) ~= "table" then return end
    local h = self.grab
    if msg.action == "drop" then self:sv_end(); return end
    local char = player.character
    if not char or not sm.exists(char) then self:sv_end("Released"); return end
    if msg.action == "unfreezeAll" then
        if self.count == 0 then return end
        local count = self.count
        self.pins, self.count = {}, 0
        -- A grabbed bearing or piston can now move with its former base.
        if h and h.part then
            h.link = nil
            if movable(h.part.body) then h.assist = loadAssist(h, self.pins) end
        end
        local text = count == 1 and "Unfrozen" or ("Unfroze " .. count .. " bodies")
        self.network:sendToClient(player, "cl_notice", {text=text, unfrozen=true})
        return
    end
    if msg.action == "freeze" then
        if not h or h.playerTarget then self:sv_end(); return end
        local body = h.part.body
        if not movable(body) or body:getMass() ~= h.part.mass then self:sv_end("Released"); return end
        return freezeBody(self, player, h)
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
        h.distance = adjustDistance(h.distance, msg.depth)
        h.position = origin + direction * h.distance
        return
    end
    local pin = msg.action == "pin"
    if pin and (h or char:isDowned() or char:getLockingInteractable()) then return end
    if not pin and msg.action ~= "grab" and msg.action ~= "player" then return end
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
    local body = hit and result.type == "body" and result:getBody()
    if not body or not movable(body) then
        local text = "Aim at a movable body off the lift"
        if pin then self.network:sendToClient(player, "cl_notice", {text=text, missed=true})
        else self:sv_end(text) end
        return
    end
    local wasPinned = unpin(self, body)
    if pin and wasPinned then
        self.network:sendToClient(player, "cl_notice", {text="Unfrozen", unfrozen=true})
        return
    end
    if pin then
        local center = body:getCenterOfMassPosition()
        local direct = {part=heldBody(body,center), distance=(result.pointWorld-origin):length()}
        direct.assist = loadAssist(direct, self.pins)
        return freezeBody(self, player, direct)
    end
    local pivot = result.pointWorld
    self.grab = {part=heldBody(body,pivot), link=pinnedLink(self,body,pivot),
        tick=sm.game.getCurrentTick(), character=char,
        distance=(pivot-origin):length(), position=pivot, rotation=body.worldRotation}
    self.grab.assist = loadAssist(self.grab, self.pins)
    self.network:sendToClients("cl_beam", {body=body, distance=self.grab.distance,
        offset=self.grab.part.offset, unfrozen=wasPinned})
end

local function drive(h, gravity, pins, grabbed)
    if h.playerTarget then
        local target = h.playerTarget
        if not freePlayer(target, h.character) then return false end
        local delta = h.position - h.offset - target.worldPosition
        local velocity = limited(delta * 8, 12)
        local impulse = limited((velocity - target:getVelocity()) * 0.40, 2.5) + gravity
        sm.physics.applyImpulse(target, impulse * target:getMass(), true)
        return true
    end
    local part = h.part
    if not movable(part.body) or part.body:getMass() ~= part.mass then return false end
    local link = h.link
    if link then
        local base = link.pin.part.body
        if not sm.exists(link.joint) or not sm.exists(base) or pins[base.id] ~= link.pin then
            return false
        end
        if link.kind == "bearing" then
            local pos, rot = hingedPose(h)
            return steer(h, pos, rot, gravity)
        end
        -- A piston can only slide. Limit how far ahead we pull, so a
        -- powered or fully extended piston does not lever its base loose.
        local center = part.body:getCenterOfMassPosition()
        local extension = (h.position - link.point + link.center - center):dot(link.normal)
        local pos = center + link.normal * clamp(extension, -0.015, 0.015)
        return steer(h, pos, link.rotation, gravity)
    end
    return steer(h, h.position - h.rotation * part.offset, h.rotation, gravity, pins, grabbed)
end

function GravityTool.server_onFixedUpdate(self, dt)
    local h = self.grab
    if not h and not next(self.pins) then return end
    local gravity = UP * (sm.physics.getGravity() * dt)
    local owner = self.tool:getOwner()
    if h and (sm.game.getCurrentTick() - h.tick > 20 or not sm.exists(h.character)
            or not owner or not sm.exists(owner) or owner.character ~= h.character
            or h.character:getLockingInteractable() or h.character:isDowned()
            or (h.position - h.character.worldPosition):length() > RANGE+4 or not drive(h, gravity, self.pins)) then
        self:sv_end("Released")
    end
    local grabbed = self.grab and self.grab.part and self.grab.part.body
    for id, pin in pairs(self.pins) do
        if not drive(pin, gravity, self.pins, grabbed) then
            self.pins[id] = nil
            self.count = self.count - 1
        end
    end
end
