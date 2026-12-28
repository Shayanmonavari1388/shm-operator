"""UI Automation backend — the preferred native path.

Uses pywinauto's UIA backend over Microsoft's documented UI Automation
framework: real accessibility trees, element patterns (Invoke, Value, Text,
Toggle, SelectionItem, ExpandCollapse) instead of blind coordinates.
Falls back to Win32 input for typing/clicking coordinates.
"""
from __future__ import annotations

import re

from .backend import IS_WINDOWS
from .types import Observation, Rect, UIElement
from .win32_backend import Win32Backend

_PATTERNS = ("Invoke", "Value", "Text", "Toggle", "SelectionItem",
             "ExpandCollapse", "Scroll", "Window")


class UIABackend(Win32Backend):
    name = "uia"

    def available(self) -> tuple[bool, str]:
        if not IS_WINDOWS:
            return False, "UI Automation needs Windows"
        try:
            import pywinauto  # noqa: F401  # type: ignore
            return True, ""
        except Exception as exc:
            return False, f"pywinauto not installed: {exc}"

    def _window(self, title_contains: str | None):  # pragma: no cover - Windows
        from pywinauto import Desktop  # type: ignore
        desktop = Desktop(backend="uia")
        if title_contains:
            return desktop.window(title_re=f".*{re.escape(title_contains)}.*")
        active = self.active_window()
        if active:
            return desktop.window(handle=active.hwnd)
        return desktop.window(active_only=True)

    def _to_element(self, wrapper, depth: int, budget: list[int],
                    path: str) -> UIElement:  # pragma: no cover - Windows
        info = wrapper.element_info
        rect = info.rectangle
        patterns = []
        for pattern in _PATTERNS:
            try:
                if wrapper.iface_pattern(pattern) is not None:
                    patterns.append(pattern)
            except Exception:
                pass
        value = None
        try:
            value = wrapper.get_value()
        except Exception:
            try:
                value = wrapper.window_text() or None
            except Exception:
                pass
        element = UIElement(
            name=info.name or "", control_type=info.control_type or "",
            automation_id=info.automation_id or "",
            class_name=info.class_name or "",
            rect=Rect(rect.left, rect.top, rect.width(), rect.height()),
            enabled=bool(info.enabled), visible=bool(info.visible),
            focused=bool(getattr(info, "has_keyboard_focus", False)),
            value=value if isinstance(value, str) else None,
            patterns=patterns, path=path)
        budget[0] -= 1
        if depth > 0 and budget[0] > 0:
            try:
                children = wrapper.children()
            except Exception:
                children = []
            for index, child in enumerate(children):
                if budget[0] <= 0:
                    break
                element.children.append(self._to_element(
                    child, depth - 1, budget, f"{path}/{index}" if path else str(index)))
        return element

    def ui_tree(self, title_contains: str | None = None, max_depth: int = 8,
                max_nodes: int = 400) -> UIElement | None:
        ok, reason = self.available()
        if not ok:
            return None
        try:  # pragma: no cover - Windows
            window = self._window(title_contains)
            return self._to_element(window, max_depth, [max_nodes], "")
        except Exception:
            return None

    def observe(self, *, screenshot: bool = False, tree: bool = True,
                window_title: str | None = None) -> Observation:
        obs = super().observe(screenshot=screenshot, tree=False)
        obs.backend = self.name
        if tree:
            obs.tree = self.ui_tree(window_title)
        return obs

    def _find(self, window_title: str, name=None, automation_id=None,
              control_type=None):  # pragma: no cover - Windows
        window = self._window(window_title)
        criteria = {}
        if name:
            # Partial, literal match — element names are data, not regex.
            criteria["title_re"] = f".*{re.escape(name)}.*"
        if automation_id:
            criteria["auto_id"] = automation_id
        if control_type:
            criteria["control_type"] = control_type
        if criteria:
            element = window.child_window(**criteria)
            element.wait("exists enabled visible", timeout=5)
            return element
        return window

    def invoke_element(self, window_title: str, *, name=None,
                       automation_id=None, control_type=None) -> dict:
        ok, reason = self.available()
        if not ok:
            return {"ok": False, "error": reason}
        try:  # pragma: no cover - Windows
            element = self._find(window_title, name, automation_id, control_type)
            try:
                element.invoke()          # Invoke pattern: no mouse needed
                method = "invoke-pattern"
            except Exception:
                element.click_input()     # real click on the real element
                method = "click-input"
            return {"ok": True, "element": name or automation_id,
                    "method": method, "backend": self.name}
        except Exception as exc:
            return {"ok": False, "error": f"invoke failed: {exc}"}

    def pattern_action(self, window_title: str, action: str, *, name=None,
                       automation_id=None, control_type=None) -> dict:
        """Toggle / ExpandCollapse / SelectionItem patterns — menus,
        dialogs, checkboxes and list items without blind coordinates."""
        ok, reason = self.available()
        if not ok:
            return {"ok": False, "error": reason}
        if action not in ("toggle", "expand", "collapse", "select"):
            return {"ok": False, "error": f"invalid pattern action: {action}"}
        try:  # pragma: no cover - Windows
            element = self._find(window_title, name, automation_id,
                                 control_type)
            method = {"toggle": "toggle", "expand": "expand",
                      "collapse": "collapse", "select": "select"}[action]
            getattr(element, method)()
            return {"ok": True, "action": action,
                    "element": name or automation_id, "backend": self.name}
        except Exception as exc:
            return {"ok": False, "error": f"{action} failed: {exc}"}

    def set_element_value(self, window_title: str, value: str, *, name=None,
                          automation_id=None) -> dict:
        ok, reason = self.available()
        if not ok:
            return {"ok": False, "error": reason}
        try:  # pragma: no cover - Windows
            element = self._find(window_title, name, automation_id)
            try:
                element.set_value(value)  # Value pattern
                method = "value-pattern"
            except Exception:
                element.click_input()
                self.press_keys("ctrl+a")
                self.type_text(value)
                method = "type"
            read_back = None
            try:
                read_back = element.get_value()
            except Exception:
                pass
            verified = None if read_back is None else value in str(read_back)
            return {"ok": verified is not False, "verified": verified,
                    "method": method, "read_back": read_back}
        except Exception as exc:
            return {"ok": False, "error": f"set value failed: {exc}"}

    def read_element_text(self, window_title: str, *, name=None,
                          automation_id=None, control_type=None) -> dict:
        """Read real text from the accessibility tree (verification source)."""
        ok, reason = self.available()
        if not ok:
            return {"ok": False, "error": reason}
        try:  # pragma: no cover - Windows
            if name or automation_id or control_type:
                element = self._find(window_title, name, automation_id,
                                     control_type)
                texts = [element.window_text()]
                try:
                    texts.append(element.get_value())
                except Exception:
                    pass
                text = "\n".join(t for t in texts if t)
            else:
                tree = self.ui_tree(window_title)
                text = "\n".join(
                    part for el in (tree.flatten() if tree else [])
                    for part in (el.name, el.value or "") if part)
            return {"ok": True, "text": text, "backend": self.name}
        except Exception as exc:
            return {"ok": False, "error": f"read text failed: {exc}"}
