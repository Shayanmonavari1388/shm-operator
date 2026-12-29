"""Native desktop window for Sh.M Operator.

Launching the app opens a real desktop window — no terminal, no browser
tab. The interface page is rendered inside the window by the operating
system's web view (Edge WebView2 on Windows, WKWebView on macOS) through
pywebview, while the existing loopback server keeps serving the UI and
API exactly as before (127.0.0.1 only, per-launch token in the page,
never in the URL).

Fallback order when pywebview is unavailable (for example the Linux
build, where GTK/WebKit cannot be bundled reliably):

1. Chromium/Edge ``--app=`` mode — still a standalone app window with
   its own taskbar entry, no browser chrome, no terminal.
2. The default browser, with the server kept running until the process
   is stopped (source runs; ``--browser`` selects this directly).

Closing the window shuts the local server down cleanly. If a task is
still running, closing asks for confirmation first.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from .config import data_dir
from .server import App, serve

APP_USER_MODEL_ID = "ShM.Operator"
WINDOW_TITLE = "Sh.M Operator"
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 840
WINDOW_MIN_WIDTH = 960
WINDOW_MIN_HEIGHT = 640
# Matches the UI background (--bg in ui/index.html) so the window never
# flashes white while the page loads.
BACKGROUND_COLOR = "#14100c"


class DesktopUnavailable(RuntimeError):
    """No native window could be opened on this machine."""


def _set_app_user_model_id() -> None:
    """Give Windows the app's own taskbar identity (icon + grouping),
    matching the installer's AppUserModelID on the shortcuts."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            APP_USER_MODEL_ID)
    except Exception:
        pass  # cosmetic only; never block startup on it


def _icon_path() -> Path | None:
    assets = Path(__file__).resolve().parent.parent / "assets"
    names = ("icon.ico", "icon-256.png") if os.name == "nt" \
        else ("icon-256.png", "icon.png")
    for name in names:
        candidate = assets / name
        if candidate.exists():
            return candidate
    return None


def _log(message: str) -> None:
    """Append to the app log file. The GUI build has no console, so
    startup problems must land somewhere the user can be pointed to."""
    try:
        folder = data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with (folder / "operator.log").open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {message}\n")
    except Exception:
        pass


def show_error(message: str) -> None:
    """Show a native error dialog (the GUI build has no console)."""
    _log(f"ERROR: {message}")
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None, message, WINDOW_TITLE, 0x10)  # MB_ICONERROR
            return
        except Exception:
            pass
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror(WINDOW_TITLE, message)
        root.destroy()
        return
    except Exception:
        pass
    print(f"{WINDOW_TITLE}: {message}", file=sys.stderr)


def _existing_operator_url(port: int) -> str | None:
    """If another Operator instance already serves this port, return its
    URL so a second launch just opens a window onto it instead of
    crashing on the busy port."""
    url = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(
                f"{url}/.well-known/agent-card.json", timeout=2) as resp:
            card = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    if isinstance(card, dict) and card.get("name") == WINDOW_TITLE:
        return f"{url}/"
    return None


def _start_server(port: int, app: App | None):
    """Start the loopback server in a thread.

    Returns (server_or_None, url). server is None when reusing an
    already-running instance (closing our window must not kill it).
    Falls back to an ephemeral port when the requested one is taken by
    something else, so double-clicking the app always opens a window.
    """
    try:
        server = serve(port=port, open_browser=False, app=app, quiet=True)
    except OSError:
        existing = _existing_operator_url(port) if port else None
        if existing:
            return None, existing
        server = serve(port=0, open_browser=False, app=app, quiet=True)
    thread = threading.Thread(target=server.serve_forever,
                              name="shm-operator-server", daemon=True)
    thread.start()
    actual_port = server.server_address[1]
    return server, f"http://127.0.0.1:{actual_port}/"


def _wait_ready(url: str, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except urllib.error.HTTPError:
            return True  # server answered; page-level errors surface in UI
        except Exception:
            time.sleep(0.1)
    return False


def _confirm_close(window, app: App | None) -> bool:
    """Closing while a task runs asks first; otherwise close freely."""
    if app is None:
        return True
    try:
        active = app.engine.active_task()
    except Exception:
        return True
    if not active:
        return True
    try:
        return bool(window.create_confirmation_dialog(
            WINDOW_TITLE,
            "A task is still running. Close Sh.M Operator and stop it?\n"
            "یک تسک هنوز در حال اجراست. برنامه بسته و تسک متوقف شود؟"))
    except Exception:
        return True


def _open_native_window(url: str, app: App | None) -> bool:
    """Open the pywebview window. Returns False when pywebview or the
    OS web view is unavailable so the caller can fall back; returns
    True once the window has been shown and closed by the user."""
    try:
        import webview
    except Exception as exc:
        _log(f"pywebview unavailable ({exc}); trying app-mode fallback")
        return False

    loaded = threading.Event()
    window = webview.create_window(
        WINDOW_TITLE,
        url,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        min_size=(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT),
        background_color=BACKGROUND_COLOR,
        text_select=True,
    )

    def _on_loaded(*_args):
        loaded.set()

    def _on_closing(*_args):
        # Returning False cancels the close (task still running and the
        # user chose to keep the app open).
        return _confirm_close(window, app)

    try:
        window.events.loaded += _on_loaded
        window.events.closing += _on_closing
    except Exception:
        pass  # older pywebview without events: window still works

    storage = data_dir() / "webview"
    try:
        storage.mkdir(parents=True, exist_ok=True)
    except Exception:
        storage = None
    start_kwargs = {"private_mode": False}
    if storage is not None:
        # Persist localStorage (UI language) like a real app would.
        start_kwargs["storage_path"] = str(storage)
    icon = _icon_path()
    try:
        if icon is not None:
            webview.start(icon=str(icon), **start_kwargs)
        else:
            webview.start(**start_kwargs)
    except TypeError:
        # Older pywebview without icon/storage_path support.
        try:
            webview.start()
        except Exception as exc:
            if loaded.is_set():
                raise
            _log(f"native window failed ({exc}); trying app-mode fallback")
            return False
    except Exception as exc:
        if loaded.is_set():
            raise
        _log(f"native window failed ({exc}); trying app-mode fallback")
        return False
    return True


def _find_chromium() -> str | None:
    candidates: list[str] = []
    if os.name == "nt":
        roots = [os.environ.get("ProgramFiles(x86)", ""),
                 os.environ.get("ProgramFiles", ""),
                 os.environ.get("LOCALAPPDATA", "")]
        for root in roots:
            if root:
                candidates.append(str(Path(root) / "Microsoft" / "Edge"
                                      / "Application" / "msedge.exe"))
                candidates.append(str(Path(root) / "Google" / "Chrome"
                                      / "Application" / "chrome.exe"))
    for name in ("msedge", "microsoft-edge", "google-chrome", "chromium",
                 "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def _open_app_mode_window(url: str) -> bool:
    """Standalone Chromium/Edge app window (no browser chrome). Blocks
    until the window is closed. A dedicated profile directory gives the
    window its own process, so waiting on it tracks the window."""
    exe = _find_chromium()
    if not exe:
        return False
    profile = data_dir() / "webview-profile"
    try:
        profile.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    args = [exe,
            f"--app={url}",
            f"--user-data-dir={profile}",
            f"--window-size={WINDOW_WIDTH},{WINDOW_HEIGHT}",
            "--no-first-run",
            "--no-default-browser-check"]
    try:
        proc = subprocess.Popen(args)
    except Exception as exc:
        _log(f"app-mode window failed ({exc})")
        return False
    proc.wait()
    return True


def _wait_for_shutdown(server) -> None:
    """Browser fallback: keep serving until interrupted (Ctrl+C in a
    source run). Split out so tests can substitute it."""
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def run_desktop(port: int = 8748, app: App | None = None) -> int:
    """Launch Sh.M Operator as a desktop application window."""
    _set_app_user_model_id()
    server, url = _start_server(port, app)
    # When reusing another instance there is no local App to inspect.
    local_app = app if server is not None else None
    try:
        if not _wait_ready(url):
            show_error("Sh.M Operator could not start its local interface. "
                       f"See the log in {data_dir()}.")
            return 1
        if _open_native_window(url, local_app):
            return 0
        if _open_app_mode_window(url):
            return 0
        # Last resort (source runs without pywebview/Chromium): the
        # browser UI, exactly like --browser. Release builds always
        # have the native window or Edge app mode available.
        _log("no native window available; opening the browser UI")
        webbrowser.open(url)
        _wait_for_shutdown(server)
        return 0
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
