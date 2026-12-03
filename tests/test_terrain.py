from pathlib import Path
import math
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


SCRIPTS = Path(__file__).resolve().parents[1] / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua terrain tests")
class TerrainTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().scripts = SCRIPTS.as_posix()
        self.lua.execute('''
            package.path = scripts .. "/?.lua;" .. package.path
            terrain = require("terrain")
            actor, pawn, world = {}, {}, {}
            calls, lookups, planeX, planeY, planeZ = 0, 0, 0, 0, 100
            package.preload.UEHelpers = function()
                return { GetPlayer = function() return pawn end }
            end
            library = { LineTraceSingle = function(self, context, start, finish,
                    channel, complex, ignored, draw, hit, ignoreSelf, color, hitColor, duration)
                calls = calls + 1
                last = { context=context, start=start, finish=finish, ignored=ignored }
                assert(self == library and context == world)
                assert(channel == 0 and complex == false and draw == 0 and ignoreSelf == true)
                assert(color.R == 0 and color.G == 0 and color.B == 0 and color.A == 1)
                assert(hitColor == color and duration == 0)
                if mode == "error" then error("optional engine failure") end
                if mode == "miss" then return false end
                local length = math.sqrt(planeX^2 + planeY^2 + 1)
                hit.ImpactPoint = { X=start.X, Y=start.Y,
                    Z=planeZ + planeX*(start.X-10) + planeY*(start.Y-20) }
                hit.ImpactNormal = { X=-planeX/length, Y=-planeY/length, Z=1/length }
                hit.Distance = start.Z - hit.ImpactPoint.Z
                hit.Time = hit.Distance / (start.Z - finish.Z)
                hit.bStartPenetrating, hit.bBlockingHit = true, true
                if alterHit then alterHit(hit) end
                return true
            end }
            StaticFindObject = function(path)
                lookups = lookups + 1
                assert(path == "/Script/Engine.Default__KismetSystemLibrary")
                return library
            end
            feet = { X=10, Y=20, Z=100 }
            target = { X=2, Y=3, Z=7 }
            state = terrain.new(world, actor, 1)
            terrain.update(state, feet, 0, 0)
            function advance(dt) terrain.update(state, feet, yaw or 0, dt) end
            function sample(side) return terrain.sample(state, side or "Left", target) end
        ''')

    def test_world_component_transform_and_normals_are_invariant(self):
        for yaw in (0, 37, 90, -135, 270, 720):
            for scale in (0.5, 1, 1.75, 3):
                for slope_x, slope_y in ((0, 0), (0.3, 0), (0, -0.4), (0.25, -0.35)):
                    with self.subTest(yaw=yaw, scale=scale, slope=(slope_x, slope_y)):
                        sample = self.lua.eval('''function(yaw, scale, sx, sy)
                            planeX, planeY, planeZ = sx, sy, 108
                            state = terrain.new(world, actor, scale)
                            terrain.update(state, feet, yaw, 0)
                            return sample()
                        end''')(yaw, scale, slope_x, slope_y)
                        cosine, sine = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
                        dx = scale * (2 * cosine - 3 * sine)
                        dy = scale * (2 * sine + 3 * cosine)
                        self.assertAlmostEqual(sample.Z, (8 + slope_x * dx + slope_y * dy) / scale)
                        norm = math.sqrt(1 + slope_x**2 + slope_y**2)
                        self.assertAlmostEqual(sample.normal.X, (-slope_x*cosine - slope_y*sine) / norm)
                        self.assertAlmostEqual(sample.normal.Y, (slope_x*sine - slope_y*cosine) / norm)
                        self.assertAlmostEqual(sample.normal.Z, 1 / norm)
                        last = self.lua.globals().last
                        self.assertAlmostEqual(last.start.X, 10 + dx)
                        self.assertAlmostEqual(last.start.Y, 20 + dy)
                        self.assertEqual(last.start.Z, 190)
                        self.assertEqual(last.finish.Z, -20)

    def test_ignore_list_contains_peer_and_optional_local_pawn_without_duplicates(self):
        self.lua.execute('''
            assert(sample())
            assert(#last.ignored == 2 and last.ignored[1] == actor and last.ignored[2] == pawn)
            pawn = actor
            advance(0.05)
            assert(sample())
            assert(#last.ignored == 1 and last.ignored[1] == actor)
            package.loaded.UEHelpers = { GetPlayer=function() error("no local player") end }
            advance(0.05)
            assert(sample())
            assert(#last.ignored == 1)
            package.loaded.UEHelpers = nil
            package.preload.UEHelpers = function() error("helpers unavailable") end
            advance(0.05)
            assert(sample())
            assert(#last.ignored == 1)
        ''')

    def test_cached_plane_projects_new_xy_and_refreshes_world_transform(self):
        self.lua.execute('''
            planeX, planeY = 0.2, -0.3
            first = sample()
            target.X, target.Y = 4, -2
            yaw = 90
            feet.X, feet.Y, feet.Z = 12, 23, 102
            advance(0.01)
            second = sample()
            assert(calls == 1)
        ''')
        sample = self.lua.globals().second
        # At yaw 90, (4,-2) maps to (2,4), then adds the updated feet origin.
        self.assertAlmostEqual(sample.Z, (100 + 0.2 * 4 - 0.3 * 7) - 102)
        self.assertAlmostEqual(sample.normal.X, 0.3 / math.sqrt(1.13))
        self.assertAlmostEqual(sample.normal.Y, 0.2 / math.sqrt(1.13))

    def test_trace_rate_is_bounded_per_side_including_repeated_renders(self):
        self.lua.execute('''
            for frame = 0, 1000 do
                if frame > 0 then advance(0.001) end
                for repeatSample = 1, 3 do assert(sample("Left")); assert(sample("Right")) end
            end
            assert(calls == 42, "expected two traces initially and per 50ms: " .. calls)
        ''')

    def test_displacement_invalidates_without_bypassing_trace_throttle(self):
        for change in ("target.X = target.X + 15.01", "feet.Z = feet.Z + 5.01"):
            with self.subTest(change=change):
                self.setUp()
                self.lua.execute('''
                    assert(sample())
                    CHANGE
                    advance(0.01)
                    assert(sample() == nil and calls == 1)
                    advance(0.04)
                    assert(sample() and calls == 2)
                '''.replace("CHANGE", change))

    def test_cache_displacement_limits_are_world_units_and_keep_boundary(self):
        self.lua.execute('''
            state = terrain.new(world, actor, 3)
            advance(0)
            assert(sample())
            target.X = target.X + 5
            feet.Z = feet.Z + 5
            advance(0.01)
            assert(sample() and calls == 1)
            target.X = target.X + 0.01
            assert(sample() == nil and calls == 1)
        ''')

    def test_displaced_feet_refresh_promptly_without_reusing_a_distant_plane(self):
        self.lua.execute('''
            assert(sample())
            target.X = target.X + 16
            advance(0.008)
            assert(sample() == nil and calls == 1)
            planeZ = 112
            advance(0.008)
            assert(sample().Z == 12 and calls == 2)
            for i = 1, 5 do assert(sample().Z == 12) end
            assert(calls == 2)
            target.X = target.X + 16
            mode = "miss"
            advance(0.016)
            assert(sample() == nil and calls == 3)
            mode = nil
            advance(0.016)
            assert(sample() == nil and calls == 3)
            advance(0.034)
            assert(sample().Z == 12 and calls == 4)
        ''')

    def test_repeated_displacements_are_bounded_to_one_trace_per_sixteen_ms(self):
        self.lua.execute('''
            assert(sample())
            for frame = 1, 160 do
                target.X = target.X + 16
                advance(0.001)
                sample()
                sample()
            end
            assert(calls == 11, "displaced-foot trace budget exceeded: " .. calls)
        ''')

    def test_trace_misses_and_errors_drop_old_surface_and_retry_after_interval(self):
        for mode in ("miss", "error"):
            with self.subTest(mode=mode):
                self.setUp()
                self.lua.globals().failureMode = mode
                self.lua.execute('''
                    assert(sample())
                    mode = failureMode
                    advance(0.05)
                    assert(sample() == nil and calls == 2)
                    mode = nil
                    for i = 1, 10 do assert(sample() == nil) end
                    assert(calls == 2)
                    advance(0.05)
                    assert(sample() and calls == 3)
                ''')

    def test_invalid_hits_walls_cliffs_and_penetration_fall_back_to_nil(self):
        invalid = (
            "hit.Distance = 0", "hit.Distance = 0.1", "hit.Distance = -1",
            "hit.Distance = 0/0", "hit.Distance = math.huge", "hit.Distance = '90'",
            "hit.Distance = nil; hit.Time = nil", "hit.Time = 0", "hit.Time = 0/0",
            "hit.ImpactPoint = nil", "hit.ImpactNormal = nil",
            "hit.ImpactPoint.Z = 0/0", "hit.ImpactPoint.X = math.huge",
            "hit.ImpactPoint.Y = '12'", "hit.ImpactPoint.Z = 180.01",
            "hit.ImpactPoint.Z = 19.99", "hit.ImpactNormal.Z = 0.549",
            "hit.ImpactNormal.Z = -1", "hit.ImpactNormal.Z = 0/0",
            "hit.ImpactNormal.X = math.huge", "hit.ImpactNormal = {X=0,Y=0,Z=0}",
            "hit.ImpactNormal = {X=5,Y=0,Z=1}",
            "hit.ImpactPoint = setmetatable({}, {__index=function() error('bad field') end})",
        )
        for change in invalid:
            with self.subTest(change=change):
                self.setUp()
                self.lua.execute("alterHit = function(hit) " + change + " end")
                self.assertIsNone(self.lua.eval("sample()"))
                self.assertIsNone(self.lua.eval("sample()"))
                self.assertEqual(self.lua.globals().calls, 1)

    def test_positive_travel_overrides_unreliable_packed_hit_flags(self):
        self.lua.execute('''
            assert(sample())
            alterHit = function(hit)
                hit.bStartPenetrating, hit.bBlockingHit = 1, false
                hit.Time = nil
            end
            advance(0.05)
            assert(sample())
            alterHit = function(hit) hit.Distance = nil; hit.Time = 0.4 end
            advance(0.05)
            assert(sample())
        ''')

    def test_cached_projection_above_height_limit_is_invalidated(self):
        self.lua.execute('''
            planeX, planeZ = 1, 175
            target.X, target.Y = 0, 0
            assert(sample())
            target.X = 10
            assert(sample() == nil and calls == 1)
            target.X = 0
            assert(sample() == nil and calls == 1)
        ''')

    def test_missing_engine_lookup_is_throttled_and_can_recover(self):
        self.lua.execute('''
            local original = StaticFindObject
            StaticFindObject = function() lookups = lookups + 1; error("not ready") end
            for i = 1, 20 do assert(sample() == nil) end
            assert(lookups == 1)
            StaticFindObject = original
            advance(0.05)
            assert(sample() and lookups == 2)
        ''')

    def test_inputs_are_copied_and_results_are_fresh(self):
        self.lua.execute('''
            local first = sample()
            first.Z, first.normal.Z = 1000, -1000
            local second = sample()
            assert(second.Z == 0 and second.normal.Z == 1)
            assert(target.X == 2 and target.Y == 3 and target.Z == 7)
            assert(feet.X == 10 and feet.Y == 20 and feet.Z == 100)
            feet.Z = 999
            assert(sample().Z == 0)
            assert(first ~= second and first.normal ~= second.normal)
        ''')

    def test_invalid_transform_target_and_elapsed_never_reach_engine(self):
        cases = (
            "terrain.update(state, {X=0,Y=0,Z=0/0}, 0, 0)",
            "terrain.update(state, nil, 0, 0)",
            "terrain.update(state, feet, math.huge, 0)",
            "state = terrain.new(world,actor,0); advance(0)",
            "state = terrain.new(world,actor,-1); advance(0)",
            "state = terrain.new(world,actor,math.huge); advance(0)",
            "target.X = 0/0", "target.Z = '7'", "target.Y = math.huge",
            "target = setmetatable({}, {__index=function() error('bad vector') end})",
        )
        for change in cases:
            with self.subTest(change=change):
                self.setUp()
                self.lua.execute(change)
                self.assertIsNone(self.lua.eval("sample()"))
                self.assertEqual(self.lua.globals().calls, 0)
        self.setUp()
        self.lua.execute('''
            assert(sample())
            advance(0/0); advance(math.huge); advance(-1); advance("invalid")
            assert(sample() and calls == 1)
        ''')


if __name__ == "__main__":
    unittest.main()
