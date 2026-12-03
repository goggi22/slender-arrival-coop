"""Opt-in test with two real headless copies: set SLENDER_COOP_TEST_GAME."""

import os
from pathlib import Path
import queue
import tempfile
import time
import unittest
from unittest.mock import patch

from launch_local import start_game
from launcher_core import Session, SessionOptions


GAME = os.environ.get("SLENDER_COOP_TEST_GAME")


@unittest.skipUnless(GAME, "set SLENDER_COOP_TEST_GAME to a test copy with UE4SS")
class RealGameTests(unittest.TestCase):
    def test_host_guest_launch_sync_pages_and_cancel_both_process_trees(self):
        events = queue.Queue()
        host_events, guest_events = [], []
        clients = []

        def headless(game, player, role, chapter, graphics, **kwargs):
            process = start_game(
                game, player, role, chapter,
                ["-nullrhi", "-nosound", "-unattended", "-NoCrashDialog"], **kwargs,
            )
            clients.append(process)
            return process

        def notify(target, kind, value):
            target.append((kind, value))
            events.put((kind, value))

        temporary_root = Path(tempfile.gettempdir()) / "opencode"
        with tempfile.TemporaryDirectory(
            prefix="slender-launcher-integration-", dir=temporary_root if temporary_root.is_dir() else None,
        ) as directory:
            root = Path(directory)
            host = Session(
                SessionOptions(Path(GAME), "host", "127.0.0.1", 0),
                lambda *event: notify(host_events, *event), data_dir=root / "host-data",
            )
            guest = None
            with patch("launcher_core.start_game", side_effect=headless):
                host.start()
                try:
                    deadline = time.monotonic() + 30
                    code = None
                    while time.monotonic() < deadline and code is None:
                        kind, value = events.get(timeout=15)
                        self.assertNotEqual(kind, "error", value)
                        if kind == "invitation":
                            code = value
                    self.assertIsNotNone(code, host_events)
                    guest = Session(
                        # The host's chapter in the invitation must override this option.
                        SessionOptions(Path(GAME), "guest", code=code, chapter="menu"),
                        lambda *event: notify(guest_events, *event), data_dir=root / "guest-data",
                    )
                    guest.start()
                    deadline = time.monotonic() + 90
                    paired = False
                    while time.monotonic() < deadline:
                        errors = [value for kind, value in host_events + guest_events if kind == "error"]
                        self.assertEqual(errors, [])
                        run_host = next((Path(value) for kind, value in host_events if kind == "session"), None)
                        run_guest = next((Path(value) for kind, value in guest_events if kind == "session"), None)
                        if run_host and run_guest:
                            host_box = run_host / "host/mailbox"
                            guest_box = run_guest / "guest/mailbox"
                            try:
                                host_pose = (host_box / "out.pose").read_bytes()
                                guest_pose = (guest_box / "out.pose").read_bytes()
                                layout = (host_box / "out.pages").read_bytes()
                                received = (guest_box / "in.pages").read_bytes()
                                reply = (guest_box / "out.pages").read_bytes()
                                paired = (
                                    b"Level02_TheEightPages" in host_pose and
                                    b"Level02_TheEightPages" in guest_pose and
                                    layout.startswith(b"PGL2\t") and len(layout.splitlines()) == 9 and
                                    received.startswith(b"PGL2\t") and
                                    reply.startswith(b"PGR2\t") and reply.split(b"\t")[2] != b"0" and
                                    (host_box / "in.pose").exists() and (guest_box / "in.pose").exists()
                                )
                            except (FileNotFoundError, PermissionError):
                                pass
                        if paired:
                            break
                        time.sleep(0.2)
                    if not paired:
                        for role, entries in (("host", host_events), ("guest", guest_events)):
                            run = next((Path(value) for kind, value in entries if kind == "session"), None)
                            if run:
                                log = run / role / "ue4ss/UE4SS.log"
                                if log.exists():
                                    print(f"{role} UE4SS tail:\n{log.read_text(encoding='utf-8', errors='replace')[-10000:]}")
                    self.assertTrue(paired, (host_events, guest_events))
                    self.assertEqual(len(clients), 2)
                    self.assertTrue(all(client.poll() is None for client in clients))
                finally:
                    host.cancel()
                    if guest:
                        guest.cancel()
                    host.thread.join(timeout=25)
                    if guest:
                        guest.thread.join(timeout=25)
                self.assertFalse(host.thread.is_alive())
                self.assertTrue(guest is None or not guest.thread.is_alive())
                self.assertTrue(all(client.poll() is not None for client in clients))
                self.assertFalse(any(kind == "error" for kind, _ in host_events + guest_events), (host_events, guest_events))


if __name__ == "__main__":
    unittest.main()
