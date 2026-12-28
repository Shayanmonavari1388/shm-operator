"""Computer-control backend interface.

Independent implementation built only on documented Windows technologies
(UI Automation, Win32, Playwright).  No proprietary runtime, no undocumented
APIs.  Backends are tried in preference order; each reports honestly whether
it is available on this machine.
"""
from __future__ import annotations

import sys
from typing import Protocol, runtime_checkable

from .types import Observation, UIElement, WindowInfo

IS_WINDOWS = sys.platform == "win32"


class BackendUnavailable(RuntimeError):
    pass


@runtime_checkable
class ComputerBackend(Protocol):
    name: str

    def available(self) -> tuple[bool, str]:
        """(usable, reason-if-not)."""
        ...

    def observe(self, *, screenshot: bool = False, tree: bool = True,
                window_title: str | None = None) -> Observation: ...

    def list_windows(self) -> list[WindowInfo]: ...

    def active_window(self) -> WindowInfo | None: ...

    def focus_window(self, title_contains: str) -> bool: ...

    def ui_tree(self, title_contains: str | None = None,
                max_depth: int = 8, max_nodes: int = 400) -> UIElement | None: ...

    def invoke_element(self, window_title: str, *, name: str | None = None,
                       automation_id: str | None = None,
                       control_type: str | None = None) -> dict: ...

    def set_element_value(self, window_title: str, value: str, *,
                          name: str | None = None,
                          automation_id: str | None = None) -> dict: ...

    def read_element_text(self, window_title: str, *,
                          name: str | None = None,
                          automation_id: str | None = None,
                          control_type: str | None = None) -> dict: ...

    def type_text(self, text: str) -> dict: ...

    def press_keys(self, keys: str) -> dict: ...

    def click(self, x: int, y: int, button: str = "left",
              double: bool = False) -> dict: ...

    def move_mouse(self, x: int, y: int) -> dict: ...

    def scroll(self, x: int, y: int, delta: int, horizontal: bool = False) -> dict: ...

    def drag(self, x1: int, y1: int, x2: int, y2: int,
             duration: float = 0.4) -> dict: ...

    def screenshot(self) -> dict: ...
