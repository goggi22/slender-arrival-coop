from pathlib import Path
import math
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua avatar tests")
class AvatarTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().scripts = SCRIPTS.as_posix()
        self.lua.globals().testDirectory = TESTS.as_posix()
        self.lua.execute('package.path = scripts .. "/?.lua;" .. testDirectory .. "/?.lua;" .. package.path')
        self.h = self.lua.execute((TESTS / "avatar_harness.lua").read_text(encoding="utf-8"))

    def spawn_kate(self, crouched=False):
        self.h.environment["SLENDER_COOP_PEER_MODEL"] = "kate"
        return self.h.spawn(crouched)

    def spawn_clips(self, crouched=False):
        self.h.environment["SLENDER_COOP_PEER_IDLE_ANIM"] = self.h.idlePath
        self.h.environment["SLENDER_COOP_PEER_WALK_ANIM"] = self.h.walkPath
        return self.spawn_kate(crouched)

    def test_default_uses_procedural_without_loading_skeletal_assets(self):
        model = self.h.spawn(False)
        self.assertIsNone(model.native)
        self.assertIsNone(model.nativeFailure)
        self.assertEqual(len(model.limbs), 4)
        self.assertEqual(len(self.h.actors), 1)
        self.assertEqual(model.actor["class"], "/Script/Engine.StaticMeshActor")

    def test_kate_uses_loaded_asset_skeleton_and_correct_transform_from_spawn(self):
        model = self.spawn_clips()
        self.assertTrue(model.native)
        self.assertEqual(model.actor.rotation.Yaw, -65)
        self.assertEqual(model.mesh.scale.X, 3.0)
        self.assertEqual(model.mesh.animation.name, "AnimSequence " + self.h.idlePath)
        self.h.move(model, 0, False)
        self.assertEqual(model.actor.rotation.Yaw, -45)
        self.assertEqual(model.mesh.playCount, 1)
        self.assertTrue(any(self.h.meshPath in message for message in self.h.logs.values()))

    def test_default_kate_stands_and_uses_bones_for_walk_and_crouch(self):
        model = self.spawn_kate(True)
        self.assertTrue(model.native)
        self.assertIsNotNone(model.pose)
        self.assertEqual(model.actor.rotation.Yaw, 115)
        crouched_height = model.mesh.GetBoneLocationByName(model.mesh, "head", 1).Z
        self.h.move(model, 10, False)
        self.assertEqual(model.animationKey, "walk")
        self.assertEqual(model.actor.rotation.Yaw, 135)
        self.assertGreater(model.mesh.GetBoneLocationByName(model.mesh, "head", 1).Z, crouched_height + 10)
        self.h.move(model, 10, False, 0.25)
        self.assertEqual(model.animationKey, "idle")
        self.assertAlmostEqual(model.mesh.GetBoneLocationByName(model.mesh, "head", 1).Z, 180)

    def test_kate_component_direction_is_invariant_when_heading_and_path_rotate_together(self):
        self.h.environment["SLENDER_COOP_PEER_MODEL"] = "kate"
        avatar = self.lua.eval('require("avatar")')
        # Lua 5.4 require can also return the module's loader path on first load.
        if isinstance(avatar, tuple):
            avatar = avatar[0]
        for crouched in (False, True):
            for relative_heading in (0, 45, 90, 135, 180, -90):
                reference = None
                for heading in (0, 37, 90, 179, -145, 360):
                    with self.subTest(crouched=crouched, relative_heading=relative_heading, heading=heading):
                        start = self.lua.table_from({"X": 17, "Y": -23, "Z": 10})
                        rotation = self.lua.table_from({"Yaw": heading})
                        model = avatar.spawn(self.h.world, start, rotation, "host", crouched)
                        self.assertTrue(model.native)
                        self.assertIsNotNone(model.pose)
                        self.assertAlmostEqual(model.actor.rotation.Yaw, heading + 90)
                        travel_yaw = math.radians(heading + relative_heading)
                        for frame in range(1, 13):
                            position = self.lua.table_from({
                                "X": start.X + frame * 2 * math.cos(travel_yaw),
                                "Y": start.Y + frame * 2 * math.sin(travel_yaw),
                                "Z": start.Z,
                            })
                            avatar.update(model, position, rotation, crouched, 0.016)
                        component_yaw = math.radians(relative_heading - 90)
                        self.assertAlmostEqual(model.pose.direction.X, math.cos(component_yaw), places=7)
                        self.assertAlmostEqual(model.pose.direction.Y, math.sin(component_yaw), places=7)
                        self.assertEqual(model.pose.weight, 1)
                        self.assertEqual(model.animationKey, "crouch" if crouched else "walk")
                        points = tuple(
                            model.mesh.GetBoneLocationByName(model.mesh, bone, 1)[axis]
                            for bone in ("LeftLeg", "LeftFoot", "RightLeg", "RightFoot")
                            for axis in ("X", "Y", "Z")
                        )
                        if reference is None:
                            reference = (model.pose.phase, points)
                        else:
                            self.assertAlmostEqual(model.pose.phase, reference[0], places=7)
                            for actual, expected in zip(points, reference[1]):
                                self.assertAlmostEqual(actual, expected, places=6)

    def test_kate_direction_uses_updated_heading_and_ignores_vertical_displacement(self):
        self.h.environment["SLENDER_COOP_PEER_MODEL"] = "kate"
        avatar = self.lua.eval('require("avatar")')
        if isinstance(avatar, tuple):
            avatar = avatar[0]
        cases = ((5, 0, 80, 0, 0, -1), (5, 0, -30, 90, -1, 0),
                 (5, 0, 10, 180, 0, 1), (0, 5, 100, 0, 1, 0))
        for x, y, z, heading, expected_x, expected_y in cases:
            with self.subTest(position=(x, y, z), heading=heading):
                model = avatar.spawn(self.h.world, self.lua.table_from({"X": 0, "Y": 0, "Z": 10}),
                                     self.lua.table_from({"Yaw": 23}), "host", False)
                avatar.update(model, self.lua.table_from({"X": x, "Y": y, "Z": z}),
                              self.lua.table_from({"Yaw": heading}), False, 0.016)
                self.assertAlmostEqual(model.actor.rotation.Yaw, heading + 90)
                self.assertAlmostEqual(model.pose.direction.X, expected_x, places=7)
                self.assertAlmostEqual(model.pose.direction.Y, expected_y, places=7)

    def test_incompatible_walk_is_rejected(self):
        self.h.environment["SLENDER_COOP_PEER_WALK_ANIM"] = "/incompatible"
        model = self.spawn_kate()
        self.h.move(model, 10, False)
        self.assertIsNone(model.animations.walk)
        self.assertIsNotNone(model.pose)
        self.assertEqual(model.animationKey, "walk")

    def test_marker_uses_world_crown_and_survives_failed_bone_queries(self):
        model = self.spawn_kate()
        self.lua.globals().marker_model = model
        self.lua.execute('''
            marker_model.mesh.GetBoneLocationByName = function(_, bone, space)
                assert(bone == "HeadTop_End" and space == 0)
                return { X = 12, Y = 34, Z = 324 }
            end
        ''')
        position = self.h.avatar.markerPosition(model)
        self.assertEqual((position.X, position.Y, position.Z), (12, 34, 348))
        self.lua.execute('''
            marker_model.mesh.GetBoneLocationByName = function() error("unavailable") end
        ''')
        position = self.h.avatar.markerPosition(model)
        self.assertEqual((position.X, position.Y, position.Z), (0, 0, 348))
        self.lua.execute('''
            marker_model.mesh.GetBoneLocationByName = function() return {X=0, Y=0, Z=0/0} end
        ''')
        self.assertEqual(self.h.avatar.markerPosition(model).Z, 348)

    def test_compatible_walk_override_plays_without_restarting_each_frame(self):
        model = self.spawn_clips()
        self.h.move(model, 10, False)
        self.h.move(model, 20, False)
        self.assertEqual(model.animationKey, "walk")
        self.assertEqual(model.mesh.playCount, 2)

    def test_kate_test_idle_with_different_skeleton_uses_confirmed_base_pose(self):
        self.h.environment["SLENDER_COOP_PEER_IDLE_ANIM"] = self.h.kateTestPath
        model = self.spawn_kate()
        self.assertTrue(model.native)
        self.assertIsNone(model.animations.idle)
        self.assertIsNotNone(model.pose)

    def test_missing_idle_uses_standing_bone_animation(self):
        self.h.assets[self.h.idlePath] = None
        model = self.spawn_clips()
        self.assertTrue(model.native)
        self.assertIsNotNone(model.pose)

    def test_pose_failure_cleans_native_actor_and_falls_back(self):
        self.h.failPose = True
        model = self.spawn_kate()
        self.assertIsNone(model.native)
        self.assertIn("poseable mesh unavailable", model.nativeFailure)
        self.assertFalse(self.h.actors[1].valid)
        self.assertEqual(len(model.limbs), 4)

    def test_playback_failure_cleans_native_actor_and_falls_back(self):
        self.h.failPlayback = True
        model = self.spawn_clips()
        self.assertIsNone(model.native)
        self.assertIn("playback failed", model.nativeFailure)
        self.assertFalse(self.h.actors[1].valid)

    def test_missing_mesh_falls_back_without_native_actor(self):
        self.h.assets[self.h.meshPath] = None
        model = self.spawn_kate()
        self.assertIsNone(model.native)
        self.assertIn("not found", model.nativeFailure)
        self.assertEqual(len(self.h.actors), 1)

    def test_logger_failure_preserves_single_native_actor(self):
        self.h.failLogger = True
        model = self.spawn_kate()
        self.assertTrue(model.native)
        self.assertEqual(len(self.h.actors), 1)
        self.assertTrue(model.actor.IsValid(model.actor))

    def test_material_diagnostic_failure_preserves_single_native_actor(self):
        self.h.failMaterialLookup = True
        model = self.spawn_kate()
        self.assertTrue(model.native)
        self.assertEqual(len(self.h.actors), 1)
        self.assertTrue(model.actor.IsValid(model.actor))

    def test_slow_walk_and_teleport_choose_correct_state(self):
        model = self.spawn_clips()
        self.h.move(model, 0.1, False)
        self.assertEqual(model.animationKey, "walk")
        self.h.move(model, 5000, False)
        self.assertEqual(model.animationKey, "idle")


if __name__ == "__main__":
    unittest.main()
