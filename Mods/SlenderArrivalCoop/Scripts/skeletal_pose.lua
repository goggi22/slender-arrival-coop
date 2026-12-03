local pose = {}
local COMPONENT_SPACE = 1
local JOINTS = {
    "Hips", "Spine2", "head", "LeftArm", "LeftForeArm", "RightArm", "RightForeArm",
    "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot",
}
local CONTACTS = { "LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase" }
local SIDES = { "Left", "Right" }
-- Stride distances were calibrated at this mesh scale; targets use component units.
local BASE_MESH_SCALE = 1.75

local function vector(x, y, z) return { X = x, Y = y, Z = z } end
local function subtract(a, b) return vector(a.X - b.X, a.Y - b.Y, a.Z - b.Z) end
local function addScaled(a, b, scale) return vector(a.X + b.X * scale, a.Y + b.Y * scale, a.Z + b.Z * scale) end
local function dot(a, b) return a.X * b.X + a.Y * b.Y + a.Z * b.Z end
local function cross(a, b) return vector(a.Y*b.Z-a.Z*b.Y, a.Z*b.X-a.X*b.Z, a.X*b.Y-a.Y*b.X) end
local function length(a) return math.sqrt(dot(a, a)) end
local function clamp(value, low, high) return math.max(low, math.min(high, value)) end
local function stepExtent(crouched) return math.pi * (crouched and 16 or 23) / (2 * BASE_MESH_SCALE) end

local function location(state, key)
    local p = state.mesh:GetBoneLocationByName(state.bones[key], COMPONENT_SPACE)
    return vector(p.X, p.Y, p.Z)
end

local function rotationBetween(a, b)
    local magnitude = length(a) * length(b)
    if magnitude < 1e-8 then return { Pitch = 0, Yaw = 0, Roll = 0 } end
    local x, y, z = a.Y * b.Z - a.Z * b.Y, a.Z * b.X - a.X * b.Z, a.X * b.Y - a.Y * b.X
    local w = magnitude + dot(a, b)
    if w < magnitude * 1e-8 then
        x, y, z, w = 0, -a.Z, a.Y, 0
        if y * y + z * z < 1e-8 then x, y, z = -a.Y, a.X, 0 end
    end
    local norm = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    return {
        Pitch = math.deg(math.asin(clamp(2 * (z * x - w * y), -1, 1))),
        Yaw = math.deg(math.atan(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))),
        Roll = math.deg(math.atan(-2 * (w * x + y * z), 1 - 2 * (x * x + y * y))),
    }
end

local function groundHeight(state)
    local height = math.huge
    for _, key in ipairs(CONTACTS) do
        local point = state.mesh:GetBoneLocationByName(state.bones[key], COMPONENT_SPACE)
        height = math.min(height, point.Z)
    end
    return height
end

function pose.bind(mesh, strideScale, surface)
    local bones = {}
    for index = 0, mesh:GetNumBones() - 1 do
        local bone = mesh:GetBoneName(index)
        bones[bone:ToString()] = bone
    end
    for _, keys in ipairs({ JOINTS, CONTACTS }) do
        for _, key in ipairs(keys) do assert(bones[key], "Kate pose is missing bone " .. key) end
    end
    local hips = mesh:GetBoneLocationByName(bones.Hips, COMPONENT_SPACE)
    local state = {
        mesh = mesh, bones = bones, phase = 0, weight = 0, idleFor = 0,
        strideScale = strideScale or 1,
        surface = surface,
        hips = { X = hips.X, Y = hips.Y, Z = hips.Z },
        math = StaticFindObject("/Script/Engine.Default__KismetMathLibrary"),
    }
    state.ground = groundHeight(state)
    state.legs, state.direction = {}, vector(0, -1, 0)
    state.standingDrop, state.crouchDrop = 0, 0
    for _, side in ipairs(SIDES) do
        local hip, knee, foot = location(state, side .. "UpLeg"), location(state, side .. "Leg"), location(state, side .. "Foot")
        local upper, lower = length(subtract(knee, hip)), length(subtract(foot, knee))
        assert(upper > 0.01 and lower > 0.01, "Kate has a degenerate leg")
        local r = mesh:GetBoneRotationByName(bones[side .. "Foot"], COMPONENT_SPACE)
        state.legs[side] = { upper = upper, lower = lower, foot = foot,
            sole = subtract(location(state, side .. "ToeBase"), foot),
            rotation = { Pitch = r.Pitch, Yaw = r.Yaw, Roll = r.Roll } }
        local extent = stepExtent(false)
        local horizontal = math.sqrt((foot.X - hip.X)^2 + (foot.Y - hip.Y)^2) + extent
        local height = hip.Z - foot.Z
        local reach = (upper + lower) * 0.98
        state.standingDrop = math.max(state.standingDrop, height - math.sqrt(math.max(1, reach * reach - horizontal * horizontal)))
        state.crouchDrop = math.max(state.crouchDrop, height * 0.32)
    end
    state.sideExtent = math.abs(state.legs.Right.foot.X - state.legs.Left.foot.X) * 0.4
    return state
end

local function rotate(state, key, roll, pitch)
    pitch = pitch or 0
    if math.abs(roll) < 0.001 and math.abs(pitch) < 0.001 then return end
    local bone = state.bones[key]
    local current = state.mesh:GetBoneRotationByName(bone, COMPONENT_SPACE)
    local rotation = state.math:ComposeRotators(current, { Pitch = pitch, Yaw = 0, Roll = roll })
    state.mesh:SetBoneRotationByName(bone, rotation, COMPONENT_SPACE)
end

local function aim(state, joint, endpoint, target)
    local origin = location(state, joint)
    local delta = rotationBetween(subtract(location(state, endpoint), origin), subtract(target, origin))
    local current = state.mesh:GetBoneRotationByName(state.bones[joint], COMPONENT_SPACE)
    state.mesh:SetBoneRotationByName(state.bones[joint], state.math:ComposeRotators(current, delta), COMPONENT_SPACE)
end

local function placeFoot(state, side, target)
    local leg = state.legs[side]
    local footRotation = target.rotation or leg.rotation
    local hip = location(state, side .. "UpLeg")
    local offset = subtract(target, hip)
    local distance = length(offset)
    local axis = addScaled(vector(0, 0, 0), offset, 1 / math.max(distance, 1e-8))
    distance = clamp(distance, math.abs(leg.upper - leg.lower) + 0.001, leg.upper + leg.lower - 0.001)
    target = addScaled(hip, axis, distance)
    local along = (leg.upper^2 - leg.lower^2 + distance^2) / (2 * distance)
    local bend = math.sqrt(math.max(0, leg.upper^2 - along^2))
    -- Knees bend toward Kate's -Y forward axis even when she walks backward.
    local pole = addScaled(vector(0, -1, 0), axis, axis.Y)
    if length(pole) < 1e-5 then pole = vector(0, 0, 1) end
    local knee = addScaled(addScaled(hip, axis, along), pole, bend / length(pole))
    aim(state, side .. "UpLeg", side .. "Leg", knee)
    aim(state, side .. "Leg", side .. "Foot", target)
    state.mesh:SetBoneRotationByName(state.bones[side .. "Foot"], footRotation, COMPONENT_SPACE)
end

local function strideFactor(state, crouched)
    local extent = stepExtent(crouched)
    return math.min(1, state.sideExtent / (extent * math.max(1e-5, math.abs(state.direction.X))))
end

local function footTarget(state, side, cycle, crouched)
    local extent = stepExtent(crouched) * strideFactor(state, crouched)
    local offset, lift
    if cycle < 0.5 then
        -- Linear stance cancels the actor's travel, keeping the planted foot still.
        offset, lift = extent * (1 - 4 * cycle), 0
    else
        local swing = (cycle - 0.5) * 2 * math.pi
        offset, lift = -extent * math.cos(swing), (crouched and 3.5 or 6) * math.sin(swing)^2
    end
    local target = addScaled(state.legs[side].foot, state.direction, offset * state.weight)
    target.Z = target.Z + lift * state.weight
    return target
end

local function rotateVectorBetween(value, from, to)
    local axis = cross(from, to)
    local first = cross(axis, value)
    return addScaled(addScaled(value, first, 1), cross(axis, first), 1 / (1 + dot(from, to)))
end

local function conformFoot(state, side, target)
    local up, leg = vector(0, 0, 1), state.legs[side]
    local ok, surface = pcall(state.surface or function() end, side, target)
    local normal = ok and type(surface) == "table" and surface.normal
    local valid = type(normal) == "table" and type(surface.Z) == "number" and surface.Z == surface.Z
        and math.abs(surface.Z) < 10000 and type(normal.X) == "number" and type(normal.Y) == "number"
        and type(normal.Z) == "number" and length(normal) > 0.5 and length(normal) < 2
    if valid then normal = addScaled(vector(0, 0, 0), normal, 1 / length(normal)) end
    valid = valid and normal.Z >= 0.55
    local previousNormal = target.normal or up
    normal = valid and normal or up
    local sole = rotateVectorBetween(target.sole or leg.sole, previousNormal, normal)
    local rotation = state.math:ComposeRotators(target.rotation or leg.rotation, rotationBetween(previousNormal, normal))
    target.rotation = { Pitch = rotation.Pitch, Yaw = rotation.Yaw, Roll = rotation.Roll }
    target.sole, target.normal = sole, normal
    if valid then
        local lift = target.Z - leg.foot.Z
        target.Z = surface.Z - dot(normal, sole) / normal.Z + lift
        return { Z = surface.Z, normal = normal, X = target.X, Y = target.Y }
    end
end

local function surfaceCorrection(state, planes)
    local correction = -math.huge
    for _, side in ipairs(SIDES) do
        local plane = planes[side] or { X = 0, Y = 0, Z = state.ground, normal = vector(0, 0, 1) }
        for _, suffix in ipairs({ "Foot", "ToeBase" }) do
            local point = location(state, side .. suffix)
            local normal = plane.normal
            local floor = plane.Z - (normal.X*(point.X-plane.X) + normal.Y*(point.Y-plane.Y)) / normal.Z
            correction = math.max(correction, floor - point.Z)
        end
    end
    return correction
end

function pose.update(state, distance, crouched, elapsed, direction, yawChange)
    elapsed = math.max(0, math.min(elapsed or 1 / 60, 0.25))
    local moving = distance > 0.01 and distance < 1000
    local settled = state.moving == false and state.weight == 0
    local changedStance = state.crouched ~= nil and state.crouched ~= crouched
    if changedStance or distance >= 1000 then
        state.phase, state.weight, state.idleFor = 0, 0, 1
        state.planted = nil
    end
    if moving then
        if direction then
            local magnitude = math.sqrt(direction.X^2 + direction.Y^2)
            if magnitude > 1e-5 then
                local angle = math.atan(direction.Y, direction.X)
                if state.weight > 0 then
                    local previous = math.atan(state.direction.Y, state.direction.X)
                    local turn = (angle - previous + math.pi) % (2 * math.pi) - math.pi
                    angle = previous + turn * (1 - math.exp(-elapsed / 0.08))
                end
                state.direction = vector(math.cos(angle), math.sin(angle), 0)
            end
        end
        state.phase = (state.phase + distance / ((crouched and 16 or 23) * state.strideScale * strideFactor(state, crouched))) % (2 * math.pi)
        state.weight = math.min(1, state.weight + elapsed / 0.12)
        state.idleFor = 0
    else
        local previousIdle = state.idleFor
        state.idleFor = state.idleFor + elapsed
        local fadeElapsed = math.max(0, state.idleFor - 0.12) - math.max(0, previousIdle - 0.12)
        state.weight = math.max(0, state.weight - fadeElapsed / 0.12)
    end
    if not moving and state.weight == 0 and settled and not changedStance then
        if not state.surface then return end
        state.surfaceIdleFor = (state.surfaceIdleFor or 0) + elapsed
        if state.surfaceIdleFor < 0.05 then return end
        elapsed, state.surfaceIdleFor = state.surfaceIdleFor, 0
    end
    for _, key in ipairs(JOINTS) do state.mesh:ResetBoneTransformByName(state.bones[key]) end

    local swing = math.sin(state.phase) * state.weight
    rotate(state, "Spine2", crouched and -16 or 4 * state.direction.Y * state.weight, -3 * state.direction.X * state.weight)
    rotate(state, "head", crouched and 12 or -4 * state.direction.Y * state.weight, 3 * state.direction.X * state.weight)
    local drop = crouched and state.crouchDrop or state.standingDrop * state.weight
    local targets, planted, planes = {}, {}, {}
    for index, side in ipairs(SIDES) do
        local cycle = (state.phase / (2 * math.pi) + (index - 1) * 0.5) % 1
        local target = footTarget(state, side, cycle, crouched)
        if cycle < 0.5 and state.weight == 1 then
            local previous = state.planted and state.planted[side]
            local footRotation = state.legs[side].rotation
            if previous then
                local turn = math.rad(-(yawChange or 0))
                local cosine, sine = math.cos(turn), math.sin(turn)
                local raw = direction or state.direction
                local magnitude = math.sqrt(raw.X^2 + raw.Y^2)
                local travel = distance / (BASE_MESH_SCALE * state.strideScale * math.max(magnitude, 1e-8))
                target = vector(previous.X * cosine - previous.Y * sine - raw.X * travel,
                    previous.X * sine + previous.Y * cosine - raw.Y * travel, target.Z)
                footRotation = state.math:ComposeRotators(previous.rotation,
                    { Pitch = 0, Yaw = -(yawChange or 0), Roll = 0 })
                if previous.normal then
                    target.normal = vector(previous.normal.X*cosine-previous.normal.Y*sine,
                        previous.normal.X*sine+previous.normal.Y*cosine, previous.normal.Z)
                    target.sole = vector(previous.sole.X*cosine-previous.sole.Y*sine,
                        previous.sole.X*sine+previous.sole.Y*cosine, previous.sole.Z)
                end
            end
            target.rotation = footRotation
            planted[side] = target
        end
        if state.surface then planes[side] = conformFoot(state, side, target) end
        targets[side] = target
    end
    local onSurface = planes.Left ~= nil or planes.Right ~= nil
    -- A turn can put the anchored foot farther from its hip than a straight step.
    for _, side in ipairs(SIDES) do
        local leg, target = state.legs[side], targets[side]
        local hip = location(state, side .. "UpLeg")
        local horizontal = (target.X-hip.X)^2 + (target.Y-hip.Y)^2
        local reach = (leg.upper + leg.lower) * 0.98
        if crouched or state.weight > 0 or onSurface then
            drop = math.max(drop, hip.Z - target.Z - math.sqrt(math.max(1, reach^2-horizontal)))
        end
    end
    state.mesh:SetBoneLocationByName(state.bones.Hips, vector(state.hips.X, state.hips.Y, state.hips.Z - drop), COMPONENT_SPACE)
    for index, side in ipairs(SIDES) do
        if crouched or state.weight > 0 or onSurface then placeFoot(state, side, targets[side]) end
        local step = swing * (index == 1 and 1 or -1)
        rotate(state, side .. "Arm", 18 * step * state.direction.Y + (crouched and 20 or 0), -8 * step * state.direction.X)
        rotate(state, side .. "ForeArm", crouched and 25 or 12 * state.weight)
    end

    -- Keep the supporting foot at its reference height as the knees bend.
    local correction = onSurface and surfaceCorrection(state, planes) or state.ground - groundHeight(state)
    local hips = location(state, "Hips")
    state.mesh:SetBoneLocationByName(state.bones.Hips, vector(hips.X, hips.Y, hips.Z + correction), COMPONENT_SPACE)
    state.planted = planted
    state.moving, state.crouched = moving, crouched
end

return pose
