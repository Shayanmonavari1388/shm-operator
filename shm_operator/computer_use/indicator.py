"""Visible execution indicator + emergency stop.

While the agent controls the desktop, a small always-on-top banner says so
and offers a Stop button; Ctrl+Alt+Esc stops from anywhere.  The user must
always be able to see that the computer is being operated and take it back.
"""
from __future__ import annotations

import threading

from .backend import IS_WINDOWS


class ExecutionIndicator:
    """Tkinter overlay (stdlib).  Safe no-op where no display exists."""

    def __init__(self, on_stop):
        self.on_stop = on_stop
        self._thread: threading.Thread | None = None
        self._root = None
        self._label = None
        self._visible = threading.Event()

    def show(self, message: str = "Sh.M Operator is controlling this computer"):
        if self._thread and self._thread.is_alive():
            self.update(message)
            return
        self._thread = threading.Thread(target=self._run, args=(message,),
                                        daemon=True, name="operator-indicator")
        self._thread.start()
        self._visible.wait(timeout=2)

    def _run(self, message: str):  # pragma: no cover - GUI
        try:
            import tkinter as tk
        except Exception:
            self._visible.set()
            return
        try:
            root = tk.Tk()
            self._root = root
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            try:
                root.attributes("-alpha", 0.94)
            except Exception:
                pass
            frame = tk.Frame(root, bg="#1d1710", padx=14, pady=8,
                             highlightbackground="#d9a441", highlightthickness=2)
            frame.pack()
            self._label = tk.Label(frame, text="● " + message, bg="#1d1710",
                                   fg="#f3e5c3", font=("Segoe UI", 10, "bold"))
            self._label.pack(side="left")
            tk.Label(frame, text="  Ctrl+Alt+Esc to stop  ", bg="#1d1710",
                     fg="#b8a888", font=("Segoe UI", 9)).pack(side="left")
            tk.Button(frame, text="STOP", bg="#8c2b1d", fg="white",
                      font=("Segoe UI", 10, "bold"), relief="flat",
                      command=self._stop_clicked).pack(side="left")
            root.update_idletasks()
            width = root.winfo_reqwidth()
            root.geometry(f"+{(root.winfo_screenwidth() - width) // 2}+12")
            self._visible.set()
            root.mainloop()
        except Exception:
            self._visible.set()

    def _stop_clicked(self):  # pragma: no cover - GUI
        self.on_stop()
        self.hide()

    def update(self, message: str):
        if self._root is not None and self._label is not None:
            try:  # pragma: no cover - GUI
                self._root.after(0, lambda: self._label.config(
                    text="● " + message))
            except Exception:
                pass

    def hide(self):
        if self._root is not None:
            try:  # pragma: no cover - GUI
                self._root.after(0, self._root.destroy)
            except Exception:
                pass
            self._root = None
            self._label = None
        self._visible.clear()


class EmergencyHotkey:
    """Ctrl+Alt+Esc watcher via documented GetAsyncKeyState polling."""

    def __init__(self, on_stop):
        self.on_stop = on_stop
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        if not IS_WINDOWS or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._watch, daemon=True,
                                        name="operator-hotkey")
        self._thread.start()

    def _watch(self):  # pragma: no cover - Windows
        import ctypes
        user32 = ctypes.windll.user32
        VK_CONTROL, VK_MENU, VK_ESCAPE = 0x11, 0x12, 0x1B
        while not self._stop.wait(0.05):
            if (user32.GetAsyncKeyState(VK_CONTROL) & 0x8000
                    and user32.GetAsyncKeyState(VK_MENU) & 0x8000
                    and user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000):
                self.on_stop()
                # Wait for release so one press fires once.
                while user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000 \
                        and not self._stop.wait(0.05):
                    pass

    def stop(self):
        self._stop.set()
