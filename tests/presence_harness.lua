local h = { files = {}, timers = {}, cancelled = {}, avatars = {}, markers = {}, logs = {}, teleports = {} }
local now, map, address, localCapsuleHalfHeight, localCrouched = 0, "Level02_TheEightPages", 1, 90, false
local function copy(p) return { X = p.X, Y = p.Y, Z = p.Z } end
local function actor(position, rotation)
    return {
        position = copy(position), rotation = rotation, valid = true,
        IsValid = function(self) return self.valid end,
        SetActorHiddenInGame = function() end,
        SetLifeSpan = function() end,
        K2_DestroyActor = function(self) self.valid = false end,
        K2_SetActorLocationAndRotation = function(self, p, r) self.position, self.rotation = copy(p), r end,
    }
end
local gameState = {
    IsValid = function() return true end,
    IsA = function() return true end,
    IsMatchInProgress = function() return true end,
}
local world = {
    IsValid = function() return true end,
    GetFullName = function() return "World /Game/Maps/Slender/" .. map .. "." .. map end,
    GetAddress = function() return address end,
    GameState = gameState,
}
local pawn = {
    IsValid = function() return true end,
    IsA = function() return true end,
    GetWorld = function() return world end,
    K2_GetActorLocation = function() return { X = 0, Y = 0, Z = 100 } end,
    K2_GetActorRotation = function() return { Yaw = 0 } end,
    CapsuleComponent = { GetScaledCapsuleHalfHeight = function() return localCapsuleHalfHeight end },
    bIsCrouched = localCrouched,
    K2_TeleportTo = function(_, position)
        h.teleports[#h.teleports + 1] = copy(position)
        return true
    end,
}
local controller = {
    IsValid = function() return true end,
    SetViewTargetWithBlend = function() end,
    SetControlRotation = function() end,
}
package.loaded.UEHelpers = {
    GetGameplayStatics = function() return { GetRealTimeSeconds = function() return now end } end,
    GetPlayerController = function() return controller end,
}
package.loaded.avatar = {
    spawn = function(_, position, rotation, _, crouched)
        local model = { actor = actor(position, rotation), crouched = crouched }
        h.avatars[#h.avatars + 1] = model
        return model
    end,
    update = function(model, position, rotation, crouched)
        model.crouched = crouched
        model.actor:K2_SetActorLocationAndRotation(position, rotation)
    end,
    destroy = function(model) if model then model.actor:K2_DestroyActor() end end,
    markerPosition = function(model)
        local p = model.actor.position
        return { X = p.X + 3, Y = p.Y + 4, Z = p.Z + (model.crouched and 130 or 180) + 24 }
    end,
}
io.open = function(path, mode)
    if mode == "rb" then
        if not h.files[path] then return end
        return { read = function(_, count) return h.files[path]:sub(1, count) end, close = function() end }
    end
    return {
        write = function(_, contents) h.files[path] = contents end,
        close = function() end,
    }
end
LoopInGameThreadWithDelay = function(delay, callback)
    h.timers[delay] = callback
    return delay
end
CancelDelayedAction = function(id) h.cancelled[id] = true end
local function spawnMarker(_, position, rotation)
    if h.failMarker then return nil, "simulated render failure" end
    local marker = actor(position, rotation)
    h.markers[#h.markers + 1] = marker
    return marker
end
h.follow = require("presence").start("/mailbox", function() return pawn, world end, spawnMarker,
    function(message) h.logs[#h.logs + 1] = message end)
h.receivePose = function(sequence, x, y, z, yaw, chapter, capsuleHalfHeight, crouched)
    h.files["/mailbox/in.pose"] = string.format(
        "SAC2\t%d\t/Game/Maps/Slender/%s\t%.3f\t%.3f\t%.3f\t%.3f\t1\t%.3f\t%d\n",
        sequence, chapter or map, x, y or 0, z or 100, yaw or 0,
        capsuleHalfHeight or 90, crouched and 1 or 0)
end
h.receive = function(sequence, x, yaw, chapter, capsuleHalfHeight, crouched)
    h.receivePose(sequence, x, 0, 100, yaw, chapter, capsuleHalfHeight, crouched)
end
h.writeIncoming = function(packet) h.files["/mailbox/in.pose"] = packet end
h.setLocalCapsule = function(value) localCapsuleHalfHeight = value end
h.setLocalCrouched = function(value)
    localCrouched = value == true or value == 1
    pawn.bIsCrouched = localCrouched
end
h.network = function(at) now = at; if not h.cancelled[100] then h.timers[100]() end end
h.render = function(at) now = at; if not h.cancelled[16] then h.timers[16]() end end
h.changeWorld = function(chapter, newAddress) map, address = chapter, newAddress end
return h
