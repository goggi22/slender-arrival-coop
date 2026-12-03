from pathlib import Path
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from launcher import Launcher
from launcher_core import Settings


class LauncherUITests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.settings = patch("launcher.load_settings", return_value=Settings())
        self.addresses = patch("launcher.local_addresses", return_value=[("10.9.0.1", "ZeroTier"), ("127.0.0.1", "Loopback")])
        self.errors = patch("launcher.messagebox.showerror")
        self.settings.start()
        self.addresses.start()
        self.error_dialog = self.errors.start()
        self.app = Launcher(self.root)

    def tearDown(self):
        for timer in self.root.tk.call("after", "info"):
            self.root.after_cancel(timer)
        self.root.destroy()
        self.errors.stop()
        self.addresses.stop()
        self.settings.stop()

    def test_role_switch_changes_visible_panel_and_editable_options(self):
        self.app.role.set("guest")
        self.app._mode_changed()
        self.assertEqual(self.app.host_panel.winfo_manager(), "")
        self.assertEqual(self.app.guest_panel.winfo_manager(), "grid")
        self.assertEqual(str(self.app.port_entry["state"]), "disabled")
        self.assertEqual(str(self.app.chapter_box["state"]), "disabled")
        self.app.role.set("host")
        self.app._mode_changed()
        self.assertEqual(self.app.host_panel.winfo_manager(), "grid")
        self.assertEqual(str(self.app.chapter_box["state"]), "readonly")

    def test_invite_is_cleared_and_buttons_restore_after_session(self):
        self.app.invitation.set("stale invitation")
        self.app._set_busy(True)
        self.app._handle_event("finished", False)
        self.assertEqual(self.app.invitation.get(), "")
        self.assertEqual(str(self.app.start_button["state"]), "normal")
        self.assertEqual(str(self.app.copy_button["state"]), "disabled")
        self.assertEqual(str(self.app.stop_button["state"]), "disabled")

    def test_cancelled_session_cannot_publish_late_invitation(self):
        from unittest.mock import Mock
        self.app.session = Mock()
        self.app.session.stop.is_set.return_value = True
        self.app._handle_event("invitation", "late code")
        self.assertEqual(self.app.invitation.get(), "")

    def test_closing_saves_preferences_even_without_starting(self):
        self.app.game.set("C:/Games/Slender-Test")
        self.app.bind.set("10.9.0.1")
        self.app.port.set("19191")
        with patch("launcher.save_settings") as save, patch.object(self.root, "destroy"):
            self.app.close()
        self.assertEqual(save.call_args.args[0].game, "C:/Games/Slender-Test")
        self.assertEqual(save.call_args.args[0].port, 19191)

    def test_guest_connection_does_not_depend_on_invalid_host_port_field(self):
        self.app.role.set("guest")
        self.app.port.set("unfinished")
        self.app.code.set("SAC1:10.9.0.1:19191:" + "a" * 32 + ":menu")
        with patch("launcher.validate_game", return_value=Path("C:/Games/Test")), patch("launcher.save_settings"), patch("launcher.Session") as session:
            session.return_value.stop.is_set.return_value = False
            self.app.start()
        self.assertFalse(self.error_dialog.called)
        self.assertEqual(session.call_args.args[0].role, "guest")
        self.assertEqual(session.call_args.args[0].chapter, "menu")
        session.return_value.start.assert_called_once()

    def test_layout_remains_accessible_in_small_windows(self):
        self.root.deiconify()
        for geometry in ("760x560", "760x750", "1060x820"):
            self.root.geometry(geometry)
            for role in ("host", "guest"):
                with self.subTest(geometry=geometry, role=role):
                    self.app.role.set(role)
                    self.app._mode_changed()
                    self.root.update()
                    self.app.content_canvas.yview_moveto(1)
                    self.root.update()
                    footer = self.app.footer
                    bottom = footer.winfo_rooty() + footer.winfo_height()
                    self.assertLessEqual(bottom, self.root.winfo_rooty() + self.root.winfo_height())
                    self.assertGreaterEqual(footer.winfo_rooty(), self.root.winfo_rooty())
                    self.assertGreaterEqual(self.app.log.winfo_height(), 50)

    def test_changing_game_path_invalidates_successful_check(self):
        with patch("launcher.validate_game", return_value=Path("C:/Games/Slender")):
            self.app.check_game()
        self.assertEqual(self.app.game_state.get(), "ГОТОВО К ЗАПУСКУ")
        self.app.game.set("C:/Games/Other")
        self.assertEqual(self.app.game_state.get(), "НУЖНА ПРОВЕРКА")
        self.assertEqual(self.app.status.get(), "Путь игры изменён. Проверьте игру перед запуском.")
        self.assertEqual(self.app.game_badge["style"], "Neutral.Badge.TLabel")
        self.app.game.set("")
        self.assertEqual(self.app.game_state.get(), "ВЫБЕРИТЕ ИГРУ")

    def test_large_fonts_keep_controls_inside_viewport_and_footer_reachable(self):
        for scale in (1.333333, 1.666667, 2.0, 2.666667):
            for timer in self.root.tk.call("after", "info"):
                self.root.after_cancel(timer)
            self.root.destroy()
            self.root = tk.Tk()
            self.root.tk.call("tk", "scaling", scale)
            self.app = Launcher(self.root)
            for geometry in ("760x560", "1060x820"):
                self.root.geometry(geometry)
                for role in ("host", "guest"):
                    with self.subTest(scale=scale, geometry=geometry, role=role):
                        self.app.role.set(role)
                        self.app._mode_changed()
                        self.root.update()
                        canvas = self.app.content_canvas
                        left = canvas.winfo_rootx()
                        right = left + canvas.winfo_width()
                        for widget in (*self.app.inputs, self.app.start_button, self.app.stop_button,
                                       self.app.game_badge, self.app.connection_badge, self.app.chapter_box):
                            if widget.winfo_ismapped():
                                self.assertGreaterEqual(widget.winfo_rootx(), left, str(widget))
                                self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(), right, str(widget))
                        canvas.yview_moveto(1)
                        self.root.update()
                        footer = self.app.footer
                        self.assertGreaterEqual(footer.winfo_rooty(), canvas.winfo_rooty())
                        self.assertLessEqual(footer.winfo_rooty() + footer.winfo_height(),
                                             canvas.winfo_rooty() + canvas.winfo_height())
                        self.assertGreaterEqual(self.app.log.winfo_height(), 50)

    def test_invalid_game_marks_badge_and_does_not_create_session(self):
        with patch("launcher.validate_game", side_effect=ValueError("Missing UE4SS")), patch("launcher.Session") as session:
            self.app.start()
        self.assertEqual(self.app.game_badge["style"], "Error.Badge.TLabel")
        session.assert_not_called()
        self.error_dialog.assert_called_once()

    def test_connection_badge_tracks_wait_loss_recovery_and_finish(self):
        self.app.session = Mock()
        self.app.session.stop.is_set.return_value = False
        self.app._set_busy(True)
        self.app._handle_event("invitation", "room code")
        self.assertEqual(self.app.connection_label.get(), "ОЖИДАНИЕ НАПАРНИКА")
        self.app._handle_event("network", "connected")
        self.assertEqual(self.app.connection_badge["style"], "Success.Badge.TLabel")
        self.app._handle_event("network", "disconnected")
        self.assertEqual(self.app.connection_label.get(), "СВЯЗЬ ПОТЕРЯНА")
        self.assertEqual(self.app.connection_badge["style"], "Error.Badge.TLabel")
        self.app._handle_event("network", "connected")
        self.assertEqual(self.app.connection_label.get(), "НАПАРНИК НА СВЯЗИ")
        self.app._handle_event("finished", False)
        self.assertEqual(self.app.connection_label.get(), "НЕ ПОДКЛЮЧЕНО")
        self.assertEqual(self.app.connection_badge["style"], "Neutral.Badge.TLabel")


if __name__ == "__main__":
    unittest.main()
