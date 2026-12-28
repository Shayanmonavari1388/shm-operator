"""Visual (screenshot) backend — used only when accessibility is insufficient.

The screenshot is handed to whichever vision-capable model the user selected
(any provider); the model returns a point, this backend maps it from image
coordinates to real screen coordinates (multi-monitor / DPI aware) and clicks
through Win32.  No grounding is faked: without a vision callback it reports
that honestly.
"""
from __future__ import annotations

from typing import Callable

from .types import Rect
from .win32_backend import Win32Backend

# (description, png_base64) -> (x, y) in image pixels, or None.
GroundingFn = Callable[[str, str], "tuple[int, int] | None"]


def image_to_screen(point: tuple[int, int], image_size: tuple[int, int],
                    screen: Rect) -> tuple[int, int]:
    """Map a point in screenshot pixels to virtual-screen coordinates."""
    if image_size[0] <= 0 or image_size[1] <= 0:
        raise ValueError("image size must be positive")
    x = screen.x + round(point[0] * screen.width / image_size[0])
    y = screen.y + round(point[1] * screen.height / image_size[1])
    return (x, y)


def normalized_to_screen(nx: float, ny: float, screen: Rect) -> tuple[int, int]:
    """Models often answer in 0..1000 normalized coordinates."""
    return (screen.x + round(nx / 1000 * screen.width),
            screen.y + round(ny / 1000 * screen.height))


class VisualBackend(Win32Backend):
    name = "visual"

    def __init__(self, grounding: GroundingFn | None = None):
        self.grounding = grounding

    def available(self) -> tuple[bool, str]:
        ok, reason = super().available()
        if not ok:
            return ok, reason
        if self.grounding is None:
            return False, "no vision model configured for visual grounding"
        return True, ""

    def locate(self, description: str) -> dict:
        """Screenshot -> vision model -> screen point. Never invented."""
        if self.grounding is None:
            return {"ok": False,
                    "error": "visual grounding needs a vision-capable model; "
                             "none is configured"}
        shot = self.screenshot()
        if not shot.get("ok"):
            return shot
        try:
            point = self.grounding(description, shot["png_base64"])
        except Exception as exc:
            return {"ok": False,
                    "error": f"vision grounding failed: {exc}"}
        if point is None:
            return {"ok": False,
                    "error": f"vision model could not locate: {description}"}
        try:
            nx, ny = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError):
            return {"ok": False,
                    "error": "vision model returned an invalid point"}
        if not (0 <= nx <= 1000 and 0 <= ny <= 1000):
            return {"ok": False,
                    "error": "vision model point outside the screenshot; "
                             "refusing to click blindly"}
        point = (nx, ny)
        screen = self.screen_rect()
        # Grounding returns normalized 0..1000 coordinates by contract.
        x, y = normalized_to_screen(point[0], point[1], screen)
        return {"ok": True, "x": x, "y": y, "description": description,
                "backend": self.name}

    def click_description(self, description: str, button: str = "left") -> dict:
        found = self.locate(description)
        if not found.get("ok"):
            return found
        result = self.click(found["x"], found["y"], button)
        result["description"] = description
        return result
