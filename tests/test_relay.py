import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from relay import is_restart, relay


def eventually(predicate, timeout=4):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("Condition was not reached before the deadline")


def contains(path, packet):
    try:
        return path.read_bytes() == packet
    except (FileNotFoundError, PermissionError):
        return False


class LossyChannel:
    def __init__(self, channel):
        self.channel = channel
        self.blocked = threading.Event()
        self.drop_first = set()
        self.dropped = set()

    def __getattr__(self, name):
        return getattr(self.channel, name)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.channel.close()

    def send(self, packet):
        kind = packet.split(b"\t", 1)[0]
        if self.blocked.is_set():
            return len(packet)
        if kind in self.drop_first and kind not in self.dropped:
            self.dropped.add(kind)
            return len(packet)
        return self.channel.send(packet)


class RelayTests(unittest.TestCase):
    def setUp(self):
        temporary_root = Path(tempfile.gettempdir()) / "opencode"
        self.temporary = tempfile.TemporaryDirectory(
            prefix="slender-relay-", dir=temporary_root if temporary_root.is_dir() else None,
        )
        self.addCleanup(self.temporary.cleanup)
        self.host_dir = Path(self.temporary.name) / "host"
        self.guest_dir = Path(self.temporary.name) / "guest"
        self.host_dir.mkdir()
        self.guest_dir.mkdir()
        self.stop = threading.Event()
        self.failures = []
        self.workers = []
        self.host_status, self.guest_status = [], []
        self.channels = []
        for _ in range(2):
            channel = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            channel.bind(("127.0.0.1", 0))
            self.channels.append(LossyChannel(channel))
        self.host, self.guest = self.channels
        self.host.connect(self.guest.getsockname())
        self.guest.connect(self.host.getsockname())

    def tearDown(self):
        self.stop.set()
        for worker in self.workers:
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive(), "Relay did not stop")
        for channel in self.channels:
            channel.close()
        self.assertEqual(self.failures, [])

    def start_pair(self):
        def run(channel, directory, statuses):
            local, peer = channel.getsockname(), channel.getpeername()
            try:
                relay(
                    directory, local[1], peer[1], local[0], peer[0],
                    channel=channel, stop=self.stop, on_status=statuses.append,
                )
            except Exception as error:
                self.failures.append(error)

        for channel, directory, statuses in (
            (self.host, self.host_dir, self.host_status),
            (self.guest, self.guest_dir, self.guest_status),
        ):
            worker = threading.Thread(target=run, args=(channel, directory, statuses))
            self.workers.append(worker)
            worker.start()
        eventually(lambda: "connected" in self.host_status and "connected" in self.guest_status)

    def test_unchanged_events_recover_after_first_datagram_is_lost(self):
        self.host.drop_first = {b"SLK1", b"SLR1"}
        self.start_pair()
        events = {
            "caught": b"SLK1\t123\t1\t1\n",
            "restart": b"SLR1\t1\t1\n",
        }
        for kind, packet in events.items():
            (self.host_dir / f"out.{kind}").write_bytes(packet)
        eventually(lambda: all(
            contains(self.guest_dir / f"in.{kind}", packet) for kind, packet in events.items()
        ))
        self.assertEqual(self.host.dropped, {b"SLK1", b"SLR1"})

    def test_received_pose_survives_temporary_windows_file_lock(self):
        self.start_pair()
        target = self.guest_dir / "in.pose"
        locked = threading.Event()
        locked.set()
        attempted = threading.Event()
        replace = Path.replace

        def replace_unless_locked(source, destination):
            if destination == target and locked.is_set():
                attempted.set()
                raise PermissionError("Simulated Windows sharing violation")
            return replace(source, destination)

        pose = b"SAC2\t1\t/Game/Maps/Slender/Level02_TheEightPages\t1\t2\t3\t45\t1\n"
        with patch.object(Path, "replace", new=replace_unless_locked):
            (self.host_dir / "out.pose").write_bytes(pose)
            self.assertTrue(attempted.wait(timeout=3), "Pose never reached the locked mailbox")
            locked.clear()
            eventually(lambda: contains(target, pose))

    def test_extended_pose_delivers_capsule_height_and_crouch_fields_over_udp(self):
        self.start_pair()
        pose = b"SAC2\t7\t/Game/Maps/Slender/Level02_TheEightPages\t1\t2\t100\t45\t1\t45\t1\n"
        (self.host_dir / "out.pose").write_bytes(pose)
        eventually(lambda: contains(self.guest_dir / "in.pose", pose))

    def test_abyss_snapshots_and_requests_retry_lost_datagrams_in_both_directions(self):
        self.host.drop_first = {b"ABH1"}
        self.guest.drop_first = {b"ABR1"}
        self.start_pair()
        snapshot = b"ABH1\t123\t456\t1\t63\t1\t0\t6\t6\n" + b"100,200,300,0,90,0\n" * 6
        request = b"ABR1\t123\t456\t1\t32\t1\t0\n"
        (self.host_dir / "out.abyss").write_bytes(snapshot)
        (self.guest_dir / "out.abyss").write_bytes(request)
        eventually(lambda: contains(self.guest_dir / "in.abyss", snapshot)
                   and contains(self.host_dir / "in.abyss", request))
        self.assertEqual(self.host.dropped, {b"ABH1"})
        self.assertEqual(self.guest.dropped, {b"ABR1"})

    def test_scoped_restart_is_validated_and_delivered(self):
        packet = b"SLR2\t4\t/Game/Maps/Slender/Level03_IntoTheAbyss\n"
        self.assertTrue(is_restart(packet))
        for invalid in (
            b"SLR2\t0\t/Game/Maps/Slender/Level03_IntoTheAbyss\n",
            b"SLR2\t1\t../../map\n", packet + b"\n", packet.replace(b"\n", b"\r\n"),
        ):
            self.assertFalse(is_restart(invalid))
        self.start_pair()
        (self.guest_dir / "out.restart").write_bytes(packet)
        eventually(lambda: contains(self.host_dir / "in.restart", packet))

    def test_same_relays_recover_after_full_connection_outage(self):
        self.start_pair()
        self.host.blocked.set()
        self.guest.blocked.set()
        pose = b"SAC2\t2\t/Game/Maps/Slender/Level02_TheEightPages\t10\t20\t30\t90\t1\n"
        (self.host_dir / "out.pose").write_bytes(pose)
        eventually(
            lambda: "disconnected" in self.host_status and "disconnected" in self.guest_status,
            timeout=6,
        )
        self.assertFalse((self.host_dir / "peer.ready").exists())
        self.assertFalse((self.guest_dir / "peer.ready").exists())
        self.host.blocked.clear()
        self.guest.blocked.clear()
        eventually(lambda: self.host_status.count("connected") == 2 and self.guest_status.count("connected") == 2)
        eventually(lambda: contains(self.guest_dir / "in.pose", pose))
        self.assertTrue((self.host_dir / "peer.ready").exists())
        self.assertTrue((self.guest_dir / "peer.ready").exists())

    def test_locked_mailbox_keeps_newest_valid_pose(self):
        self.start_pair()
        target = self.guest_dir / "in.pose"
        locked = threading.Event()
        locked.set()
        attempts = [threading.Event(), threading.Event()]
        replace = Path.replace
        poses = [
            b"SAC2\t1\t/Game/Maps/Slender/Level02_TheEightPages\t1\t2\t3\t45\t1\n",
            b"SAC2\t2\t/Game/Maps/Slender/Level02_TheEightPages\t10\t20\t30\t90\t1\n",
        ]

        def replace_unless_locked(source, destination):
            if destination == target and locked.is_set():
                packet = source.read_bytes()
                for pose, attempted in zip(poses, attempts):
                    if packet == pose:
                        attempted.set()
                raise PermissionError("Simulated Windows sharing violation")
            return replace(source, destination)

        with patch.object(Path, "replace", new=replace_unless_locked):
            for pose, attempted in zip(poses, attempts):
                self.host.send(pose)
                self.assertTrue(attempted.wait(timeout=3), "Pose never reached the locked mailbox")
            locked.clear()
            eventually(lambda: contains(target, poses[-1]))


if __name__ == "__main__":
    unittest.main()
