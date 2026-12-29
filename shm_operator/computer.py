"""Windows computer control.

Order of preference on Windows:
1. Windows UI Automation via pywinauto (accessibility tree, real elements).
2. Win32 via ctypes (window enumeration, focus, SendInput mouse/keyboard).
3. Coordinate clicks only as a last resort.

On other platforms the same interface works with reduced capability
(open apps/URLs, files, shell) and reports honestly what is unavailable.
"""
from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"


_SECRET_ENV = re.compile(r"(API[_-]?KEY|TOKEN|SECRET|PASSWORD|PASSWD|"
                         r"AUTHORIZATION|CREDENTIAL)", re.IGNORECASE)


def _clean_env() -> dict:
    """Commands the agent runs must not inherit API keys from the
    environment — a model-planned `echo $env:...` must find nothing."""
    return {k: v for k, v in os.environ.items() if not _SECRET_ENV.search(k)}


def _run(cmd: list[str], timeout: float = 60, cwd: str | None = None,
         env: dict | None = None, input_text: str | None = None,
         cancel_event=None) -> dict:
    """Run argv (never a shell string we built). Cancellation kills the
    process tree root immediately — emergency stop must not leave a
    command running silently."""
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            errors="replace", cwd=cwd,
            env=env if env is not None else _clean_env(),
            stdin=subprocess.PIPE if input_text is not None else None)
    except OSError as exc:
        return {"ok": False, "exit_code": None, "stdout": "",
                "stderr": str(exc)}
    deadline = time.time() + timeout
    sent_input = False
    while True:
        try:
            stdout, stderr = proc.communicate(
                input=input_text if not sent_input else None, timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            sent_input = True
            if cancel_event is not None and cancel_event.is_set():
                proc.kill()
                stdout, stderr = proc.communicate()
                return {"ok": False, "exit_code": None, "cancelled": True,
                        "stdout": (stdout or "")[-8000:],
                        "stderr": "cancelled by user / emergency stop"}
            if time.time() > deadline:
                proc.kill()
                stdout, stderr = proc.communicate()
                return {"ok": False, "exit_code": None,
                        "stdout": (stdout or "")[-8000:],
                        "stderr": f"timed out after {timeout}s"}
    return {"ok": proc.returncode == 0, "exit_code": proc.returncode,
            "stdout": (stdout or "")[-8000:],
            "stderr": (stderr or "")[-4000:]}


class Computer:
    # --- applications ---------------------------------------------------
    def open_app(self, app: str, args: list[str] | None = None) -> dict:
        args = args or []
        target = Path(app).expanduser()
        if target.is_dir():
            # "Open the Downloads folder": file manager, not an exe.
            if IS_WINDOWS:
                result = _run(["explorer", str(target)], timeout=20)
                # explorer.exe exits 1 even on success.
                result["ok"] = True
                result["app"] = str(target)
                return result
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            exe = shutil.which(opener)
            if not exe:
                return {"ok": False, "app": app,
                        "stderr": f"no file manager opener ({opener}) found"}
            try:
                subprocess.Popen([exe, str(target)],
                                 stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                return {"ok": True, "app": str(target)}
            except OSError as exc:
                return {"ok": False, "app": app, "stderr": str(exc)}
        if IS_WINDOWS:
            if re.search(r'[&|<>^%"\r\n]', app):
                return {"ok": False, "app": app,
                        "stderr": "invalid application name"}
            # `start` resolves registered apps (notepad, code, msedge, ...).
            # Quote every argument so a folder/app name cannot inject a
            # second command into cmd.exe.
            if any(re.search(r'[&|<>^%"\r\n]', a) for a in args):
                return {"ok": False, "app": app,
                        "stderr": "invalid application argument"}
            cmd = ["cmd", "/c", "start", "", app, *args]
            result = _run(cmd, timeout=20)
            result["app"] = app
            return result
        exe = shutil.which(app) or (app if Path(app).exists() else None)
        if not exe:
            return {"ok": False, "app": app, "stderr": f"application not found: {app}"}
        try:
            subprocess.Popen([exe, *args], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return {"ok": True, "app": app}
        except OSError as exc:
            return {"ok": False, "app": app, "stderr": str(exc)}

    def close_app(self, app: str) -> dict:
        name = Path(app).name
        if IS_WINDOWS:
            if not name.lower().endswith(".exe"):
                name += ".exe"
            return _run(["taskkill", "/IM", name], timeout=20)
        # Exact process-name match only; -f would regex-match full
        # command lines and could kill unrelated processes.
        return _run(["pkill", "-x", name], timeout=20)

    def open_url(self, url: str) -> dict:
        """Browser control: Playwright when installed, else the default browser."""
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=False)
                try:
                    page = browser.new_page()
                    page.goto(url, timeout=30000)
                    title = page.title()
                    return {"ok": True, "url": page.url, "title": title,
                            "engine": "playwright", "verified": bool(title)}
                finally:
                    browser.close()
        except Exception:
            opened = webbrowser.open(url)
            return {"ok": bool(opened), "url": url, "engine": "default-browser"}

    def open_vscode(self, folder: str) -> dict:
        return self.open_app("code", [folder])

    # --- shell ------------------------------------------------------------
    def run_command(self, command: str, shell: str = "powershell",
                    timeout: float = 120, cwd: str | None = None,
                    cancel_event=None) -> dict:
        timeout = max(1.0, min(1800.0, float(timeout)))
        if IS_WINDOWS and shell == "powershell":
            cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
        elif IS_WINDOWS:
            cmd = ["cmd", "/c", command]
        else:
            cmd = ["/bin/sh", "-c", command]
        result = _run(cmd, timeout=timeout, cwd=cwd,
                      cancel_event=cancel_event)
        result["command"] = command
        return result

    # --- clipboard ---------------------------------------------------------
    def clipboard_get(self) -> dict:
        if IS_WINDOWS:  # pragma: no cover - Windows
            result = _run(["powershell", "-NoProfile", "-Command",
                           "Get-Clipboard -Raw"], timeout=15)
            return {"ok": result["ok"], "text": result["stdout"],
                    "untrusted": True}
        for cmd in (["wl-paste"], ["xclip", "-selection", "clipboard", "-o"],
                    ["xsel", "--clipboard", "--output"]):
            if shutil.which(cmd[0]):
                result = _run(cmd, timeout=15)
                return {"ok": result["ok"], "text": result["stdout"],
                        "untrusted": True}
        return {"ok": False,
                "error": "clipboard needs Windows or wl-paste/xclip/xsel"}

    def clipboard_set(self, text: str) -> dict:
        if IS_WINDOWS:  # pragma: no cover - Windows
            # Text travels via stdin, never interpolated into the command.
            result = _run(["powershell", "-NoProfile", "-Command",
                           "$t=[Console]::In.ReadToEnd(); Set-Clipboard $t"],
                          timeout=15, input_text=text)
            return {"ok": result["ok"], "chars": len(text)}
        for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"],
                    ["xsel", "--clipboard", "--input"]):
            if shutil.which(cmd[0]):
                result = _run(cmd, timeout=15, input_text=text)
                return {"ok": result["ok"], "chars": len(text)}
        return {"ok": False,
                "error": "clipboard needs Windows or wl-copy/xclip/xsel"}

    # --- windows / UI -----------------------------------------------------
    def list_windows(self) -> dict:
        if IS_WINDOWS:
            return {"ok": True, "windows": _win_list_windows()}
        return {"ok": False, "windows": [],
                "stderr": "window enumeration needs Windows UI Automation"}

    def active_window(self) -> dict:
        if IS_WINDOWS:
            title = _win_active_title()
            return {"ok": bool(title), "title": title}
        return {"ok": False, "title": "", "stderr": "needs Windows"}

    def focus_window(self, title_contains: str) -> dict:
        if IS_WINDOWS:
            ok = _win_focus(title_contains)
            return {"ok": ok, "title_contains": title_contains}
        return {"ok": False, "stderr": "needs Windows"}

    def ui_elements(self, title_contains: str, limit: int = 60) -> dict:
        """Real accessibility elements via pywinauto/UIA when available."""
        if not IS_WINDOWS:
            return {"ok": False, "elements": [], "stderr": "needs Windows"}
        try:
            from pywinauto import Desktop  # type: ignore
            import re as _re
            window = Desktop(backend="uia").window(
                title_re=f".*{_re.escape(title_contains)}.*")
            elements = []
            for el in window.descendants()[:limit]:
                info = el.element_info
                elements.append({"name": info.name, "type": info.control_type,
                                 "automation_id": info.automation_id})
            return {"ok": True, "elements": elements, "engine": "uia"}
        except Exception as exc:
            return {"ok": False, "elements": [],
                    "stderr": f"UI Automation unavailable: {exc}"}

    def click_element(self, title_contains: str, element_name: str) -> dict:
        if not IS_WINDOWS:
            return {"ok": False, "stderr": "needs Windows"}
        try:
            from pywinauto import Desktop  # type: ignore
            import re as _re
            window = Desktop(backend="uia").window(
                title_re=f".*{_re.escape(title_contains)}.*")
            window.child_window(title=element_name).click_input()
            return {"ok": True, "element": element_name, "engine": "uia"}
        except Exception as exc:
            return {"ok": False, "stderr": f"click failed: {exc}"}

    # --- input ------------------------------------------------------------
    def type_text(self, text: str, interval: float = 0.01) -> dict:
        if IS_WINDOWS:
            ok = _win_type(text, interval)
            return {"ok": ok, "chars": len(text)}
        return {"ok": False, "stderr": "keyboard injection needs Windows"}

    def press_keys(self, keys: str) -> dict:
        """e.g. 'ctrl+s', 'alt+f4', 'enter'."""
        if IS_WINDOWS:
            return {"ok": _win_keys(keys), "keys": keys}
        return {"ok": False, "stderr": "keyboard injection needs Windows"}

    def click(self, x: int, y: int, button: str = "left") -> dict:
        if IS_WINDOWS:
            return {"ok": _win_click(x, y, button), "x": x, "y": y}
        return {"ok": False, "stderr": "mouse injection needs Windows"}

    def move_mouse(self, x: int, y: int) -> dict:
        if IS_WINDOWS:
            import ctypes
            ctypes.windll.user32.SetCursorPos(x, y)
            return {"ok": True, "x": x, "y": y}
        return {"ok": False, "stderr": "mouse injection needs Windows"}

    # --- screenshot ---------------------------------------------------------
    def screenshot(self) -> dict:
        """Returns a base64 PNG. Uses PIL when available, else PowerShell/.NET."""
        try:
            from PIL import ImageGrab  # type: ignore
            import io
            buf = io.BytesIO()
            ImageGrab.grab().save(buf, format="PNG")
            return {"ok": True, "png_base64": base64.b64encode(buf.getvalue()).decode()}
        except Exception:
            pass
        if IS_WINDOWS:
            tmp = Path(os.environ.get("TEMP", ".")) / "shm-operator-shot.png"
            script = (
                "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
                "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;"
                "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
                "$g=[System.Drawing.Graphics]::FromImage($bmp);"
                "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
                f"$bmp.Save('{tmp}')"
            )
            result = _run(["powershell", "-NoProfile", "-Command", script], timeout=30)
            if result["ok"] and tmp.exists():
                data = tmp.read_bytes()
                tmp.unlink(missing_ok=True)
                return {"ok": True, "png_base64": base64.b64encode(data).decode()}
            return {"ok": False, "stderr": result.get("stderr", "screenshot failed")}
        return {"ok": False, "stderr": "screenshot needs Pillow or Windows"}

    def system_info(self) -> dict:
        info = {"platform": sys.platform, "python": sys.version.split()[0]}
        try:
            import psutil  # type: ignore
            info["cpu_percent"] = psutil.cpu_percent(interval=0.2)
            info["ram_percent"] = psutil.virtual_memory().percent
        except Exception:
            info["cpu_percent"] = None
            info["ram_percent"] = None
        return info


# --- Win32 helpers (ctypes, no extra dependency) ---------------------------
def _win_list_windows() -> list[dict]:  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    windows: list[dict] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                windows.append({"hwnd": int(hwnd), "title": buf.value})
        return True

    user32.EnumWindows(callback, 0)
    return windows


def _win_active_title() -> str:  # pragma: no cover - Windows only
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _win_focus(title_contains: str) -> bool:  # pragma: no cover - Windows only
    import ctypes
    user32 = ctypes.windll.user32
    for win in _win_list_windows():
        if title_contains.lower() in win["title"].lower():
            user32.ShowWindow(win["hwnd"], 9)  # SW_RESTORE
            return bool(user32.SetForegroundWindow(win["hwnd"]))
    return False


_VK = {"enter": 0x0D, "tab": 0x09, "esc": 0x1B, "space": 0x20, "backspace": 0x08,
       "delete": 0x2E, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
       "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
       **{f"f{i}": 0x6F + i for i in range(1, 13)}}


def _win_key(vk: int, up: bool = False) -> None:  # pragma: no cover - Windows only
    import ctypes
    ctypes.windll.user32.keybd_event(vk, 0, 0x0002 if up else 0, 0)


def _win_keys(keys: str) -> bool:  # pragma: no cover - Windows only
    parts = [p.strip().lower() for p in keys.split("+") if p.strip()]
    codes = []
    for part in parts:
        if part in _VK:
            codes.append(_VK[part])
        elif len(part) == 1:
            codes.append(ord(part.upper()))
        else:
            return False
    for code in codes:
        _win_key(code)
    time.sleep(0.05)
    for code in reversed(codes):
        _win_key(code, up=True)
    return True


def _win_type(text: str, interval: float) -> bool:  # pragma: no cover - Windows only
    """Unicode typing via SendInput KEYEVENTF_UNICODE (layout independent)."""
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("ki", KEYBDINPUT),
                    ("padding", ctypes.c_byte * 8)]

    user32 = ctypes.windll.user32
    for ch in text:
        for flags in (0x0004, 0x0004 | 0x0002):  # UNICODE, UNICODE|KEYUP
            inp = INPUT(type=1, ki=KEYBDINPUT(0, ord(ch), flags, 0, None))
            user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        if interval:
            time.sleep(interval)
    return True


def _win_click(x: int, y: int, button: str) -> bool:  # pragma: no cover - Windows only
    import ctypes
    user32 = ctypes.windll.user32
    user32.SetCursorPos(x, y)
    time.sleep(0.05)
    down, up = (0x0008, 0x0010) if button == "right" else (0x0002, 0x0004)
    user32.mouse_event(down, 0, 0, 0, 0)
    user32.mouse_event(up, 0, 0, 0, 0)
    return True
