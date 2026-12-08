local ue = require("UEHelpers")
local protocol = require("abyss_protocol")
local abyss = {}
local MAP = "/Game/Maps/Slender/Level03_IntoTheAbyss"
local WORLD = "World " .. MAP .. ".Level03_IntoTheAbyss"
local NEXT_MAP = "/Game/Maps/Slender/Level04_Flashback"
local NEXT_WORLD = "World " .. NEXT_MAP .. ".Level04_Flashback"
local GENERATOR_CLASS = "BP_InteractableGenerator_Master_C"
local INTERVAL = 250
local REACH = 500
local PEER_TIMEOUT = 2
local RETRY_HANDLER = "/Game/Blueprints/UI/Slender/GameOver/W_GameOverScreen.W_GameOverScreen_C:BndEvt__W_GameOverScreen_btn_retry_K2Node_ComponentBoundEvent_0_Clicked__DelegateSignature"

local function valid(object) return object and object:IsValid() end

local function readPacket(path)
    local file = io.open(path, "rb")
    if not file then return end
    local packet = file:read(protocol.maximumBytes + 1)
    file:close()
    return protocol.parse(packet)
end

local function writePacket(path, packet)
    local file = io.open(path, "wb")
    if not file then return false end
    local written, closed = file:write(packet), file:close()
    return written and closed
end

local function transform(actor)
    local p, r = actor:K2_GetActorLocation(), actor:K2_GetActorRotation()
    return { p.X, p.Y, p.Z, r.Pitch, r.Yaw, r.Roll }
end

local function sameTransform(a, b)
    for i = 1, 6 do
        local delta = a[i] - b[i]
        if i > 3 then delta = (delta + 180) % 360 - 180 end
        if math.abs(delta) > 0.05 then return false end
    end
    return true
end

local function place(actor, desired)
    if sameTransform(transform(actor), desired) then return end
    local root = actor.RootComponent
    local original = root.Mobility
    root:SetMobility(2)
    local ok, failure = pcall(function()
        actor:K2_SetActorLocationAndRotation({ X = desired[1], Y = desired[2], Z = desired[3] },
            { Pitch = desired[4], Yaw = desired[5], Roll = desired[6] }, false, {}, true)
    end)
    root:SetMobility(original)
    if not ok then error(failure) end
    assert(sameTransform(transform(actor), desired), "generator did not move to the host position")
end

local function findGenerators(address)
    local found = {}
    for _, actor in ipairs(FindAllOf(GENERATOR_CLASS) or {}) do
        -- LiftLights inherits the generator class but is only a display panel.
        if valid(actor) and actor:GetClass():GetFName():ToString() == GENERATOR_CLASS
            and actor:GetWorld():GetAddress() == address then
            found[#found + 1] = { actor = actor, name = actor:GetFName():ToString() }
        end
    end
    table.sort(found, function(a, b) return a.name < b.name end)
    if #found == 0 or #found > 8 then return end
    return found
end

local function disable(actor)
    actor.bAvailableForPickup = false
    actor:ToggleInteractivity(false)
end

local function merge(mask, intents, goal, count)
    local total = protocol.count(mask)
    for i = 1, count do
        local bit = 1 << (i - 1)
        if total < goal and (intents & bit) ~= 0 and (mask & bit) == 0 then
            mask, total = mask | bit, total + 1
        end
    end
    return mask
end

function abyss.start(directory, role, log, followSpawn)
    local incoming, outgoing = directory .. "/in.abyss", directory .. "/out.abyss"
    local state, address
    local serial = 0
    local function token()
        serial = serial + 1
        return tostring(os.time()) .. string.format("%06d", serial)
    end

    local function near(actor, pawn)
        local a, b = actor:K2_GetActorLocation(), pawn:K2_GetActorLocation()
        return (a.X - b.X)^2 + (a.Y - b.Y)^2 + (a.Z - b.Z)^2 <= REACH^2
    end

    local function select(actor)
        if not state or not state.round or not state.inProgress or state.applying then return end
        if not valid(actor) then return end
        local entry = state.byActor and state.byActor[actor:GetAddress()]
        local panel = valid(state.panel) and actor:GetAddress() == state.panel:GetAddress()
        if not entry and not panel then return end
        local pawn = ue.GetPlayer()
        if not valid(pawn) or not near(actor, pawn) then return end
        if state.caught or state.phase > 0 then disable(actor); return end
        if pawn:IsCaught() then return end
        if panel then
            if protocol.count(state.mask) >= state.goal then
                state.liftWanted = true
                disable(actor)
                log("Lift requested; gathering both players for the ascent.")
            end
        elseif ((state.intents | state.mask) & entry.bit) == 0 then
            state.intents = state.intents | entry.bit
            disable(actor)
            log("Generator requested: " .. entry.name .. ".")
        else
            disable(actor)
        end
    end

    RegisterHook("/Script/ProjectX.Item:OnSelected", function(context, sender)
        if not state or state.applying then return end
        local controller = sender:get()
        if valid(controller) and controller:GetAddress() == state.controller then select(context:get()) end
    end)
    RegisterHook("/Script/ProjectX.InteractionComponent:Server_Select", function(context, target)
        if not state or state.applying or context:get():GetAddress() ~= state.interaction then return end
        local component = target:get()
        local actor = valid(component) and state.byComponent and state.byComponent[component:GetAddress()]
        if actor then select(actor) end
    end)
    local retryHooked = false
    local function hookRetry()
        if retryHooked then return end
        local handler = StaticFindObject(RETRY_HANDLER)
        if not valid(handler) then return end
        RegisterHook(RETRY_HANDLER, function()
            if state and state.sawGameOver and (state.caught or state.localCaught) then
                state.retryClicked = true
            end
        end)
        retryHooked = true
    end
    local function observeGameOver(pawn)
        if state.localCaught or state.phase > 0 or not state.hadPlayer then return end
        if valid(pawn) and not pawn:IsCaught() and not state.lostPawn then return end
        if not valid(state.gameOver) or not state.gameOver:IsVisible() then
            for _, widget in ipairs(FindAllOf("W_GameOverScreen_C") or {}) do
                if valid(widget) and widget:IsInViewport() and widget:IsVisible() then state.gameOver = widget; break end
            end
        end
        -- Game over transfers possession to a spectator; the original character can remain caught.
        if valid(state.gameOver) and state.gameOver:IsVisible() then
            state.localCaught, state.catchApplied, state.sawGameOver = true, true, true
        end
    end

    local function track(entries)
        state.entries, state.byActor, state.byComponent = entries, {}, {}
        for i, entry in ipairs(entries) do
            entry.bit = 1 << (i - 1)
            state.byActor[entry.actor:GetAddress()] = entry
            local component = entry.actor.InteractableComponent
            if valid(component) then state.byComponent[component:GetAddress()] = entry.actor end
        end
        local component = state.panel.InteractableComponent
        if valid(component) then state.byComponent[component:GetAddress()] = state.panel end
    end

    local function applyLayout(layout)
        local previous, attempted = {}, 0
        local ok, failure = pcall(function()
            for i, entry in ipairs(state.entries) do
                previous[i], attempted = transform(entry.actor), i
                place(entry.actor, layout[i])
            end
        end)
        if not ok then
            for i = attempted, 1, -1 do pcall(place, state.entries[i].actor, previous[i]) end
            error(failure)
        end
        state.layout = layout
    end

    local function applyGenerators(pawn, playerState)
        local appliedCount = protocol.count(state.applied)
        for _, entry in ipairs(state.entries) do
            if (state.mask & entry.bit) ~= 0 and (state.applied & entry.bit) == 0 then
                -- The native callback updates the chapter HUD, lights and AI noise stimulus.
                playerState:SetScore(appliedCount)
                state.applying = true
                local ok, failure = pcall(function() entry.actor:OnItemInteracted(pawn) end)
                state.applying = false
                if not ok then error(failure) end
                disable(entry.actor)
                state.applied = state.applied | entry.bit
                appliedCount = appliedCount + 1
                log(string.format("Shared generator confirmed: %d/%d.", appliedCount, state.goal))
            end
        end
        local count = protocol.count(state.mask)
        if playerState:GetScore() ~= count then playerState:SetScore(count) end
    end

    local function applyCatch(pawn)
        if not state.caught or state.catchApplied then return end
        local catcher
        for _, enemy in ipairs(FindAllOf("BP_Chaser_C") or {}) do
            if valid(enemy) and enemy:GetWorld():GetAddress() == address then catcher = enemy; break end
        end
        if not catcher then
            for _, spawner in ipairs(FindAllOf("BP_AISpawner_C") or {}) do
                if valid(spawner) and spawner:GetWorld():GetAddress() == address then
                    local class = spawner.AIToSpawn
                    if valid(class) and class:GetFName():ToString() == "BP_Chaser_C" then
                        local p = pawn:K2_GetActorLocation()
                        catcher = ue.GetWorld():SpawnActor(class, { X = p.X + 250, Y = p.Y, Z = p.Z },
                            { Pitch = 0, Yaw = 180, Roll = 0 })
                        if valid(catcher) then
                            catcher:SetActorEnableCollision(false)
                            local controller = catcher:GetController()
                            local brain = valid(controller) and controller.BrainComponent
                            if valid(brain) then brain:StopLogic("Shared co-op game over") end
                        end
                        break
                    end
                end
            end
        end
        if not valid(catcher) then return end
        pawn:SetCaught(catcher)
        state.catchApplied = true
        log("A player was caught in Into the Abyss; sharing game over.")
    end

    local function applyLift(pawn, controller)
        if state.phase ~= 1 or state.liftApplied or state.caught then return end
        local lerper
        for _, actor in ipairs(FindAllOf("BP_TransformLerper_C") or {}) do
            if valid(actor) and actor:GetWorld():GetAddress() == address
                and actor:GetFName():ToString() == "BP_ElevatorLerper" then lerper = actor; break end
        end
        if not lerper or not state.panel.bIsFunctional then return end
        local p = state.panel.ActivationBox:K2_GetComponentLocation()
        local panelPosition = state.panel:K2_GetActorLocation()
        local rotation = state.panel:K2_GetActorRotation()
        p = { X = p.X, Y = p.Y, Z = panelPosition.Z + pawn.CapsuleComponent:GetScaledCapsuleHalfHeight() + 5 }
        if not pawn:K2_TeleportTo(p, rotation) then return end
        controller:SetViewTargetWithBlend(pawn, 0, 0, 0, true)
        controller:SetControlRotation(rotation)
        lerper:Activate()
        state.liftApplied = true
        disable(state.panel)
        log("Both players are taking the mine lift.")
    end

    local function publish()
        state.serial = state.serial + 1
        if role == "host" then
            if not state.peer then return end
            return writePacket(outgoing, protocol.snapshot(state.peer, state.round, state.serial,
                state.mask, state.phase, state.caught, state.layout, state.goal))
        end
        return writePacket(outgoing, protocol.request(state.request, state.round, state.serial,
            state.intents, state.liftWanted, state.localCaught))
    end

    local function travel(world)
        if state.travelRequested then return end
        state.travelRequested = true
        followSpawn(NEXT_MAP)
        log("Leaving Into the Abyss together for Flashback.")
        ue.GetGameplayStatics():OpenLevel(world, FName(NEXT_MAP), true, "")
    end

    local function repairRetry(world, now)
        if state.retryRequested or not state.sawGameOver or not (state.caught or state.localCaught)
            or not state.lostPawn or ue.GetGameplayStatics():IsGamePaused(world) or not state.retryClicked then
            state.retryAt = nil
            return false
        end
        -- Direct chapter starts can leave Retry with no pawn and no queued map load.
        -- Allow the native retry to finish first, then reload only if it left a dead world.
        state.retryAt = state.retryAt or now
        if now - state.retryAt < 2 then return false end
        state.retryRequested = true
        log("Retry closed game over without restoring a player; reloading Into the Abyss.")
        ue.GetGameplayStatics():OpenLevel(world, FName(MAP), true, "")
        return true
    end

    local function update()
        local world = ue.GetWorld()
        if not valid(world) then return end
        local name = world:GetFullName()
        if state and state.round and state.goal and protocol.count(state.mask) >= state.goal
            and not state.caught and name == NEXT_WORLD then
            if role == "host" and state.peer then
                state.phase = 2
                if publish() then state, address = nil, nil end
            elseif role == "guest" then
                state.serial = state.serial + 1
                if writePacket(outgoing, protocol.request(state.request, state.round, state.serial,
                    state.intents, 2, false)) then state, address = nil, nil end
            end
            return
        end
        local current = name == WORLD and world:GetAddress() or nil
        if current ~= address then
            state, address = nil, current
            os.remove(outgoing)
            if address then
                state = { ticks = 0, mask = 0, intents = 0, applied = 0, phase = 0,
                    serial = 0, peerSerial = 0, retired = {}, retiredPeers = {}, request = token() }
            end
        end
        if not state then return end
        state.ticks = state.ticks + 1
        if state.ticks < 8 then return end
        hookRetry()
        local controller, pawn = ue.GetPlayerController(), ue.GetPlayer()
        if not valid(controller) then return end
        local now = ue.GetGameplayStatics():GetRealTimeSeconds(world)
        if valid(pawn) and pawn:IsA("/Script/ProjectX.ProjectXCharacter") then
            state.player, state.hadPlayer, state.lostPawn = pawn, true, false
        else
            state.lostPawn = true
            pawn = state.player
        end
        if not valid(pawn) then
            observeGameOver(nil)
            if repairRetry(world, now) then return end
            if role == "host" then state.caught = state.caught or state.localCaught end
            if state.round then publish() end
            return
        end
        local gameState, playerState = world.GameState, controller.PlayerState
        if not valid(gameState) or not valid(playerState) then return end
        state.inProgress = gameState:IsMatchInProgress()
        state.controller = controller:GetAddress()
        state.pawn = pawn:GetAddress()
        local interaction = pawn:GetInteractionComponent()
        state.interaction = valid(interaction) and interaction:GetAddress() or nil
        if not state.entries then
            local entries = findGenerators(address)
            local panel = world.AuthorityGameMode.ElevatorPanel
            local goal = math.floor(world.AuthorityGameMode.ScoreToEndMatch)
            if not entries or not valid(panel) or goal < 1 or goal > #entries then return end
            state.panel, state.goal = panel, goal
            track(entries)
            if role == "host" then
                state.round = token()
                log(string.format("Into the Abyss ready: %d generators, goal %d.", #entries, goal))
            end
        end
        observeGameOver(pawn)
        if repairRetry(world, now) then return end
        local packet = readPacket(incoming)
        if role == "host" then
            state.layout = {}
            for i, entry in ipairs(state.entries) do state.layout[i] = transform(entry.actor) end
            if packet and packet.kind == "ABR1" then
                if packet.request ~= state.peer and (not state.peer or packet.round == "0")
                    and not state.retiredPeers[packet.request] then
                    if state.peer then state.retiredPeers[state.peer] = true end
                    state.peer, state.peerSerial, state.lastPeerAt = packet.request, 0, nil
                end
                if packet.request == state.peer and packet.round == state.round and packet.serial > state.peerSerial then
                    state.peerSerial, state.lastPeerAt = packet.serial, now
                    if not state.caught and state.phase == 0 then
                        state.mask = merge(state.mask, packet.mask, state.goal, #state.entries)
                        state.localCaught = state.localCaught or packet.caught
                        state.liftWanted = state.liftWanted or packet.phase == 1
                        state.advance = state.advance or packet.phase == 2
                    end
                end
            end
            if state.lastPeerAt then
                state.mask = merge(state.mask, state.intents, state.goal, #state.entries)
                if state.phase == 0 then
                    state.caught = state.localCaught or false
                    if not state.caught and protocol.count(state.mask) >= state.goal then
                        if state.advance then state.phase = 2 elseif state.liftWanted then state.phase = 1 end
                    end
                end
                if not state.caught and protocol.count(state.mask) >= state.goal and packet
                    and packet.request == state.peer and packet.round == state.round and packet.phase == 2 then state.phase = 2 end
            end
        elseif packet and packet.kind == "ABH1" and packet.request == state.request and not state.retired[packet.round] then
            if packet.round ~= state.round then
                if #packet.layout ~= #state.entries then return end
                if state.round then state.retired[state.round] = true end
                state.round, state.peerSerial = packet.round, 0
                state.mask, state.intents, state.applied = 0, 0, 0
                state.phase, state.caught, state.localCaught, state.liftWanted = 0, false, false, false
                state.liftApplied, state.catchApplied = false, false
                state.goal = packet.goal
                followSpawn(MAP)
                log("Applied the host generator layout in Into the Abyss.")
            end
            if packet.serial > state.peerSerial then
                applyLayout(packet.layout)
                state.peerSerial, state.lastPeerAt = packet.serial, now
                state.mask = state.mask | packet.mask
                state.phase, state.caught = math.max(state.phase, packet.phase), state.caught or packet.caught
            end
        end
        state.peerReady = state.round and state.lastPeerAt and now - state.lastPeerAt < PEER_TIMEOUT
        if state.peerReady and not state.started then
            -- Retry/direct map travel can inherit the death/menu pause from the previous world.
            ue.GetGameplayStatics():SetGamePaused(world, false)
            if gameState:IsInWarmUp() then controller:StartMatch() end
            controller:SetViewTargetWithBlend(pawn, 0, 0, 0, true)
            local camera = controller.PlayerCameraManager
            if valid(camera) then camera:StopCameraFade() end
            state.started = true
        end
        if state.round and state.lastPeerAt then
            applyGenerators(pawn, playerState)
            applyCatch(pawn)
        end
        publish()
        if state.phase == 2 then travel(world); return end
        applyLift(pawn, controller)
    end

    local timer
    timer = LoopInGameThreadWithDelay(INTERVAL, function()
        local ok, failure = pcall(update)
        if not ok then
            CancelDelayedAction(timer)
            os.remove(outgoing)
            state = nil
            log("Into the Abyss sync stopped: " .. tostring(failure))
        end
    end)
end

return abyss
