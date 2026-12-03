from pathlib import Path
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


PROJECT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua walking tests")
class DemoWalkTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute('''
            now, position = 0, { X = 0, Y = 0, Z = 100 }
            inputs, rotations, logs = {}, {}, {}
            movement = { IsMovingOnGround = function() return true end }
            pawn = {
                IsValid = function() return true end,
                IsA = function() return true end,
                K2_GetActorLocation = function() return position end,
                K2_GetActorRotation = function() return { Yaw = 0 } end,
                CharacterMovement = movement,
                K2_SetActorRotation = function(_, rotation) rotations[#rotations + 1] = rotation end,
                AddMovementInput = function(_, direction, scale, force)
                    inputs[#inputs + 1] = { direction = direction, scale = scale, force = force }
                end,
                K2_TeleportTo = function() error("Walking must not teleport") end,
            }
            local world = {
                IsValid = function() return true end,
                GetFullName = function() return "World /Game/Maps/Slender/Level01_Prologue.Level01_Prologue" end,
            }
            package.loaded.UEHelpers = {
                GetWorld = function() return world end,
                GetPlayer = function() return pawn end,
                GetPlayerController = function() return {
                    IsValid = function() return true end, SetControlRotation = function() end,
                    StartMatch = function() end, ResetIgnoreMoveInput = function() end,
                } end,
                GetGameplayStatics = function() return { GetRealTimeSeconds = function() return now end } end,
            }
            os.getenv = function(key)
                if key == "SLENDER_COOP_DEMO_BOT" then return "1" end
                if key == "SLENDER_COOP_DEMO_CHAPTER" then return "prologue" end
            end
            LoopInGameThreadWithDelay = function(delay, action) interval, tick = delay, action; return 1 end
            print = function(message) logs[#logs + 1] = message end
        ''')
        self.lua.execute((PROJECT / "local_demo.lua").read_text(encoding="utf-8"))

    def test_walking_uses_horizontal_input_and_leaves_height_to_physics(self):
        self.lua.execute('tick(); now = 0.02; position.Z = 120; tick()')
        state = self.lua.globals()
        self.assertEqual(state.interval, 0)
        self.assertEqual(state.movement.MaxWalkSpeed, 160)
        for entry in state.inputs.values():
            direction = entry.direction
            self.assertEqual(direction.Z, 0)
            self.assertAlmostEqual(direction.X ** 2 + direction.Y ** 2, 1)
            self.assertEqual(entry.scale, 1)
            self.assertTrue(entry.force)
        self.assertEqual(state.position.Z, 120)

    def test_turn_rate_is_limited_between_updates(self):
        self.lua.execute('tick(); now = 0.02; tick()')
        rotations = self.lua.globals().rotations
        self.assertLessEqual(abs(rotations[2].Yaw), 120 * 0.02 + 1e-9)

    def test_blocked_route_changes_direction_without_teleport(self):
        self.lua.execute('tick(); now = 6.1; tick(); now = 6.12; tick()')
        inputs = self.lua.globals().inputs
        self.assertLess(inputs[1].direction.Y, 0)
        self.assertGreater(inputs[2].direction.Y, 0)


if __name__ == "__main__":
    unittest.main()
