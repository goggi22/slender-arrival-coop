local h = { files = {}, hooks = {}, logs = {}, now = 0, address = 1, map = "Level03_IntoTheAbyss",
    score = 0, caught = false, nativeCalls = 0, liftCalls = 0, teleports = {}, travels = {}, follow = {} }
local actors, world, pawn, controller, panel, lerper
local spectator = { IsValid = function() return true end, IsA = function() return false end }
local function name(value) return { ToString = function() return value end } end
local function copy(value) return { X = value.X, Y = value.Y, Z = value.Z } end
local function actor(id, class, x)
    local a = { valid = true, id = id, class = class, position = { X = x, Y = 0, Z = 0 },
        rotation = { Pitch = 0, Yaw = 0, Roll = 0 }, bAvailableForPickup = true }
    a.IsValid = function(self) return self.valid end
    a.GetAddress = function(self) return self.id end
    a.GetFName = function() return name("Generator_" .. id) end
    a.GetClass = function() return { GetFName = function() return name(class) end } end
    a.GetWorld = function() return world end
    a.K2_GetActorLocation = function(self) return copy(self.position) end
    a.K2_GetActorRotation = function(self) return self.rotation end
    a.ToggleInteractivity = function() end
    a.RootComponent = { Mobility = 0, SetMobility = function(self, value) self.Mobility = value end }
    a.K2_SetActorLocationAndRotation = function(self, position, rotation)
        if h.failPlace == self.id then error("placement failed") end
        self.position, self.rotation = copy(position), rotation
    end
    a.InteractableComponent = { IsValid = function() return true end, GetAddress = function() return id + 100 end }
    a.OnItemInteracted = function()
        if h.failActivate then error("activation failed") end
        h.nativeCalls, h.score = h.nativeCalls + 1, h.score + 1
        panel.bIsFunctional = h.score >= 6
    end
    return a
end
world = {
    IsValid = function() return true end,
    GetAddress = function() return h.address end,
    GetFullName = function() return "World /Game/Maps/Slender/" .. h.map .. "." .. h.map end,
    GameState = { IsValid = function() return true end, IsMatchInProgress = function() return true end,
        IsInWarmUp = function() return false end },
}
panel = actor(50, "BP_ElevatorPanel_C", 2000)
panel.ActivationBox = { K2_GetComponentLocation = function() return { X = 1800, Y = 0, Z = 200 } end }
world.AuthorityGameMode = { ScoreToEndMatch = 6, ElevatorPanel = panel }
local interaction = { IsValid = function() return true end, GetAddress = function() return 200 end }
pawn = {
    IsValid = function() return true end, IsA = function() return true end,
    GetAddress = function() return 202 end,
    K2_GetActorLocation = function() return h.position or { X = 0, Y = 0, Z = 160 } end,
    GetInteractionComponent = function() return interaction end,
    CapsuleComponent = { GetScaledCapsuleHalfHeight = function() return 160 end },
    IsCaught = function() return h.caught end,
    SetCaught = function() h.caught, h.gameOver = true, true end,
    K2_TeleportTo = function(_, p) h.teleports[#h.teleports + 1] = p; return true end,
}
controller = {
    IsValid = function() return true end, GetAddress = function() return 201 end,
    SetViewTargetWithBlend = function() end, SetControlRotation = function() end,
    PlayerState = {
        IsValid = function() return true end,
        GetScore = function() return h.score end,
        SetScore = function(_, value) h.score = value; panel.bIsFunctional = value >= 6 end,
    },
}
lerper = actor(51, "BP_TransformLerper_C", 0)
lerper.GetFName = function() return name("BP_ElevatorLerper") end
lerper.Activate = function() h.liftCalls = h.liftCalls + 1 end
actors = {}
for i = 1, 6 do actors[i] = actor(i, "BP_InteractableGenerator_Master_C", i * 1000) end
h.generators = actors
FindAllOf = function(class)
    if class == "BP_InteractableGenerator_Master_C" then return actors end
    if class == "BP_TransformLerper_C" then return { lerper } end
    if class == "BP_Chaser_C" then return { actor(52, "BP_Chaser_C", 0) } end
    if class == "W_GameOverScreen_C" then return { {
        IsValid = function() return true end, IsInViewport = function() return true end,
        IsVisible = function() return h.gameOver == true end,
    } } end
    return {}
end
package.loaded.UEHelpers = {
    GetWorld = function() return world end, GetPlayer = function() return h.spectating and spectator or pawn end,
    GetPlayerController = function() return controller end,
    GetGameplayStatics = function() return {
        GetRealTimeSeconds = function() return h.now end,
        SetGamePaused = function() h.pauseResets = (h.pauseResets or 0) + 1 end,
        IsGamePaused = function() return h.paused == true end,
        OpenLevel = function(_, _, map) h.travels[#h.travels + 1] = map end,
    } end,
}
FName = function(value) return value end
StaticFindObject = function() return { IsValid = function() return true end } end
LoopInGameThreadWithDelay = function(_, tick) h.callback = tick; return 1 end
CancelDelayedAction = function() h.cancelled = true end
RegisterHook = function(path, callback) h.hooks[path] = callback end
os.remove = function(path) h.files[path] = nil end
os.time = function() return 1796669000 end
io.open = function(path, mode)
    if mode == "rb" then
        if not h.files[path] then return end
        return { read = function(_, count) return h.files[path]:sub(1, count) end, close = function() return true end }
    end
    if h.failWrite then return end
    return { write = function(_, packet) h.files[path] = packet; return true end, close = function() return true end }
end
local function param(value) return { get = function() return value end } end
h.select = function(index, distant)
    local a = index == 0 and panel or actors[index]
    h.position = distant and { X = -10000, Y = 0, Z = 160 } or { X = a.position.X, Y = a.position.Y, Z = a.position.Z + 160 }
    h.hooks["/Script/ProjectX.Item:OnSelected"](param(a), param(controller))
    -- The native call is only allowed to activate available items.
    if a.bAvailableForPickup then a:OnItemInteracted(pawn) end
end
h.interact = function(index)
    local a = actors[index]
    h.position = { X = a.position.X, Y = a.position.Y, Z = a.position.Z + 160 }
    h.hooks["/Script/ProjectX.InteractionComponent:Server_Select"](param(interaction), param(a.InteractableComponent))
    if a.bAvailableForPickup then a:OnItemInteracted(pawn) end
end
h.tick = function()
    h.now = h.now + 0.25
    if not h.cancelled then h.callback() end
end
h.fatal = function()
    h.caught, h.gameOver = true, true
end
h.restart = function()
    h.address, h.caught, h.score, h.gameOver = h.address + 1, false, 0, false
    panel.bIsFunctional = false
    for _, a in ipairs(actors) do a.bAvailableForPickup = true end
end
h.clickRetry = function()
    h.hooks["/Game/Blueprints/UI/Slender/GameOver/W_GameOverScreen.W_GameOverScreen_C:BndEvt__W_GameOverScreen_btn_retry_K2Node_ComponentBoundEvent_0_Clicked__DelegateSignature"]()
    h.gameOver = false
end
h.packet = function() return require("abyss_protocol").parse(h.files["/mailbox/out.abyss"]) end
require("abyss").start("/mailbox", harnessRole,
    function(message) h.logs[#h.logs + 1] = message end,
    function(map) h.follow[#h.follow + 1] = map end)
return h
