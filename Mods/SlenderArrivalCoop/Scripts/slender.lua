local ue = require("UEHelpers")
local slender = {}

local CHAPTER = "World /Game/Maps/Slender/Level02_TheEightPages.Level02_TheEightPages"
local PROLOGUE_MAP = "/Game/Maps/Slender/Level01_Prologue"
local ARRIVAL_MAP = "/Game/Maps/Slender/Level05_TheArrival"
local ENEMY_CLASS = "BP_SlenderMan_Forest_C"
local ENEMY_PATH = "/Game/Blueprints/AI/Classes/Teleporter/BP_SlenderMan_Forest.BP_SlenderMan_Forest_C"
local MESH_PATH = "/Game/Art/Characters/Slender/Slenderman/SK_Slender01.SK_Slender01"
local INTERVAL = 125
local CONNECTION_TIMEOUT = 12

local function isValid(object)
    return object and object:IsValid()
end

local function isInWorld(actor, address)
    if not isValid(actor) then return false end
    local world = actor:GetWorld()
    return isValid(world) and world:GetAddress() == address
end

local function readSnapshot(path, round, lastSequence)
    local file = io.open(path, "rb")
    if not file then return end
    local packet = file:read(257)
    file:close()
    if not packet or #packet > 256 or packet:sub(-1) ~= "\n" then return end

    local fields = {}
    for field in (packet:sub(1, -2) .. "\t"):gmatch("([^\t]*)\t") do
        fields[#fields + 1] = field
    end
    if fields[1] ~= "SLD1" or (round and fields[2] ~= round) or not fields[3]
        or not fields[3]:match("^%d+$") or #fields[3] > 12 then return end
    local sequence = tonumber(fields[3])
    if sequence <= lastSequence then return end
    local state = fields[4]
    if state == "0" and #fields == 4 then return sequence, nil, fields[2] end
    if (state ~= "1" and state ~= "2") or #fields ~= 10 then return end

    local values = {}
    for i = 5, 10 do
        local value = tonumber(fields[i])
        local limit = i <= 7 and 1e7 or 360
        if not value or not (math.abs(value) <= limit) then return end
        values[#values + 1] = value
    end
    return sequence, {
        location = { X = values[1], Y = values[2], Z = values[3] },
        rotation = { Pitch = values[4], Yaw = values[5], Roll = values[6] },
        hidden = state == "1",
    }, fields[2]
end

local function sendSnapshot(path, round, sequence, enemy)
    local file = io.open(path, "wb")
    if not file then return end
    local mesh = enemy and enemy.Mesh
    if isValid(mesh) then
        local hidden = enemy.bHidden or mesh.bHiddenInGame or not mesh:IsVisible()
        local p, r = mesh:K2_GetComponentLocation(), mesh:K2_GetComponentRotation()
        file:write(string.format("SLD1\t%s\t%d\t%d\t%.3f\t%.3f\t%.3f\t%.3f\t%.3f\t%.3f\n",
            round, sequence, hidden and 1 or 2, p.X, p.Y, p.Z, r.Pitch, r.Yaw, r.Roll))
    else
        file:write(string.format("SLD1\t%s\t%d\t0\n", round, sequence))
    end
    file:close()
end

local function readCaught(path, round, lastSequence)
    local file = io.open(path, "rb")
    if not file then return end
    local packet = file:read(257)
    file:close()
    if not packet or #packet > 256 or packet:sub(-1) ~= "\n" then return end
    local fields = {}
    for field in (packet:sub(1, -2) .. "\t"):gmatch("([^\t]*)\t") do
        fields[#fields + 1] = field
    end
    if fields[1] ~= "SLK1" or (round and fields[2] ~= round) or fields[4] ~= "1" or not fields[3]
        or not fields[3]:match("^%d+$") or #fields[3] > 12 then return end
    local sequence = tonumber(fields[3])
    if sequence <= lastSequence then return end
    return sequence, fields[2]
end

local function sendCaught(path, round, sequence)
    local file = io.open(path, "wb")
    if not file then return end
    file:write(string.format("SLK1\t%s\t%d\t1\n", round, sequence))
    file:close()
end

local function makeProxy(world, snapshot)
    local class = StaticFindObject("/Script/Engine.SkeletalMeshActor")
    local asset = StaticFindObject(MESH_PATH)
    if not isValid(asset) then
        LoadAsset(MESH_PATH)
        asset = StaticFindObject(MESH_PATH)
    end
    assert(isValid(class) and isValid(asset), "stock Slender mesh could not be loaded")
    local actor = world:SpawnActor(class, snapshot.location, snapshot.rotation)
    assert(isValid(actor), "could not create the Slender model")
    actor:SetActorEnableCollision(false)
    actor:SetActorHiddenInGame(snapshot.hidden)
    local mesh = actor.SkeletalMeshComponent
    mesh:SetSkeletalMeshAsset(asset)
    mesh:SetVisibility(not snapshot.hidden, true)
    return actor
end

local function rememberEnemy(actor)
    local controller = actor:GetController()
    local brain = isValid(controller) and controller.BrainComponent or nil
    return {
        actor = actor,
        hidden = actor.bHidden,
        collision = actor:GetActorEnableCollision(),
        ticking = actor:IsActorTickEnabled(),
        attackCollision = actor.AttackSphere:GetCollisionEnabled(),
        brain = brain,
        running = isValid(brain) and brain:IsRunning(),
    }
end

local function silenceEnemy(original)
    local actor = original.actor
    if isValid(original.brain) and original.brain:IsRunning() then
        original.brain:StopLogic("Slender is controlled by the co-op host")
    end
    actor.CharacterMovement:StopMovementImmediately()
    actor.AttackSphere:SetCollisionEnabled(0)
    actor:SetActorEnableCollision(false)
    actor:SetActorTickEnabled(false)
    actor:SetActorHiddenInGame(true)
end

local function restoreEnemy(original)
    local actor = original.actor
    actor:SetActorHiddenInGame(original.hidden)
    actor:SetActorTickEnabled(original.ticking)
    actor:SetActorEnableCollision(original.collision)
    actor.AttackSphere:SetCollisionEnabled(original.attackCollision)
    if original.running and isValid(original.brain) then original.brain:RestartLogic() end
end

function slender.start(directory, role, pairedRound, log)
    local outgoing = directory .. "/out.slender"
    local incoming = directory .. "/in.slender"
    local outgoingCaught = directory .. "/out.caught"
    local incomingCaught = directory .. "/in.caught"
    local nativeEnemies = {}
    local currentRound, currentMap, address, proxy, hostEnemy
    local sequence, lastSequence, silenceTicks = 0, 0, 0
    local caughtSequence, lastCaughtSequence, caughtApplied = 0, 0, false
    local caughtPending = false
    local attached = false

    local function mapOf(worldName)
        return worldName and worldName:match("^World (/Game/Maps/Slender/[%w_]+)%.")
    end

    local function catchOnly(map)
        return map == PROLOGUE_MAP or map == ARRIVAL_MAP
    end

    local function clearProxy()
        if isValid(proxy) then
            proxy:SetActorHiddenInGame(true)
            proxy:K2_DestroyActor()
        end
        proxy = nil
    end

    local function releaseGuest(worldAddress)
        clearProxy()
        for _, original in pairs(nativeEnemies) do
            if isInWorld(original.actor, worldAddress) then restoreEnemy(original) end
        end
        nativeEnemies = {}
        attached = false
    end

    local function mute(actor)
        if not isInWorld(actor, address) then return end
        local key = actor:GetAddress()
        local original = nativeEnemies[key]
        if not original or not isValid(original.actor) then
            original = rememberEnemy(actor)
            nativeEnemies[key] = original
        end
        silenceEnemy(original)
    end

    if role == "guest" then
        RegisterHook("/Script/ProjectX.ProjectXAISpawner:OnAISpawned", function(_, spawned)
            if not attached then return end
            local actor = spawned:get()
            if isValid(actor) and actor:IsA(ENEMY_PATH) then mute(actor) end
        end)
    end

    local function pickEnemy()
        local hiddenCandidate
        for _, actor in ipairs(FindAllOf(ENEMY_CLASS) or {}) do
            if isInWorld(actor, address) then
                local mesh = actor.Mesh
                if not actor.bHidden and isValid(mesh) and not mesh.bHiddenInGame then return actor end
                hiddenCandidate = hiddenCandidate or actor
            end
        end
        return hiddenCandidate
    end

    local function update()
        local world = ue.GetWorld()
        if not isValid(world) then return end
        local worldAddress = world:GetAddress()
        local map = mapOf(world:GetFullName())
        local isCatchOnly = catchOnly(map)
        local round = world:GetFullName() == CHAPTER and pairedRound() or nil
        if isCatchOnly and (map ~= currentMap or worldAddress ~= address) then
            if role == "guest" then
                releaseGuest(worldAddress)
                if currentMap or address then
                    os.remove(incoming)
                    os.remove(incomingCaught)
                end
            else
                os.remove(outgoing)
                os.remove(outgoingCaught)
            end
            currentRound = role == "host" and (tostring(os.time()) .. tostring(worldAddress)) or nil
            currentMap, address, hostEnemy = map, worldAddress, nil
            lastSequence, silenceTicks = 0, 0
            caughtSequence, lastCaughtSequence, caughtApplied = 0, 0, false
            caughtPending = false
        elseif not isCatchOnly and (round ~= currentRound or worldAddress ~= address) then
            if role == "guest" then
                releaseGuest(worldAddress)
            else
                os.remove(outgoing)
                os.remove(outgoingCaught)
            end
            currentRound, currentMap, address, hostEnemy = round, map, worldAddress, nil
            lastSequence, silenceTicks = 0, 0
            caughtSequence, lastCaughtSequence, caughtApplied = 0, 0, false
            caughtPending = false
        end
        if isCatchOnly then
            if not currentRound then
                local received, _, snapshotRound = readSnapshot(incoming, nil, lastSequence)
                if received then
                    currentRound = snapshotRound
                    lastSequence = received
                end
            end
            if not currentRound then return end

            local caughtAt = readCaught(incomingCaught, currentRound, lastCaughtSequence)
            if caughtAt then
                lastCaughtSequence = caughtAt
                if not caughtApplied then
                    caughtApplied = true
                    local victim = ue.GetPlayer()
                    if isValid(victim) and not victim:IsCaught() then
                        local mirrored, failure = pcall(function() victim:CustomGameOver() end)
                        log(mirrored and "The other player was caught; showing the same game over here."
                            or ("Could not mirror the catch: " .. tostring(failure)))
                    end
                end
            end

            if not caughtPending then
                local victim = ue.GetPlayer()
                if isValid(victim) and victim:IsCaught() then
                    caughtPending = true
                    log("You were caught; the other player will see the same game over.")
                end
            end
            if caughtPending then
                caughtSequence = caughtSequence + 1
                sendCaught(outgoingCaught, currentRound, caughtSequence)
            end

            if role == "host" then
                sequence = sequence + 1
                sendSnapshot(outgoing, currentRound, sequence, nil)
                return
            end
            return
        end

        if not round then return end

        if role == "host" then
            if not isInWorld(hostEnemy, address) then
                hostEnemy = pickEnemy()
            else
                local mesh = hostEnemy.Mesh
                if hostEnemy.bHidden or not isValid(mesh) or mesh.bHiddenInGame then
                    -- The level keeps a hidden placeholder at the origin; prefer any enemy that is on screen.
                    hostEnemy = pickEnemy() or hostEnemy
                end
            end
            sequence = sequence + 1
            sendSnapshot(outgoing, round, sequence, hostEnemy)
            if not caughtPending then
                local victim = ue.GetPlayer()
                if isValid(victim) and victim:IsCaught() then
                    caughtPending = true
                    log("You were caught; the guest will see the same game over.")
                end
            end
            if caughtPending then
                caughtSequence = caughtSequence + 1
                sendCaught(outgoingCaught, round, caughtSequence)
            end
            return
        end

        local caughtAt = readCaught(incomingCaught, round, lastCaughtSequence)
        if caughtAt then
            lastCaughtSequence = caughtAt
            if not caughtApplied then
                caughtApplied = true
                local victim = ue.GetPlayer()
                if isValid(victim) then
                    local catcher
                    if isValid(proxy) then
                        catcher = proxy
                    else
                        for _, original in pairs(nativeEnemies) do
                            if isValid(original.actor) then catcher = original.actor; break end
                        end
                    end
                    local mirrored, failure
                    if catcher then
                        mirrored, failure = pcall(function() victim:SetCaught(catcher) end)
                    else
                        mirrored, failure = false, "no local catcher"
                    end
                    if not mirrored then
                        mirrored, failure = pcall(function() victim:CustomGameOver() end)
                    end
                    log(mirrored and "Host was caught; showing the same game over here."
                        or ("Could not mirror the catch: " .. tostring(failure)))
                end
            end
        end

        local received, snapshot = readSnapshot(incoming, round, lastSequence)
        if not received then
            silenceTicks = silenceTicks + 1
            if attached and silenceTicks >= CONNECTION_TIMEOUT then
                releaseGuest(address)
                log("Slender feed timed out; restored local AI.")
            end
            return
        end

        lastSequence, silenceTicks = received, 0
        for _, actor in ipairs(FindAllOf(ENEMY_CLASS) or {}) do mute(actor) end
        if not attached then
            attached = true
            log("Using the host's Slender positions in The Eight Pages.")
        end
        if not snapshot then clearProxy(); return end
        if not isValid(proxy) then proxy = makeProxy(world, snapshot) end
        proxy:K2_SetActorLocationAndRotation(snapshot.location, snapshot.rotation, false, {}, true)
        proxy:SetActorHiddenInGame(snapshot.hidden)
        proxy.SkeletalMeshComponent:SetVisibility(not snapshot.hidden, true)
    end

    local timer
    timer = LoopInGameThreadWithDelay(INTERVAL, function()
        local ok, failure = pcall(update)
        if not ok then
            CancelDelayedAction(timer)
            if role == "guest" then
                releaseGuest(address)
            else
                os.remove(outgoing)
                os.remove(outgoingCaught)
            end
            log("Slender sync stopped: " .. tostring(failure))
        end
    end)
end

return slender
