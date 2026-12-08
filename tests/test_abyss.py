from pathlib import Path
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua chapter tests")
class AbyssTests(unittest.TestCase):
    def setUp(self):
        self.runtimes = []
        self.host, self.guest = self.client("host"), self.client("guest")
        self.pump(16)

    def client(self, role):
        lua = LuaRuntime(unpack_returned_tuples=True)
        self.runtimes.append(lua)
        lua.globals().harnessRole, lua.globals().scripts = role, SCRIPTS.as_posix()
        lua.execute('package.path = scripts .. "/?.lua;" .. package.path')
        return lua.execute((TESTS / "abyss_harness.lua").read_text())

    def pump(self, count=4):
        for _ in range(count):
            for sender, receiver in ((self.host, self.guest), (self.guest, self.host)):
                sender.tick()
                packet = sender.files["/mailbox/out.abyss"]
                if packet:
                    receiver.files["/mailbox/in.abyss"] = packet

    def tearDown(self):
        for client in (self.host, self.guest):
            self.assertFalse(client.cancelled, list(client.logs.values()))

    def test_host_and_guest_have_one_round_and_matching_layout(self):
        self.assertEqual(self.host.packet().round, self.guest.packet().round)
        for i in range(1, 7):
            self.assertEqual(self.host.generators[i].position.X, self.guest.generators[i].position.X)

    def test_pickup_by_each_role_updates_native_score_and_lights_once(self):
        self.host.select(1)
        self.pump()
        self.guest.interact(2)
        self.pump()
        for client in (self.host, self.guest):
            self.assertEqual(client.score, 2)
            self.assertEqual(client.nativeCalls, 2)
            self.assertFalse(client.generators[1].bAvailableForPickup)
            self.assertFalse(client.generators[2].bAvailableForPickup)

    def test_simultaneous_and_repeated_selection_does_not_duplicate_credit(self):
        self.host.select(1)
        self.guest.select(1)
        self.pump()
        for _ in range(8):
            self.host.select(1)
            self.guest.interact(1)
            self.pump(1)
        self.assertEqual((self.host.score, self.guest.score), (1, 1))
        self.assertEqual((self.host.nativeCalls, self.guest.nativeCalls), (1, 1))

    def test_lost_request_keeps_intent_until_it_is_confirmed(self):
        self.guest.select(2)
        for _ in range(12):
            self.guest.tick()
            self.host.tick()
        self.assertEqual(self.host.score, 0)
        self.pump()
        self.assertEqual((self.host.score, self.guest.score), (1, 1))

    def test_reordered_snapshot_cannot_remove_progress_or_repeat_native_activation(self):
        stale = self.host.files["/mailbox/out.abyss"]
        self.host.select(1)
        self.pump()
        self.guest.files["/mailbox/in.abyss"] = stale
        self.guest.tick()
        self.assertEqual((self.guest.score, self.guest.nativeCalls), (1, 1))

    def test_native_generator_relayout_on_host_is_followed_without_resetting_score(self):
        self.host.select(1)
        self.pump()
        self.host.generators[2].position.X = 9000
        self.host.generators[2].rotation.Yaw = 45
        self.pump()
        self.assertEqual(self.guest.generators[2].position.X, 9000)
        self.assertEqual(self.guest.generators[2].rotation.Yaw, 45)
        self.assertEqual(self.guest.score, 1)

    def test_host_restart_creates_new_round_and_rejects_old_intents(self):
        self.guest.select(2)
        self.pump()
        old_round = self.host.packet().round
        stale = self.guest.files["/mailbox/out.abyss"]
        self.host.restart()
        self.host.files["/mailbox/in.abyss"] = stale
        self.pump(16)
        self.assertNotEqual(old_round, self.host.packet().round)
        self.assertEqual((self.host.score, self.guest.score), (0, 0))

    def test_guest_new_request_restores_host_progress_without_reactivating_host_generators(self):
        self.host.select(3)
        self.pump()
        before = self.host.nativeCalls
        self.guest.restart()
        self.pump(16)
        self.assertEqual((self.host.score, self.guest.score), (1, 1))
        self.assertEqual(self.host.nativeCalls, before)

    def test_catch_from_either_role_reaches_both_players(self):
        self.guest.fatal()
        self.pump()
        self.assertTrue(self.host.caught)
        self.assertTrue(self.host.packet().caught)

    def test_survivable_chaser_pounce_does_not_end_the_shared_run(self):
        self.guest.caught = True
        self.pump()
        self.assertFalse(self.host.caught)
        self.assertFalse(self.host.packet().caught)

    def test_game_over_keeps_exchange_running_after_spectator_possession(self):
        before = self.guest.packet().serial
        self.guest.fatal()
        self.guest.spectating = True
        self.pump(12)
        self.assertTrue(self.host.caught)
        self.assertGreater(self.guest.packet().serial, before + 4)

    def test_retry_repairs_an_unpaused_dead_world_only_after_native_retry_had_time(self):
        self.guest.fatal()
        self.guest.spectating = True
        self.pump(4)
        self.guest.clickRetry()
        self.pump(4)
        self.assertEqual(len(self.guest.travels), 0)
        self.pump(12)
        self.assertEqual(list(self.guest.travels.values()), ["/Game/Maps/Slender/Level03_IntoTheAbyss"])

    def test_visible_game_over_and_pause_never_trigger_an_automatic_retry(self):
        self.guest.fatal()
        self.guest.spectating = True
        self.pump(20)
        self.assertEqual(len(self.guest.travels), 0)
        self.guest.gameOver, self.guest.paused = False, True
        self.pump(20)
        self.assertEqual(len(self.guest.travels), 0)

    def test_lift_waits_for_goal_and_runs_once_for_both_players(self):
        # An early panel press follows the native unavailable-panel behavior.
        self.guest.select(0)
        self.pump()
        self.assertEqual((self.host.liftCalls, self.guest.liftCalls), (0, 0))
        for i in range(1, 7):
            self.host.select(i)
            self.pump()
        self.guest.select(0)
        self.pump(12)
        self.assertEqual((self.host.score, self.guest.score), (6, 6))
        self.assertEqual((self.host.liftCalls, self.guest.liftCalls), (1, 1))
        self.assertEqual((len(self.host.teleports), len(self.guest.teleports)), (1, 1))

    def test_host_entering_next_map_leaves_a_repeatable_transition_for_guest(self):
        for i in range(1, 7):
            self.host.select(i)
            self.pump()
        self.guest.select(0)
        self.pump()
        self.host.map, self.host.address = "Level04_Flashback", 2
        self.pump()
        self.assertEqual(list(self.guest.travels.values()), ["/Game/Maps/Slender/Level04_Flashback"])

    def test_guest_leaving_the_mine_first_also_brings_the_host(self):
        for i in range(1, 7):
            self.host.select(i)
            self.pump()
        self.guest.select(0)
        self.pump()
        self.guest.map, self.guest.address = "Level04_Flashback", 2
        self.pump()
        self.assertEqual(list(self.host.travels.values()), ["/Game/Maps/Slender/Level04_Flashback"])

    def test_old_guest_request_cannot_replace_a_rejoined_guest(self):
        stale = self.guest.files["/mailbox/out.abyss"]
        self.guest.restart()
        self.pump(16)
        request = self.host.packet().request
        self.host.files["/mailbox/in.abyss"] = stale
        self.host.tick()
        self.assertEqual(self.host.packet().request, request)

    def test_foreign_round_cannot_activate_generators_or_force_game_over(self):
        packet = self.guest.files["/mailbox/out.abyss"]
        fields = packet.rstrip("\n").split("\t")
        fields[2], fields[4], fields[6] = "999", "63", "1"
        self.host.files["/mailbox/in.abyss"] = "\t".join(fields) + "\n"
        self.host.tick()
        self.assertEqual(self.host.score, 0)
        self.assertFalse(self.host.caught)

    def test_shared_start_clears_inherited_pause_only_once_per_world(self):
        self.assertEqual((self.host.pauseResets, self.guest.pauseResets), (1, 1))
        self.pump(30)
        self.assertEqual((self.host.pauseResets, self.guest.pauseResets), (1, 1))
        self.host.restart()
        self.guest.restart()
        self.pump(16)
        self.assertEqual((self.host.pauseResets, self.guest.pauseResets), (2, 2))
