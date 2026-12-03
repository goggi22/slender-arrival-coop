from pathlib import Path
import tkinter as tk
import unittest
from unittest.mock import patch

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

    def test_layout_fits_smallest_supported_window(self):
        self.root.deiconify()
        self.root.geometry("760x750")
        for role in ("host", "guest"):
            self.app.role.set(role)
            self.app._mode_changed()
            self.root.update()
            footer = self.app.log.master.grid_slaves(row=15)[0]
            bottom = footer.winfo_rooty() + footer.winfo_height()
            self.assertLessEqual(bottom, self.root.winfo_rooty() + self.root.winfo_height(), role)
            self.assertGreaterEqual(self.app.log.winfo_height(), 50)


if __name__ == "__main__":
    unittest.main()
