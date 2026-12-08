local ue = require("UEHelpers")
local restart = {}
local CHECK_INTERVAL_MS = 250
local MAX_PACKET_BYTES = 256
local CHAPTER_PREFIX = "/Game/Maps/Slender/"
local RESEND_TICKS = 24
local RESEND_EVERY = 4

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

local function parseRequest(packet)
    if not packet then return end
    local sequence, map = packet:match("^SLR2\t(%d+)\t(/Game/Maps/Slender/[%w_]+)\n$")
    if sequence and #sequence <= 12 then return tonumber(sequence), map end
    sequence = packet and packet:match("^SLR1\t(%d+)\t1\n$")
    if sequence and #sequence <= 12 then return tonumber(sequence) end
end

local function chapterOf(worldName)
    local map = worldName and worldName:match("(/Game/[^%.]+)%.[^%.]+$")
    if map and map:find(CHAPTER_PREFIX, 1, true) == 1 then return map end
end

function restart.start(directory, log)
    local outgoing = directory .. "/out.restart"
    local incoming = directory .. "/in.restart"
    local worldAddress, chapter
    local sequence, lastSequence = 0, 0
    local announceTicks, followTicks = 0, 0

    local function reload(map)
        local world = ue.GetWorld()
        if not world:IsValid() then return false end
        local ok, failure = pcall(function()
            ue.GetGameplayStatics():OpenLevel(world, FName(map), true, "")
        end)
        if not ok then log("Could not restart the chapter: " .. tostring(failure)) end
        return ok
    end

    local function update()
        local world = ue.GetWorld()
        if not world:IsValid() then return end
        local address = world:GetAddress()
        local current = chapterOf(world:GetFullName())
        if current ~= chapter then announceTicks = 0 end

        -- Keep repeating the request while the peer loads: the relay only forwards changed packets.
        if announceTicks > 0 then
            announceTicks = announceTicks - 1
            if announceTicks % RESEND_EVERY == 0 then
                sequence = sequence + 1
                writePacket(outgoing, string.format("SLR2\t%d\t%s\n", sequence, chapter))
            end
        end
        if followTicks > 0 then followTicks = followTicks - 1 end

        local request, requestedMap = parseRequest(readPacket(incoming))
        if request and request > lastSequence and current then
            lastSequence = request
            if (not requestedMap or requestedMap == current) and followTicks == 0 then
                followTicks = RESEND_TICKS
                log("The other player restarted the chapter; following them.")
                reload(current)
                return
            end
        end

        if current and current == chapter and address ~= worldAddress and followTicks == 0 then
            announceTicks = RESEND_TICKS
            sequence = sequence + 1
            if writePacket(outgoing, string.format("SLR2\t%d\t%s\n", sequence, current)) then
                log("Chapter was restarted here; the other player will follow.")
            end
        end
        worldAddress, chapter = address, current
    end

    local timer
    timer = LoopInGameThreadWithDelay(CHECK_INTERVAL_MS, function()
        local ok, failure = pcall(update)
        if not ok then
            CancelDelayedAction(timer)
            os.remove(outgoing)
            log("Restart sync stopped: " .. tostring(failure))
        end
    end)
end

return restart
