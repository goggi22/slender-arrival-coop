-- Start the same scene in both local test clients; only the headless peer moves on its own.
local ue = require("UEHelpers")
local selected = os.getenv("SLENDER_COOP_DEMO_CHAPTER")
local eightPages = selected == "eight-pages"
local abyss = selected == "abyss"
local chapter = eightPages and "/Game/Maps/Slender/Level02_TheEightPages"
    or abyss and "/Game/Maps/Slender/Level03_IntoTheAbyss" or "/Game/Maps/Slender/Level01_Prologue"
local isBot = os.getenv("SLENDER_COOP_DEMO_BOT") == "1"
local requestedLevel = false
local chapterTicks = 0
local start, forwardX, forwardY, lastMoveAt, waypointSince
local waypoint = 1
local WALK_ROUTE = { { 300, -150 }, { 300, 150 }, { 100, 150 }, { 100, -150 } }
-- Movement input is consumed every engine frame, including uncapped headless frames.
local BOT_UPDATE_MS = 0
local WALK_SPEED = 160
local nextWalkLog = 0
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
timer = LoopInGameThreadWithDelay(isBot and not eightPages and not abyss and BOT_UPDATE_MS or isBot and 2000 or 500, function()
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
    if (eightPages or abyss) and not startedMatch then
        if chapterTicks < 4 and not isBot then return end
        controller:StartMatch()
        startedMatch = true
        return
    end

    if not isBot or abyss then
        if chapterTicks < 4 then return end
        -- Opening the map directly bypasses the menu code that attaches the camera.
        if abyss then ue.GetGameplayStatics():SetGamePaused(world, false) end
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

    local position = pawn:K2_GetActorLocation()
    local now = ue.GetGameplayStatics():GetRealTimeSeconds(world)
    if not start then
        start = { X = position.X, Y = position.Y, Z = position.Z }
        local heading = math.rad(pawn:K2_GetActorRotation().Yaw)
        forwardX, forwardY = math.cos(heading), math.sin(heading)
        lastMoveAt, waypointSince = now, now
        controller:StartMatch()
        controller:ResetIgnoreMoveInput()
        pawn.CharacterMovement.MaxWalkSpeed = WALK_SPEED
        print("[LocalCoopBot] Walking with character movement, collision and gravity.\n")
    end

    local forward, side = WALK_ROUTE[waypoint][1], WALK_ROUTE[waypoint][2]
    local dx = start.X + forward * forwardX - side * forwardY - position.X
    local dy = start.Y + forward * forwardY + side * forwardX - position.Y
    local distance = math.sqrt(dx * dx + dy * dy)
    if distance < 35 or now - waypointSince >= 6 then
        waypoint = waypoint % #WALK_ROUTE + 1
        waypointSince = now
        return
    end

    local elapsed = math.min(math.max(now - lastMoveAt, 0), 0.1)
    lastMoveAt = now
    local yaw = pawn:K2_GetActorRotation().Yaw
    local targetYaw = math.deg(math.atan(dy, dx))
    local turn = (targetYaw - yaw + 180) % 360 - 180
    yaw = yaw + math.max(-120 * elapsed, math.min(120 * elapsed, turn))
    local rotation = { Pitch = 0, Yaw = yaw, Roll = 0 }
    controller:SetControlRotation(rotation)
    pawn:K2_SetActorRotation(rotation, false)
    pawn:AddMovementInput({ X = dx / distance, Y = dy / distance, Z = 0 }, 1, true)
    if now >= nextWalkLog then
        nextWalkLog = now + 2
        print(string.format("[LocalCoopBot] Walking at (%.2f, %.2f, %.2f), waypoint=%d, grounded=%s\n",
            position.X, position.Y, position.Z, waypoint, tostring(pawn.CharacterMovement:IsMovingOnGround())))
    end
end)
