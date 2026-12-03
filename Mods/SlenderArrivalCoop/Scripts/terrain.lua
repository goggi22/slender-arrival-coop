local terrain = {}
local TRACE_INTERVAL = 0.05
local DISPLACED_TRACE_INTERVAL = 0.016
local MAX_SHIFT_SQUARED = 15 * 15
local MAX_BASE_SHIFT = 5
local MAX_HEIGHT = 80
local MIN_NORMAL_Z = 0.55

local function finite(value)
    return type(value) == "number" and value == value and math.abs(value) < math.huge
end

local function vector(value)
    if value == nil then return end
    local x, y, z = value.X, value.Y, value.Z
    if finite(x) and finite(y) and finite(z) then return { X = x, Y = y, Z = z } end
end

local function surface(point, normal)
    point, normal = vector(point), vector(normal)
    if not point or not normal or normal.Z < MIN_NORMAL_Z then return end
    local length = math.sqrt(normal.X^2 + normal.Y^2 + normal.Z^2)
    if not finite(length) or length == 0 then return end
    normal = { X = normal.X / length, Y = normal.Y / length, Z = normal.Z / length }
    if normal.Z < MIN_NORMAL_Z then return end
    return { point = point, normal = normal }
end

local function project(plane, x, y, baseZ)
    local point, normal = plane.point, plane.normal
    if not vector(point) or not vector(normal) or normal.Z < MIN_NORMAL_Z then return end
    local z = point.Z - ((x - point.X)*normal.X + (y - point.Y)*normal.Y) / normal.Z
    if finite(z) and math.abs(z - baseZ) <= MAX_HEIGHT then return z end
end

local function ignoredActors(actor)
    local ignored = {}
    if actor then ignored[1] = actor end
    local ok, pawn = pcall(function()
        local helpers = require("UEHelpers")
        return helpers.GetPlayer()
    end)
    if ok and pawn and pawn ~= actor then ignored[#ignored + 1] = pawn end
    return ignored
end

local function trace(state, x, y)
    local library = StaticFindObject("/Script/Engine.Default__KismetSystemLibrary")
    if not library then return end
    local hit = {}
    local color = { R = 0, G = 0, B = 0, A = 1 }
    local success = library:LineTraceSingle(state.world,
        { X = x, Y = y, Z = state.feet.Z + 90 },
        { X = x, Y = y, Z = state.feet.Z - 120 },
        0, false, ignoredActors(state.actor), 0, hit, true, color, color, 0)
    if success ~= true then return end
    -- UE4SS aliases packed hit flags; positive travel distinguishes initial overlap.
    local distance, time = hit.Distance, hit.Time
    if distance ~= nil then
        if not finite(distance) or distance <= 0.1 then return end
    elseif not finite(time) or time <= 1e-6 then
        return
    end
    if time ~= nil and (not finite(time) or time <= 1e-6) then return end
    local plane = surface(hit.ImpactPoint, hit.ImpactNormal)
    if plane and math.abs(plane.point.Z - state.feet.Z) <= MAX_HEIGHT then return plane end
end

function terrain.new(world, actor, scale)
    return { world = world, actor = actor, scale = scale == nil and 1 or scale, time = 0, sides = {} }
end

function terrain.update(state, feet, meshYaw, elapsed)
    if finite(elapsed) and elapsed >= 0 then state.time = state.time + elapsed end
    local ok, position = pcall(vector, feet)
    state.feet = ok and position or nil
    state.cosine, state.sine = nil, nil
    if state.feet and finite(meshYaw) and finite(state.scale) and state.scale > 0 then
        local radians = math.rad(meshYaw % 360)
        state.cosine, state.sine = math.cos(radians), math.sin(radians)
    else
        for _, cache in pairs(state.sides) do cache.plane = nil end
    end
    return state
end

local function sample(state, side, target)
    if side ~= "Left" and side ~= "Right" then return end
    target = vector(target)
    if not target or not state.feet or not state.cosine then return end
    local cosine, sine, scale = state.cosine, state.sine, state.scale
    local x = state.feet.X + scale*(target.X*cosine - target.Y*sine)
    local y = state.feet.Y + scale*(target.X*sine + target.Y*cosine)
    if not finite(x) or not finite(y) then return end
    local cache = state.sides[side]
    if not cache then
        cache = { tracedAt = -math.huge }
        state.sides[side] = cache
    end
    local z
    if cache.plane then
        if (x-cache.x)^2 + (y-cache.y)^2 > MAX_SHIFT_SQUARED
            or math.abs(state.feet.Z-cache.baseZ) > MAX_BASE_SHIFT then
            cache.plane, cache.displaced = nil, true
        else
            z = project(cache.plane, x, y, state.feet.Z)
            if not z then cache.plane, cache.displaced = nil, true end
        end
    end
    -- Acceleration and stance changes can move a foot beyond the cached plane before 50 ms.
    local interval = cache.displaced and DISPLACED_TRACE_INTERVAL or TRACE_INTERVAL
    if state.time - cache.tracedAt >= interval - 1e-9 then
        -- Clear before probing so a miss or an optional engine error cannot reuse old ground.
        cache.plane, cache.displaced, z = nil, nil, nil
        cache.tracedAt = state.time
        local ok, plane = pcall(trace, state, x, y)
        if ok and plane then
            z = project(plane, x, y, state.feet.Z)
            if z then
                cache.plane, cache.x, cache.y, cache.baseZ = plane, x, y, state.feet.Z
            end
        end
    end
    if not cache.plane or not z then return end
    local normal = cache.plane.normal
    local componentZ = (z - state.feet.Z) / scale
    if not finite(componentZ) then return end
    return { Z = componentZ, normal = {
        X = normal.X*cosine + normal.Y*sine,
        Y = -normal.X*sine + normal.Y*cosine,
        Z = normal.Z,
    } }
end

function terrain.sample(state, side, targetComponent)
    local ok, result = pcall(sample, state, side, targetComponent)
    if ok then return result end
end

return terrain
