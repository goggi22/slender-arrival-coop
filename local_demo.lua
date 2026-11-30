-- Start the same scene in both local test clients; only the headless peer moves on its own.
local ue = require("UEHelpers")
local eightPages = os.getenv("SLENDER_COOP_DEMO_CHAPTER") == "eight-pages"
local chapter = eightPages and "/Game/Maps/Slender/Level02_TheEightPages" or "/Game/Maps/Slender/Level01_Prologue"
local isBot = os.getenv("SLENDER_COOP_DEMO_BOT") == "1"
local requestedLevel = false
local chapterTicks = 0
local start, forwardX, forwardY
local side = -1
local startedMatch = false
local botPage

local function layoutAccepted()
    local prepared = io.open(os.getenv("SLENDER_COOP_DIR") .. "/out.pages", "r")
    if not prepared then return false end
    local line = prepared:read("l")
    prepared:close()
    local round = line and line:match("^PGR2\t%d+\t(%d+)\t%d+$")
    return round and round ~= "0"
end

local function pickDemoPage(controller)
    if not botPage then
        if not layoutAccepted() then return end
        for _, actor in ipairs(FindAllOf("BP_PickUp_TheEightPages_C") or {}) do
            if actor:IsValid() and actor.bAvailableForPickup then
                botPage = actor
                break
            end
        end
    end
    if botPage and botPage:IsValid() and botPage.bAvailableForPickup then
        botPage:OnSelected(controller, botPage.Box)
    end
end

local timer
timer = LoopInGameThreadWithDelay(isBot and 2000 or 500, function()
    local world = ue.GetWorld()
    if not world:IsValid() then return end
    local name = world:GetFullName()
    if not requestedLevel and name:find("SlenderMainMenu", 1, true) then
        requestedLevel = true
        ue.GetGameplayStatics():OpenLevel(world, FName(chapter), true, "")
        return
    end
    if not name:find(chapter, 1, true) then return end

    local pawn = ue.GetPlayer()
    if not pawn:IsValid() or not pawn:IsA("/Script/Engine.Character") then return end

    chapterTicks = chapterTicks + 1
    local controller = ue.GetPlayerController()
    if not controller:IsValid() then return end
    if eightPages and not startedMatch then
        if chapterTicks < 4 and not isBot then return end
        controller:StartMatch()
        startedMatch = true
        return
    end

    if not isBot then
        if chapterTicks < 4 then return end
        -- Opening the map directly bypasses the menu code that attaches the camera.
        controller:SetViewTargetWithBlend(pawn, 0, 0, 0, true)
        local camera = controller.PlayerCameraManager
        if camera and camera:IsValid() then camera:StopCameraFade() end
        print("[LocalCoopDemo] Chapter camera ready.\n")
        CancelDelayedAction(timer)
        return
    end

    if eightPages then
        pickDemoPage(controller)
        if botPage and botPage:IsValid() and botPage.bHidden then
            print("[LocalCoopDemo] Bot's page was confirmed.\n")
            CancelDelayedAction(timer)
        end
        return
    end

    local rotation = pawn:K2_GetActorRotation()
    if not start then
        start = pawn:K2_GetActorLocation()
        local heading = math.rad(rotation.Yaw)
        forwardX, forwardY = math.cos(heading), math.sin(heading)
    end

    local target = {
        X = start.X + 330 * forwardX - side * 125 * forwardY,
        Y = start.Y + 330 * forwardY + side * 125 * forwardX,
        Z = start.Z + 30,
    }
    side = -side
    if pawn:K2_TeleportTo(target, rotation) then
        print(string.format("[LocalCoopBot] Moved to (%.2f, %.2f, %.2f)\n", target.X, target.Y, target.Z))
    end
end)
