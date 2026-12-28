"""Sh.M Operator Computer Use Runtime.

Independent native Windows computer control (UI Automation first, Win32,
visual grounding, Playwright) behind one provider-independent interface.
Built only on documented Windows technologies — no proprietary runtime.
"""
from .acceptance import run_acceptance
from .backend import BackendUnavailable, ComputerBackend
from .browser_backend import BrowserBackend
from .indicator import EmergencyHotkey, ExecutionIndicator
from .runtime import ComputerUseRuntime
from .types import ActionResult, Observation, Rect, UIElement, WindowInfo
from .uia_backend import UIABackend
from .visual_backend import VisualBackend, image_to_screen, normalized_to_screen
from .win32_backend import Win32Backend

__all__ = [
    "ActionResult", "BackendUnavailable", "BrowserBackend", "ComputerBackend",
    "ComputerUseRuntime", "EmergencyHotkey", "ExecutionIndicator",
    "Observation", "Rect", "UIABackend", "UIElement", "VisualBackend",
    "Win32Backend", "WindowInfo", "image_to_screen", "normalized_to_screen",
    "run_acceptance",
]
