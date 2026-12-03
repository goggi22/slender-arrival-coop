from pathlib import Path
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua presence tests")
class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.create_harness()

    def create_harness(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().scripts = SCRIPTS.as_posix()
        self.lua.execute('package.path = scripts .. "/?.lua;" .. package.path')
        self.h = self.lua.execute((TESTS / "presence_harness.lua").read_text(encoding="utf-8"))

    def seed(self):
        self.h.receive(1, 0, 0)
        self.h.network(0)
        self.h.render(0)

    def tearDown(self):
        for message in self.h.logs.values():
            self.assertNotIn("sync stopped", message)

    def test_model_and_marker_share_interpolation_without_extra_network_writes(self):
        self.seed()
        self.h.receive(2, 100, 90)
        self.h.network(0.1)
        outgoing = self.h.files["/mailbox/out.pose"]
        self.h.render(0.12)
        self.h.render(0.18)
        model = self.h.avatars[1].actor
        marker = self.h.markers[1]
        self.assertGreater(model.position.X, 0)
        self.assertLess(model.position.X, 100)
        self.assertAlmostEqual(model.position.Z, 10)
        self.assertGreater(model.rotation.Yaw, 0)
        self.assertLess(model.rotation.Yaw, 90)
        self.assertGreater(marker.position.X, 0)
        self.assertLess(marker.position.X, 100)
        self.assertAlmostEqual(marker.position.X, model.position.X + 3)
        self.assertAlmostEqual(marker.position.Y, model.position.Y + 4)
        self.assertAlmostEqual(marker.position.Z, 214)
        self.assertEqual(self.h.files["/mailbox/out.pose"], outgoing)

    def test_peer_feet_use_peer_capsule_even_when_local_player_crouches(self):
        self.seed()
        self.h.setLocalCapsule(45)
        self.h.setLocalCrouched(True)
        self.h.receive(2, 100, 90, None, 90, False)
        self.h.network(0.1)
        self.h.render(0.18)
        model = self.h.avatars[1].actor
        self.assertAlmostEqual(model.position.Z, 10)

    def test_remote_crouch_and_restand_keep_feet_planted(self):
        self.seed()
        self.h.receivePose(2, 0, 0, 100, 0, None, 90, False)
        self.h.network(0.1)
        self.h.receivePose(3, 0, 0, 55, 0, None, 45, True)
        self.h.network(0.2)

        for at in (0.24, 0.28, 0.32):
            with self.subTest(phase="crouch", at=at):
                self.h.render(at)
                self.assertAlmostEqual(self.h.avatars[1].actor.position.Z, 10)
        self.assertAlmostEqual(self.h.markers[1].position.Z, 164)

        self.h.receivePose(4, 0, 0, 100, 0, None, 90, False)
        self.h.network(0.4)
        for at in (0.44, 0.48, 0.52):
            with self.subTest(phase="restand", at=at):
                self.h.render(at)
                self.assertAlmostEqual(self.h.avatars[1].actor.position.Z, 10)
        self.assertFalse(self.h.avatars[1].crouched)
        self.assertAlmostEqual(self.h.markers[1].position.Z, 214)

    def test_outgoing_pose_contains_local_capsule_height_and_crouch_flag(self):
        self.seed()
        self.h.setLocalCapsule(45)
        self.h.setLocalCrouched(True)
        self.h.network(0.1)
        self.assertEqual(
            self.h.files["/mailbox/out.pose"],
            "SAC2\t2\t/Game/Maps/Slender/Level02_TheEightPages\t0.000\t0.000\t100.000\t0.000\t1\t45.000\t1\n",
        )

    def test_invalid_pose_numbers_and_flags_are_ignored(self):
        invalid_packets = (
            "SAC2\t2\t/Game/Maps/Slender/Level02_TheEightPages\tnan\t0\t100\t0\t1\t90\t0\n",
            "SAC2\t3\t/Game/Maps/Slender/Level02_TheEightPages\tinf\t0\t100\t0\t1\t90\t0\n",
            "SAC2\t4\t/Game/Maps/Slender/Level02_TheEightPages\t-inf\t0\t100\t0\t1\t90\t0\n",
            "SAC2\t5\t/Game/Maps/Slender/Level02_TheEightPages\t999\t0\t100\tnan\t1\t90\t0\n",
            "SAC2\t6\t/Game/Maps/Slender/Level02_TheEightPages\t999\t0\t100\tinf\t1\t90\t0\n",
            "SAC2\t7\t/Game/Maps/Slender/Level02_TheEightPages\t999\t0\t100\t0\t1\tnan\t0\n",
            "SAC2\t8\t/Game/Maps/Slender/Level02_TheEightPages\t999\t0\t100\t0\t1\tinf\t0\n",
            "SAC2\t9\t/Game/Maps/Slender/Level02_TheEightPages\t999\t0\t100\t0\t1\t0\t0\n",
            "SAC2\t10\t/Game/Maps/Slender/Level02_TheEightPages\t999\t0\t100\t0\t1\t1001\t0\n",
            "SAC2\t11\t/Game/Maps/Slender/Level02_TheEightPages\t999\t0\t100\t0\t2\t90\t0\n",
            "SAC2\t12\t/Game/Maps/Slender/Level02_TheEightPages\t999\t0\t100\t0\t1\t90\t2\n",
            "SAC2\t13\t/Game/Maps/Slender/Level02_TheEightPages\t1e309\t0\t100\t0\t1\t90\t0\n",
            "SAC2\t14\t/Game/Maps/Slender/Level02\t999\t0\t100\t0\t1\t1e309\t0\n",
        )
        for packet in invalid_packets:
            with self.subTest(packet=packet):
                self.create_harness()
                self.seed()
                self.h.writeIncoming(packet)
                self.h.network(0.1)
                self.h.render(0.12)
                self.assertAlmostEqual(self.h.avatars[1].actor.position.X, 0)
                self.assertAlmostEqual(self.h.avatars[1].actor.position.Z, 10)

    def test_legacy_sac2_and_sac1_packets_use_default_capsule_height(self):
        self.seed()
        self.h.setLocalCapsule(45)
        self.h.writeIncoming(
            "SAC2\t2\t/Game/Maps/Slender/Level02_TheEightPages\t0\t0\t100\t0\t1\n"
        )
        self.h.network(0.1)
        self.h.render(0.2)
        self.assertAlmostEqual(self.h.avatars[1].actor.position.Z, -60)

        self.h.writeIncoming(
            "SAC1\t3\t/Game/Maps/Slender/Level02_TheEightPages\t0\t0\t100\n"
        )
        self.h.network(0.3)
        self.h.render(0.4)
        self.assertAlmostEqual(self.h.avatars[1].actor.position.Z, -60)

    def test_peer_crouch_state_is_forwarded_to_avatar(self):
        self.seed()
        self.h.receive(2, 100, 90, None, 45, True)
        self.h.network(0.1)
        self.h.render(0.18)
        model = self.h.avatars[1]
        self.assertTrue(model.crouched)

    def test_timeout_removes_peer_and_new_packet_respawns_without_old_motion(self):
        self.seed()
        self.h.render(1.6)
        self.assertFalse(self.h.avatars[1].actor.valid)
        self.assertFalse(self.h.markers[1].valid)
        self.h.network(2)
        self.h.render(2)
        self.assertEqual(len(self.h.avatars), 1)
        self.h.receive(2, 300, 90)
        self.h.network(2.1)
        self.h.render(2.1)
        self.assertEqual(len(self.h.avatars), 2)
        self.assertEqual(self.h.avatars[2].actor.position.X, 300)

    def test_world_change_discards_old_model_and_interpolation(self):
        self.seed()
        self.h.changeWorld("Level03_IntoTheAbyss", 2)
        self.h.render(0.02)
        self.assertFalse(self.h.avatars[1].actor.valid)
        self.h.network(0.1)
        self.h.render(0.1)
        self.assertEqual(len(self.h.avatars), 1)
        self.h.receive(2, 300, 0, "Level03_IntoTheAbyss")
        self.h.network(0.2)
        self.h.render(0.2)
        self.assertEqual(self.h.avatars[2].actor.position.X, 300)

    def test_shared_spawn_uses_actual_host_position_without_interpolation_delay(self):
        self.seed()
        self.h.follow("/Game/Maps/Slender/Level02_TheEightPages")
        self.h.receive(2, 100, 90)
        self.h.network(0.1)
        self.h.render(0.18)
        self.assertEqual(self.h.teleports[1].X, 100)
        self.assertGreater(self.h.avatars[1].actor.position.X, 0)
        self.assertLess(self.h.avatars[1].actor.position.X, 100)

    def test_teleport_moves_model_and_marker_immediately(self):
        self.seed()
        self.h.receive(2, 5000, 90)
        self.h.network(0.1)
        self.h.render(0.1)
        self.assertEqual(self.h.avatars[1].actor.position.X, 5000)
        self.assertEqual(self.h.markers[1].position.X, 5003)


if __name__ == "__main__":
    unittest.main()
