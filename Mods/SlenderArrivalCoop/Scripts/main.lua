local UEHelpers = require("UEHelpers")

local function log(message)
    print("[SlenderArrivalCoop] " .. message .. "\n")
end

local function getPlayerAndWorld(quiet)
    local pawn = UEHelpers.GetPlayer()
    if not pawn or not pawn:IsValid() then
        if not quiet then log("No player pawn. Enter a chapter and try again.") end
        return
    end

    local world = pawn:GetWorld()
    if not world or not world:IsValid() then
        if not quiet then log("No active world. Wait for the chapter to load and try again.") end
        return
    end
    return pawn, world
end

local function inspectPlayer(pawn, world)
    local location = pawn:K2_GetActorLocation()
    local rotation = pawn:K2_GetActorRotation()
    log(string.format(
        "world=%s | pawn_class=%s | position=(%.3f, %.3f, %.3f) | rotation=(pitch=%.2f, yaw=%.2f, roll=%.2f)",
        world:GetFullName(), pawn:GetClass():GetFullName(),
        location.X, location.Y, location.Z, rotation.Pitch, rotation.Yaw, rotation.Roll
    ))
end

local function spawnMarker(world, spot, rotation, label, size)
    local markerClass = StaticFindObject("/Script/Engine.TextRenderActor")
    if not markerClass or not markerClass:IsValid() then
        return nil, "TextRenderActor is unavailable in this build."
    end

    local marker = world:SpawnActor(markerClass, spot, rotation)
    if not marker or not marker:IsValid() then
        return nil, "Could not spawn the marker."
    end

    -- Remove partially initialized markers if a later engine call fails.
    marker:SetLifeSpan(5)
    local text = marker.TextRender
    if not text or not text:IsValid() then
        marker:K2_DestroyActor()
        return nil, "Marker has no text component."
    end

    text:SetMobility(2) -- EComponentMobility::Movable
    text:K2_SetText(FText(label))
    text:SetTextRenderColor({ R = 50, G = 255, B = 135, A = 255 })
    text:SetWorldSize(size)
    text:SetHorizontalAlignment(1) -- EHTA_Center
    return marker
end

local function showTestMarker(pawn, world)
    if not pawn:IsA("/Script/Engine.Character") then
        log("No playable character. Enter a chapter and try again.")
        return
    end

    local origin = pawn:K2_GetActorLocation()
    local view = pawn:GetControlRotation()
    local pitch, yaw = math.rad(view.Pitch), math.rad(view.Yaw)
    local distance = 250 -- Unreal units are centimeters.
    local spot = {
        X = origin.X + distance * math.cos(pitch) * math.cos(yaw),
        Y = origin.Y + distance * math.cos(pitch) * math.sin(yaw),
        Z = origin.Z + pawn.BaseEyeHeight + distance * math.sin(pitch),
    }
    local marker, failure = spawnMarker(world, spot, { Pitch = -view.Pitch, Yaw = view.Yaw + 180, Roll = 0 }, "COOP", 32)
    if not marker then
        log(failure)
        return
    end

    log(string.format("Test marker placed at (%.2f, %.2f, %.2f)", spot.X, spot.Y, spot.Z))
end

local function bindProbe(key, action)
    RegisterKeyBind(key, { ModifierKey.CONTROL }, function()
        ExecuteInGameThread(function()
            local success, failure = pcall(function()
                local pawn, world = getPlayerAndWorld()
                if pawn then action(pawn, world) end
            end)
            if not success then
                log("Probe failed: " .. tostring(failure))
            end
        end)
    end)
end

bindProbe(Key.F7, showTestMarker)
bindProbe(Key.F8, inspectPlayer)
log("Player probe loaded. Ctrl+F8: inspect player. Ctrl+F7: place test marker.")

local mailbox = os.getenv("SLENDER_COOP_DIR")
if mailbox and mailbox ~= "" then
    local followSpawn = require("presence").start(mailbox, getPlayerAndWorld, spawnMarker, log)
    local role = os.getenv("SLENDER_COOP_ROLE")
    if role == "host" or role == "guest" then
        local pairedRound = require("pages").start(mailbox, role, log, followSpawn)
        require("slender").start(mailbox, role, pairedRound, log)
        require("abyss").start(mailbox, role, log, followSpawn)
        require("restart").start(mailbox, log)
    end
end
