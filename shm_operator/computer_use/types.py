"""Provider-independent computer-use data types.

The model never talks to a backend directly.  Every backend returns these
plain structures, so OpenAI/Claude/Gemini/Ollama/aggregator models are all
interchangeable without rebuilding the control engine.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field


@dataclass
class Rect:
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class WindowInfo:
    hwnd: int = 0
    title: str = ""
    class_name: str = ""
    pid: int = 0
    rect: Rect = field(default_factory=Rect)
    active: bool = False
    minimized: bool = False
    maximized: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class UIElement:
    """One node of an accessibility (UI Automation) tree."""
    name: str = ""
    control_type: str = ""
    automation_id: str = ""
    class_name: str = ""
    rect: Rect = field(default_factory=Rect)
    enabled: bool = True
    visible: bool = True
    focused: bool = False
    value: str | None = None
    patterns: list[str] = field(default_factory=list)
    children: list["UIElement"] = field(default_factory=list)
    # Stable path from the window root, e.g. "0/3/1" — used to re-find it.
    path: str = ""

    def to_dict(self, max_depth: int = 12) -> dict:
        data = asdict(self)
        if max_depth <= 0:
            data["children"] = []
        else:
            data["children"] = [c.to_dict(max_depth - 1) for c in self.children]
        return data

    def flatten(self) -> list["UIElement"]:
        out = [self]
        for child in self.children:
            out.extend(child.flatten())
        return out

    def find(self, *, name: str | None = None, automation_id: str | None = None,
             control_type: str | None = None) -> "UIElement | None":
        for el in self.flatten():
            if name is not None and name.lower() not in el.name.lower():
                continue
            if automation_id is not None and el.automation_id != automation_id:
                continue
            if control_type is not None and \
                    el.control_type.lower() != control_type.lower():
                continue
            return el
        return None


@dataclass
class Observation:
    """A snapshot of the live desktop at one moment."""
    timestamp: float = field(default_factory=time.time)
    backend: str = ""
    active_window: WindowInfo | None = None
    windows: list[WindowInfo] = field(default_factory=list)
    cursor: tuple[int, int] | None = None
    screen: Rect = field(default_factory=Rect)
    tree: UIElement | None = None          # accessibility tree of active/focus window
    screenshot_png_base64: str | None = None
    error: str = ""

    def to_dict(self, *, include_screenshot: bool = False) -> dict:
        data = {
            "timestamp": self.timestamp, "backend": self.backend,
            "active_window": self.active_window.to_dict()
            if self.active_window else None,
            "windows": [w.to_dict() for w in self.windows],
            "cursor": self.cursor, "screen": self.screen.to_dict(),
            "tree": self.tree.to_dict() if self.tree else None,
            "error": self.error,
        }
        if include_screenshot:
            data["screenshot_png_base64"] = self.screenshot_png_base64
        elif self.screenshot_png_base64:
            data["screenshot_bytes"] = len(self.screenshot_png_base64) * 3 // 4
        return data

    def summary(self) -> str:
        active = self.active_window.title if self.active_window else "(none)"
        return (f"active={active!r} windows={len(self.windows)} "
                f"cursor={self.cursor}")


@dataclass
class ActionResult:
    ok: bool
    action: str
    backend: str = ""
    detail: dict = field(default_factory=dict)
    error: str = ""
    before: Observation | None = None
    after: Observation | None = None
    verified: bool | None = None   # None = no verification requested/possible

    def to_dict(self, *, include_observations: bool = True) -> dict:
        data = {"ok": self.ok, "action": self.action, "backend": self.backend,
                "detail": self.detail, "error": self.error,
                "verified": self.verified}
        if include_observations:
            data["before"] = self.before.to_dict() if self.before else None
            data["after"] = self.after.to_dict() if self.after else None
        return data
