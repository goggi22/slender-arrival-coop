local h = {
    files = {},
    logs = {},
    map = "Level01_Prologue",
    address = 1,
    caught = false,
    customGameOver = 0,
    setCaught = 0,
}

local world = {
    IsValid = function() return true end,
    GetAddress = function() return h.address end,
    GetFullName = function()
        return "World /Game/Maps/Slender/" .. h.map .. "." .. h.map
    end,
}

local pawn = {
    IsValid = function() return true end,
    IsCaught = function() return h.caught end,
    SetCaught = function()
        h.caught, h.setCaught = true, h.setCaught + 1
    end,
    CustomGameOver = function()
        h.customGameOver = h.customGameOver + 1
        h.gameOver = true
    end,
}

package.loaded.UEHelpers = {
    GetWorld = function() return world end,
    GetPlayer = function() return pawn end,
}

io.open = function(path, mode)
    if mode == "rb" then
        if not h.files[path] then return end
        return {
            read = function(_, count) return h.files[path]:sub(1, count) end,
            close = function() return true end,
        }
    end
    return {
        write = function(_, packet) h.files[path] = packet; return true end,
        close = function() return true end,
    }
end

os.remove = function(path) h.files[path] = nil end
os.time = function() return 1796669000 end
FindAllOf = function() return {} end
RegisterHook = function() end
StaticFindObject = function() return { IsValid = function() return true end } end
LoadAsset = function() end
LoopInGameThreadWithDelay = function(_, callback) h.callback = callback; return 1 end
CancelDelayedAction = function() h.cancelled = true end

h.tick = function()
    if not h.cancelled then h.callback() end
end
h.receive = function(kind, packet)
    h.files["/mailbox/in." .. kind] = packet
end
h.log = function(message) h.logs[#h.logs + 1] = message end

require("slender").start("/mailbox", harnessRole, function() return nil end, h.log)
return h
