local ue = require("UEHelpers")
local avatar = require("avatar")
local motion = require("motion")
local presence = {}
local MAX_PACKET_BYTES = 256
local UPDATE_MS = 100
local RENDER_MS = 16
local PEER_TIMEOUT_SECONDS = 1.5
local SPAWN_TIMEOUT_TICKS = 300
local DEFAULT_CAPSULE_HALF_HEIGHT = 160

local function readCapsuleState(pawn)
    local halfHeight = DEFAULT_CAPSULE_HALF_HEIGHT
    local capsule = pawn and pawn.CapsuleComponent
    if capsule and capsule.GetScaledCapsuleHalfHeight then
        local ok, value = pcall(function() return capsule:GetScaledCapsuleHalfHeight() end)
        value = tonumber(value)
        if ok and value and value >= 1 and value <= 1000 then halfHeight = value end
    end
    local crouched = false
    if pawn then
        crouched = pawn.bIsCrouched == true or pawn.bIsCrouched == 1
        if not crouched and pawn.IsCrouched then
            local ok, value = pcall(function() return pawn:IsCrouched() end)
            crouched = ok and value == true
        end
    end
    return halfHeight, crouched
end

local function finiteNumber(value, minimum, maximum)
    local number = tonumber(value)
    if not number or number ~= number or number == math.huge or number == -math.huge
        or number < minimum or number > maximum then
        return
    end
    return number
end

local function readPose(path)
    local file = io.open(path, "rb")
    if not file then return end
    local packet = file:read(MAX_PACKET_BYTES + 1)
    file:close()
    if not packet or #packet > MAX_PACKET_BYTES then return end

    local map, x, y, z, yaw, active, capsuleHalfHeight, crouched = packet:match(
        "^SAC2\t%d+\t(/Game/Maps/Slender/[%w_]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([01])\t([^\t]+)\t([01])\n$")
    local hasPeerState = map ~= nil
    if not map then
        map, x, y, z, yaw, active = packet:match(
            "^SAC2\t%d+\t(/Game/Maps/Slender/[%w_]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([01])\n$")
    end
    if not map then
        map, x, y, z = packet:match("^SAC1\t%d+\t(/Game/Maps/Slender/[%w_]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\n$")
    end
    x, y, z = finiteNumber(x, -1e7, 1e7), finiteNumber(y, -1e7, 1e7), finiteNumber(z, -1e7, 1e7)
    if not (map and x and y and z) then return end
    if hasPeerState then
        yaw = finiteNumber(yaw, -360, 360)
        capsuleHalfHeight = finiteNumber(capsuleHalfHeight, 1, 1000)
        if not yaw or not capsuleHalfHeight then return end
        return packet, map, { X = x, Y = y, Z = z }, yaw, active == "1", capsuleHalfHeight, crouched == "1"
    end
    if yaw then
        yaw = finiteNumber(yaw, -360, 360)
        if not yaw then return end
    end
    return packet, map, { X = x, Y = y, Z = z }, yaw, active == "1", DEFAULT_CAPSULE_HALF_HEIGHT, false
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
    local peerMotion = motion.new()
    local lastPeerAt, renderPawn, renderWorld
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
        lastPeerAt, renderPawn, renderWorld = nil, nil, nil
        peerMotion = motion.new()
        avatarFailed = nil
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
        local packet, peerMap, spot, peerYaw, peerActive, peerCapsuleHalfHeight, peerCrouched = readPose(incoming)
        local fresh = packet and packet ~= lastPacket
        if fresh then lastPacket = packet end

        local pawn, world = getPlayerAndWorld(true)
        local map = world and world:GetFullName():match("^World (/Game/Maps/Slender/[%w_]+)%.")
        if not map or not pawn:IsA("/Script/Engine.Character") then
            clearPeer()
            return
        end

        local worldAddress = world:GetAddress()
        if peerWorld and peerWorld ~= worldAddress then clearPeer() end
        if fresh and peerMap ~= map then clearPeer() end

        local gameState = world.GameState
        local active = matchInProgress(gameState)
        local anchor = fresh and peerMap == map and peerActive and spot or nil
        followHost(pawn, map, gameState, active, anchor, peerYaw)

        local position = pawn:K2_GetActorLocation()
        local capsuleHalfHeight, crouched = readCapsuleState(pawn)
        local file = io.open(outgoing, "wb")
        if file then
            sequence = sequence + 1
            local yaw = pawn:K2_GetActorRotation().Yaw
            file:write(string.format("SAC2\t%d\t%s\t%.3f\t%.3f\t%.3f\t%.3f\t%d\t%.3f\t%d\n",
                sequence, map, position.X, position.Y, position.Z, yaw, active and 1 or 0,
                capsuleHalfHeight, crouched and 1 or 0))
            file:close()
            openFailed = false
        elseif not openFailed then
            log("Could not write pose in " .. directory)
            openFailed = true
        end

        local now = ue.GetGameplayStatics():GetRealTimeSeconds(world)
        if fresh and peerMap == map then
            motion.push(peerMotion, spot, peerYaw, now, peerCapsuleHalfHeight, peerCrouched)
            lastPeerAt = now
            peerWorld, renderPawn, renderWorld = worldAddress, pawn, world
        elseif lastPeerAt and now - lastPeerAt >= PEER_TIMEOUT_SECONDS then
            clearPeer()
            log("Peer marker removed after timeout.")
        end
    end

    local function renderPeer()
        if not lastPeerAt then return end
        if not renderPawn:IsValid() or not renderWorld:IsValid()
            or renderPawn:GetWorld():GetAddress() ~= peerWorld then
            clearPeer()
            return
        end
        local now = ue.GetGameplayStatics():GetRealTimeSeconds(renderWorld)
        if now - lastPeerAt >= PEER_TIMEOUT_SECONDS then
            clearPeer()
            log("Peer marker removed after timeout.")
            return
        end
        local spot, peerYaw = motion.sample(peerMotion, now)
        if not spot then return end
        local peerCapsuleHalfHeight = spot.CapsuleHalfHeight or DEFAULT_CAPSULE_HALF_HEIGHT
        local peerCrouched = spot.Crouched == true

        if not avatarFailed then
            local ok, failure = pcall(function()
                local feet = {
                    X = spot.X,
                    Y = spot.Y,
                    Z = spot.Z - (peerCapsuleHalfHeight or DEFAULT_CAPSULE_HALF_HEIGHT),
                }
                local facing = { Pitch = 0, Yaw = peerYaw or 0, Roll = 0 }
                if peerAvatar and peerAvatar.actor:IsValid() then
                    avatar.update(peerAvatar, feet, facing, peerCrouched, math.max(0, now - (peerAvatar.renderAt or now)))
                    peerAvatar.renderAt = now
                else
                    local model, reason = avatar.spawn(
                        renderWorld, feet, facing, peerOutfit, peerCrouched, log)
                    if not model then error(reason) end
                    peerAvatar = model
                    peerAvatar.renderAt = now
                    log("Peer avatar spawned in " .. renderWorld:GetFullName() .. ".")
                    if model.native then
                        log(model.pose and "Peer avatar uses the native Kate mesh with procedural bone animation."
                            or "Peer avatar uses the native Kate mesh and animation assets.")
                    elseif model.nativeFailure then
                        log("Native Kate mesh unavailable; using procedural fallback: " .. model.nativeFailure)
                    else
                        log("Peer avatar uses the procedural model.")
                    end
                end
            end)
            if not ok then
                avatar.destroy(peerAvatar)
                peerAvatar, avatarFailed = nil, true
                log("Peer avatar unavailable: " .. tostring(failure))
            end
        end

        spot = peerAvatar and avatar.markerPosition(peerAvatar) or { X = spot.X, Y = spot.Y, Z = spot.Z + 110 }
        local position = renderPawn:K2_GetActorLocation()
        local yaw = math.deg(math.atan(position.Y - spot.Y, position.X - spot.X))
        local rotation = { Pitch = 0, Yaw = yaw, Roll = 0 }
        if peerMarker and peerMarker:IsValid() then
            peerMarker:K2_SetActorLocationAndRotation(spot, rotation, false, {}, true)
        else
            local failure
            peerMarker, failure = spawnMarker(renderWorld, spot, rotation, "COOP PEER", peerAvatar and 18 or 32)
            if not peerMarker then error(failure) end
            log(string.format("Peer marker spawned in %s at (%.2f, %.2f, %.2f)",
                renderWorld:GetFullName(), spot.X, spot.Y, spot.Z))
        end
        -- The timer above also handles a paused world, where lifespan does not advance.
        peerMarker:SetLifeSpan(3)
    end

    local updateTimer, renderTimer
    local function guarded(action)
        local ok, failure = pcall(action)
        if not ok then
            CancelDelayedAction(updateTimer)
            CancelDelayedAction(renderTimer)
            pendingSpawn = nil
            log("Presence sync stopped: " .. tostring(failure))
            clearPeer()
        end
    end
    updateTimer = LoopInGameThreadWithDelay(UPDATE_MS, function() guarded(update) end)
    renderTimer = LoopInGameThreadWithDelay(RENDER_MS, function() guarded(renderPeer) end)
    log("Presence sync enabled for " .. directory)
    return function(map)
        pendingSpawn = { map = map, remaining = SPAWN_TIMEOUT_TICKS }
    end
end

return presence
