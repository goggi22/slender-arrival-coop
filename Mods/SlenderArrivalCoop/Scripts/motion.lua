local motion = {}
local BUFFER_SECONDS = 0.1
local RESET_GAP_SECONDS = 0.5
local TELEPORT_DISTANCE_SQUARED = 1000 * 1000
local MAX_SNAPSHOTS = 32
local DEFAULT_CAPSULE_HALF_HEIGHT = 160

local function copyPosition(position)
    return { X = position.X, Y = position.Y, Z = position.Z }
end

local function sampledPosition(snapshot)
    local position = copyPosition(snapshot.position)
    position.CapsuleHalfHeight = snapshot.capsuleHalfHeight
    position.Crouched = snapshot.crouched
    return position
end

local function normalizeYaw(yaw)
    return (yaw + 180) % 360 - 180
end

function motion.new()
    return { snapshots = {} }
end

function motion.push(state, position, yaw, now, capsuleHalfHeight, crouched)
    local snapshots = state.snapshots
    local previous = snapshots[#snapshots]
    if previous then
        local dx, dy, dz = position.X - previous.position.X, position.Y - previous.position.Y, position.Z - previous.position.Z
        if now < previous.at or now - previous.at >= RESET_GAP_SECONDS
            or dx * dx + dy * dy + dz * dz >= TELEPORT_DISTANCE_SQUARED then
            snapshots = {}
            state.snapshots = snapshots
        end
    end
    local snapshot = {
        position = copyPosition(position),
        yaw = normalizeYaw(yaw or (previous and previous.yaw) or 0),
        capsuleHalfHeight = capsuleHalfHeight or (previous and previous.capsuleHalfHeight) or DEFAULT_CAPSULE_HALF_HEIGHT,
        crouched = crouched == true or crouched == 1,
        at = now,
    }
    if #snapshots > 0 and snapshots[#snapshots].at == now then
        snapshots[#snapshots] = snapshot
    else
        snapshots[#snapshots + 1] = snapshot
    end
    if #snapshots > MAX_SNAPSHOTS then table.remove(snapshots, 1) end
end

function motion.sample(state, now)
    local snapshots = state.snapshots
    if #snapshots == 0 then return end
    local at = now - BUFFER_SECONDS
    while #snapshots > 2 and snapshots[2].at <= at do table.remove(snapshots, 1) end
    local first, last = snapshots[1], snapshots[#snapshots]
    if at <= first.at then
        return sampledPosition(first), first.yaw
    end
    if at >= last.at then
        return sampledPosition(last), last.yaw
    end

    for i = 1, #snapshots - 1 do
        local a, b = snapshots[i], snapshots[i + 1]
        if at <= b.at then
            local alpha = (at - a.at) / (b.at - a.at)
            local position = {
                X = a.position.X + (b.position.X - a.position.X) * alpha,
                Y = a.position.Y + (b.position.Y - a.position.Y) * alpha,
                Z = a.position.Z + (b.position.Z - a.position.Z) * alpha,
            }
            local yaw = a.yaw + normalizeYaw(b.yaw - a.yaw) * alpha
            local capsuleHalfHeight = a.capsuleHalfHeight
                + (b.capsuleHalfHeight - a.capsuleHalfHeight) * alpha
            local crouched = a.crouched
            if alpha >= 0.5 - 1e-6 then crouched = b.crouched end
            position.CapsuleHalfHeight = capsuleHalfHeight
            position.Crouched = crouched
            return position, normalizeYaw(yaw)
        end
    end
end

return motion
