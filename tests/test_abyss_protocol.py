from pathlib import Path
import random
import unittest

from relay import is_abyss

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


SCRIPTS = Path(__file__).resolve().parents[1] / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua chapter tests")
class AbyssProtocolTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().scripts = SCRIPTS.as_posix()
        self.p = self.lua.execute('package.path = scripts .. "/?.lua;" .. package.path; return require("abyss_protocol")')[0]
        self.layout = self.lua.table_from([
            self.lua.table_from([100 * i, -123.25, 90, 0, 25.5, 0]) for i in range(6)
        ])

    def assert_accepted(self, packet):
        self.assertTrue(is_abyss(packet.encode()), packet)
        self.assertIsNotNone(self.p.parse(packet), packet)

    def assert_rejected(self, packet):
        self.assertFalse(is_abyss(packet.encode()), packet)
        self.assertIsNone(self.p.parse(packet), packet)

    def snapshot(self, mask=0, phase=0, caught=False):
        return self.p.snapshot("123", "456", 1, mask, phase, caught, self.layout, 6)

    def test_layout_and_all_lift_phases_round_trip_between_lua_and_relay(self):
        for mask, phase, caught in ((0, 0, False), (21, 0, False), (21, 0, True), (63, 1, False), (63, 2, False)):
            with self.subTest(mask=mask, phase=phase, caught=caught):
                packet = self.snapshot(mask, phase, caught)
                self.assert_accepted(packet)
                received = self.p.parse(packet)
                self.assertEqual((received.mask, received.phase, received.caught), (mask, phase, caught))
                self.assertEqual(len(received.layout), 6)
                self.assertEqual(received.layout[3][2], -123.25)

    def test_requests_include_round_zero_until_host_responds(self):
        for round_id in (None, "456"):
            packet = self.p.request("123", round_id, 12, 21, True, False)
            self.assert_accepted(packet)
            self.assertEqual(self.p.parse(packet).round, round_id or "0")
        self.assert_accepted(self.p.request("123", "456", 13, 63, 2, False))

    def test_bad_headers_truncated_rows_and_nonfinite_transforms_are_rejected(self):
        good = self.snapshot()
        malformed = [
            "", good[:-1], good + "\n", good + "trailing\n", good.replace("ABH1", "ABH2"),
            good.replace("\t123\t", "\t0\t"), good.replace("\t456\t", "\t0\t"),
            good.replace("\t456\t1\t", "\t456\t0\t"), good.replace("\t456\t1\t", "\t456\t1000000000000\t"),
            good.replace("\t6\t6\n", "\t5\t6\n"), good.replace("\t6\t6\n", "\t6\t7\n"),
            good.replace("\t6\t6\n", "\t0\t0\n"), good.replace("\t6\t6\n", "\t9\t6\n"),
            good.replace("ABH1\t123", "ABH1\t" + "1" * 25),
            good.replace("0.000,-123.250", "nan,-123.250", 1),
            good.replace("0.000,-123.250", "inf,-123.250", 1),
            good.replace("0.000,-123.250", "1e309,-123.250", 1),
            good.replace("0.000,-123.250", "10000001,-123.250", 1),
            good.replace(",25.500,", ",361,"), good.replace("\n", "\r\n"),
            good.replace("\t456\t1\t0\t0\t0", "\t456\t1\t64\t0\t0"),
            self.snapshot(0, 1), self.snapshot(0, 2), self.snapshot(63, 1, True),
            "ABR1\t123\t0\t1\t0\t3\t0\n", "ABR1\t123\t0\t1\t256\t0\t0\n",
            "ABR1\t123\t0\t1\t0\t0\t2\n", "ABR1\t123\t0\t1\t0\t0\t0\n1,2,3,0,0,0\n",
        ]
        for packet in malformed:
            with self.subTest(packet=packet):
                self.assert_rejected(packet)

    def test_seeded_mask_fuzz_keeps_lua_and_python_in_agreement(self):
        rng = random.Random(46992)
        for _ in range(300):
            mask, phase, caught = rng.randrange(256), rng.randrange(3), bool(rng.randrange(2))
            packet = self.snapshot(mask, phase, caught)
            expected = mask < 64 and (phase == 0 or mask == 63 and not caught)
            self.assertEqual(is_abyss(packet.encode()), expected)
            self.assertEqual(self.p.parse(packet) is not None, expected)


if __name__ == "__main__":
    unittest.main()
