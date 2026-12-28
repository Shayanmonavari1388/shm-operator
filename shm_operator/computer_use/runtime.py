"""Computer Use Runtime — independent, provider-independent.

One interface over the backends, in preference order:
  1. UI Automation (accessibility tree, real elements/patterns)
  2. Win32 (windows, focus, SendInput mouse/keyboard)
  3. Visual screenshot grounding (only with a vision-capable model)
  4. Playwright for browser-specific work

Every action is observed before and after; verification is explicit.
The selected LLM is replaceable — it only ever sees Observations and
ActionResults, never backend internals.
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from .browser_backend import BrowserBackend
from .indicator import EmergencyHotkey, ExecutionIndicator
from .types import ActionResult, Observation
from .uia_backend import UIABackend
from .visual_backend import GroundingFn, VisualBackend
from .win32_backend import Win32Backend


class ComputerUseRuntime:
    def __init__(self, grounding: GroundingFn | None = None,
                 *, show_indicator: bool = True):
        self.uia = UIABackend()
        self.win32 = Win32Backend()
        self.visual = VisualBackend(grounding)
        self.browser = BrowserBackend()
        self._stopped = threading.Event()
        self._lock = threading.RLock()
        self.indicator = ExecutionIndicator(self.emergency_stop) \
            if show_indicator else None
        self.hotkey = EmergencyHotkey(self.emergency_stop)
        self.action_log: list[dict] = []
        self._controlling = False
        self._generation = 0  # bumped by emergency stop

    # --- backend selection -------------------------------------------------
    def backends_status(self) -> list[dict]:
        status = []
        for backend in (self.uia, self.win32, self.visual, self.browser):
            ok, reason = backend.available()
            status.append({"name": backend.name, "available": ok,
                           "reason": reason})
        return status

    def _desktop(self):
        """Best available desktop backend: UIA first, then Win32."""
        if self.uia.available()[0]:
            return self.uia
        return self.win32

    # --- control session / emergency stop -----------------------------------
    def begin_control(self, message: str = "Sh.M Operator is controlling "
                                           "this computer"):
        self._stopped.clear()
        self._controlling = True
        if self.indicator:
            self.indicator.show(message)
        self.hotkey.start()

    def end_control(self):
        self._controlling = False
        if self.indicator:
            self.indicator.hide()
        self.hotkey.stop()

    def emergency_stop(self):
        """Immediate: current/next actions refuse to run; banner hides;
        the browser session closes so nothing keeps acting. The
        generation bump invalidates any action already in flight: its
        result is reported as stopped, never as success."""
        self._generation += 1
        self._stopped.set()
        self._controlling = False
        if self.indicator:
            self.indicator.hide()
        self.hotkey.stop()
        try:
            self.browser.close()
        except Exception:
            pass

    def set_grounding(self, grounding) -> None:
        """Attach/replace the vision model without rebuilding the runtime
        (model switching must not rebuild the control engine)."""
        self.visual.grounding = grounding

    @property
    def stopped(self) -> bool:
        return self._stopped.is_set()

    def _guard(self, action: str) -> ActionResult | None:
        if self._stopped.is_set():
            return ActionResult(False, action,
                                error="emergency stop is active")
        return None

    # --- observation ----------------------------------------------------------
    def observe(self, *, screenshot: bool = False, tree: bool = True,
                window_title: str | None = None) -> Observation:
        return self._desktop().observe(screenshot=screenshot, tree=tree,
                                       window_title=window_title)

    def wait_for_window(self, title_contains: str, timeout: float = 15,
                        poll: float = 0.3) -> Observation:
        """Long-running interactive tasks: wait until a window really appears."""
        deadline = time.time() + timeout
        obs = self.observe(tree=False)
        while time.time() < deadline and not self._stopped.is_set():
            if any(title_contains.lower() in w.title.lower()
                   for w in obs.windows):
                return obs
            self._stopped.wait(min(poll, max(0.0, deadline - time.time())))
            obs = self.observe(tree=False)
        obs.error = f"window not found within {timeout}s: {title_contains}"
        return obs

    def wait_until(self, predicate: Callable[[Observation], bool],
                   timeout: float = 30, poll: float = 0.5) -> Observation:
        deadline = time.time() + timeout
        obs = self.observe(tree=False)
        while time.time() < deadline and not self._stopped.is_set():
            if predicate(obs):
                return obs
            self._stopped.wait(min(poll, max(0.0, deadline - time.time())))
            obs = self.observe(tree=False)
        return obs

    # --- verified action wrapper ------------------------------------------------
    def _act(self, action: str, fn: Callable[[], dict], *,
             verify: Callable[[Observation], bool] | None = None,
             settle: float = 0.4, observe_tree: bool = False) -> ActionResult:
        blocked = self._guard(action)
        if blocked:
            return blocked
        with self._lock:
            if not self._controlling:
                self.begin_control()
            before = self.observe(tree=observe_tree)
            blocked = self._guard(action)  # stop may land during observe
            if blocked:
                return blocked
            generation = self._generation
            try:
                detail = fn() or {}
            except Exception as exc:
                detail = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            if generation != self._generation or self._stopped.is_set():
                detail = {"ok": False, "cancelled": True,
                          "error": "emergency stop during action; "
                                   "result not trusted"}
            if settle and not self._stopped.is_set():
                self._stopped.wait(settle)
            after = self.observe(tree=observe_tree)
            verified = None
            if verify is not None:
                try:
                    verified = bool(verify(after))
                except Exception:
                    verified = False
            elif isinstance(detail.get("verified"), bool):
                verified = detail["verified"]
            result = ActionResult(
                ok=bool(detail.get("ok", True)) and verified is not False,
                action=action, backend=detail.get("backend",
                                                  self._desktop().name),
                detail=detail, error=detail.get("error", ""),
                before=before, after=after, verified=verified)
            self.action_log.append({
                "action": action, "ok": result.ok,
                "verified": verified, "backend": result.backend,
                "error": result.error, "at": time.time(),
                "before": before.summary(), "after": after.summary()})
            if len(self.action_log) > 500:
                del self.action_log[:-500]
            return result

    # --- actions ------------------------------------------------------------------
    def focus_window(self, title_contains: str) -> ActionResult:
        return self._act("focus_window", lambda: {
            "ok": self._desktop().focus_window(title_contains),
            "title_contains": title_contains},
            verify=lambda obs: bool(obs.active_window) and
            title_contains.lower() in obs.active_window.title.lower())

    def invoke_element(self, window_title: str, *, name: str | None = None,
                       automation_id: str | None = None,
                       control_type: str | None = None) -> ActionResult:
        """Accessibility first; visual grounding only if UIA cannot."""
        def run():
            result = self.uia.invoke_element(
                window_title, name=name, automation_id=automation_id,
                control_type=control_type)
            if not result.get("ok") and name and self.visual.available()[0]:
                visual = self.visual.click_description(name)
                if visual.get("ok"):
                    return visual
            return result
        return self._act("invoke_element", run, observe_tree=True)

    def set_element_value(self, window_title: str, value: str, *,
                          name: str | None = None,
                          automation_id: str | None = None) -> ActionResult:
        return self._act("set_element_value", lambda: self.uia
                         .set_element_value(window_title, value, name=name,
                                            automation_id=automation_id),
                         observe_tree=True)

    def read_window_text(self, window_title: str) -> ActionResult:
        return self._act("read_window_text", lambda: self.uia
                         .read_element_text(window_title), settle=0)

    def verify_window_contains(self, window_title: str, text: str) -> ActionResult:
        """Verification from the real accessibility tree, not a screenshot guess."""
        def run():
            read = self.uia.read_element_text(window_title)
            found = bool(read.get("ok")) and text in read.get("text", "")
            return {"ok": found, "verified": found, "text": text,
                    "error": "" if found else
                    f"text not found in {window_title!r} accessibility tree"}
        return self._act("verify_window_contains", run, settle=0)

    def type_text(self, text: str) -> ActionResult:
        def run():
            # Chunked so emergency stop lands between chunks instead of
            # after a long paste finishes typing.
            sent = 0
            for i in range(0, len(text), 64):
                if self._stopped.is_set():
                    return {"ok": False, "cancelled": True, "chars": sent,
                            "error": "emergency stop during typing"}
                result = self._desktop().type_text(text[i:i + 64])
                if not result.get("ok"):
                    return result
                sent += len(text[i:i + 64])
            return {"ok": True, "chars": sent}
        return self._act("type_text", run)

    def press_keys(self, keys: str) -> ActionResult:
        return self._act("press_keys", lambda: self._desktop().press_keys(keys))

    def click(self, x: int, y: int, button: str = "left",
              double: bool = False) -> ActionResult:
        return self._act(
            "click", lambda: self._desktop().click(int(x), int(y), button,
                                                   double),
            verify=lambda obs: obs.cursor is not None
            and abs(obs.cursor[0] - int(x)) <= 2
            and abs(obs.cursor[1] - int(y)) <= 2)

    def click_description(self, description: str) -> ActionResult:
        return self._act("click_description", lambda: self.visual
                         .click_description(description), observe_tree=True)

    def move_mouse(self, x: int, y: int) -> ActionResult:
        return self._act("move_mouse", lambda: self._desktop()
                         .move_mouse(int(x), int(y)), settle=0.1)

    def scroll(self, x: int, y: int, delta: int,
               horizontal: bool = False) -> ActionResult:
        return self._act("scroll", lambda: self._desktop()
                         .scroll(int(x), int(y), int(delta), horizontal))

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> ActionResult:
        return self._act("drag", lambda: self._desktop()
                         .drag(int(x1), int(y1), int(x2), int(y2)))

    def pattern_action(self, window_title: str, action: str, *,
                       name: str | None = None,
                       automation_id: str | None = None,
                       control_type: str | None = None) -> ActionResult:
        return self._act(f"pattern_{action}", lambda: self.uia.pattern_action(
            window_title, action, name=name, automation_id=automation_id,
            control_type=control_type), observe_tree=True)

    def window_state(self, title_contains: str, state: str) -> ActionResult:
        def verify(obs):
            match = [w for w in obs.windows
                     if title_contains.lower() in w.title.lower()]
            if state == "close":
                return not match
            if not match:
                return False
            if state == "minimize":
                return match[0].minimized
            if state == "maximize":
                return match[0].maximized
            return True
        return self._act("window_state", lambda: self._desktop()
                         .window_state(title_contains, state), verify=verify)

    def screenshot(self) -> ActionResult:
        return self._act("screenshot", lambda: self._desktop().screenshot(),
                         settle=0)
