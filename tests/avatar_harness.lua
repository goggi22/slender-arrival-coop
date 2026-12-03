local h = { environment = {}, assets = {}, actors = {}, logs = {}, lookups = 0 }
os.getenv = function(key) return h.environment[key] end
local function object(fields)
    fields = fields or {}
    fields.IsValid = function(self) return self.valid ~= false end
    fields.GetFullName = function(self) return self.name end
    return fields
end
local kateSkeleton = object({ name = "Skeleton /Game/KateSkeleton.KateSkeleton" })
local otherSkeleton = object({ name = "Skeleton /Game/MannequinSkeleton.MannequinSkeleton" })
h.meshPath = "/Game/Art/Characters/Slender/Kate/sk_Kate_mixamo.sk_Kate_mixamo"
h.idlePath = "/compatible-idle"
h.walkPath = "/compatible-walk"
h.crouchPath = "/Game/Art/Characters/Slender/Kate/Kate_Crouching_Idle_Anim_mixamo_com.Kate_Crouching_Idle_Anim_mixamo_com"
h.assets[h.meshPath] = object({ name = "SkeletalMesh " .. h.meshPath, Skeleton = kateSkeleton })
h.assets[h.idlePath] = object({ name = "AnimSequence " .. h.idlePath, Skeleton = kateSkeleton })
h.assets[h.walkPath] = object({ name = "AnimSequence " .. h.walkPath, Skeleton = kateSkeleton })
h.assets[h.crouchPath] = object({ name = "AnimSequence " .. h.crouchPath, Skeleton = kateSkeleton })
h.assets["/incompatible"] = object({ name = "AnimSequence /incompatible", Skeleton = otherSkeleton })
h.kateTestPath = "/Game/Art/Characters/Slender/Kate/KateTest1_Anim.KateTest1_Anim"
h.assets[h.kateTestPath] = object({ name = "AnimSequence " .. h.kateTestPath, Skeleton = otherSkeleton })
local missing = object({ valid = false })
StaticFindObject = function(path)
    h.lookups = h.lookups + 1
    if path == "/Script/Engine.Default__KismetMathLibrary" then return require("skeletal_pose_harness").math end
    if path:sub(1, 8) == "/Script/" then return object({ name = path }) end
    if path:sub(1, 8) == "/Engine/" then return object() end
    return h.assets[path] or missing
end
LoadAsset = function(path) return h.assets[path] or missing end
FName = function(name) return name end
local function component()
    local result = object({ sections = 0, playCount = 0 })
    result.SetMobility = function() end
    result.SetVisibility = function() end
    result.SetComponentTickEnabled = function() end
    result.SetSkeletalMeshAsset = function(self, asset) self.asset = asset end
    result.SetSkinnedAssetAndUpdate = function(self, asset)
        if h.failPose then error("poseable mesh unavailable") end
        self.asset = asset
    end
    result.SetRelativeScale3D = function(self, scale) self.scale = scale end
    result.SetAnimationMode = function() end
    result.PlayAnimation = function(self, animation, looping)
        if h.failPlayback then error("animation playback failed") end
        self.animation, self.looping = animation, looping
        self.playCount = self.playCount + 1
    end
    result.GetSkeletalMeshAsset = function() error("opaque component getter must not be used") end
    result.GetNumMaterials = function() return 0 end
    if h.failMaterialLookup then
        result.GetNumMaterials = nil
        setmetatable(result, { __index = function(_, key)
            if key == "GetNumMaterials" then error("material lookup failed") end
        end })
    end
    result.CreateMeshSection_LinearColor = function(self) self.sections = self.sections + 1 end
    result.GetNumSections = function(self) return self.sections end
    result.CreateDynamicMaterialInstance = function() return object({ SetVectorParameterValue = function() end }) end
    result.K2_SetRelativeRotation = function() end
    return result
end
h.world = {
    SpawnActor = function(_, class, position, rotation)
        local actor = object({ position = position, rotation = rotation, class = class.name })
        actor.RootComponent = component()
        actor.SkeletalMeshComponent = actor.RootComponent
        actor.SetLifeSpan = function() end
        actor.SetActorEnableCollision = function() end
        actor.SetActorHiddenInGame = function() end
        actor.K2_DestroyActor = function(self) self.valid = false end
        actor.K2_SetActorLocationAndRotation = function(self, p, r) self.position, self.rotation = p, r end
        actor.AddComponentByClass = function(_, class, _, transform)
            local mesh = component()
            if class.name == "/Script/Engine.PoseableMeshComponent" then
                for key, value in pairs(require("skeletal_pose_harness").new()) do mesh[key] = value end
                mesh.scale = transform.Scale3D
                h.poseMesh = mesh
            end
            return mesh
        end
        h.actors[#h.actors + 1] = actor
        return actor
    end,
}
h.spawn = function(crouched)
    h.avatar = require("avatar")
    return h.avatar.spawn(h.world, { X = 0, Y = 0, Z = 10 }, { Yaw = 25 }, "host", crouched,
        function(message)
            if h.failLogger then error("logger failed") end
            h.logs[#h.logs + 1] = message
        end)
end
h.move = function(model, x, crouched, elapsed)
    h.avatar.update(model, { X = x, Y = 0, Z = 10 }, { Yaw = 45 }, crouched, elapsed)
end
return h
