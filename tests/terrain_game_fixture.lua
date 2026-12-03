local terrainUE = require("UEHelpers")
local terrainAvatar = require("avatar")
local terrainBox = os.getenv("SLENDER_COOP_DIR")
local terrainTimer
terrainTimer = LoopInGameThreadWithDelay(500, function()
    local world, pawn = terrainUE.GetWorld(), terrainUE.GetPlayer()
    if not world:IsValid() or not pawn:IsValid() or not pawn:IsA("/Script/Engine.Character") then return end
    if not world:GetFullName():find("Level01_Prologue", 1, true) then return end
    CancelDelayedAction(terrainTimer)
    local model, platform
    local ok, result = pcall(function()
        local cube = LoadAsset("/Engine/BasicShapes/Cube.Cube")
        assert(cube and cube:IsValid(), "test platform cube unavailable")
        local position = pawn:K2_GetActorLocation()
        local origin = { X = position.X + 3000, Y = position.Y, Z = position.Z + 1800 }
        local system = terrainUE.GetKismetSystemLibrary()
        local function trace(x, y)
            local hit = {}
            local success = system:LineTraceSingle(world, { X=x,Y=y,Z=origin.Z+400 },
                { X=x,Y=y,Z=origin.Z-400 }, 0, false, {pawn}, 0, hit, true,
                {R=0,G=0,B=0,A=1}, {R=0,G=0,B=0,A=1}, 0)
            assert(success and hit.Distance > 0.1, "test platform trace failed")
            return hit.ImpactPoint, hit.ImpactNormal
        end
        local worst, worstDrift, worstNormal = 0, 0, 0
        for index, angles in ipairs({ {0,0}, {18,0}, {-18,0}, {0,18}, {0,-18}, {12,10} }) do
            platform = world:SpawnActor(StaticFindObject("/Script/Engine.StaticMeshActor"), origin,
                {Pitch=angles[1],Yaw=0,Roll=angles[2]})
            platform:SetLifeSpan(30)
            platform.RootComponent:SetMobility(2)
            platform.StaticMeshComponent:SetStaticMesh(cube)
            platform.StaticMeshComponent:SetRelativeScale3D({X=12,Y=12,Z=0.2})
            platform.StaticMeshComponent:SetCollisionEnabled(3)
            platform:SetActorEnableCollision(true)
            local point, normal = trace(origin.X, origin.Y)
            local feet = { X=point.X,Y=point.Y,Z=point.Z }
            local reason
            model, reason = terrainAvatar.spawn(world, feet, {Yaw=index*37}, "host", false)
            assert(model and model.pose and model.terrain, reason or "terrain Kate missing")
            local supported, raised, previous = {}, {}, {}
            for frame=1,160 do
                local travel=frame>100 and -1 or 1
                feet = { X=feet.X+travel*1.2, Y=feet.Y+travel*0.5 }
                feet.Z = point.Z - (normal.X*(feet.X-point.X)+normal.Y*(feet.Y-point.Y))/normal.Z
                terrainAvatar.update(model,feet,{Yaw=index*37+math.max(0,frame-120)},frame>80,0.016)
                assert(model.terrain.sides.Left.plane and model.terrain.sides.Right.plane,
                    "surface cache lost on platform "..index.." frame "..frame..
                    " left="..tostring(model.terrain.sides.Left.plane~=nil)..
                    " right="..tostring(model.terrain.sides.Right.plane~=nil))
                for sideIndex, side in ipairs({"Left","Right"}) do
                    local toe = model.mesh:GetBoneLocationByName(FName(side.."ToeBase"),0)
                    local floor = point.Z - (normal.X*(toe.X-point.X)+normal.Y*(toe.Y-point.Y))/normal.Z
                    local gap = toe.Z-floor
                    assert(gap==gap and gap > -0.15, "toe penetrated slope by "..gap)
                    local cycle=(model.pose.phase/(2*math.pi)+(sideIndex-1)*0.5)%1
                    local planted = cycle<0.5 and model.pose.weight==1
                    if planted then
                        worst=math.max(worst,math.abs(gap))
                        assert(math.abs(gap)<0.2,"support toe left slope by "..gap)
                        supported[side]=true
                        local old=previous[side]
                        if old then
                            local drift=math.sqrt((toe.X-old.X)^2+(toe.Y-old.Y)^2+(toe.Z-old.Z)^2)
                            worstDrift=math.max(worstDrift,drift)
                            assert(drift<0.2,"support toe slid on slope by "..drift)
                        end
                    elseif gap>1 then raised[side]=true end
                    previous[side]=planted and {X=toe.X,Y=toe.Y,Z=toe.Z} or nil
                    local ankle=model.mesh:GetBoneLocationByName(FName(side.."Foot"),0)
                    local soleDepth=(toe.X-ankle.X)*normal.X+(toe.Y-ankle.Y)*normal.Y+(toe.Z-ankle.Z)*normal.Z
                    local expected=model.pose.legs[side].sole.Z*3
                    worstNormal=math.max(worstNormal,math.abs(soleDepth-expected))
                    assert(math.abs(soleDepth-expected)<0.02,"foot did not follow physical normal")
                    local marker = terrainAvatar.markerPosition(model)
                    local crown = model.mesh:GetBoneLocationByName(FName("HeadTop_End"),0)
                    assert(math.abs(marker.Z-crown.Z-24)<0.01,"terrain changed crown marker gap")
                end
            end
            assert(supported.Left and supported.Right and raised.Left and raised.Right,"incomplete terrain gait cycle")
            terrainAvatar.destroy(model);model=nil
            platform:K2_DestroyActor();platform=nil
        end
        return string.format("PASS: 6 physical platforms, 960 updates, standing/crouched slope contact, swing lift, marker; max gap %.6f, drift %.6f, normal error %.6f",worst,worstDrift,worstNormal)
    end)
    if model then pcall(terrainAvatar.destroy,model) end
    if platform then pcall(function() platform:K2_DestroyActor() end) end
    local file=io.open(terrainBox.."/terrain-result.txt","w")
    if file then file:write(ok and result or "FAIL: "..tostring(result));file:close() end
    terrainUE.GetKismetSystemLibrary():QuitGame(world,terrainUE.GetPlayerController(),0,true)
end)
