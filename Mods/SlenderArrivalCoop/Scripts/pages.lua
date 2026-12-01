local ue = require("UEHelpers")
local pages = {}
local CHAPTER_MAP = "/Game/Maps/Slender/Level02_TheEightPages"
local CHAPTER = "World " .. CHAPTER_MAP .. ".Level02_TheEightPages"
local NEXT_CHAPTER = "/Game/Maps/Slender/Level03_IntoTheAbyss"
local NEXT_WORLD = "World " .. NEXT_CHAPTER .. ".Level03_IntoTheAbyss"
local PAGE_CLASS = "BP_PickUp_TheEightPages_C"
local PAGE_COUNT = 8
local ALL_PAGES = (1 << PAGE_COUNT) - 1
local CHECK_INTERVAL_MS = 250
local CHAPTER_SETTLE_TICKS = 8
local FINALE_TICKS = 48
local PICKUP_REACH = 500
local MAX_PACKET_BYTES = 1024

local function readPacket(path)
    local file = io.open(path, "rb")
    if not file then return end
    local packet = file:read(MAX_PACKET_BYTES + 1)
    file:close()
    if packet and #packet <= MAX_PACKET_BYTES then return packet end
end

local function writePacket(path, packet)
    local file = io.open(path, "wb")
    if not file then return false end
    local written = file:write(packet)
    local closed = file:close()
    return written and closed
end

local function transform(actor)
    local p, r = actor:K2_GetActorLocation(), actor:K2_GetActorRotation()
    return { p.X, p.Y, p.Z, r.Pitch, r.Yaw, r.Roll }
end

local function findPages(worldAddress)
    local found = {}
    for _, actor in ipairs(FindAllOf(PAGE_CLASS) or {}) do
        if actor:IsValid() and not actor.bHidden and actor.bAvailableForPickup then
            local world = actor:GetWorld()
            if world:IsValid() and world:GetAddress() == worldAddress then
                local location = transform(actor)
                local key = string.format("%.3f,%.3f,%.3f,%.3f,%.3f,%.3f", table.unpack(location))
                found[#found + 1] = { actor = actor, location = location, key = key }
            end
        end
    end
    if #found ~= PAGE_COUNT then return end
    table.sort(found, function(a, b) return a.key < b.key end)
    return found
end

local function parseLayout(rows)
    local layout = {}
    for line in rows:gmatch("([^\n]*)\n") do
        local xyzr = {}
        for field in (line .. ","):gmatch("([^,]*),") do
            local value = tonumber(field)
            local limit = #xyzr < 3 and 1e7 or 360
            if not value or not (math.abs(value) <= limit) then return end
            xyzr[#xyzr + 1] = value
        end
        if #xyzr ~= 6 then return end
        layout[#layout + 1] = xyzr
    end
    if #layout == PAGE_COUNT then return layout end
end

local function parseRequest(packet)
    if not packet then return end
    local request, round, mask = packet:match("^PGR2\t(%d+)\t(%d+)\t(%d+)\n$")
    mask = tonumber(mask)
    if request and #request <= 24 and #round <= 24 and mask and mask <= ALL_PAGES then
        return request, round, mask
    end
end

local function parseResponse(packet, expectedRequest)
    if not packet or packet:sub(-1) ~= "\n" then return end
    local kind, request, round, mask, rows = packet:match("^(PG[LT]2)\t(%d+)\t(%d+)\t(%d+)\n(.*)$")
    mask = tonumber(mask)
    if request == expectedRequest and round and round ~= "0" and #round <= 24 and mask and mask <= ALL_PAGES then
        return round, mask, rows, kind == "PGT2"
    end
end

local function sameTransform(a, b)
    for i = 1, 6 do
        local delta = a[i] - b[i]
        if i > 3 then delta = (delta + 180) % 360 - 180 end
        if math.abs(delta) > 0.05 then return false end
    end
    return true
end

local function placePage(actor, desired)
    if sameTransform(transform(actor), desired) then return end
    local root = actor.RootComponent
    local originalMobility = root.Mobility
    root:SetMobility(2) -- EComponentMobility::Movable
    local ok, err = pcall(function()
        local position = { X = desired[1], Y = desired[2], Z = desired[3] }
        local rotation = { Pitch = desired[4], Yaw = desired[5], Roll = desired[6] }
        actor:K2_SetActorLocationAndRotation(position, rotation, false, {}, true)
    end)
    root:SetMobility(originalMobility)
    if not ok then error(err) end
    assert(sameTransform(transform(actor), desired), "page did not move to the host position")
end

local function applyLayout(original, layout, log)
    local attempted = 0
    local ok, err = pcall(function()
        for i, entry in ipairs(original) do
            attempted = i
            placePage(entry.actor, layout[i])
        end
    end)
    if not ok then
        for i = attempted, 1, -1 do
            local restored, failure = pcall(placePage, original[i].actor, original[i].location)
            if not restored then log("Failed to restore page " .. i .. ": " .. tostring(failure)) end
        end
        error(err)
    end
end

local function trackPages(state, entries)
    state.entries = entries
    state.byActor, state.byInteractable = {}, {}
    for i, entry in ipairs(entries) do
        local actor = entry.actor
        entry.bit = 1 << (i - 1)
        state.byActor[actor:GetAddress()] = entry
        local interactable = actor.InteractableComponent
        if interactable and interactable:IsValid() then
            state.byInteractable[interactable:GetAddress()] = entry
        end
    end
end

local function disablePickup(actor)
    actor.bAvailableForPickup = false
    actor:ToggleInteractivity(false)
end

local function applyCollected(state, playerState, inProgress)
    if state.applied ~= state.collected then
        local count = 0
        for _, entry in ipairs(state.entries) do
            if (state.collected & entry.bit) ~= 0 then
                count = count + 1
                if (state.applied & entry.bit) == 0 and entry.actor:IsValid() then
                    disablePickup(entry.actor)
                    entry.actor:SetActorEnableCollision(false)
                    entry.actor:SetActorHiddenInGame(true)
                end
            end
        end
        state.applied, state.count = state.collected, count
    end
    if inProgress and playerState and playerState:IsValid() and playerState:GetScore() ~= state.count then
        playerState:SetScore(state.count)
    end
end

function pages.start(directory, role, log, followSpawn)
    local outgoing = directory .. "/out.pages"
    local incoming = directory .. "/in.pages"
    local worldAddress, state
    local serial = 0

    local function token()
        serial = serial + 1
        return tostring(os.time()) .. string.format("%06d", serial)
    end

    local function publish(packet)
        if packet ~= state.published then
            if not writePacket(outgoing, packet) then return false end
            state.published = packet
        end
        return true
    end

    local function publishResponse(kind)
        return publish(string.format("%s\t%s\t%s\t%d\n%s", kind, state.peer, state.round, state.collected, state.layout))
    end

    local function queuePickup(entry, reason)
        if not entry or ((state.intents | state.collected) & entry.bit) ~= 0 then return end
        if not entry.actor:IsValid() or not entry.actor.bAvailableForPickup then return end
        local player = ue.GetPlayer()
        if not player or not player:IsValid() then return end
        local a, b = player:K2_GetActorLocation(), entry.actor:K2_GetActorLocation()
        local reach = math.sqrt((a.X - b.X) ^ 2 + (a.Y - b.Y) ^ 2 + (a.Z - b.Z) ^ 2)
        -- The engine also selects items that are nowhere near the player; only nearby pages count.
        if reach > PICKUP_REACH then return end
        log(string.format("Page pickup requested at %s (%s, %.0f cm away).", entry.key, reason, reach))
        disablePickup(entry.actor)
        state.intents = state.intents | entry.bit
    end

    local function canPick()
        return state and state.peerReady and state.inProgress
    end

    RegisterHook("/Script/ProjectX.Item:OnSelected", function(context, sender)
        if not canPick() then return end
        local actor, controller = context:get(), sender:get()
        if controller:IsValid() and controller:GetAddress() == state.controller then
            queuePickup(state.byActor[actor:GetAddress()], "selected")
        end
    end)

    RegisterHook("/Script/ProjectX.InteractionComponent:Server_Select", function(context, target)
        if not canPick() then return end
        local component, interactable = context:get(), target:get()
        if interactable:IsValid() and component:GetAddress() == state.interaction then
            queuePickup(state.byInteractable[interactable:GetAddress()], "interacted")
        end
    end)

    local function hostUpdate(packet, address)
        if not state.layout then
            local found = findPages(address)
            if not found then return end
            trackPages(state, found)
            local lines = {}
            for i, entry in ipairs(found) do lines[i] = entry.key end
            state.layout = table.concat(lines, "\n") .. "\n"
            state.round = token()
            log("Host page layout ready.")
        end

        local request, round, mask = parseRequest(packet)
        if request and request ~= state.peer then
            state.peer, state.peerReady = request, false
        elseif request and request == state.peer and round == state.round then
            state.peerReady = true
            state.collected = state.collected | mask
        end
        if not state.peer then return end
        state.collected = state.collected | state.intents
        return publishResponse("PGL2")
    end

    local function guestUpdate(packet, address)
        if not state.request then state.request = token() end
        local round, mask, rows, advance = parseResponse(packet, state.request)
        if round and round ~= state.round then
            local layout, original = parseLayout(rows), findPages(address)
            if layout and original then
                applyLayout(original, layout, log)
                trackPages(state, original)
                state.round = round
                state.collected, state.applied, state.intents = mask, 0, 0
                state.advance = nil
                followSpawn(CHAPTER_MAP)
                log("Applied host layout to all eight pages.")
            end
        end
        if round and round == state.round then
            state.collected = state.collected | mask
            state.advance = state.advance or advance
        end
        local sent = publish(string.format("PGR2\t%s\t%s\t%d\n", state.request, state.round or "0", state.intents))
        state.peerReady = sent and state.round ~= nil
        return state.peerReady
    end

    local function update()
        local world = ue.GetWorld()
        if not world:IsValid() then return end

        local name = world:GetFullName()
        if role == "host" and state and state.peer and name == NEXT_WORLD then
            if not publishResponse("PGT2") then return end
            log("Host entered Into the Abyss; notified guest.")
            -- The relay keeps resending this snapshot while the guest loads.
            worldAddress, state = nil, nil
            return
        end

        local address = name == CHAPTER and world:GetAddress() or nil
        if address ~= worldAddress then
            -- Leave the final snapshot available if scoring takes this client to the next chapter.
            if address or not state or state.applied ~= ALL_PAGES then os.remove(outgoing) end
            worldAddress = address
            state = address and { ticks = 0, collected = 0, applied = 0, intents = 0, count = 0 } or nil
        end
        if not state then return end
        if state.ticks < CHAPTER_SETTLE_TICKS then
            state.ticks = state.ticks + 1
            return
        end

        local controller = ue.GetPlayerController()
        local gameState = world.GameState
        state.inProgress = controller:IsValid() and gameState and gameState:IsValid() and gameState:IsMatchInProgress()
        if state.inProgress then
            state.controller = controller:GetAddress()
            local pawn = controller.Pawn
            local interaction = pawn and pawn:IsValid() and pawn:GetInteractionComponent()
            state.interaction = interaction and interaction:IsValid() and interaction:GetAddress() or nil
        end
        local packet = readPacket(incoming)
        local exchange = role == "host" and hostUpdate or guestUpdate
        if not exchange(packet, address) then return end
        applyCollected(state, controller:IsValid() and controller.PlayerState, state.inProgress)

        if role == "host" and state.collected == ALL_PAGES and not state.travelRequested then
            state.finale = (state.finale or 0) + 1
            if state.finale == 1 then
                log("All eight pages are collected; the chapter is ending.")
            end
            if state.finale >= FINALE_TICKS then
                state.travelRequested = true
                followSpawn(NEXT_CHAPTER)
                log("Leaving The Eight Pages for Into the Abyss.")
                ue.GetGameplayStatics():OpenLevel(world, FName(NEXT_CHAPTER), true, "")
                return
            end
        end

        if role == "guest" and state.advance and not state.travelRequested then
            state.travelRequested = true
            followSpawn(NEXT_CHAPTER)
            log("Following host into Into the Abyss.")
            ue.GetGameplayStatics():OpenLevel(world, FName(NEXT_CHAPTER), true, "")
        end
    end

    local timer
    timer = LoopInGameThreadWithDelay(CHECK_INTERVAL_MS, function()
        local ok, err = pcall(update)
        if not ok then
            CancelDelayedAction(timer)
            state = nil
            os.remove(outgoing)
            log("Page sync stopped: " .. tostring(err))
        end
    end)
    return function()
        return state and state.peerReady and state.inProgress and not state.travelRequested and state.round or nil
    end
end

return pages
