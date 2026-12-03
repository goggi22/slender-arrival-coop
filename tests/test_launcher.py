from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from launcher_core import Session, SessionOptions, Settings, game_root, load_settings, save_settings, validate_game


def fake_game(root):
    game = root / "Игра со Slender"
    loader = game / "SlenderTheArrival/Binaries/Win64/ue4ss"
    (loader / "Mods/shared/UEHelpers").mkdir(parents=True)
    for path in (game / "SlenderTheArrival.exe", loader / "UE4SS.dll", loader.parent / "dwmapi.dll"):
        path.write_bytes(b"test")
    return game.resolve()


class SettingsTests(unittest.TestCase):
    def test_save_load_unicode_paths_and_literal_percent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config/coop.ini"
            settings = Settings("C:/Игры/100% Slender", "10.1.2.3", 19999, "guest", "menu", False)
            save_settings(settings, path)
            self.assertEqual(load_settings(path), settings)
            self.assertFalse(path.with_suffix(".tmp").exists())

    def test_corrupt_missing_and_invalid_settings_use_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "coop.ini"
            self.assertEqual(load_settings(path), Settings())
            for content in ("[broken", "[launcher]\nport=nope", "[launcher]\nwindowed=fish"):
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    self.assertEqual(load_settings(path), Settings())
            path.write_text("[launcher]\nport=99999\nrole=nope\nchapter=nope", encoding="utf-8")
            self.assertEqual(load_settings(path), Settings())

    def test_game_selection_normalizes_exe_root_and_binaries(self):
        with tempfile.TemporaryDirectory() as directory:
            game = fake_game(Path(directory))
            for selection in (game, game / "SlenderTheArrival.exe", game / "SlenderTheArrival/Binaries/Win64"):
                self.assertEqual(game_root(str(selection)), game)
                self.assertEqual(validate_game(str(selection)), game)

    def test_incomplete_ue4ss_is_reported_before_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            game = fake_game(Path(directory))
            (game / "SlenderTheArrival/Binaries/Win64/ue4ss/UE4SS.dll").unlink()
            with self.assertRaisesRegex(ValueError, "UE4SS"):
                validate_game(str(game))

    def test_empty_game_path_does_not_select_current_directory(self):
        with self.assertRaises(ValueError):
            game_root("")


class SessionTests(unittest.TestCase):
    def test_cancel_waiting_host_does_not_start_game_and_releases_socket(self):
        import socket
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            game = fake_game(root)
            events = []
            ready = threading.Event()

            def notify(kind, value):
                events.append((kind, value))
                if kind == "invitation":
                    ready.set()

            options = SessionOptions(game, "host", "127.0.0.1", 0)
            with patch("launcher_core.start_game") as start:
                session = Session(options, notify, data_dir=root / "data")
                session.start()
                try:
                    self.assertTrue(ready.wait(5))
                finally:
                    session.cancel()
                    session.thread.join(timeout=5)
                self.assertFalse(session.thread.is_alive())
                start.assert_not_called()
            self.assertIn(("finished", False), events)
            self.assertFalse(any(kind == "error" for kind, _ in events), events)
            code = next(value for kind, value in events if kind == "invitation")
            from lobby import Invitation
            invite = Invitation.decode(code)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as channel:
                channel.bind((invite.address, invite.port))

    def test_invalid_game_reports_error_and_finishes(self):
        with tempfile.TemporaryDirectory() as directory:
            events = []
            session = Session(SessionOptions(Path(directory), "host"), lambda *event: events.append(event))
            session.start()
            session.thread.join(timeout=5)
            self.assertFalse(session.thread.is_alive())
            self.assertTrue(any(kind == "error" for kind, _ in events))
            self.assertIn(("finished", True), events)


if __name__ == "__main__":
    unittest.main()
