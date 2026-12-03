"""Opt-in startup check for the standalone EXE, isolated from Python and source files."""

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


EXECUTABLE = os.environ.get("SLENDER_COOP_TEST_EXE")


@unittest.skipUnless(os.name == "nt" and EXECUTABLE, "set SLENDER_COOP_TEST_EXE to the built Windows EXE")
class FrozenLauncherTests(unittest.TestCase):
    def test_opens_and_closes_with_no_python_on_path_or_sources_in_working_directory(self):
        api = ctypes.WinDLL("user32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        api.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        api.FindWindowW.restype = wintypes.HWND
        api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        api.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        temporary_root = Path(tempfile.gettempdir()) / "opencode"
        with tempfile.TemporaryDirectory(
            prefix="slender-frozen-", dir=temporary_root if temporary_root.is_dir() else None,
        ) as directory:
            root = Path(directory)
            executable = root / "Slender-Coop-Launcher.exe"
            shutil.copyfile(EXECUTABLE, executable)
            environment = dict(os.environ)
            for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
                environment.pop(key, None)
            environment["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
            environment["LOCALAPPDATA"] = str(root / "data")
            process = subprocess.Popen([str(executable)], cwd=root, env=environment)
            try:
                deadline = time.monotonic() + 20
                window = None
                while time.monotonic() < deadline:
                    self.assertIsNone(process.poll(), "Packaged launcher exited before showing its window")
                    candidate = api.FindWindowW(None, "Slender: The Arrival — Co-op Launcher")
                    if candidate and self._owns_window(api, kernel, candidate, executable):
                        window = candidate
                        break
                    time.sleep(0.05)
                self.assertTrue(window, "Packaged launcher did not open its window")
                api.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE
                self.assertEqual(process.wait(timeout=15), 0)
            finally:
                if process.poll() is None:
                    subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
                    process.wait(timeout=10)

    @staticmethod
    def _owns_window(api, kernel, window, executable):
        pid = wintypes.DWORD()
        api.GetWindowThreadProcessId(window, ctypes.byref(pid))
        handle = kernel.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return False
        try:
            path = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(path))
            return (
                bool(kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))) and
                Path(path.value).resolve() == executable.resolve()
            )
        finally:
            kernel.CloseHandle(handle)


if __name__ == "__main__":
    unittest.main()
