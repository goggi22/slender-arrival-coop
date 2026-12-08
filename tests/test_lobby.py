import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import lobby
from lobby import Cancelled, Invitation, join_host, open_channel, wait_for_guest
from relay import relay


def eventually(predicate, timeout=4):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("Condition was not reached before the deadline")


class LobbyTests(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.host = open_channel("127.0.0.1", 0)
        self.guest = open_channel("127.0.0.1", 0)
        self.invite = Invitation("127.0.0.1", self.host.getsockname()[1], "a" * 32)
        self.workers = []
        self.failures = []

    def tearDown(self):
        self.stop.set()
        for worker in self.workers:
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive(), "Network worker did not stop")
        self.host.close()
        self.guest.close()
        self.assertEqual(self.failures, [])

    def background(self, action):
        def run():
            try:
                action()
            except Cancelled:
                pass
            except Exception as error:
                self.failures.append(error)
        worker = threading.Thread(target=run)
        self.workers.append(worker)
        worker.start()
        return worker

    def test_invitation_round_trip_and_whitespace(self):
        for chapter in ("eight-pages", "abyss", "menu"):
            invitation = Invitation("10.10.1.2", 17777, "b" * 32, chapter)
            self.assertEqual(Invitation.decode(" \n" + invitation.encode() + "\n"), invitation)

    def test_invalid_invitations(self):
        for code in (
            "", "http://example.com", "SAC2:127.0.0.1:17777:" + "a" * 32 + ":menu",
            f"SAC1:8.8.8.8:17777:{'a' * 32}:menu",
            f"SAC1:127.0.0.1:0:{'a' * 32}:menu",
            f"SAC1:127.0.0.1:65536:{'a' * 32}:menu",
            f"SAC1:127.0.0.1:17777:{'a' * 31}:menu",
            f"SAC1:127.0.0.1:17777:{'a' * 32}:unknown",
        ):
            with self.subTest(code=code), self.assertRaises(ValueError):
                Invitation.decode(code)

    def test_pairing_pins_both_endpoints(self):
        connected = []
        self.background(lambda: connected.append(wait_for_guest(self.host, self.invite, self.stop)))
        endpoint = join_host(self.guest, self.invite, self.stop)
        eventually(lambda: len(connected) == 1)
        self.assertEqual(endpoint, self.host.getsockname())
        self.assertEqual(connected[0], self.guest.getsockname())
        self.assertEqual(self.host.getpeername(), self.guest.getsockname())
        self.assertEqual(self.guest.getpeername(), self.host.getsockname())

    def test_wrong_token_does_not_reserve_room(self):
        connected = []
        self.background(lambda: connected.append(wait_for_guest(self.host, self.invite, self.stop)))
        wrong = Invitation(self.invite.address, self.invite.port, "b" * 32)
        with self.assertRaises(TimeoutError):
            join_host(self.guest, wrong, self.stop, timeout=0.3)
        self.assertEqual(connected, [])
        join_host(self.guest, self.invite, self.stop)
        eventually(lambda: len(connected) == 1)

    def test_lost_join_and_accept_are_retried(self):
        connected = []
        send = lobby.send_to
        dropped = set()

        def lose_first(channel, packet, endpoint):
            kind = packet.split(b"\t")[1]
            if kind in (b"JOIN", b"ACCEPT") and kind not in dropped:
                dropped.add(kind)
                return
            send(channel, packet, endpoint)

        with patch("lobby.send_to", side_effect=lose_first):
            self.background(lambda: connected.append(wait_for_guest(self.host, self.invite, self.stop)))
            join_host(self.guest, self.invite, self.stop)
            eventually(lambda: len(connected) == 1)
        self.assertEqual(dropped, {b"JOIN", b"ACCEPT"})

    def test_lost_confirm_is_recovered_by_relay_heartbeat(self):
        connected = []
        send = lobby.send_to

        def lose_confirm(channel, packet, endpoint):
            if b"\tCONFIRM\t" not in packet:
                send(channel, packet, endpoint)

        with patch("lobby.send_to", side_effect=lose_confirm):
            self.background(lambda: connected.append(wait_for_guest(self.host, self.invite, self.stop)))
            join_host(self.guest, self.invite, self.stop)
        self.guest.send(lobby.HELLO)
        eventually(lambda: len(connected) == 1)

    def test_host_wait_is_cancellable(self):
        self.stop.set()
        with self.assertRaises(Cancelled):
            wait_for_guest(self.host, self.invite, self.stop)

    def test_guest_wait_is_cancellable(self):
        self.stop.set()
        with self.assertRaises(Cancelled):
            join_host(self.guest, self.invite, self.stop)

    def test_relay_pair_forwards_valid_state_and_expires_peer(self):
        self.background(lambda: wait_for_guest(self.host, self.invite, self.stop))
        join_host(self.guest, self.invite, self.stop)
        eventually(lambda: self._host_connected())
        with tempfile.TemporaryDirectory() as directory:
            host_dir = Path(directory) / "host"
            guest_dir = Path(directory) / "guest"
            host_dir.mkdir()
            guest_dir.mkdir()
            host_status, guest_status = [], []
            guest_stop = threading.Event()

            def run(channel, mailbox, stop, statuses):
                local, peer = channel.getsockname(), channel.getpeername()
                relay(mailbox, local[1], peer[1], local[0], peer[0], channel=channel, stop=stop, on_status=statuses.append)

            self.background(lambda: run(self.host, host_dir, self.stop, host_status))
            guest_worker = self.background(lambda: run(self.guest, guest_dir, guest_stop, guest_status))
            try:
                eventually(lambda: (host_dir / "peer.ready").exists() and (guest_dir / "peer.ready").exists())
                pose = b"SAC2\t1\t/Game/Maps/Slender/Level02_TheEightPages\t1\t2\t3\t45\t1\n"
                (host_dir / "out.pose").write_bytes(pose)
                eventually(lambda: (guest_dir / "in.pose").exists())
                self.assertEqual((guest_dir / "in.pose").read_bytes(), pose)
                (host_dir / "out.pose").write_bytes(b"invalid\n")
                time.sleep(0.1)
                self.assertEqual((guest_dir / "in.pose").read_bytes(), pose)
                guest_stop.set()
                guest_worker.join(timeout=2)
                eventually(lambda: "disconnected" in host_status, timeout=6)
                self.assertFalse((host_dir / "peer.ready").exists())
                self.assertIn("connected", guest_status)
                guest_endpoint = self.host.getpeername()
                resumed = open_channel(guest_endpoint[0], guest_endpoint[1])
                resumed.connect(self.host.getsockname())
                self.guest = resumed
                guest_stop.clear()
                self.background(lambda: run(resumed, guest_dir, guest_stop, guest_status))
                (host_dir / "out.pose").write_bytes(pose)
                eventually(lambda: host_status.count("connected") == 2)
                eventually(lambda: (guest_dir / "in.pose").exists())
                self.assertEqual((guest_dir / "in.pose").read_bytes(), pose)
            finally:
                guest_stop.set()
                self.stop.set()
                for worker in self.workers:
                    worker.join(timeout=3)

    def _host_connected(self):
        try:
            self.host.getpeername()
            return True
        except OSError:
            return False


if __name__ == "__main__":
    unittest.main()
