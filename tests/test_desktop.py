"""Desktop-window tests: launching the app opens a native GUI window,
never a terminal and never a browser tab (unless explicitly asked).

A fake pywebview module stands in for the OS web view; the loopback
server underneath is the real one.
"""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("SHM_OPERATOR_HOME",
                      tempfile.mkdtemp(prefix="shm-operator-desktop-"))

from shm_operator import desktop
from shm_operator.config import Settings
from shm_operator.memory import Store
from shm_operator.server import App


def make_app(tmp):
    return App(settings=Settings(allowed_dirs=[tmp]),
               store=Store(Path(tmp) / "desktop.db"))


class FakeEvent:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def fire(self, *args):
        return [h(*args) for h in self.handlers]


class FakeWindow:
    def __init__(self):
        self.events = types.SimpleNamespace(loaded=FakeEvent(),
                                            closing=FakeEvent())
        self.confirm_answer = True
        self.confirm_calls = []

    def create_confirmation_dialog(self, title, message):
        self.confirm_calls.append((title, message))
        return self.confirm_answer


class FakeWebview(types.ModuleType):
    def __init__(self, fail_start=False):
        super().__init__("webview")
        self.window = FakeWindow()
        self.create_kwargs = None
        self.create_args = None
        self.start_kwargs = None
        self.fail_start = fail_start

    def create_window(self, title, url, **kwargs):
        self.create_args = (title, url)
        self.create_kwargs = kwargs
        return self.window

    def start(self, **kwargs):
        self.start_kwargs = kwargs
        if self.fail_start:
            raise RuntimeError("WebView2 runtime missing")
        self.window.events.loaded.fire()


class DesktopWindowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="shm-operator-desktop-")
        self.app = make_app(self.tmp)

    def run_with_fake(self, fake):
        with mock.patch.dict(sys.modules, {"webview": fake}):
            return desktop.run_desktop(port=0, app=self.app)

    def test_launch_opens_native_window_not_browser(self):
        fake = FakeWebview()
        with mock.patch.object(desktop.webbrowser, "open") as browser_open, \
                mock.patch.object(desktop, "_open_app_mode_window") as app_mode:
            code = self.run_with_fake(fake)
        self.assertEqual(code, 0)
        browser_open.assert_not_called()
        app_mode.assert_not_called()
        title, url = fake.create_args
        self.assertEqual(title, "Sh.M Operator")
        self.assertTrue(url.startswith("http://127.0.0.1:"), url)
        # No token in the URL, ever (it is injected into the page).
        self.assertNotIn("token", url)
        self.assertEqual(fake.create_kwargs["background_color"], "#14100c")
        self.assertGreaterEqual(fake.create_kwargs["width"], 960)
        # Persistent profile so UI language survives restarts.
        self.assertFalse(fake.start_kwargs["private_mode"])
        self.assertIn("storage_path", fake.start_kwargs)

    def test_server_stops_when_window_closes(self):
        fake = FakeWebview()
        self.assertEqual(self.run_with_fake(fake), 0)
        # run_desktop returned, so its server was shut down in finally;
        # a fresh launch on an ephemeral port still works.
        self.assertEqual(self.run_with_fake(FakeWebview()), 0)

    def test_close_asks_only_while_task_running(self):
        fake = FakeWebview()
        self.assertEqual(self.run_with_fake(fake), 0)
        closing = fake.window.events.closing.handlers[0]
        # Idle: closes freely, no dialog.
        self.assertTrue(closing())
        self.assertEqual(fake.window.confirm_calls, [])
        # Running task: dialog decides.
        with mock.patch.object(self.app.engine, "active_task",
                               return_value={"id": "t1", "status": "running"}):
            fake.window.confirm_answer = False
            self.assertFalse(closing())
            fake.window.confirm_answer = True
            self.assertTrue(closing())
        self.assertEqual(len(fake.window.confirm_calls), 2)

    def test_webview_failure_falls_back_to_app_mode_window(self):
        fake = FakeWebview(fail_start=True)
        with mock.patch.object(desktop, "_open_app_mode_window",
                               return_value=True) as app_mode, \
                mock.patch.object(desktop.webbrowser, "open") as browser_open:
            code = self.run_with_fake(fake)
        self.assertEqual(code, 0)
        app_mode.assert_called_once()
        browser_open.assert_not_called()

    def test_missing_webview_falls_back_to_app_mode_window(self):
        with mock.patch.dict(sys.modules, {"webview": None}), \
                mock.patch.object(desktop, "_open_app_mode_window",
                                  return_value=True) as app_mode:
            code = desktop.run_desktop(port=0, app=self.app)
        self.assertEqual(code, 0)
        app_mode.assert_called_once()

    def test_browser_is_only_the_last_resort(self):
        with mock.patch.dict(sys.modules, {"webview": None}), \
                mock.patch.object(desktop, "_open_app_mode_window",
                                  return_value=False), \
                mock.patch.object(desktop.webbrowser, "open") as browser_open, \
                mock.patch.object(desktop, "_wait_for_shutdown"):
            code = desktop.run_desktop(port=0, app=self.app)
        self.assertEqual(code, 0)
        browser_open.assert_called_once()

    def test_second_launch_reuses_running_instance(self):
        # First instance serving on a real port...
        server, url = desktop._start_server(0, self.app)
        port = server.server_address[1]
        try:
            self.assertTrue(desktop._wait_ready(url, timeout=5))
            # ...a second launch on the same port opens a window onto it
            # instead of crashing, and closing it must not kill instance 1.
            fake = FakeWebview()
            with mock.patch.dict(sys.modules, {"webview": fake}):
                code = desktop.run_desktop(port=port, app=make_app(self.tmp))
            self.assertEqual(code, 0)
            self.assertEqual(fake.create_args[1], url)
            self.assertTrue(desktop._wait_ready(url, timeout=5))
        finally:
            server.shutdown()
            server.server_close()

    def test_busy_port_with_foreign_app_uses_ephemeral_port(self):
        import socket
        blocker = socket.socket()
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        try:
            fake = FakeWebview()
            with mock.patch.dict(sys.modules, {"webview": fake}):
                code = desktop.run_desktop(port=port, app=self.app)
            self.assertEqual(code, 0)
            self.assertNotIn(f":{port}/", fake.create_args[1])
        finally:
            blocker.close()


class EntryPointTests(unittest.TestCase):
    def test_default_launch_is_desktop_window(self):
        from shm_operator import __main__ as entry
        with mock.patch("shm_operator.desktop.run_desktop",
                        return_value=0) as run_desktop:
            self.assertEqual(entry.main([]), 0)
        run_desktop.assert_called_once_with(port=8748)

    def test_server_flag_is_headless(self):
        from shm_operator import __main__ as entry
        fake_server = mock.Mock()
        fake_server.serve_forever.side_effect = KeyboardInterrupt
        with mock.patch.object(entry, "serve",
                               return_value=fake_server) as serve:
            self.assertEqual(entry.main(["--server"]), 0)
        serve.assert_called_once_with(port=8748, open_browser=False)

    def test_browser_flag_opens_browser(self):
        from shm_operator import __main__ as entry
        fake_server = mock.Mock()
        fake_server.serve_forever.side_effect = KeyboardInterrupt
        with mock.patch.object(entry, "serve",
                               return_value=fake_server) as serve:
            self.assertEqual(entry.main(["--browser"]), 0)
        serve.assert_called_once_with(port=8748, open_browser=True)


class PackagingTests(unittest.TestCase):
    """The shipped exe must be a GUI program, not a console program."""

    root = Path(__file__).resolve().parent.parent

    def test_gui_exe_has_no_console_and_cli_companion_exists(self):
        spec = (self.root / "installer" / "operator.spec").read_text(
            encoding="utf-8")
        self.assertIn('name="ShM-Operator"', spec)
        self.assertIn('name="ShM-Operator-CLI"', spec)
        # GUI exe + onefile: console=False; only the CLI companion keeps
        # a console.
        self.assertEqual(spec.count("console=False"), 2)
        self.assertEqual(spec.count("console=True"), 1)
        self.assertIn("webview.platforms.edgechromium", spec)

    def test_linux_desktop_entry_opens_no_terminal(self):
        entry = (self.root / "installer" / "shm-operator.desktop").read_text(
            encoding="utf-8")
        self.assertIn("Terminal=false", entry)

    def test_windows_build_installs_pywebview_and_smokes_gui_exe(self):
        script = (self.root / "installer" / "build-windows.ps1").read_text(
            encoding="utf-8")
        self.assertIn("pywebview", script)
        self.assertIn("ShM-Operator-CLI.exe", script)
        self.assertIn("--version", script)


if __name__ == "__main__":
    unittest.main()
