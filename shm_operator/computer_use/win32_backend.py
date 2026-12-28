"""Win32 backend — documented user32 APIs via ctypes, no extra dependency.

Window enumeration (title/class/pid/rect/state), focus, cursor, mouse
(move/click/double/right/scroll/drag), Unicode typing and key chords via
SendInput, and screenshots (Pillow, else .NET through PowerShell).
"""
from __future__ import annotations

import base64
import os
import subprocess
import time
from pathlib import Path

from .backend import IS_WINDOWS, BackendUnavailable
from .types import Observation, Rect, UIElement, WindowInfo

_VK = {"enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
       "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24,
       "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "ctrl": 0x11,
       "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
       "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
       **{f"f{i}": 0x6F + i for i in range(1, 13)}}


class Win32Backend:
    name = "win32"

    def available(self) -> tuple[bool, str]:
        return (True, "") if IS_WINDOWS else (False, "needs Windows")

    def _user32(self):  # pragma: no cover - Windows only
        if not IS_WINDOWS:
            raise BackendUnavailable("Win32 backend needs Windows")
        import ctypes
        return ctypes.windll.user32

    # --- observation -----------------------------------------------------
    def list_windows(self) -> list[WindowInfo]:  # pragma: no cover - Windows
        import ctypes
        from ctypes import wintypes
        user32 = self._user32()
        foreground = user32.GetForegroundWindow()
        windows: list[WindowInfo] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if not length:
                return True
            title_buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title_buf, length + 1)
            class_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_buf, 256)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            windows.append(WindowInfo(
                hwnd=int(hwnd), title=title_buf.value,
                class_name=class_buf.value, pid=int(pid.value),
                rect=Rect(rect.left, rect.top, rect.right - rect.left,
                          rect.bottom - rect.top),
                active=int(hwnd) == int(foreground),
                minimized=bool(user32.IsIconic(hwnd)),
                maximized=bool(user32.IsZoomed(hwnd))))
            return True

        user32.EnumWindows(callback, 0)
        return windows

    def active_window(self) -> WindowInfo | None:  # pragma: no cover - Windows
        for win in self.list_windows():
            if win.active:
                return win
        return None

    def cursor_pos(self) -> tuple[int, int]:  # pragma: no cover - Windows
        import ctypes
        from ctypes import wintypes
        point = wintypes.POINT()
        self._user32().GetCursorPos(ctypes.byref(point))
        return (point.x, point.y)

    def screen_rect(self) -> Rect:  # pragma: no cover - Windows
        user32 = self._user32()
        # Virtual screen: covers all monitors.
        return Rect(user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
                    user32.GetSystemMetrics(78), user32.GetSystemMetrics(79))

    def observe(self, *, screenshot: bool = False, tree: bool = True,
                window_title: str | None = None) -> Observation:
        obs = Observation(backend=self.name)
        try:
            obs.windows = self.list_windows()
            obs.active_window = next((w for w in obs.windows if w.active), None)
            obs.cursor = self.cursor_pos()
            obs.screen = self.screen_rect()
        except BackendUnavailable as exc:
            obs.error = str(exc)
            return obs
        if screenshot:
            shot = self.screenshot()
            if shot.get("ok"):
                obs.screenshot_png_base64 = shot["png_base64"]
            else:
                obs.error = shot.get("error", "screenshot failed")
        return obs

    # --- windows -----------------------------------------------------------
    def focus_window(self, title_contains: str) -> bool:  # pragma: no cover
        user32 = self._user32()
        for win in self.list_windows():
            if title_contains.lower() in win.title.lower():
                user32.ShowWindow(win.hwnd, 9)  # SW_RESTORE
                # Alt-tap trick documented for foreground restrictions.
                user32.keybd_event(0x12, 0, 0, 0)
                user32.keybd_event(0x12, 0, 0x0002, 0)
                return bool(user32.SetForegroundWindow(win.hwnd))
        return False

    def window_state(self, title_contains: str, state: str) -> dict:
        """minimize / maximize / restore / close a real window."""
        if state not in ("minimize", "maximize", "restore", "close"):
            return {"ok": False, "error": f"invalid window state: {state}"}
        if not IS_WINDOWS:
            return {"ok": False, "error": "window control needs Windows"}
        user32 = self._user32()  # pragma: no cover - Windows
        for win in self.list_windows():  # pragma: no cover - Windows
            if title_contains.lower() in win.title.lower():
                if state == "close":
                    user32.PostMessageW(win.hwnd, 0x0010, 0, 0)  # WM_CLOSE
                else:
                    user32.ShowWindow(win.hwnd, {"minimize": 6,
                                                 "maximize": 3,
                                                 "restore": 9}[state])
                return {"ok": True, "window": win.title, "state": state}
        return {"ok": False,  # pragma: no cover - Windows
                "error": f"window not found: {title_contains}"}

    def ui_tree(self, title_contains=None, max_depth=8, max_nodes=400):
        return None  # Win32 has no accessibility tree; UIA backend provides it.

    def invoke_element(self, *a, **kw) -> dict:
        return {"ok": False, "error": "element invoke needs the UIA backend"}

    def set_element_value(self, *a, **kw) -> dict:
        return {"ok": False, "error": "element value needs the UIA backend"}

    def read_element_text(self, *a, **kw) -> dict:
        return {"ok": False, "error": "element text needs the UIA backend"}

    # --- input ---------------------------------------------------------------
    def move_mouse(self, x: int, y: int) -> dict:  # pragma: no cover - Windows
        self._user32().SetCursorPos(int(x), int(y))
        return {"ok": True, "x": x, "y": y, "cursor": self.cursor_pos()}

    def click(self, x: int, y: int, button: str = "left",
              double: bool = False) -> dict:  # pragma: no cover - Windows
        user32 = self._user32()
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.05)
        down, up = {"right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)} \
            .get(button, (0x0002, 0x0004))
        for _ in range(2 if double else 1):
            user32.mouse_event(down, 0, 0, 0, 0)
            time.sleep(0.03)
            user32.mouse_event(up, 0, 0, 0, 0)
            time.sleep(0.08)
        return {"ok": True, "x": x, "y": y, "button": button, "double": double}

    def scroll(self, x: int, y: int, delta: int,
               horizontal: bool = False) -> dict:  # pragma: no cover - Windows
        user32 = self._user32()
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.03)
        # MOUSEEVENTF_WHEEL / HWHEEL; delta in wheel notches (120 each).
        user32.mouse_event(0x1000 if horizontal else 0x0800, 0, 0,
                           int(delta) * 120, 0)
        return {"ok": True, "x": x, "y": y, "delta": delta,
                "horizontal": horizontal}

    def drag(self, x1: int, y1: int, x2: int, y2: int,
             duration: float = 0.4) -> dict:  # pragma: no cover - Windows
        user32 = self._user32()
        user32.SetCursorPos(int(x1), int(y1))
        time.sleep(0.05)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        steps = max(5, int(duration / 0.02))
        for i in range(1, steps + 1):
            user32.SetCursorPos(int(x1 + (x2 - x1) * i / steps),
                                int(y1 + (y2 - y1) * i / steps))
            time.sleep(duration / steps)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        return {"ok": True, "from": [x1, y1], "to": [x2, y2]}

    def type_text(self, text: str, interval: float = 0.008) -> dict:
        if not IS_WINDOWS:
            return {"ok": False, "error": "keyboard injection needs Windows"}
        return self._type_windows(text, interval)  # pragma: no cover

    def _type_windows(self, text, interval):  # pragma: no cover - Windows
        """Unicode typing via SendInput KEYEVENTF_UNICODE (layout independent,
        works for Persian text in any keyboard layout)."""
        import ctypes
        from ctypes import wintypes

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("ki", KEYBDINPUT),
                        ("padding", ctypes.c_byte * 8)]

        user32 = self._user32()
        sent = 0
        for ch in text:
            if ch == "\n":
                self.press_keys("enter")
                sent += 1
                continue
            for flags in (0x0004, 0x0004 | 0x0002):
                inp = INPUT(type=1, ki=KEYBDINPUT(0, ord(ch), flags, 0, None))
                sent += user32.SendInput(1, ctypes.byref(inp),
                                         ctypes.sizeof(INPUT))
            if interval:
                time.sleep(interval)
        expected = sum(1 if ch == "\n" else 2 for ch in text)
        return {"ok": sent >= expected, "chars": len(text),
                "events_sent": sent}

    def press_keys(self, keys: str) -> dict:
        parts = [p.strip().lower() for p in keys.split("+") if p.strip()]
        codes = []
        for part in parts:
            if part in _VK:
                codes.append(_VK[part])
            elif len(part) == 1:
                codes.append(ord(part.upper()))
            else:
                return {"ok": False, "error": f"unknown key: {part}"}
        if not codes:
            return {"ok": False, "error": "no keys given"}
        if not IS_WINDOWS:
            return {"ok": False, "error": "keyboard injection needs Windows"}
        user32 = self._user32()  # pragma: no cover - Windows
        for code in codes:  # pragma: no cover - Windows
            user32.keybd_event(code, 0, 0, 0)
        time.sleep(0.05)  # pragma: no cover
        for code in reversed(codes):  # pragma: no cover - Windows
            user32.keybd_event(code, 0, 0x0002, 0)
        return {"ok": True, "keys": keys}  # pragma: no cover

    # --- screenshot ------------------------------------------------------------
    def screenshot(self) -> dict:
        try:
            from PIL import ImageGrab  # type: ignore
            import io
            buf = io.BytesIO()
            ImageGrab.grab(all_screens=True).save(buf, format="PNG")
            return {"ok": True,
                    "png_base64": base64.b64encode(buf.getvalue()).decode()}
        except Exception:
            pass
        if IS_WINDOWS:  # pragma: no cover - Windows
            tmp = Path(os.environ.get("TEMP", ".")) / "shm-operator-shot.png"
            script = (
                "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
                "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
                "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
                "$g=[System.Drawing.Graphics]::FromImage($bmp);"
                "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
                f"$bmp.Save('{tmp}')")
            proc = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                                  capture_output=True, text=True, timeout=30)
            if proc.returncode == 0 and tmp.exists():
                data = tmp.read_bytes()
                tmp.unlink(missing_ok=True)
                return {"ok": True, "png_base64": base64.b64encode(data).decode()}
            return {"ok": False, "error": proc.stderr[-500:] or "screenshot failed"}
        return {"ok": False, "error": "screenshot needs Pillow or Windows"}
