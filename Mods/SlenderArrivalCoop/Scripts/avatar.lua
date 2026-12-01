local avatar = {}

local OUTER_RING = {
    { 1, 0.55 }, { 0.55, 1 }, { -0.55, 1 }, { -1, 0.55 },
    { -1, -0.55 }, { -0.55, -1 }, { 0.55, -1 }, { 1, -0.55 },
}

local COLORS = {
    host = {
        jacket = { R = 0.06, G = 0.30, B = 0.24, A = 1 },
        pack = { R = 0.55, G = 0.32, B = 0.10, A = 1 },
        trim = { R = 0.74, G = 0.65, B = 0.32, A = 1 },
    },
    guest = {
        jacket = { R = 0.61, G = 0.19, B = 0.08, A = 1 },
        pack = { R = 0.13, G = 0.27, B = 0.37, A = 1 },
        trim = { R = 0.49, G = 0.73, B = 0.72, A = 1 },
    },
}
local COMMON = {
    skin = { R = 0.66, G = 0.44, B = 0.29, A = 1 },
    fabric = { R = 0.14, G = 0.17, B = 0.22, A = 1 },
    leather = { R = 0.09, G = 0.06, B = 0.05, A = 1 },
    metal = { R = 0.34, G = 0.39, B = 0.40, A = 1 },
}

local function vector(x, y, z)
    return { X = x, Y = y, Z = z }
end

local function face(mesh, a, b, c, d)
    local ab, ac = vector(b.X - a.X, b.Y - a.Y, b.Z - a.Z), vector(c.X - a.X, c.Y - a.Y, c.Z - a.Z)
    local x, y, z = ab.Y * ac.Z - ab.Z * ac.Y, ab.Z * ac.X - ab.X * ac.Z, ab.X * ac.Y - ab.Y * ac.X
    local length = math.sqrt(x * x + y * y + z * z)
    local normal = vector(x / length, y / length, z / length)
    local first = #mesh.vertices
    for _, point in ipairs({ a, b, c, d }) do
        mesh.vertices[#mesh.vertices + 1] = point
        mesh.normals[#mesh.normals + 1] = normal
    end
    -- Unreal faces the side with clockwise vertex order when viewed from outside.
    for _, index in ipairs(d and { 0, 2, 1, 0, 3, 2 } or { 0, 2, 1 }) do
        mesh.triangles[#mesh.triangles + 1] = first + index
    end
end

-- Profiles are {height, front-to-back radius, side-to-side radius} in centimeters.
local function loft(mesh, centerX, centerY, profiles)
    local rings = {}
    for i, profile in ipairs(profiles) do
        local points = {}
        for j, corner in ipairs(OUTER_RING) do
            points[j] = vector(centerX + profile[2] * corner[1], centerY + profile[3] * corner[2], profile[1])
        end
        rings[i] = points
    end
    for i = 1, #rings - 1 do
        for j = 1, #OUTER_RING do
            local nextIndex = j % #OUTER_RING + 1
            face(mesh, rings[i][j], rings[i][nextIndex], rings[i + 1][nextIndex], rings[i + 1][j])
        end
    end
    local bottom, top = rings[1], rings[#rings]
    local baseCenter = vector(centerX, centerY, profiles[1][1])
    local topCenter = vector(centerX, centerY, profiles[#profiles][1])
    for j = 1, #OUTER_RING do
        local nextIndex = j % #OUTER_RING + 1
        face(mesh, baseCenter, bottom[nextIndex], bottom[j])
        face(mesh, topCenter, top[j], top[nextIndex])
    end
end

local function shape(sections, color, x, y, profiles)
    local mesh = sections[color]
    if not mesh then
        mesh = { vertices = {}, triangles = {}, normals = {} }
        sections[color] = mesh
    end
    loft(mesh, x, y, profiles)
end

local function body(role)
    local sections = {}
    shape(sections, "fabric", 0, 0, { { 77, 13, 20 }, { 88, 15, 21 }, { 98, 13, 20 } })
    shape(sections, "jacket", 0, 0, { { 87, 14, 20 }, { 115, 16, 23 }, { 138, 15, 25 }, { 146, 10, 16 } })
    shape(sections, "skin", 0, 0, { { 142, 7, 7 }, { 149, 8, 8 }, { 154, 7, 7 } })
    shape(sections, "skin", 3, 0, { { 149, 7, 7 }, { 155, 10, 9 }, { 167, 11, 10 }, { 173, 8, 8 } })
    shape(sections, "skin", 13, 0, { { 156, 2, 2 }, { 160, 3, 2.2 }, { 165, 1, 1.5 } })
    for _, y in ipairs({ -4.5, 4.5 }) do
        shape(sections, "leather", 13.6, y, { { 162, 0.9, 1.3 }, { 164, 0.9, 1.3 } })
    end
    shape(sections, "fabric", 1, 0, { { 164, 11, 11 }, { 174, 12, 11 }, { 180, 8, 8 } })
    if role == "guest" then
        shape(sections, "fabric", 10, 0, { { 167, 12, 11 }, { 170, 12, 11 } })
    end
    shape(sections, "pack", -20, 0, { { 92, 8, 13 }, { 97, 13, 17 }, { 134, 12, 17 }, { 144, 7, 12 } })
    shape(sections, "trim", -32, 0, { { 108, 3, 11 }, { 127, 4, 12 }, { 131, 2, 10 } })
    if role == "host" then
        shape(sections, "trim", -22, 0, { { 140, 5, 18 }, { 145, 8, 20 }, { 152, 8, 20 }, { 156, 5, 18 } })
    end
    for _, y in ipairs({ -13, 13 }) do
        shape(sections, "leather", 13, y, { { 98, 3, 2.3 }, { 136, 3.5, 2.5 }, { 145, 2, 2.5 } })
    end
    shape(sections, "trim", 16, 0, { { 121, 2.5, 16 }, { 124, 2.5, 16 } })
    return sections
end

local function arm(flashlight)
    local sections = {}
    shape(sections, "jacket", 0, 0, { { -47, 5, 5 }, { -27, 7, 7 }, { -5, 9, 8 }, { 4, 7, 6 } })
    shape(sections, "trim", 0, 0, { { -47, 5.2, 5.2 }, { -43, 5.5, 5.5 } })
    shape(sections, "leather", 0, 0, { { -58, 4, 4 }, { -53, 5, 5 }, { -47, 4.5, 4.5 } })
    if flashlight then
        shape(sections, "metal", 6, 0, { { -59, 4, 4 }, { -40, 4, 4 }, { -36, 5.7, 5.7 } })
        shape(sections, "trim", 6, 0, { { -36, 4.5, 4.5 }, { -35, 4.5, 4.5 } })
    end
    return sections
end

local function leg()
    local sections = {}
    shape(sections, "fabric", 0, 0, { { -66, 6, 6 }, { -40, 8, 8 }, { -8, 10, 9 }, { 4, 9, 9 } })
    shape(sections, "leather", 5, 0, { { -84, 15, 8 }, { -79, 15, 8 }, { -66, 8, 7 }, { -62, 6, 6 } })
    shape(sections, "trim", 5, 0, { { -83, 15.2, 8.2 }, { -81, 15.2, 8.2 } })
    return sections
end

local function addPart(actor, componentClass, material, colors, pivot, sections)
    local transform = { Translation = pivot, Rotation = { X = 0, Y = 0, Z = 0, W = 1 }, Scale3D = vector(1, 1, 1) }
    local component = actor:AddComponentByClass(componentClass, false, transform, false)
    assert(component:IsValid(), "could not create an avatar mesh component")
    local index = 0
    for color, mesh in pairs(sections) do
        component:CreateMeshSection_LinearColor(index, mesh.vertices, mesh.triangles, mesh.normals,
            {}, {}, {}, {}, {}, {}, false, true)
        local tint = component:CreateDynamicMaterialInstance(index, material, FName("None"))
        assert(tint:IsValid(), "could not create an avatar material")
        tint:SetVectorParameterValue(FName("Color"), colors[color] or COMMON[color])
        index = index + 1
    end
    assert(component:GetNumSections() == index, "avatar mesh sections were not created")
    return component
end

function avatar.spawn(world, feet, rotation, role)
    local actor
    local ok, result = pcall(function()
        local actorClass = StaticFindObject("/Script/Engine.StaticMeshActor")
        local componentClass = StaticFindObject("/Script/ProceduralMeshComponent.ProceduralMeshComponent")
        local materialPath = "/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"
        local material = StaticFindObject(materialPath)
        if not material:IsValid() then
            LoadAsset(materialPath)
            material = StaticFindObject(materialPath)
        end
        assert(actorClass:IsValid() and componentClass:IsValid() and material:IsValid(), "avatar rendering is unavailable")

        actor = world:SpawnActor(actorClass, feet, rotation)
        assert(actor:IsValid(), "could not spawn the avatar")
        actor:SetLifeSpan(3)
        actor:SetActorEnableCollision(false)
        actor.RootComponent:SetMobility(2)

        local colors = COLORS[role]
        addPart(actor, componentClass, material, colors, vector(0, 0, 0), body(role))
        local leftArm = addPart(actor, componentClass, material, colors, vector(0, -24, 140), arm(false))
        local rightArm = addPart(actor, componentClass, material, colors, vector(0, 24, 140), arm(true))
        local leftLeg = addPart(actor, componentClass, material, colors, vector(0, -11, 84), leg())
        local rightLeg = addPart(actor, componentClass, material, colors, vector(0, 11, 84), leg())
        return { actor = actor, limbs = { leftArm, rightArm, leftLeg, rightLeg }, feet = feet, phase = 0 }
    end)
    if not ok then
        if actor and actor:IsValid() then actor:K2_DestroyActor() end
        return nil, tostring(result)
    end
    return result
end

function avatar.update(model, feet, rotation)
    model.actor:K2_SetActorLocationAndRotation(feet, rotation, false, {}, true)
    model.actor:SetLifeSpan(3)
    local dx, dy = feet.X - model.feet.X, feet.Y - model.feet.Y
    local distance = math.sqrt(dx * dx + dy * dy)
    model.feet = feet
    if distance > 1 and distance < 160 then
        model.phase = (model.phase + distance / 23) % (2 * math.pi)
    else
        model.phase = 0
    end
    local swing = math.sin(model.phase)
    local angles = { -20 * swing, 20 * swing, 29 * swing, -29 * swing }
    for i, limb in ipairs(model.limbs) do
        limb:K2_SetRelativeRotation({ Pitch = angles[i], Yaw = 0, Roll = 0 }, false, {}, true)
    end
end

function avatar.destroy(model)
    if model and model.actor:IsValid() then
        model.actor:SetActorHiddenInGame(true)
        model.actor:K2_DestroyActor()
    end
end

return avatar
