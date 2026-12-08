local testUE = require("UEHelpers")
local testBox = os.getenv("SLENDER_COOP_DIR")
local testLast, testPending, testTicks = nil, nil, 0
local testPawn
local testPosition={X=0,Y=0,Z=0}
local testWindowReady=false
local testSuppressChaser=false

local function read(name)
    local f = io.open(testBox .. "/" .. name, "r")
    if not f then return end
    local text = f:read("l"); f:close(); return text
end
local function write(name, text)
    local f = assert(io.open(testBox .. "/" .. name, "w"))
    f:write(text); f:close()
end
local function generators(world)
    local list = {}
    for _, actor in ipairs(FindAllOf("BP_InteractableGenerator_Master_C") or {}) do
        if actor:IsValid() and actor:GetWorld():GetAddress() == world:GetAddress()
            and actor:GetClass():GetFName():ToString() == "BP_InteractableGenerator_Master_C" then list[#list + 1] = actor end
    end
    table.sort(list, function(a,b) return a:GetFName():ToString() < b:GetFName():ToString() end)
    return list
end
local function nearby(pawn, actor, offset)
    local p = actor:K2_GetActorLocation()
    pawn:K2_SetActorLocationAndRotation({ X=p.X, Y=p.Y + (offset or 120), Z=p.Z+180 },
        { Pitch=0, Yaw=0, Roll=0 }, false, {}, true)
end

LoopInGameThreadWithDelay(100, function()
    local world, pc, pawn = testUE.GetWorld(), testUE.GetPlayerController(), testUE.GetPlayer()
    if not world:IsValid() or not pc:IsValid() then return end
    if read("test-quit") then testUE.GetKismetSystemLibrary():QuitGame(world, pc, 0, true); return end
    if pawn and pawn:IsValid() and pawn:IsA("/Script/ProjectX.ProjectXCharacter") then testPawn=pawn
    elseif testPawn and testPawn:IsValid() and testPawn:GetWorld():GetAddress()==world:GetAddress() then pawn=testPawn
    else pawn=nil end
    local ok, failure = pcall(function()
        local name = world:GetFullName()
        local inAbyss = name:find("Level03_IntoTheAbyss",1,true) ~= nil
        if inAbyss and not testWindowReady then
            testUE.GetKismetSystemLibrary():ExecuteConsoleCommand(world,"r.SetRes 800x450w",pc)
            testUE.GetKismetSystemLibrary():ExecuteConsoleCommand(world,"t.MaxFPS 60",pc)
            testWindowReady=true
        end
        if testSuppressChaser and inAbyss then
            for _, chaser in ipairs(FindAllOf("BP_Chaser_C") or {}) do
                if chaser:IsValid() and chaser:GetWorld():GetAddress() == world:GetAddress() then
                    chaser:SetActorTickEnabled(false)
                    chaser:SetActorEnableCollision(false)
                    local ai = chaser:GetController()
                    local brain = ai and ai:IsValid() and ai.BrainComponent
                    if brain and brain:IsValid() then brain:StopLogic("Integration test") end
                end
            end
        end
        local list = inAbyss and generators(world) or {}
        local action = read("test-action")
        if action and action ~= testLast then
            testLast = action
            local command, argument = action:match("^%d+ ([%w%-]+) ?(.*)$")
            if command == "place" and inAbyss then
                FindFirstOf("BP_Generator_Manager_C"):PlaceAllActors()
            elseif command == "select" and inAbyss then
                local actor = tonumber(argument) == 0 and world.AuthorityGameMode.ElevatorPanel or list[tonumber(argument)]
                assert(actor and actor:IsValid(), "missing requested actor")
                nearby(pawn, actor)
                if tonumber(argument) == 0 then
                    actor:OnSelected(pc, actor.Mesh)
                else
                    testPending = actor
                end
            elseif command == "repeat" and inAbyss then
                local actor = list[tonumber(argument)]
                nearby(pawn, actor)
                actor:OnSelected(pc, actor.Mesh)
            elseif command == "catch" and inAbyss then
                local spawner = FindFirstOf("BP_AISpawner_C")
                local catcher
                for _, actor in ipairs(FindAllOf("BP_Chaser_C") or {}) do
                    if actor:IsValid() and actor:GetWorld():GetAddress() == world:GetAddress() then catcher=actor;break end
                end
                if not catcher then
                    local p=pawn:K2_GetActorLocation()
                    catcher=world:SpawnActor(spawner.AIToSpawn,{X=p.X+3000,Y=p.Y,Z=p.Z},{Pitch=0,Yaw=0,Roll=0})
                end
                pawn:SetCaught(catcher)
            elseif command == "restart" then
                testPending=nil
                write("test-action-done",action)
                local retry
                for _, widget in ipairs(FindAllOf("W_GameOverScreen_C") or {}) do
                    if widget:IsValid() and widget:IsInViewport() and widget:IsVisible() then retry=widget;break end
                end
                assert(retry,"native retry screen is unavailable")
                retry["BndEvt__W_GameOverScreen_btn_retry_K2Node_ComponentBoundEvent_0_Clicked__DelegateSignature"](
                    retry,"retry","Retry",0,nil)
                testSuppressChaser=true
                return
            elseif command == "exit" and inAbyss then
                local target
                for _, actor in ipairs(FindAllOf("Actor") or {}) do
                    if actor:IsValid() and actor:GetFName():ToString() == "LevelEndTrigger" then target=actor;break end
                end
                if not target then
                    local dump = io.open(testBox .. "/test-trigger-dump", "w")
                    if dump then
                        for _, actor in ipairs(FindAllOf("Actor") or {}) do
                            if actor:IsValid() and actor:GetWorld():GetAddress() == world:GetAddress() then
                                dump:write(actor:GetFName():ToString(), "\t",
                                    actor:GetClass():GetFName():ToString(), "\t",
                                    actor:GetFullName(), "\n")
                            end
                        end
                        dump:close()
                    end
                    error("missing native LevelEndTrigger")
                end
                local origin, extent = {}, {}
                target:GetActorBounds(false,origin,extent,false,false)
                write("test-exit-target", string.format("%.3f,%.3f,%.3f",origin.X,origin.Y,origin.Z))
                pawn:K2_SetActorLocationAndRotation(origin,{Pitch=0,Yaw=0,Roll=0},false,{},true)
            end
            write("test-action-done",action)
        end
        if testPending and inAbyss then
            if not testPending:IsValid() then testPending=nil else
                local actor=testPending;testPending=nil
                -- Exercise the same native selection RPC used by a completed interaction.
                local interaction=pawn:GetInteractionComponent()
                interaction:Server_Select(actor.InteractableComponent,interaction)
            end
        end
        local score = pc.PlayerState:IsValid() and pc.PlayerState:GetScore() or -1
        local gameOverVisible,gameOverVisibility=false,1
        for _, widget in ipairs(FindAllOf("W_GameOverScreen_C") or {}) do
            if widget:IsValid() and widget:IsInViewport() then
                if widget:IsVisible() then gameOverVisible=true;gameOverVisibility=widget:GetVisibility();break end
            end
        end
        write("test-game-over", string.format("%d\t%d\n",gameOverVisible and 1 or 0,gameOverVisibility))
        local functional = inAbyss and world.AuthorityGameMode.ElevatorPanel.bIsFunctional
        local liftZ = -1
        if inAbyss then
            local elevator=FindFirstOf("BP_MineElevator_C")
            if elevator:IsValid() then liftZ=elevator:K2_GetActorLocation().Z end
        end
        if pawn then testPosition=pawn:K2_GetActorLocation() end
        local p=testPosition
        local caught=pawn and pawn:IsCaught() or gameOverVisible
        local rows={string.format("%s\t%d\t%.0f\t%d\t%d\t%.3f\t%d\t%.3f\t%.3f\t%.3f\n",name,
            world:GetAddress(),score,functional and 1 or 0,caught and 1 or 0,liftZ,
            testUE.GetGameplayStatics():IsGamePaused(world) and 1 or 0,p.X,p.Y,p.Z)}
        for _,a in ipairs(list)do
            local at,r=a:K2_GetActorLocation(),a:K2_GetActorRotation()
            rows[#rows+1]=string.format("%s\t%.3f\t%.3f\t%.3f\t%.3f\t%d\n",a:GetFName():ToString(),at.X,at.Y,at.Z,r.Yaw,a.bAvailableForPickup and 1 or 0)
        end
        write("test-state",table.concat(rows))
        testTicks=testTicks+1
        if testTicks%10==0 then
            local f=io.open(testBox.."/test-history.tsv","a")
            if f then f:write(rows[1]);f:close()end
        end
    end)
    if not ok then write("test-error",tostring(failure)) end
end)
