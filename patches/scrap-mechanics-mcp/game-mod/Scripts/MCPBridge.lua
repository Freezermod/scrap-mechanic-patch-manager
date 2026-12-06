MCPBridge = class()
MCPBridgeSlots = MCPBridgeSlots or {}

local slots = MCPBridgeSlots
local directory = "$CONTENT_DATA/.blueprint-editor-"
local enabled = directory .. "enabled.json"
local bridgeUuid = "6638106e-14c2-4f8c-8366-cd4b10d08d4b"
local gateUuid = "9f0f56e8-2c31-4d83-996c-d00a9b296c3f"
local gateModes = { "AND", "OR", "XOR", "NAND", "NOR", "XNOR" }
local maxNumber = 9999
local maxNameBytes = 80
local maxBatchBlocks = 256
local gridScale = 4
local gridAxes = { "x", "y", "z" }

local function mailbox(number, kind)
    return directory .. "bridge-" .. number .. "-" .. kind .. ".json"
end

local function vector(value)
    return { x = value.x, y = value.y, z = value.z }
end

local function paintColor(color)
    assert(type(color) == "string" and #color == 6 and color:match("^%x+$"),
           "Use a six-digit RGB paint color.")
    return sm.color.new(tonumber(color .. "ff", 16))
end

local function boundsBetween(a, b)
    local bounds = { min = {}, max = {} }
    for _, axis in ipairs(gridAxes) do
        bounds.min[axis] = math.min(a[axis], b[axis])
        bounds.max[axis] = math.max(a[axis], b[axis])
    end
    return bounds
end

local function shapeBounds(shape)
    local size = shape.isBlock and shape:getBoundingBox() * gridScale
                 or sm.item.getShapeSize(shape.shapeUuid)
    local corner = shape.localPosition
    local opposite = corner + shape.xAxis * size.x + shape.yAxis * size.y + shape.zAxis * size.z
    return boundsBetween(corner, opposite)
end

local function slotTaken(number)
    local bridge = slots[number]
    if bridge and not sm.exists(bridge.shape) then
        slots[number] = nil
        return false
    end
    return bridge ~= nil
end

local function freeNumber()
    for number = 1, maxNumber do
        if not slotTaken(number) then return number end
    end
end

local function validNumber(number)
    return type(number) == "number" and number % 1 == 0 and number >= 1 and number <= maxNumber
end

local function describeShape(shape, bodies)
    local result = {
        shape_id = shape.id, uuid = tostring(shape.shapeUuid), color = tostring(shape.color),
        local_position = vector(shape.localPosition), world_position = vector(shape.worldPosition),
        is_block = shape.isBlock, grid_bounds = shapeBounds(shape)
    }
    local interactable = shape.interactable
    if interactable then
        local children = {}
        for _, child in ipairs(interactable:getChildren()) do
            if bodies[child.shape.body.id] then
                children[#children + 1] = { id = child.id, body_id = child.shape.body.id }
            end
        end
        result.interactable = {
            id = interactable.id, type = interactable:getType(), active = interactable.active,
            outgoing = children, max_parents = interactable:getMaxParentCount(),
            input_type = interactable:getConnectionInputType(),
            output_type = interactable:getConnectionOutputType()
        }
        if result.interactable.type == "scripted" then
            result.interactable.max_children = interactable:getMaxChildCount()
        end
        if result.uuid == gateUuid and interactable.getMcpGateMode then
            local mode = interactable:getMcpGateMode()
            if mode then result.interactable.settings = { mode = gateModes[mode + 1] } end
        end
    end
    return result
end

local function creationBodies(anchor)
    local bodies = { [anchor.id] = anchor }
    for _, body in ipairs(anchor:getCreationBodies()) do
        bodies[body.id] = body
    end
    return bodies
end

local function requireBody(bodies, id)
    local body = bodies[id]
    assert(body, "That body is outside this bridge's creation. Inspect the creation again.")
    return body
end

local function findInteractable(body, id)
    for _, interactable in ipairs(body:getInteractables()) do
        if interactable.id == id then return interactable end
    end
    error("That interactable is no longer on the selected body.")
end

local function findShape(body, id)
    for _, shape in ipairs(body:getShapes()) do
        if shape.id == id then return shape end
    end
    error("That part is no longer on the selected body.")
end

local function editWire(parent, child, action)
    assert(action == "connect" or action == "disconnect", "Unknown wire action.")
    assert(parent.id ~= child.id, "Cannot wire an interactable to itself.")
    local connected = false
    for _, existing in ipairs(parent:getChildren()) do
        if existing.id == child.id then
            connected = true
            break
        end
    end
    local desired = action == "connect"
    if connected ~= desired then
        if desired then
            assert(parent:connect(child), "The game rejected the connection.")
        else
            assert(parent:disconnect(child), "The game rejected the disconnection.")
        end
    end
    return { changed = connected ~= desired, connected = desired }
end

local function gateModeIndex(mode)
    for index, label in ipairs(gateModes) do
        if label == mode then return index - 1 end
    end
    error("Select AND, OR, XOR, NAND, NOR, or XNOR.")
end

local function editGate(shape, mode)
    assert(tostring(shape.shapeUuid) == gateUuid, "Select a vanilla logic gate.")
    local gate = shape.interactable
    assert(gate and gate.setMcpGateMode, "Update Scrap Mechanics MCP in Patch Manager using the game installation path.")
    local previous = gate:getMcpGateMode()
    local changed = gate:setMcpGateMode(mode)
    assert(changed ~= nil, "The game rejected the gate mode.")
    return { changed = changed, previous_mode = gateModes[previous + 1], mode = gateModes[mode + 1] }
end

local function coordinates(value)
    assert(type(value) == "table" and #value == 3, "Expected three integer coordinates.")
    for _, component in ipairs(value) do
        assert(type(component) == "number" and component % 1 == 0, "Expected integer coordinates.")
    end
    return sm.vec3.new(value[1], value[2], value[3])
end

local function partAxes(args)
    local z, x = coordinates(args.z_axis), coordinates(args.x_axis)
    assert(z:length() == 1 and x:length() == 1 and z:dot(x) == 0,
           "Part axes must be perpendicular unit grid vectors.")
    return z, x
end

local function blockContact(a, b)
    local touchingAxes = 0
    for _, axis in ipairs(gridAxes) do
        local overlap = math.min(a.max[axis], b.max[axis]) - math.max(a.min[axis], b.min[axis])
        if overlap < 0 then return nil end
        if overlap == 0 then touchingAxes = touchingAxes + 1 end
    end
    if touchingAxes == 0 then return "overlap" end
    if touchingAxes == 1 then return "face" end
end

local function containsBounds(outer, inner)
    for _, axis in ipairs(gridAxes) do
        if outer.min[axis] > inner.min[axis] or outer.max[axis] < inner.max[axis] then return false end
    end
    return true
end

local function expandGroup(group, blocks, visited)
    for _, index in ipairs(group) do
        for _, neighbor in ipairs(blocks[index].neighbors) do
            if not visited[neighbor] then
                visited[neighbor] = true
                group[#group + 1] = neighbor
            end
        end
    end
end

local function planBlocks(body, requested)
    assert(type(requested) == "table" and #requested >= 1 and #requested <= maxBatchBlocks,
           "Provide 1 to " .. maxBatchBlocks .. " blocks.")
    local existing = {}
    for _, shape in ipairs(body:getShapes()) do
        existing[#existing + 1] = { id = shape.id, bounds = shapeBounds(shape) }
    end

    local blocks, attached, groups, visited = {}, {}, {}, {}
    for i, entry in ipairs(requested) do
        local uuid = sm.uuid.new(entry.uuid)
        assert(sm.item.isBlock(uuid), "Block " .. i .. " must use a block UUID.")
        local position = coordinates(entry.position)
        local size = coordinates(entry.size or { 1, 1, 1 })
        assert(size.x > 0 and size.y > 0 and size.z > 0, "Block " .. i .. " has a nonpositive size.")
        local bounds = boundsBetween(position, position + size)
        local block = { uuid = uuid, position = position, size = size, bounds = bounds, neighbors = {} }

        for _, shape in ipairs(existing) do
            local contact = blockContact(bounds, shape.bounds)
            assert(contact ~= "overlap", "Block " .. i .. " overlaps existing shape " .. shape.id .. ".")
            if contact == "face" and not visited[i] then
                visited[i] = true
                attached[#attached + 1] = i
            end
        end
        for j, other in ipairs(blocks) do
            local contact = blockContact(bounds, other.bounds)
            assert(contact ~= "overlap", "Blocks " .. j .. " and " .. i .. " overlap.")
            if contact == "face" then
                block.neighbors[#block.neighbors + 1] = j
                other.neighbors[#other.neighbors + 1] = i
            end
        end
        blocks[i] = block
    end

    expandGroup(attached, blocks, visited)
    for index in ipairs(blocks) do
        if not visited[index] then
            local group = { index }
            visited[index] = true
            expandGroup(group, blocks, visited)
            groups[#groups + 1] = group
        end
    end
    return { blocks = blocks, attached = attached, groups = groups }
end

local function beginBlockPlacement(body, requested)
    local plan = planBlocks(body, requested)
    local placement = { body = body, plan = plan, shapes = {}, imported = {} }
    local origin, rotation = body:transformPoint(sm.vec3.zero()), body.worldRotation
    local static = body:isStatic()
    local world = body:getWorld()
    local ok, err = pcall(function()
        for _, index in ipairs(plan.attached) do
            local block = plan.blocks[index]
            local shape = body:createBlock(block.uuid, block.size, block.position, true)
            assert(shape and sm.exists(shape), "The game rejected block " .. index .. ".")
            placement.shapes[index] = shape
        end

        for _, group in ipairs(plan.groups) do
            local children = {}
            for _, index in ipairs(group) do
                local block = plan.blocks[index]
                local color = sm.item.getShapeDefaultColor(block.uuid)
                children[#children + 1] = {
                    shapeId = tostring(block.uuid), pos = vector(block.position), bounds = vector(block.size),
                    xaxis = 1, zaxis = 3, color = tostring(color):sub(1, 6)
                }
            end
            -- Import the entire island in one update, so gravity cannot split it during assembly.
            local blueprint = {
                version = 4, bodies = {{
                    type = static and 1 or nil, childs = children,
                    transform = {
                        pos = vector(origin),
                        rot = { x = rotation.x, y = rotation.y, z = rotation.z, w = rotation.w }
                    }
                }}
            }
            local created = sm.creation.importFromString(world, sm.json.writeJsonString(blueprint),
                                                         sm.vec3.zero(), sm.quat.identity(), true)
            assert(created and #created == 1, "The game could not create a disconnected block group.")
            placement.imported[#placement.imported + 1] = created[1]
        end
    end)
    if not ok then placement.error = err end
    return placement
end

local function prepareBatch(bodies, args, nativeGateSettings)
    assert(type(args.operations) == "table" and #args.operations > 0 and #args.operations <= 2048,
           "Provide 1 to 2048 operations.")
    local batch = { actions = {}, results = {}, placed = {}, nextIndex = 1 }
    local names, occupied, identifiers = {}, {}, {}
    local placeCount = 0

    local function target(reference, controller)
        if type(reference) == "string" then
            assert(names[reference], "Unknown or invalid earlier placement " .. reference .. ".")
            return reference
        end
        assert(type(reference) == "table", "Provide a part name or live identifiers.")
        local body = requireBody(bodies, reference.body_id)
        if not identifiers[body.id] then
            local cached = { shapes = {}, interactables = {} }
            for _, shape in ipairs(body:getShapes()) do
                cached.shapes[shape.id] = shape
                if shape.interactable then cached.interactables[shape.interactable.id] = shape end
            end
            identifiers[body.id] = cached
        end
        local cached = identifiers[body.id]
        local shape
        if controller then shape = cached.interactables[reference.interactable_id]
        else shape = cached.shapes[reference.shape_id] end
        assert(shape, "That " .. (controller and "interactable" or "part") .. " is no longer on the selected body.")
        return shape
    end

    local function prepare(op)
        if op.op == "place_part" then
            assert(type(op.name) == "string" and #op.name <= 80 and op.name:match("^[%w_.%-]+$"),
                   "Use a part name containing letters, digits, dots, underscores, or hyphens.")
            assert(not names[op.name], "Duplicate part name " .. op.name .. ".")
            assert(placeCount < 256, "A batch can place up to 256 parts.")
            local body = requireBody(bodies, op.body_id)
            local uuid = sm.uuid.new(op.shape_uuid)
            assert(tostring(uuid) ~= bridgeUuid, "Place bridge parts by hand.")
            assert(sm.item.isPart(uuid), "Use a part UUID. Use live_place_blocks for blocks.")
            local pos = coordinates(op.position)
            local z, x = partAxes(op)
            local size = sm.item.getShapeSize(uuid)
            local bbox = boundsBetween(pos, pos + x * size.x + z:cross(x) * size.y + z * size.z)
            local boxes = occupied[body.id]
            if not boxes then
                boxes = {}
                for _, shape in ipairs(body:getShapes()) do
                    boxes[#boxes + 1] = { label = "shape " .. shape.id, bounds = shapeBounds(shape) }
                end
                occupied[body.id] = boxes
            end
            for _, box in ipairs(boxes) do
                assert(blockContact(bbox, box.bounds) ~= "overlap", "Placement overlaps " .. box.label .. ".")
            end
            boxes[#boxes + 1] = { label = op.name, bounds = bbox }
            names[op.name] = tostring(uuid)
            placeCount = placeCount + 1
            return { op = op.op, name = op.name, body = body, uuid = uuid, position = pos, z = z, x = x }
        elseif op.op == "wire" then
            assert(op.action == "connect" or op.action == "disconnect", "Unknown wire action.")
            local parent, child = target(op.parent, true), target(op.child, true)
            assert(parent ~= child, "Cannot wire an interactable to itself.")
            return { op = op.op, parent = parent, child = child, action = op.action }
        elseif op.op == "paint" then
            return { op = op.op, target = target(op.target, false), color = paintColor(op.color) }
        elseif op.op == "set_gate_mode" then
            assert(nativeGateSettings, "Update Scrap Mechanics MCP in Patch Manager using the game installation path.")
            local gate = target(op.target, true)
            local uuid = type(gate) == "string" and names[gate] or tostring(gate.shapeUuid)
            assert(uuid == gateUuid, "Select a vanilla logic gate.")
            return { op = op.op, target = gate, mode = gateModeIndex(op.mode) }
        end
        error("Unknown batch operation.")
    end

    for i, op in ipairs(args.operations) do
        local ok, value = pcall(prepare, op)
        batch.results[i] = { index = i, op = type(op) == "table" and op.op or "invalid", ok = ok }
        if type(op) == "table" then batch.results[i].name = op.name end
        if ok then batch.actions[i] = value else batch.results[i].error = tostring(value) end
    end
    return batch
end

local function runBatchEdit(batch, op, bodies, anchor)
    local function getShape(reference)
        local shape = reference
        if type(reference) == "string" then
            shape = batch.placed[reference]
            assert(shape, "Placement " .. reference .. " did not succeed.")
        end
        assert(sm.exists(shape) and bodies[shape.body.id], "The referenced part is no longer on this creation.")
        return shape
    end
    if op.op == "place_part" then
        local body = op.body
        if body == batch.anchor then body = anchor end
        assert(sm.exists(body) and bodies[body.id], "The target body is no longer on this creation.")
        local shape = body:createPart(op.uuid, op.position, op.z, op.x, false)
        assert(shape and sm.exists(shape), "The game rejected placement on this body.")
        return shape
    elseif op.op == "wire" then
        local parent, child = getShape(op.parent).interactable, getShape(op.child).interactable
        assert(parent and child, "Both wire endpoints must be interactable parts.")
        return editWire(parent, child, op.action)
    elseif op.op == "set_gate_mode" then
        return editGate(getShape(op.target), op.mode)
    end
    local shape = getShape(op.target)
    shape:setColor(op.color)
    return { shape_id = shape.id, color = tostring(op.color) }
end

local function run(self, operation, args)
    local anchor = self.shape.body
    local bodies = creationBodies(anchor)
    if operation == "place" or operation == "place_blocks" or operation == "edit_batch" then
        for _, bridge in pairs(slots) do
            if bridge ~= self and (bridge.pendingPlacement or bridge.pendingBatch) and sm.exists(bridge.shape) then
                assert(not bodies[bridge.shape.body.id],
                       "Another bridge is placing blocks on this creation. Inspect it before retrying.")
            end
        end
    end

    if operation == "bodies" then
        local result = {}
        for _, body in pairs(bodies) do
            result[#result + 1] = {
                id = body.id, position = vector(body.worldPosition),
                shapes = #body:getShapes(), is_bridge_body = body.id == anchor.id
            }
        end
        table.sort(result, function(a, b) return a.id < b.id end)
        return { bridge = self.number, session = self.session, bodies = result }
    elseif operation == "inspect" then
        local body = requireBody(bodies, args.body_id)
        local shapes = {}
        for _, shape in ipairs(body:getShapes()) do
            shapes[#shapes + 1] = describeShape(shape, bodies)
        end
        return { bridge = self.number, session = self.session, body_id = body.id, shapes = shapes }
    elseif operation == "edit_batch" then
        local batch = prepareBatch(bodies, args, self.interactable.setMcpGateMode ~= nil)
        if args.dry_run then return { dry_run = true, operations = batch.results } end
        batch.anchor = anchor
        return batch
    elseif operation == "wire" then
        local parent = findInteractable(requireBody(bodies, args.parent_body), args.parent_id)
        local child = findInteractable(requireBody(bodies, args.child_body), args.child_id)
        return editWire(parent, child, args.action)
    end

    local body = requireBody(bodies, args.body_id)
    if operation == "place_blocks" then
        return beginBlockPlacement(body, args.blocks)
    elseif operation == "set_gate_mode" then
        return editGate(findInteractable(body, args.interactable_id).shape, gateModeIndex(args.mode))
    elseif operation == "paint" or operation == "remove" then
        local shape = findShape(body, args.shape_id)
        if operation == "paint" then
            shape:setColor(paintColor(args.color))
            return { shape = describeShape(shape, bodies) }
        end
        assert(tostring(shape.shapeUuid) ~= bridgeUuid, "Remove bridge parts by hand.")
        shape:destroyShape()
        return { removed = args.shape_id }
    elseif operation == "place" then
        if args.size then return beginBlockPlacement(body, { args }) end
        local uuid = sm.uuid.new(args.uuid)
        assert(tostring(uuid) ~= bridgeUuid, "Place bridge parts by hand.")
        local localPosition = coordinates(args.position)
        local z, x = partAxes(args)
        local shape = body:createPart(uuid, localPosition, z, x, false)
        assert(shape and sm.exists(shape), "The game rejected placement on this body.")
        return { shapes = { shape }, imported = {} }
    end
    error("Unknown operation.")
end

local function release(self)
    if self.number and slots[self.number] == self then
        slots[self.number] = nil
        sm.json.save({ protocol = 2, connected = false }, mailbox(self.number, "status"))
    end
end

local function updateIdentity(self)
    if self.number then
        self.storage:save({ number = self.number, name = self.name })
    end
    self.network:setClientData({ number = self.number or 0, name = self.name })
    self.nextHeartbeat = 0
end

local function assign(self, number)
    release(self)
    self.number = number
    self.session = tostring(sm.uuid.new())
    self.lastRequest = nil
    if number then slots[number] = self end
    updateIdentity(self)
end

function MCPBridge.server_onCreate(self)
    local saved = self.storage:load()
    local number = type(saved) == "table" and saved.number or nil
    local name = type(saved) == "table" and saved.name or ""
    if not validNumber(number) or slotTaken(number) then number = freeNumber() end
    self.name = type(name) == "string" and name or ""
    self.nextPoll = 0
    assign(self, number)
end

function MCPBridge.server_onDestroy(self)
    release(self)
end

function MCPBridge.server_onUnload(self)
    release(self)
end

function MCPBridge.sv_setName(self, request, player)
    if type(request) ~= "table" or type(request.text) ~= "string" then return end
    local name = request.text:match("^%s*(.-)%s*$")
    local errorMessage
    if #name > maxNameBytes or name:find("%c") then
        errorMessage = "Use a shorter name without control characters"
    else
        self.name = name
        updateIdentity(self)
    end
    self.network:sendToClient(player, "cl_nameResult", {
        number = self.number or 0, name = self.name, message = errorMessage, ok = not errorMessage
    })
end

local function respond(self, id, success, result)
    local response = { id = id, session = self.session, ok = success }
    if success then response.result = result else response.error = tostring(result) end
    sm.json.save(response, mailbox(self.number, "response"))
end

local function placedOnBody(placement, bodies)
    if sm.exists(placement.body) and bodies[placement.body.id] then return placement.body end
    for _, shape in pairs(placement.shapes) do
        if sm.exists(shape) and bodies[shape.body.id] then return shape.body end
    end
end

local function blockResults(body, indices, blocks, bodies)
    local shapes = {}
    if body and sm.exists(body) then
        for _, shape in ipairs(body:getShapes()) do
            if shape.isBlock then shapes[#shapes + 1] = { shape = shape, bounds = shapeBounds(shape) } end
        end
    end

    -- Scrap Mechanic can merge neighboring blocks of the same material and color.
    local entries, missing = {}, {}
    for _, index in ipairs(indices) do
        local block = blocks[index]
        local found
        for _, candidate in ipairs(shapes) do
            if candidate.shape.shapeUuid == block.uuid and containsBounds(candidate.bounds, block.bounds) then
                found = candidate.shape
                break
            end
        end
        if found then
            entries[#entries + 1] = { index = index, shape = describeShape(found, bodies) }
        else
            missing[#missing + 1] = index
        end
    end
    return entries, missing
end

local function placementResult(placement, bodies, final)
    local plan = placement.plan
    if not plan then
        local shape = placement.shapes[1]
        if sm.exists(shape) and bodies[shape.body.id] then
            return { shape = describeShape(shape, bodies), attached = true }
        end
        return nil
    end

    local attached, unconfirmed = blockResults(placedOnBody(placement, bodies), plan.attached, plan.blocks, bodies)
    local disconnected = {}
    for i, group in ipairs(plan.groups) do
        local body = placement.imported[i]
        if body and (not sm.exists(body) or bodies[body.id]) then body = nil end
        local entries, missing = blockResults(body, group, plan.blocks, bodies)
        for _, index in ipairs(missing) do unconfirmed[#unconfirmed + 1] = index end
        if #entries > 0 then disconnected[#disconnected + 1] = { body_id = body.id, blocks = entries } end
    end
    if #unconfirmed > 0 and not final then return nil end
    table.sort(attached, function(a, b) return a.index < b.index end)
    table.sort(unconfirmed)
    if placement.operation == "place" then
        if attached[1] then return { shape = attached[1].shape, attached = true } end
        if disconnected[1] then
            return { shape = disconnected[1].blocks[1].shape,
                     attached = false, body_id = disconnected[1].body_id }
        end
        return nil
    end
    return { attached = attached, disconnected = disconnected, unconfirmed = unconfirmed, error = placement.error }
end

local function finishPlacement(self, tick)
    local pending = self.pendingPlacement
    if not pending then return true end
    local final = pending.error ~= nil or tick >= pending.deadline
    local success, result = pcall(placementResult, pending, creationBodies(self.shape.body), final)
    if success and not result and not final then return false end
    self.pendingPlacement = nil
    if success and result then
        respond(self, pending.id, true, result)
    else
        if not pending.plan then
            local shape = pending.shapes[1]
            if sm.exists(shape) then shape:destroyShape() end
        end
        respond(self, pending.id, false, pending.error or (not success and tostring(result))
                or (pending.plan and "The game did not confirm placement. Inspect the creation before retrying."
                    or "The part did not attach to this creation."))
    end
    return true
end

local function advanceBatch(self, tick)
    local batch = self.pendingBatch
    if not batch then return true end
    local anchor = self.shape.body
    local bodies = creationBodies(anchor)
    if batch.waiting then
        local waiting = batch.waiting
        local result = batch.results[waiting.index]
        local shape = waiting.shape
        if sm.exists(shape) and bodies[shape.body.id] then
            local ok, value = pcall(describeShape, shape, bodies)
            batch.placed[result.name] = shape
            result.result = { body_id = shape.body.id }
            if ok then result.result.shape = value
            else
                result.result.shape = { shape_id = shape.id }
                result.result.inspection_error = tostring(value)
            end
        elseif sm.exists(shape) and tick < waiting.deadline then
            return false
        else
            if sm.exists(shape) then shape:destroyShape() end
            result.ok, result.error = false, "The part did not attach to this creation."
        end
        batch.waiting = nil
    end

    for _ = 1, 64 do
        local i = batch.nextIndex
        local result = batch.results[i]
        if not result then
            self.pendingBatch = nil
            respond(self, batch.id, true, { dry_run = false, operations = batch.results })
            return true
        end
        batch.nextIndex = i + 1
        local op = batch.actions[i]
        if op then
            local ok, value = pcall(runBatchEdit, batch, op, bodies, anchor)
            result.ok = ok
            if not ok then
                result.error = tostring(value)
            elseif op.op == "place_part" then
                batch.waiting = { index = i, shape = value, deadline = tick + 20 }
                return false
            else
                result.result = value
            end
        end
    end
    return false
end

function MCPBridge.server_onFixedUpdate(self)
    local tick = sm.game.getCurrentTick()
    if tick < self.nextPoll or not self.number or slots[self.number] ~= self then return end
    self.nextPoll = tick + 4
    if not sm.json.fileExists(enabled) then
        if self.pendingPlacement then finishPlacement(self, math.huge) end
        self.pendingBatch = nil
        self.session = nil
        self.lastRequest = nil
        self.nextHeartbeat = 0
        return
    end
    if not self.session then self.session = tostring(sm.uuid.new()) end

    if tick >= self.nextHeartbeat then
        local body = self.shape.body
        sm.json.save({
            protocol = 2, connected = true, bridge = self.number, name = self.name, session = self.session,
            body_id = body.id, shape_id = self.shape.id, position = vector(self.shape.worldPosition),
            world_id = body:getWorld().id, tick = tick, native_gate_settings = self.interactable.setMcpGateMode ~= nil
        }, mailbox(self.number, "status"))
        self.nextHeartbeat = tick + 40
    end

    if not finishPlacement(self, tick) or not advanceBatch(self, tick) then return end
    local requestFile = mailbox(self.number, "request")
    if not sm.json.fileExists(requestFile) then return end
    local read, request = pcall(sm.json.open, requestFile)
    if not read or type(request) ~= "table" or request.session ~= self.session
        or request.bridge ~= self.number or type(request.id) ~= "string"
        or request.id == self.lastRequest then return end

    self.lastRequest = request.id
    local success, result = pcall(run, self, request.operation, request.args)
    if success and (request.operation == "place" or request.operation == "place_blocks") then
        result.id, result.operation, result.deadline = request.id, request.operation, tick + 20
        self.pendingPlacement = result
    elseif success and request.operation == "edit_batch" and not result.dry_run then
        result.id = request.id
        self.pendingBatch = result
        advanceBatch(self, tick)
    else
        respond(self, request.id, success, result)
    end
end

local function bridgeTitle(number)
    return number and number > 0 and ("MCP Bridge " .. number) or "MCP Bridge"
end

function MCPBridge.client_onClientDataUpdate(self, data)
    self.clNumber = data.number
    self.clName = data.name
end

function MCPBridge.client_canInteract(self)
    sm.gui.setCenterIcon("Use")
    local label = self.clName and self.clName ~= "" and self.clName:gsub("#", "##") or bridgeTitle(self.clNumber)
    sm.gui.setInteractionText("", sm.gui.getKeyBinding("Use", true), label)
    return true
end

function MCPBridge.client_onInteract(self, character, pressed)
    if not pressed then return end
    if not self.menu then
        self.menu = sm.gui.createGuiFromLayout("$GAME_DATA/Gui/Layouts/PopUp/PopUp_TextInput.layout")
        self.menu:setTextChangedCallback("Input", "cl_numberChanged")
        self.menu:setTextAcceptedCallback("Input", "cl_numberAccepted")
        self.menu:setButtonCallback("Ok", "cl_applyNumber")
        self.menu:setButtonCallback("Cancel", "cl_closeMenu")
    end
    local number = self.clNumber or 0
    self.pendingIdentity = self.clName or ""
    self.menu:setText("Title", bridgeTitle(number))
    self.menu:setText("Input", self.pendingIdentity)
    self.menu:setText("Ok", "Apply")
    self.menu:open()
end

function MCPBridge.cl_numberChanged(self, widget, text)
    self.pendingIdentity = text
end

function MCPBridge.cl_numberAccepted(self, widget, text)
    self.pendingIdentity = text
    self:cl_applyNumber()
end

function MCPBridge.cl_applyNumber(self)
    self.network:sendToServer("sv_setName", { text = self.pendingIdentity })
end

function MCPBridge.cl_closeMenu(self)
    self.menu:close()
end

function MCPBridge.cl_nameResult(self, data)
    self.clNumber = data.number
    self.clName = data.name
    if not self.menu or not self.menu:isActive() then return end
    if data.ok then
        self.pendingIdentity = data.name or ""
        self.menu:setText("Input", self.pendingIdentity)
        self.menu:setText("Title", bridgeTitle(data.number))
    else
        self.menu:setText("Title", data.message)
    end
end

function MCPBridge.client_onDestroy(self)
    if self.menu then self.menu:destroy() end
end
