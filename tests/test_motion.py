from pathlib import Path
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


SCRIPTS = Path(__file__).resolve().parents[1] / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua motion tests")
class MotionTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().scripts = SCRIPTS.as_posix()
        self.motion = self.lua.execute('package.path = scripts .. "/?.lua;" .. package.path; local m = require("motion"); return m')
        self.state = self.motion.new()

    def push(self, at, x, yaw=0, y=0, z=0, capsule=90, crouched=False):
        position = self.lua.table_from({"X": x, "Y": y, "Z": z})
        self.motion.push(self.state, position, yaw, at, capsule, crouched)
        return position

    def test_intermediate_frames_interpolate_position_and_yaw(self):
        self.push(0, 0)
        self.push(0.1, 100, yaw=90, y=200, z=300)
        for at, alpha in ((0.12, 0.2), (0.13, 0.3), (0.18, 0.8)):
            with self.subTest(at=at):
                position, yaw = self.motion.sample(self.state, at)
                self.assertAlmostEqual(position.X, 100 * alpha)
                self.assertAlmostEqual(position.Y, 200 * alpha)
                self.assertAlmostEqual(position.Z, 300 * alpha)
                self.assertAlmostEqual(yaw, 90 * alpha)

    def test_intermediate_frames_interpolate_remote_capsule_height_and_crouch_state(self):
        self.push(0, 0, z=100, capsule=90, crouched=False)
        self.push(0.1, 100, z=55, capsule=45, crouched=True)
        for at, crouched in ((0.14, False), (0.18, True)):
            with self.subTest(at=at):
                position, _ = self.motion.sample(self.state, at)
                self.assertAlmostEqual(position.Z - position.CapsuleHalfHeight, 10)
                self.assertEqual(position.Crouched, crouched)
                self.assertGreater(position.CapsuleHalfHeight, 45)
                self.assertLess(position.CapsuleHalfHeight, 90)

    def test_restand_interpolates_back_to_standing_height_without_lifting_feet(self):
        self.push(0, 0, z=100, capsule=90, crouched=False)
        self.push(0.1, 100, z=55, capsule=45, crouched=True)
        self.push(0.2, 200, z=100, capsule=90, crouched=False)
        for at, crouched in ((0.24, True), (0.28, False), (0.35, False)):
            with self.subTest(at=at):
                position, _ = self.motion.sample(self.state, at)
                self.assertAlmostEqual(position.Z - position.CapsuleHalfHeight, 10)
                self.assertEqual(position.Crouched, crouched)

    def test_turn_crosses_180_degrees_by_shortest_path(self):
        self.push(0, 0, yaw=170)
        self.push(0.1, 0, yaw=-170)
        _, yaw = self.motion.sample(self.state, 0.18)
        self.assertGreater(abs(yaw), 170)
        self.assertLess(abs(yaw), 180)

    def test_packet_gap_holds_last_position_without_extrapolation(self):
        self.push(0, 0)
        self.push(0.1, 100)
        position, _ = self.motion.sample(self.state, 2)
        self.assertEqual(position.X, 100)

    def test_teleport_snaps_without_crossing_intermediate_positions(self):
        self.push(0, 0)
        self.push(0.1, 1000, yaw=90)
        position, yaw = self.motion.sample(self.state, 0.1)
        self.assertEqual(position.X, 1000)
        self.assertEqual(yaw, 90)

    def test_return_after_long_packet_gap_starts_at_new_position(self):
        self.push(0, 0)
        self.push(0.7, 100)
        position, _ = self.motion.sample(self.state, 0.7)
        self.assertEqual(position.X, 100)

    def test_world_clock_reset_discards_old_snapshots(self):
        self.push(10, 100)
        self.push(0, 200)
        position, _ = self.motion.sample(self.state, 0)
        self.assertEqual(position.X, 200)

    def test_equal_timestamps_replace_snapshot(self):
        self.push(0, 10)
        self.push(0, 20)
        position, _ = self.motion.sample(self.state, 0.1)
        self.assertEqual(position.X, 20)
        self.assertEqual(len(self.state.snapshots), 1)

    def test_input_and_returned_positions_do_not_alias_buffer(self):
        position = self.push(0, 10)
        position.X = 999
        sample, _ = self.motion.sample(self.state, 0)
        self.assertEqual(sample.X, 10)
        sample.X = 999
        sample, _ = self.motion.sample(self.state, 0)
        self.assertEqual(sample.X, 10)

    def test_buffer_is_bounded_when_rendering_is_suspended(self):
        for i in range(1000):
            self.push(i / 1000, i)
        self.assertLessEqual(len(self.state.snapshots), 32)
        position, _ = self.motion.sample(self.state, 2)
        self.assertEqual(position.X, 999)

    def test_slow_walk_advances_limb_animation_at_small_render_steps(self):
        phase = self.lua.execute('''
            local avatar = require("avatar")
            local actor = { K2_SetActorLocationAndRotation = function() end, SetLifeSpan = function() end }
            local model = { actor = actor, feet = { X = 0, Y = 0, Z = 0 }, phase = 0, limbs = {} }
            avatar.update(model, { X = 0.5, Y = 0, Z = 0 }, { Pitch = 0, Yaw = 0, Roll = 0 })
            return model.phase
        ''')
        self.assertGreater(phase, 0)


if __name__ == "__main__":
    unittest.main()
