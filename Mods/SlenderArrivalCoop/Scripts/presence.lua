local ue = require("UEHelpers")
local avatar = require("avatar")
local presence = {}
local MAX_PACKET_BYTES = 256
local UPDATE_MS = 100
local PEER_TIMEOUT_TICKS = 15
local SPAWN_TIMEOUT_TICKS = 300

local function readPose(path)
    local file = io.open(path, "rb")
    if not file then return end
    local packet = file:read(MAX_PACKET_BYTES + 1)
    file:close()
    if not packet or #packet > MAX_PACKET_BYTES then return end

    local map, x, y, z, yaw, active = packet:match("^SAC2\t%d+\t(/Game/Maps/Slender/[%w_]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([01])\n$")
    if not map then
        map, x, y, z = packet:match("^SAC1\t%d+\t(/Game/Maps/Slender/[%w_]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\n$")
    end
    x, y, z = tonumber(x), tonumber(y), tonumber(z)
    yaw = tonumber(yaw)
    if map and x and y and z and math.abs(x) <= 1e7 and math.abs(y) <= 1e7 and math.abs(z) <= 1e7 then
        return packet, map, { X = x, Y = y, Z = z }, yaw and math.abs(yaw) <= 360 and yaw, active == "1"
    end
end

local function matchInProgress(gameState)
    return gameState and gameState:IsValid() and gameState:IsA("/Script/ProjectX.ProjectXGameState")
        and gameState:IsMatchInProgress()
end

function presence.start(directory, getPlayerAndWorld, spawnMarker, log)
    local outgoing = directory .. "/out.pose"
    local incoming = directory .. "/in.pose"
    local sequence = 0
    local lastPacket
    local peerMarker, peerWorld
    local peerAvatar, avatarFailed
    local peerOutfit = os.getenv("SLENDER_COOP_ROLE") == "host" and "guest" or "host"
    local idleTicks = 0
    local openFailed = false
    local pendingSpawn

    local function clearPeer()
        avatar.destroy(peerAvatar)
        peerAvatar = nil
        if peerMarker and peerMarker:IsValid() then
            peerMarker:SetActorHiddenInGame(true)
            peerMarker:K2_DestroyActor()
        end
        peerMarker, peerWorld = nil, nil
    end

    local function followHost(pawn, map, gameState, active, anchor, yaw)
        if not pendingSpawn then return end
        if map ~= pendingSpawn.map then
            if pendingSpawn.entered then pendingSpawn = nil end
            return
        end
        pendingSpawn.entered = true
        pendingSpawn.remaining = pendingSpawn.remaining - 1
        if pendingSpawn.remaining <= 0 then
            log("Shared spawn timed out; using the local spawn.")
            pendingSpawn = nil
            return
        end
        if not anchor or not yaw then return end

        local controller = ue.GetPlayerController()
        if not controller:IsValid() then return end
        if not active then
            if not pendingSpawn.started and gameState and gameState:IsValid() and gameState:IsInWarmUp() then
                controller:StartMatch()
                pendingSpawn.started = true
            end
            return
        end

        local rotation = { Pitch = 0, Yaw = yaw, Roll = 0 }
        if pawn:K2_TeleportTo(anchor, rotation) then
            controller:SetViewTargetWithBlend(pawn, 0, 0, 0, true)
            controller:SetControlRotation(rotation)
            local camera = controller.PlayerCameraManager
            if camera and camera:IsValid() then camera:StopCameraFade() end
            pendingSpawn = nil
            log("Guest spawned at the host position in " .. map .. ".")
        end
    end

    local function update()
        local packet, peerMap, spot, peerYaw, peerActive = readPose(incoming)
        local fresh = packet and packet ~= lastPacket
        if fresh then lastPacket = packet end

        local pawn, world = getPlayerAndWorld(true)
        local map = world and world:GetFullName():match("^World (/Game/Maps/Slender/[%w_]+)%.")
        if not map or not pawn:IsA("/Script/Engine.Character") then
            clearPeer()
            return
        end

        local worldAddress = world:GetAddress()
        if peerMarker and (peerWorld ~= worldAddress or not peerMarker:IsValid()) then clearPeer() end
        if fresh and peerMap ~= map then clearPeer() end

        local gameState = world.GameState
        local active = matchInProgress(gameState)
        local anchor = fresh and peerMap == map and peerActive and spot or nil
        followHost(pawn, map, gameState, active, anchor, peerYaw)

        local position = pawn:K2_GetActorLocation()
        local file = io.open(outgoing, "wb")
        if file then
            sequence = sequence + 1
            local yaw = pawn:K2_GetActorRotation().Yaw
            file:write(string.format("SAC2\t%d\t%s\t%.3f\t%.3f\t%.3f\t%.3f\t%d\n",
                sequence, map, position.X, position.Y, position.Z, yaw, active and 1 or 0))
            file:close()
            openFailed = false
        elseif not openFailed then
            log("Could not write pose in " .. directory)
            openFailed = true
        end

        if not fresh then
            if peerMarker then
                idleTicks = idleTicks + 1
                if idleTicks >= PEER_TIMEOUT_TICKS then
                    clearPeer()
                    log("Peer marker removed after timeout.")
                end
            end
            return
        end
        idleTicks = 0
        if peerMap ~= map then return end

        if not avatarFailed then
            local ok, failure = pcall(function()
                local feet = { X = spot.X, Y = spot.Y, Z = spot.Z - pawn.CapsuleComponent:GetScaledCapsuleHalfHeight() }
                local facing = { Pitch = 0, Yaw = peerYaw or 0, Roll = 0 }
                if peerAvatar and peerAvatar.actor:IsValid() then
                    avatar.update(peerAvatar, feet, facing)
                else
                    local model, reason = avatar.spawn(world, feet, facing, peerOutfit)
                    if not model then error(reason) end
                    peerAvatar = model
                    log("Peer avatar spawned in " .. map .. ".")
                end
            end)
            if not ok then
                avatar.destroy(peerAvatar)
                peerAvatar, avatarFailed = nil, true
                log("Peer avatar unavailable: " .. tostring(failure))
            end
        end

        spot.Z = spot.Z + 110
        local yaw = math.deg(math.atan(position.Y - spot.Y, position.X - spot.X))
        local rotation = { Pitch = 0, Yaw = yaw, Roll = 0 }
        if peerMarker then
            peerMarker:K2_SetActorLocationAndRotation(spot, rotation, false, {}, true)
        else
            local failure
            peerMarker, failure = spawnMarker(world, spot, rotation, "COOP PEER", peerAvatar and 18 or 32)
            if not peerMarker then error(failure) end
            peerWorld = worldAddress
            log(string.format("Peer marker spawned in %s at (%.2f, %.2f, %.2f)", map, spot.X, spot.Y, spot.Z))
        end
        -- The timer above also handles a paused world, where lifespan does not advance.
        peerMarker:SetLifeSpan(3)
    end

    local timer
    timer = LoopInGameThreadWithDelay(UPDATE_MS, function()
        local ok, failure = pcall(update)
        if not ok then
            CancelDelayedAction(timer)
            pendingSpawn = nil
            log("Presence sync stopped: " .. tostring(failure))
            clearPeer()
        end
    end)
    log("Presence sync enabled for " .. directory)
    return function(map)
        pendingSpawn = { map = map, remaining = SPAWN_TIMEOUT_TICKS }
    end
end

return presence
