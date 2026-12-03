local harness = {}
local references = {
    { "Hips", nil, 0, 0, 100 }, { "Spine2", "Hips", 0, 0, 50 }, { "head", "Spine2", 0, 0, 30 },
    { "LeftArm", "Spine2", -25, 0, 10 }, { "LeftForeArm", "LeftArm", 0, 0, -35 },
    { "RightArm", "Spine2", 25, 0, 10 }, { "RightForeArm", "RightArm", 0, 0, -35 },
    { "LeftUpLeg", "Hips", -8, 0, 0 }, { "LeftLeg", "LeftUpLeg", 0, 0, -45 },
    { "LeftFoot", "LeftLeg", 0, 0, -45 }, { "LeftToeBase", "LeftFoot", 0, -15, -10 },
    { "RightUpLeg", "Hips", 8, 0, 0 }, { "RightLeg", "RightUpLeg", 0, 0, -45 },
    { "RightFoot", "RightLeg", 0, 0, -45 }, { "RightToeBase", "RightFoot", 0, -15, -10 },
}
local function key(bone) return type(bone) == "table" and bone.name or bone end
local function quaternion(rotation)
    local pitch, yaw, roll = math.rad(rotation.Pitch or 0) / 2,
        math.rad(rotation.Yaw or 0) / 2, math.rad(rotation.Roll or 0) / 2
    local sp, cp, sy, cy, sr, cr = math.sin(pitch), math.cos(pitch),
        math.sin(yaw), math.cos(yaw), math.sin(roll), math.cos(roll)
    return {
        X = cr * sp * sy - sr * cp * cy,
        Y = -cr * sp * cy - sr * cp * sy,
        Z = cr * cp * sy - sr * sp * cy,
        W = cr * cp * cy + sr * sp * sy,
    }
end

local function multiply(a, b)
    return {
        X = a.W * b.X + a.X * b.W + a.Y * b.Z - a.Z * b.Y,
        Y = a.W * b.Y - a.X * b.Z + a.Y * b.W + a.Z * b.X,
        Z = a.W * b.Z + a.X * b.Y - a.Y * b.X + a.Z * b.W,
        W = a.W * b.W - a.X * b.X - a.Y * b.Y - a.Z * b.Z,
    }
end

local function inverse(q) return { X = -q.X, Y = -q.Y, Z = -q.Z, W = q.W } end

local function rotate(q, point)
    local tx = 2 * (q.Y * point.Z - q.Z * point.Y)
    local ty = 2 * (q.Z * point.X - q.X * point.Z)
    local tz = 2 * (q.X * point.Y - q.Y * point.X)
    return {
        X = point.X + q.W * tx + q.Y * tz - q.Z * ty,
        Y = point.Y + q.W * ty + q.Z * tx - q.X * tz,
        Z = point.Z + q.W * tz + q.X * ty - q.Y * tx,
    }
end

local function rotator(q)
    local sinPitch = math.max(-1, math.min(1, 2 * (q.Z * q.X - q.W * q.Y)))
    local pitch = math.asin(sinPitch)
    local yaw, roll
    if math.abs(sinPitch) >= 1 - 1e-14 then
        -- At gimbal lock, choose zero roll and preserve the equivalent orientation.
        pitch = sinPitch >= 0 and math.pi / 2 or -math.pi / 2
        yaw = math.atan(2 * (q.W * q.Z - q.X * q.Y), 1 - 2 * (q.X * q.X + q.Z * q.Z))
        roll = 0
    else
        yaw = math.atan(2 * (q.W * q.Z + q.X * q.Y), 1 - 2 * (q.Y * q.Y + q.Z * q.Z))
        roll = math.atan(-2 * (q.W * q.X + q.Y * q.Z), 1 - 2 * (q.X * q.X + q.Y * q.Y))
    end
    return { Pitch = math.deg(pitch), Yaw = math.deg(yaw), Roll = math.deg(roll) }
end

local function transform(mesh, name)
    local bone = mesh.bones[name]
    local rotation = quaternion({ Pitch = bone.pitch, Yaw = bone.yaw, Roll = bone.roll })
    if not bone.parent then return { X = bone.X, Y = bone.Y, Z = bone.Z, rotation = rotation } end
    local parent = transform(mesh, bone.parent)
    local offset = rotate(parent.rotation, bone)
    return {
        X = parent.X + offset.X,
        Y = parent.Y + offset.Y,
        Z = parent.Z + offset.Z,
        rotation = multiply(parent.rotation, rotation),
    }
end

function harness.new()
    local mesh = { bones = {}, names = {}, writes = 0 }
    for _, item in ipairs(references) do
        mesh.bones[item[1]] = {
            parent = item[2], X = item[3], Y = item[4], Z = item[5],
            pitch = 0, yaw = 0, roll = 0, ref = item,
            refTransform = { X = item[3], Y = item[4], Z = item[5], Pitch = 0, Yaw = 0, Roll = 0 },
        }
        mesh.names[#mesh.names + 1] = { name = item[1], ToString = function(self) return self.name end }
    end
    mesh.GetNumBones = function(self) return #self.names end
    mesh.GetBoneName = function(self, index) return self.names[index + 1] end
    mesh.GetBoneLocationByName = function(self, bone, space)
        assert(space == 1, "expected component space")
        local point = transform(self, key(bone))
        local result = rotator(point.rotation)
        result.X, result.Y, result.Z = point.X, point.Y, point.Z
        return result
    end
    mesh.GetBoneRotationByName = function(self, bone, space)
        assert(space == 1)
        return rotator(transform(self, key(bone)).rotation)
    end
    mesh.SetBoneRotationByName = function(self, bone, rotation, space)
        assert(space == 1)
        local joint = self.bones[key(bone)]
        local localRotation = quaternion(rotation)
        if joint.parent then
            localRotation = multiply(inverse(transform(self, joint.parent).rotation), localRotation)
        end
        local angles = rotator(localRotation)
        joint.pitch, joint.yaw, joint.roll = angles.Pitch, angles.Yaw, angles.Roll
        self.writes = self.writes + 1
    end
    mesh.SetBoneLocationByName = function(self, bone, point, space)
        assert(space == 1)
        local joint = self.bones[key(bone)]
        local offset = { X = point.X, Y = point.Y, Z = point.Z }
        if joint.parent then
            local parent = transform(self, joint.parent)
            offset = rotate(inverse(parent.rotation), {
                X = point.X - parent.X, Y = point.Y - parent.Y, Z = point.Z - parent.Z,
            })
        end
        joint.X, joint.Y, joint.Z = offset.X, offset.Y, offset.Z
        self.writes = self.writes + 1
    end
    mesh.ResetBoneTransformByName = function(self, bone)
        local joint = self.bones[key(bone)]
        local reference = joint.refTransform
        joint.X, joint.Y, joint.Z = reference.X, reference.Y, reference.Z
        joint.pitch, joint.yaw, joint.roll = reference.Pitch, reference.Yaw, reference.Roll
    end
    return mesh
end

harness.math = { ComposeRotators = function(_, a, b)
    return rotator(multiply(quaternion(b), quaternion(a)))
end }
return harness
