from pathlib import Path
import math
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua skeletal pose tests")
class SkeletalPoseTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().scripts = SCRIPTS.as_posix()
        self.lua.globals().testDirectory = TESTS.as_posix()
        self.lua.execute('''
            package.path = scripts .. "/?.lua;" .. testDirectory .. "/?.lua;" .. package.path
            harness = require("skeletal_pose_harness")
            StaticFindObject = function() return harness.math end
            pose = require("skeletal_pose")
            mesh = harness.new()
            state = pose.bind(mesh)
            pose.update(state, 0, false)
        ''')

    def gait_metrics(self, direction, crouched, stride_scale=1):
        return self.lua.eval('''function(dx, dy, crouched, strideScale)
            local sample = pose.bind(harness.new(), strideScale)
            local direction = { X = dx, Y = dy }
            local metrics = {
                drift = 0, groundError = 0, penetration = 0, segmentError = 0,
                separation = math.huge, swingClearance = math.huge,
                kneeBend = math.huge, maxCoordinate = 0,
                stanceSamples = { 0, 0 }, swingSamples = { 0, 0 }, finite = true,
            }
            local previous = {}
            local actorX, actorY = 0, 0
            local function length(a, b)
                return math.sqrt((a.X-b.X)^2 + (a.Y-b.Y)^2 + (a.Z-b.Z)^2)
            end
            for frame = 1, 768 do
                local distance = 0.75 * strideScale
                actorX, actorY = actorX + dx * distance, actorY + dy * distance
                pose.update(sample, distance, crouched, 0.016, direction)
                local feet = {}
                for index, side in ipairs({ "Left", "Right" }) do
                    local hip = sample.mesh:GetBoneLocationByName(side .. "UpLeg", 1)
                    local knee = sample.mesh:GetBoneLocationByName(side .. "Leg", 1)
                    local foot = sample.mesh:GetBoneLocationByName(side .. "Foot", 1)
                    local toe = sample.mesh:GetBoneLocationByName(side .. "ToeBase", 1)
                    feet[index] = foot
                    for _, point in ipairs({ hip, knee, foot, toe }) do
                        for _, axis in ipairs({ "X", "Y", "Z" }) do
                            local value = point[axis]
                            metrics.finite = metrics.finite and value == value and math.abs(value) < math.huge
                            metrics.maxCoordinate = math.max(metrics.maxCoordinate, math.abs(value))
                        end
                    end
                    metrics.segmentError = math.max(metrics.segmentError,
                        math.abs(length(hip, knee) - sample.legs[side].upper),
                        math.abs(length(knee, foot) - sample.legs[side].lower))
                    local axis = { X = foot.X-hip.X, Y = foot.Y-hip.Y, Z = foot.Z-hip.Z }
                    local along = ((knee.X-hip.X)*axis.X + (knee.Y-hip.Y)*axis.Y
                        + (knee.Z-hip.Z)*axis.Z) / length(hip, foot)^2
                    -- The knee must lie on Kate's -Y side of the hip-to-ankle axis.
                    metrics.kneeBend = math.min(metrics.kneeBend, hip.Y + along*axis.Y - knee.Y)
                    local cycle = (sample.phase / (2*math.pi) + (index-1)*0.5) % 1
                    local world = { X = actorX + foot.X*1.75*strideScale,
                        Y = actorY + foot.Y*1.75*strideScale, Z = foot.Z*1.75*strideScale }
                    if sample.weight == 1 then
                        metrics.penetration = math.max(metrics.penetration,
                            sample.ground - foot.Z, sample.ground - toe.Z)
                        if cycle < 0.5 then
                            metrics.groundError = math.max(metrics.groundError, math.abs(toe.Z-sample.ground))
                            if previous[index] then
                                metrics.drift = math.max(metrics.drift, length(world, previous[index]))
                                metrics.stanceSamples[index] = metrics.stanceSamples[index] + 1
                            end
                        elseif cycle > 0.65 and cycle < 0.85 then
                            metrics.swingClearance = math.min(metrics.swingClearance, toe.Z-sample.ground)
                            metrics.swingSamples[index] = metrics.swingSamples[index] + 1
                        end
                    end
                    previous[index] = sample.weight == 1 and cycle < 0.5 and world or nil
                end
                metrics.separation = math.min(metrics.separation, feet[2].X - feet[1].X)
            end
            return metrics
        end''')(*direction, crouched, stride_scale)

    def test_directional_gaits_keep_support_stationary_and_preserve_leg_geometry(self):
        diagonal = 2 ** -0.5
        directions = {
            "forward": (0, -1), "backward": (0, 1),
            "left": (-1, 0), "right": (1, 0),
            "forward_left": (-diagonal, -diagonal),
            "forward_right": (diagonal, -diagonal),
            "backward_left": (-diagonal, diagonal),
            "backward_right": (diagonal, diagonal),
        }
        for name, direction in directions.items():
            for crouched in (False, True):
                for scale in (1, 3 / 1.75):
                    metrics = self.gait_metrics(direction, crouched, scale)
                    for side in (1, 2):
                        with self.subTest(direction=name, crouched=crouched, scale=scale, side=side):
                            self.assertGreater(metrics.stanceSamples[side], 50)
                            self.assertGreater(metrics.swingSamples[side], 20)
                    checks = {
                        "world_support_drift": (metrics.drift, 1e-5),
                        "support_toe_ground_error": (metrics.groundError, 1e-5),
                        "ground_penetration": (metrics.penetration, 1e-5),
                        "segment_length_error": (metrics.segmentError, 1e-5),
                    }
                    for invariant, (value, tolerance) in checks.items():
                        with self.subTest(direction=name, crouched=crouched, scale=scale, invariant=invariant):
                            self.assertLessEqual(value, tolerance)
                    with self.subTest(direction=name, crouched=crouched, scale=scale, invariant="clearance_and_order"):
                        self.assertTrue(metrics.finite)
                        self.assertLess(metrics.maxCoordinate, 1000)
                        self.assertGreater(metrics.separation, 0)
                        self.assertGreater(metrics.swingClearance, 0.5)
                    if name == "backward":
                        with self.subTest(crouched=crouched, scale=scale, invariant="forward_knee_bend"):
                            self.assertGreater(metrics.kneeBend, 0.1)

    def transition_metrics(self, transition, crouched, stride_scale, pause=False):
        return self.lua.eval('''function(transition, crouched, strideScale, pause)
            local sample = pose.bind(harness.new(), strideScale)
            local scale = 1.75 * strideScale
            local actorX, actorY, yaw = 0, 0, 0
            local previous = {}
            local metrics = { ankleDrift = 0, toeDrift = 0, gapDrift = 0,
                groundError = 0, segmentError = 0, reachRatio = 0,
                boundarySamples = 0, supportSamples = { 0, 0 }, finite = true }
            local function distance(a, b)
                return math.sqrt((a.X-b.X)^2 + (a.Y-b.Y)^2 + (a.Z-b.Z)^2)
            end
            local function world(point)
                local cosine, sine = math.cos(yaw), math.sin(yaw)
                return { X = actorX + scale*(point.X*cosine-point.Y*sine),
                    Y = actorY + scale*(point.X*sine+point.Y*cosine), Z = scale*point.Z }
            end
            for frame = 1, 120 do
                local dx, dy, heading = 0, -1, 0
                if frame > 60 then
                    if transition == "reverse" then dy = 1
                    elseif transition == "left" then dx, dy = -1, 0
                    elseif transition == "right" then dx, dy = 1, 0
                    elseif transition == "heading" then heading = math.rad(frame-60)
                    else error("unknown transition") end
                end
                local yawChange = math.deg(heading-yaw)
                yaw = heading
                actorX, actorY = actorX+2*dx, actorY+2*dy
                local direction = { X = dx*math.cos(yaw)+dy*math.sin(yaw),
                    Y = -dx*math.sin(yaw)+dy*math.cos(yaw) }
                pose.update(sample, 2, crouched, 0.016, direction, yawChange)
                for index, side in ipairs({ "Left", "Right" }) do
                    local hip = sample.mesh:GetBoneLocationByName(side.."UpLeg", 1)
                    local knee = sample.mesh:GetBoneLocationByName(side.."Leg", 1)
                    local ankle = sample.mesh:GetBoneLocationByName(side.."Foot", 1)
                    local leg = sample.legs[side]
                    metrics.segmentError = math.max(metrics.segmentError,
                        math.abs(distance(hip,knee)-leg.upper), math.abs(distance(knee,ankle)-leg.lower))
                    metrics.reachRatio = math.max(metrics.reachRatio,
                        distance(hip,ankle)/(leg.upper+leg.lower))
                    local cycle = (sample.phase/(2*math.pi)+(index-1)*0.5) % 1
                    local planted = sample.weight == 1 and cycle < 0.5
                    for _, suffix in ipairs({ "Foot", "ToeBase" }) do
                        local name = side..suffix
                        local point = sample.mesh:GetBoneLocationByName(name, 1)
                        local contact = world(point)
                        for _, axis in ipairs({ "X", "Y", "Z" }) do
                            local value = contact[axis]
                            metrics.finite = metrics.finite and value == value and math.abs(value) < math.huge
                        end
                        if planted and suffix == "ToeBase" then
                            metrics.groundError = math.max(metrics.groundError, math.abs(point.Z-sample.ground))
                        end
                        if planted and previous[name] and frame > 60 then
                            local key = suffix == "Foot" and "ankleDrift" or "toeDrift"
                            metrics[key] = math.max(metrics[key], distance(contact,previous[name]))
                            if suffix == "Foot" then
                                metrics.supportSamples[index] = metrics.supportSamples[index]+1
                                if frame == 61 then metrics.boundarySamples = metrics.boundarySamples+1 end
                            end
                        end
                        previous[name] = planted and contact or nil
                    end
                end
                if pause and frame == 61 then
                    local before = {}
                    for _, name in ipairs({ "LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase" }) do
                        before[name] = world(sample.mesh:GetBoneLocationByName(name, 1))
                    end
                    pose.update(sample, 0, crouched, 0.032, { X=0, Y=0 }, 0)
                    for name, point in pairs(before) do
                        local after = world(sample.mesh:GetBoneLocationByName(name, 1))
                        metrics.gapDrift = math.max(metrics.gapDrift, distance(point,after))
                    end
                end
            end
            return metrics
        end''')(transition, crouched, stride_scale, pause)

    def assert_transition_contacts(self, metrics):
        self.assertTrue(metrics.finite)
        self.assertGreater(metrics.boundarySamples, 0, "transition must occur during an existing support phase")
        for side in (1, 2):
            self.assertGreater(metrics.supportSamples[side], 5, "both feet must provide support after turning")
        self.assertLessEqual(metrics.segmentError, 1e-5)
        self.assertLessEqual(metrics.reachRatio, 1 + 1e-5)
        self.assertLessEqual(metrics.groundError, 1e-5)
        for contact, drift in (("ankle", metrics.ankleDrift), ("toe", metrics.toeDrift)):
            with self.subTest(contact=contact):
                self.assertLessEqual(drift, 0.05,
                    f"planted {contact} drift={drift:.6g} world units; max leg reach ratio={metrics.reachRatio:.6g}")

    def test_reversal_and_forward_to_strafe_preserve_world_support_contacts(self):
        for transition in ("reverse", "left", "right"):
            for crouched in (False, True):
                for scale in (1, 3 / 1.75):
                    with self.subTest(transition=transition, crouched=crouched, scale=scale):
                        self.assert_transition_contacts(self.transition_metrics(transition, crouched, scale))

    def test_changing_heading_preserves_world_support_contacts(self):
        for crouched in (False, True):
            for scale in (1, 3 / 1.75):
                with self.subTest(crouched=crouched, scale=scale):
                    self.assert_transition_contacts(self.transition_metrics("heading", crouched, scale))

    def test_packet_gap_after_turn_preserves_pose_and_resumed_support(self):
        for transition in ("reverse", "left", "right", "heading"):
            for crouched in (False, True):
                for scale in (1, 3 / 1.75):
                    with self.subTest(transition=transition, crouched=crouched, scale=scale):
                        metrics = self.transition_metrics(transition, crouched, scale, pause=True)
                        self.assertLessEqual(metrics.gapDrift, 0.05,
                            f"32 ms packet gap moved a foot by {metrics.gapDrift:.6g} world units")
                        self.assert_transition_contacts(metrics)

    def test_direction_normalization_default_forward_and_unsigned_reverse_phase(self):
        self.lua.execute('''
            local implicit = pose.bind(harness.new())
            local forward = pose.bind(harness.new())
            local backward = pose.bind(harness.new())
            local unit = pose.bind(harness.new())
            local scaled = pose.bind(harness.new())
            local previous = 0
            for frame = 1, 256 do
                pose.update(implicit, 2, false, 0.016)
                pose.update(forward, 2, false, 0.016, { X=0, Y=-1 })
                pose.update(backward, 2, false, 0.016, { X=0, Y=1 })
                pose.update(unit, 2, false, 0.016, { X=0.6, Y=0.8 })
                pose.update(scaled, 2, false, 0.016, { X=3, Y=4 })
                assert(math.abs((backward.phase-previous) % (2*math.pi) - 2/23) < 1e-5,
                    "backward travel must advance unsigned phase")
                assert(math.abs((forward.phase-backward.phase+math.pi) % (2*math.pi)-math.pi) < 1e-5,
                    "forward and backward travel must have equal phase")
                assert(math.abs((unit.phase-scaled.phase+math.pi) % (2*math.pi)-math.pi) < 1e-5,
                    "direction magnitude must not alter phase")
                previous = backward.phase
                for _, bone in ipairs({ "LeftLeg", "LeftFoot", "RightLeg", "RightFoot" }) do
                    local a = implicit.mesh:GetBoneLocationByName(bone, 1)
                    local b = forward.mesh:GetBoneLocationByName(bone, 1)
                    local c = unit.mesh:GetBoneLocationByName(bone, 1)
                    local d = scaled.mesh:GetBoneLocationByName(bone, 1)
                    for _, axis in ipairs({ "X", "Y", "Z" }) do
                        assert(math.abs(a[axis]-b[axis]) < 1e-5, "default direction must face -Y")
                        assert(math.abs(c[axis]-d[axis]) < 1e-5, "direction magnitude must not alter gait")
                    end
                end
            end
        ''')

    def test_repeated_directional_cycles_return_to_same_pose_without_drift(self):
        self.lua.execute('''
            for _, crouched in ipairs({ false, true }) do
                for _, direction in ipairs({ {X=0,Y=-1}, {X=0,Y=1}, {X=-1,Y=0},
                    {X=1,Y=0}, {X=math.sqrt(0.5),Y=-math.sqrt(0.5)} }) do
                    local sample = pose.bind(harness.new())
                    local rate = crouched and 16 or 23
                    local extent = math.pi * rate / 3.5
                    local factor = math.min(1, sample.sideExtent / (extent * math.max(1e-5, math.abs(direction.X))))
                    local distance = 2*math.pi*rate*factor / 64
                    local reference
                    for cycle = 1, 12 do
                        for frame = 1, 64 do pose.update(sample, distance, crouched, 0.016, direction) end
                        local points = {}
                        for _, bone in ipairs({ "Hips", "head", "LeftLeg", "LeftFoot", "LeftToeBase",
                            "RightLeg", "RightFoot", "RightToeBase" }) do
                            local point = sample.mesh:GetBoneLocationByName(bone, 1)
                            points[bone] = point
                            if reference then
                                for _, axis in ipairs({ "X", "Y", "Z" }) do
                                    assert(math.abs(point[axis]-reference[bone][axis]) < 1e-5,
                                        bone .. " accumulated " .. axis .. " drift at cycle " .. cycle)
                                end
                            end
                        end
                        reference = reference or points
                    end
                end
            end
        ''')

    def test_full_walk_and_crouch_cycles_keep_supporting_foot_grounded(self):
        self.lua.execute('''
            for _, crouched in ipairs({ false, true }) do
                for step = 1, 256 do
                    pose.update(state, 2, crouched, 0.016)
                    local minimum = math.huge
                    for _, name in ipairs({ "LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase" }) do
                        local p = mesh:GetBoneLocationByName(name, 1)
                        assert(p.Z == p.Z and math.abs(p.Z) < 1000)
                        minimum = math.min(minimum, p.Z)
                    end
                    assert(math.abs(minimum - state.ground) < 0.00001)
                end
            end
        ''')

    def test_crouch_and_restand_restore_exact_reference_without_drift(self):
        self.lua.execute('''
            local initial = mesh:GetBoneLocationByName("head", 1)
            for cycle = 1, 100 do
                pose.update(state, 6, false, 0.016)
                pose.update(state, 0, true, 0.016)
                assert(mesh:GetBoneLocationByName("head", 1).Z < initial.Z - 10)
                pose.update(state, 0, false, 0.016)
                local restored = mesh:GetBoneLocationByName("head", 1)
                assert(math.abs(restored.Z - initial.Z) < 0.00001)
                assert(math.abs(restored.Y - initial.Y) < 0.00001)
            end
        ''')

    def test_short_packet_gap_preserves_phase_and_pose_then_fades_to_idle(self):
        self.lua.execute('''
            for step = 1, 10 do pose.update(state, 3, false, 0.016) end
            local phase = state.phase
            local before = mesh:GetBoneLocationByName("LeftFoot", 1)
            pose.update(state, 0, false, 0.032)
            local after = mesh:GetBoneLocationByName("LeftFoot", 1)
            assert(state.phase == phase)
            assert(math.abs(after.Y - before.Y) < 0.00001)
            pose.update(state, 3, false, 0.016)
            assert(math.abs(state.phase - phase - 3 / 23) < 0.00001)
            pose.update(state, 0, false, 0.25)
            assert(state.weight == 0)
            assert(math.abs(mesh:GetBoneLocationByName("head", 1).Z - 180) < 0.00001)
        ''')

    def test_equal_travel_at_different_frame_rates_gives_same_pose(self):
        self.lua.execute('''
            local other = pose.bind(harness.new())
            for step = 1, 100 do pose.update(state, 1, false, 0.01) end
            for step = 1, 20 do pose.update(other, 5, false, 0.05) end
            assert(math.abs(state.phase - other.phase) < 0.00001)
            local a = state.mesh:GetBoneLocationByName("LeftFoot", 1)
            local b = other.mesh:GetBoneLocationByName("LeftFoot", 1)
            assert(math.abs(a.Y - b.Y) < 0.00001 and math.abs(a.Z - b.Z) < 0.00001)
        ''')

    def test_scaled_stride_preserves_phase_and_contacts_for_normalized_travel(self):
        self.lua.execute('''
            local strideScale = 3 / 1.75
            local scaled = pose.bind(harness.new(), strideScale)
            for _, crouched in ipairs({ false, true }) do
                for step = 1, 256 do
                    pose.update(state, 2, crouched, 0.016)
                    pose.update(scaled, 2 * strideScale, crouched, 0.016)
                    assert(math.abs(state.phase - scaled.phase) < 0.00001)
                    local minimum = math.huge
                    for _, name in ipairs({ "LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase" }) do
                        local a = state.mesh:GetBoneLocationByName(name, 1)
                        local b = scaled.mesh:GetBoneLocationByName(name, 1)
                        assert(math.abs(a.X - b.X) < 0.00001)
                        assert(math.abs(a.Y - b.Y) < 0.00001)
                        assert(math.abs(a.Z - b.Z) < 0.00001)
                        minimum = math.min(minimum, b.Z)
                    end
                    assert(math.abs(minimum - scaled.ground) < 0.00001)
                end
            end
        ''')

    def test_gradual_stop_finishes_at_reference_pose(self):
        self.lua.execute('''
            for step = 1, 20 do pose.update(state, 2, false, 0.016) end
            for frame = 1, 40 do pose.update(state, 0, false, 0.016) end
            assert(state.weight == 0)
            assert(math.abs(mesh:GetBoneLocationByName("head", 1).Z - 180) < 0.00001)
            assert(math.abs(mesh:GetBoneLocationByName("LeftFoot", 1).Y) < 0.00001)
        ''')

    def test_grace_boundary_fades_only_time_beyond_grace_at_any_frame_rate(self):
        self.lua.execute('''
            local results = {}
            for _, steps in ipairs({ { 0.13 }, { 0.1, 0.03 }, { 0.01, 0.01, 0.01, 0.01,
                0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01 } }) do
                local sample = pose.bind(harness.new())
                pose.update(sample, 30, false, 0.25)
                for _, elapsed in ipairs(steps) do pose.update(sample, 0, false, elapsed) end
                assert(math.abs(sample.weight - 11 / 12) < 0.00001)
                results[#results + 1] = sample.mesh:GetBoneLocationByName("LeftFoot", 1)
            end
            for _, point in ipairs(results) do
                assert(math.abs(point.Y - results[1].Y) < 0.00001)
                assert(math.abs(point.Z - results[1].Z) < 0.00001)
            end
        ''')

    def test_teleport_clears_gait_and_idle_does_not_rewrite_bones(self):
        self.lua.execute('''
            pose.update(state, 40, false, 0.016)
            pose.update(state, 5000, false, 0.016)
            assert(state.phase == 0 and state.weight == 0)
            local writes = mesh.writes
            pose.update(state, 0, false, 0.016)
            assert(mesh.writes == writes)
        ''')

    def test_direction_changes_blend_without_flipping_or_losing_ground(self):
        self.lua.execute('''
            for step = 1, 20 do pose.update(state, 2, false, 0.016, {X=0,Y=-1}) end
            pose.update(state, 2, false, 0.016, {X=0,Y=1})
            assert(state.direction.Y < 0, "a reversal snapped in one frame")
            for step = 1, 80 do
                pose.update(state, 2, false, 0.016, {X=0,Y=1})
                local minimum = math.huge
                for _, name in ipairs({"LeftFoot","LeftToeBase","RightFoot","RightToeBase"}) do
                    local point = mesh:GetBoneLocationByName(name, 1)
                    assert(point.X == point.X and point.Y == point.Y and point.Z == point.Z)
                    minimum = math.min(minimum, point.Z)
                end
                assert(math.abs(minimum-state.ground) < 1e-5)
            end
            assert(state.direction.Y > 0.99999, "direction did not reach reversed travel")
            local partitioned = {}
            for _, times in ipairs({{0.12}, {0.03,0.03,0.03,0.03}}) do
                local sample = pose.bind(harness.new())
                pose.update(sample, 2, false, 0.25, {X=0,Y=-1})
                for _, elapsed in ipairs(times) do
                    pose.update(sample, 100*elapsed, false, elapsed, {X=1,Y=0})
                end
                partitioned[#partitioned+1] = sample.direction
            end
            assert(math.abs(partitioned[1].X-partitioned[2].X) < 1e-5)
            assert(math.abs(partitioned[1].Y-partitioned[2].Y) < 1e-5)
        ''')

    def surface_metrics(self, normal, heights=(0, 0), direction=(0, -1),
                        crouched=False, stride_scale=1, frames=1, distance=0, right_normal=None):
        return self.lua.eval('''function(nx, ny, nz, rx, ry, rz, leftHeight, rightHeight,
            dx, dy, crouched, strideScale, frames, travel)
            local rig = harness.new()
            local referenceDepth, referenceLength = {}, {}
            local function distance(a, b)
                return math.sqrt((a.X-b.X)^2 + (a.Y-b.Y)^2 + (a.Z-b.Z)^2)
            end
            for _, side in ipairs({ "Left", "Right" }) do
                local ankle = rig:GetBoneLocationByName(side.."Foot", 1)
                local toe = rig:GetBoneLocationByName(side.."ToeBase", 1)
                referenceDepth[side] = toe.Z-ankle.Z
                referenceLength[side] = distance(toe, ankle)
            end
            local ground = rig:GetBoneLocationByName("LeftToeBase", 1).Z
            local heights = { Left=leftHeight, Right=rightHeight }
            local normals = { Left={X=nx,Y=ny,Z=nz}, Right={X=rx,Y=ry,Z=rz} }
            local metrics = { contactError=0, penetration=0, segmentError=0,
                soleDepthError=0, soleLengthError=0, reachRatio=0, maxCoordinate=0,
                finite=true, calls={ Left=0, Right=0 }, contacts={ Left=0, Right=0 } }
            local function floorAt(side, point)
                local normal = normals[side]
                return ground + heights[side] - (normal.X*point.X+normal.Y*point.Y)/normal.Z
            end
            local surface = function(side, target)
                assert(side == "Left" or side == "Right", "invalid sampler side")
                assert(type(target.X) == "number" and type(target.Y) == "number",
                    "surface sampler needs a component-space target")
                metrics.calls[side] = metrics.calls[side]+1
                return { Z=floorAt(side, target), normal=normals[side] }
            end
            local sample = pose.bind(rig, strideScale, surface)
            metrics.callbackRetained = sample.surface == surface
            for frame = 1, frames do
                pose.update(sample, travel*strideScale, crouched, 0.05, { X=dx, Y=dy })
                for index, side in ipairs({ "Left", "Right" }) do
                    local hip = rig:GetBoneLocationByName(side.."UpLeg", 1)
                    local knee = rig:GetBoneLocationByName(side.."Leg", 1)
                    local ankle = rig:GetBoneLocationByName(side.."Foot", 1)
                    local toe = rig:GetBoneLocationByName(side.."ToeBase", 1)
                    for _, point in ipairs({ hip, knee, ankle, toe }) do
                        for _, axis in ipairs({ "X", "Y", "Z", "Pitch", "Yaw", "Roll" }) do
                            local value = point[axis]
                            metrics.finite = metrics.finite and value == value and math.abs(value) < math.huge
                        end
                        metrics.maxCoordinate = math.max(metrics.maxCoordinate,
                            math.abs(point.X), math.abs(point.Y), math.abs(point.Z))
                    end
                    local leg = sample.legs[side]
                    local normal = normals[side]
                    metrics.segmentError = math.max(metrics.segmentError,
                        math.abs(distance(hip, knee)-leg.upper),
                        math.abs(distance(knee, ankle)-leg.lower))
                    metrics.reachRatio = math.max(metrics.reachRatio,
                        distance(hip, ankle)/(leg.upper+leg.lower))
                    metrics.soleLengthError = math.max(metrics.soleLengthError,
                        math.abs(distance(toe, ankle)-referenceLength[side]))
                    metrics.soleDepthError = math.max(metrics.soleDepthError,
                        math.abs((toe.X-ankle.X)*normal.X + (toe.Y-ankle.Y)*normal.Y
                            + (toe.Z-ankle.Z)*normal.Z-referenceDepth[side]))
                    for _, point in ipairs({ ankle, toe }) do
                        metrics.penetration = math.max(metrics.penetration, floorAt(side, point)-point.Z)
                    end
                    local cycle = (sample.phase/(2*math.pi)+(index-1)*0.5) % 1
                    if travel == 0 or (sample.weight == 1 and cycle < 0.5) then
                        metrics.contacts[side] = metrics.contacts[side]+1
                        metrics.contactError = math.max(metrics.contactError,
                            math.abs(toe.Z-floorAt(side, toe)))
                    end
                end
            end
            return metrics
        end''')(*normal, *(right_normal or normal), *heights, *direction,
                crouched, stride_scale, frames, distance)

    def assert_surface_geometry(self, metrics):
        self.assertTrue(metrics.callbackRetained)
        self.assertTrue(metrics.finite, "slope IK produced a non-finite position or rotation")
        self.assertLess(metrics.maxCoordinate, 1000)
        for side in ("Left", "Right"):
            with self.subTest(side=side):
                self.assertGreater(metrics.calls[side], 0, "each leg must sample its own plane")
                self.assertGreater(metrics.contacts[side], 0, "each leg must provide a tested contact")
        for invariant, value, tolerance in (
            ("toe_plane_contact", metrics.contactError, 0.05),
            ("foot_or_toe_penetration", metrics.penetration, 0.05),
            ("upper_and_lower_lengths", metrics.segmentError, 1e-5),
            ("reference_sole_depth_along_normal", metrics.soleDepthError, 1e-5),
            ("ankle_to_toe_length", metrics.soleLengthError, 1e-5),
            ("leg_reach_ratio", metrics.reachRatio, 1+1e-5),
        ):
            with self.subTest(invariant=invariant):
                self.assertLessEqual(value, tolerance)

    def test_stationary_feet_conform_to_longitudinal_and_cross_slopes(self):
        for angle in (-20, 20):
            sine, cosine = math.sin(math.radians(angle)), math.cos(math.radians(angle))
            for axis, normal in (("longitudinal", (0, sine, cosine)),
                                 ("cross", (sine, 0, cosine))):
                for crouched in (False, True):
                    with self.subTest(axis=axis, angle=angle, crouched=crouched):
                        self.assert_surface_geometry(self.surface_metrics(normal, crouched=crouched))

    def test_heading_equivalent_component_normals_conform_to_same_world_slope(self):
        for angle in (-20, 20):
            # A fixed world normal expressed under different actor headings.
            world_y, world_z = math.sin(math.radians(angle)), math.cos(math.radians(angle))
            for heading in (45, 90, 135, 180, 270):
                yaw = math.radians(heading)
                component = (world_y*math.sin(yaw), world_y*math.cos(yaw), world_z)
                with self.subTest(angle=angle, heading=heading):
                    self.assert_surface_geometry(self.surface_metrics(component))

    def test_each_foot_uses_its_own_step_height_and_plane(self):
        for heights in ((0, 12), (12, 0), (-8, 8), (8, -8)):
            for crouched in (False, True):
                with self.subTest(heights=heights, crouched=crouched):
                    self.assert_surface_geometry(self.surface_metrics(
                        (0, 0, 1), heights=heights, crouched=crouched))

    def test_feet_conform_to_independent_normals_on_adjacent_sloped_steps(self):
        sine, cosine = math.sin(math.radians(20)), math.cos(math.radians(20))
        for crouched in (False, True):
            for distance, frames in ((0, 1), (0.75, 192)):
                with self.subTest(crouched=crouched, moving=distance > 0):
                    self.assert_surface_geometry(self.surface_metrics(
                        (0, sine, cosine), right_normal=(-sine, 0, cosine),
                        heights=(0, 8), direction=(0, 1), crouched=crouched,
                        distance=distance, frames=frames))

    def test_backward_and_strafe_gaits_keep_contacts_on_sloped_planes(self):
        for angle in (-20, 20):
            sine, cosine = math.sin(math.radians(angle)), math.cos(math.radians(angle))
            for axis, normal in (("longitudinal", (0, sine, cosine)),
                                 ("cross", (sine, 0, cosine))):
                for name, direction in (("backward", (0, 1)), ("left", (-1, 0)), ("right", (1, 0))):
                    for crouched in (False, True):
                        for scale in (1, 3/1.75):
                            with self.subTest(axis=axis, angle=angle, direction=name,
                                              crouched=crouched, scale=scale):
                                metrics = self.surface_metrics(normal, direction=direction,
                                    crouched=crouched, stride_scale=scale, frames=192, distance=0.75)
                                for side in ("Left", "Right"):
                                    self.assertGreater(metrics.contacts[side], 30)
                                self.assert_surface_geometry(metrics)

    def test_invalid_surface_samples_fall_back_to_existing_flat_gait(self):
        cases = {
            "miss": "return nil",
            "false_miss": "return false",
            "callback_error": "error('trace unavailable')",
            "empty_sample": "return {}",
            "missing_height": "return { normal={X=0,Y=0,Z=1} }",
            "nan_height": "return { Z=0/0, normal={X=0,Y=0,Z=1} }",
            "infinite_height": "return { Z=math.huge, normal={X=0,Y=0,Z=1} }",
            "nan_normal": "return { Z=0, normal={X=0/0,Y=0,Z=1} }",
            "infinite_normal": "return { Z=0, normal={X=0,Y=math.huge,Z=1} }",
            "zero_normal": "return { Z=0, normal={X=0,Y=0,Z=0} }",
            "downward_normal": "return { Z=0, normal={X=0,Y=0,Z=-1} }",
            "missing_normal_axis": "return { Z=0, normal={X=0,Z=1} }",
            "wrong_height_type": "return { Z='floor', normal={X=0,Y=0,Z=1} }",
            "wrong_sample_type": "return 42",
            "wrong_normal_type": "return { Z=0, normal=true }",
            "non_callable_sampler": None,
        }
        check = self.lua.eval('''function(callback)
            local fallback = pose.bind(harness.new(), 1, callback)
            local flat = pose.bind(harness.new())
            for frame = 1, 40 do
                local crouched = frame > 20
                local travel = frame % 10 < 5 and 0.75 or 0
                pose.update(fallback, travel, crouched, 0.05, {X=0,Y=1})
                pose.update(flat, travel, crouched, 0.05, {X=0,Y=1})
                for _, bone in ipairs({ "Hips", "head", "LeftLeg", "LeftFoot", "LeftToeBase",
                    "RightLeg", "RightFoot", "RightToeBase" }) do
                    local actual = fallback.mesh:GetBoneLocationByName(bone, 1)
                    local expected = flat.mesh:GetBoneLocationByName(bone, 1)
                    for _, axis in ipairs({ "X", "Y", "Z", "Pitch", "Yaw", "Roll" }) do
                        assert(actual[axis] == actual[axis] and math.abs(actual[axis]) < math.huge,
                            bone.." has a non-finite "..axis)
                        assert(math.abs(actual[axis]-expected[axis]) < 1e-5,
                            bone.." invalid surface changed flat "..axis)
                    end
                end
            end
        end''')
        for name, body in cases.items():
            with self.subTest(sample=name):
                callback = self.lua.eval("function(side, target) " + body + " end") if body else True
                check(callback)

    def test_active_sampler_refreshes_idle_feet_at_twenty_hz(self):
        self.lua.execute('''
            local height, calls = 0, 0
            local sample = pose.bind(harness.new(), 1, function(side, target)
                calls = calls+1
                return { Z=height, normal={X=0,Y=0,Z=1} }
            end)
            pose.update(sample, 0, false, 0.05)
            for _, newHeight in ipairs({ 12, -8, 0 }) do
                height = newHeight
                local before = calls
                for frame = 1, 5 do pose.update(sample, 0, false, 0.01) end
                assert(calls-before == 2, "idle sampler must refresh both feet once per 50 ms")
                for _, side in ipairs({ "Left", "Right" }) do
                    local toe = sample.mesh:GetBoneLocationByName(side.."ToeBase", 1)
                    assert(math.abs(toe.Z-height) <= 0.05,
                        side.." idle toe did not follow floor change: "..toe.Z.." vs "..height)
                end
                assert(sample.weight == 0 and sample.phase == 0, "floor refresh must stay idle")
            end
            local before = calls
            for frame = 1, 100 do pose.update(sample, 0, false, 0.01) end
            assert(calls-before == 40, "settled feet must be sampled at 20 Hz, not every render frame")
        ''')

    def test_slope_crouch_and_restand_do_not_accumulate_hip_drift(self):
        self.lua.execute('''
            for _, angle in ipairs({ -20, 20 }) do
                local nx, nz = math.sin(math.rad(angle)), math.cos(math.rad(angle))
                local sample = pose.bind(harness.new(), 1, function(side, target)
                    local height = side == "Left" and 0 or 8
                    return { Z=height-nx*target.X/nz, normal={X=nx,Y=0,Z=nz} }
                end)
                local references = {}
                for cycle = 1, 40 do
                    for _, crouched in ipairs({ false, true, false }) do
                        pose.update(sample, 0, crouched, 0.05)
                        for _, bone in ipairs({ "Hips", "head", "LeftFoot", "LeftToeBase",
                            "RightFoot", "RightToeBase" }) do
                            local point = sample.mesh:GetBoneLocationByName(bone, 1)
                            local key = tostring(crouched)..bone
                            if references[key] then
                                for _, axis in ipairs({ "X", "Y", "Z" }) do
                                    assert(math.abs(point[axis]-references[key][axis]) < 1e-5,
                                        key.." accumulated "..axis.." drift at cycle "..cycle)
                                end
                            else references[key] = point end
                        end
                        for _, side in ipairs({ "Left", "Right" }) do
                            local toe = sample.mesh:GetBoneLocationByName(side.."ToeBase", 1)
                            local height = side == "Left" and 0 or 8
                            assert(math.abs(toe.Z-(height-nx*toe.X/nz)) <= 0.05,
                                side.." lost its plane during crouch/restand")
                        end
                    end
                end
            end
        ''')


if __name__ == "__main__":
    unittest.main()
