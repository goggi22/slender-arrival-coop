import math
import threading
import unittest

from lobby import Invitation, join_host, open_channel, wait_for_guest
from network_check import ProbeStats, _parse_probe, format_stats, run_probe


class NetworkCheckTests(unittest.TestCase):
    def test_probe_parser_rejects_malformed_and_wrong_room_packets(self):
        token = "a" * 32
        valid = f"SACD1\t{token}\tPING\t12\n".encode("ascii")
        self.assertEqual(_parse_probe(valid, token), (b"PING", 12))
        for packet in (
            valid[:-1],
            valid + b"extra",
            valid.replace(b"PING", b"DROP"),
            valid.replace(token.encode(), b"b" * 32),
            f"SACD1\t{token}\tPONG\t0\n".encode("ascii"),
            f"SACD1\t{token}\tPING\t1\r\n".encode("ascii"),
        ):
            with self.subTest(packet=packet):
                self.assertIsNone(_parse_probe(packet, token))

    def test_probe_stats_report_loss_and_latency(self):
        self.assertEqual(ProbeStats(4, 3, (1.0, 2.0, 3.0)).loss_percent, 25.0)
        summary = format_stats(ProbeStats(2, 0, ()))
        self.assertIn("потери: 100.0%", summary)
        self.assertIn("ни одного ответа", summary)

    def test_probe_rejects_nonfinite_duration_and_interval(self):
        for duration, interval in ((math.nan, 1), (1, math.inf), (1, math.nan)):
            with self.subTest(duration=duration, interval=interval), self.assertRaises(ValueError):
                run_probe(None, "a" * 32, duration, interval=interval)

    def test_local_host_guest_complete_handshake_and_exchange_probes(self):
        token = "c" * 32
        host = open_channel("127.0.0.1", 0)
        guest = open_channel("127.0.0.1", 0)
        invitation = Invitation("127.0.0.1", host.getsockname()[1], token)
        stop = threading.Event()
        results = {}
        failures = []

        def host_run():
            try:
                results["host_peer"] = wait_for_guest(host, invitation, stop)
                results["host"] = run_probe(host, token, 0.3, interval=0.05)
            except Exception as error:
                failures.append(error)

        worker = threading.Thread(target=host_run)
        worker.start()
        try:
            results["guest_peer"] = join_host(guest, invitation, stop)
            results["guest"] = run_probe(guest, token, 0.3, interval=0.05)
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive(), "host UDP check did not finish")
            self.assertEqual(failures, [])
            self.assertEqual(results["host_peer"], guest.getsockname())
            self.assertEqual(results["guest_peer"], host.getsockname())
            self.assertGreater(results["host"].received, 0)
            self.assertGreater(results["guest"].received, 0)
        finally:
            stop.set()
            host.close()
            guest.close()
            worker.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
