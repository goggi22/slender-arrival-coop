from pathlib import Path
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua Slender tests")
class SlenderTests(unittest.TestCase):
    def client(self, role):
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.globals().harnessRole, lua.globals().scripts = role, SCRIPTS.as_posix()
        lua.execute('package.path = scripts .. "/?.lua;" .. package.path')
        return lua, lua.execute((TESTS / "slender_harness.lua").read_text(encoding="utf-8"))

    def test_prologue_shares_catch_without_replacing_local_slender(self):
        host_lua, host = self.client("host")
        guest_lua, guest = self.client("guest")

        host.tick()
        guest.receive("slender", host.files["/mailbox/out.slender"])
        guest.tick()
        self.assertFalse(guest.gameOver)

        host.caught = True
        host.tick()
        guest.receive("caught", host.files["/mailbox/out.caught"])
        guest.tick()
        self.assertEqual(guest.customGameOver, 1)
        self.assertTrue(guest.gameOver)

        guest.tick()
        self.assertEqual(guest.customGameOver, 1)

    def test_the_arrival_uses_the_same_catch_only_channel(self):
        host_lua, host = self.client("host")
        guest_lua, guest = self.client("guest")
        host.map = guest.map = "Level05_TheArrival"

        host.tick()
        guest.receive("slender", host.files["/mailbox/out.slender"])
        guest.tick()
        host.caught = True
        host.tick()
        guest.receive("caught", host.files["/mailbox/out.caught"])
        guest.tick()

        self.assertEqual(guest.customGameOver, 1)
        self.assertTrue(any("game over" in message.lower() for message in guest.logs.values()))

    def test_guest_catch_is_sent_back_to_the_host(self):
        host_lua, host = self.client("host")
        guest_lua, guest = self.client("guest")

        host.tick()
        guest.receive("slender", host.files["/mailbox/out.slender"])
        guest.tick()
        guest.caught = True
        guest.tick()
        host.receive("caught", guest.files["/mailbox/out.caught"])
        host.tick()

        self.assertEqual(host.customGameOver, 1)
        self.assertTrue(host.gameOver)


if __name__ == "__main__":
    unittest.main()
