"""Computer Use Runtime tests — fake desktop backend, no Windows needed.

They prove the runtime contract: observe before/after, verify, emergency
stop, backend preference/fallback, visual coordinate mapping, and that the
acceptance runner refuses to fake results off Windows.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shm_operator.computer_use import (
    ComputerUseRuntime, Observation, Rect, UIElement, VisualBackend,
    WindowInfo, image_to_screen, normalized_to_screen, run_acceptance)
from shm_operator.config import Settings
from shm_operator.permissions import PermissionManager
from shm_operator.tools import TOOL_SCHEMAS, Tools


class FakeDesktop:
    """In-memory desktop standing in for UIA/Win32 in tests only."""
    name = "fake-uia"

    def __init__(self):
        self.windows = [WindowInfo(hwnd=1, title="Untitled - Notepad",
                                   class_name="Notepad", pid=42,
                                   rect=Rect(0, 0, 800, 600), active=True)]
        self.typed = ""
        self.clicked = []
        self.invoked = []

    def available(self):
        return True, ""

    def observe(self, *, screenshot=False, tree=True, window_title=None):
        tree_obj = UIElement(
            name="Untitled - Notepad", control_type="Window",
            children=[UIElement(name="Text editor", control_type="Document",
                                automation_id="TextBox", value=self.typed,
                                patterns=["Text", "Value"], path="0")]) \
            if tree else None
        return Observation(backend=self.name, active_window=self.windows[0],
                           windows=list(self.windows), cursor=(10, 10),
                           screen=Rect(0, 0, 1920, 1080), tree=tree_obj,
                           screenshot_png_base64="aGVsbG8=" if screenshot else None)

    def focus_window(self, title_contains):
        return title_contains.lower() in self.windows[0].title.lower()

    def type_text(self, text):
        self.typed += text
        return {"ok": True, "chars": len(text)}

    def press_keys(self, keys):
        return {"ok": True, "keys": keys}

    def click(self, x, y, button="left", double=False):
        self.clicked.append((x, y, button, double))
        return {"ok": True, "x": x, "y": y}

    def move_mouse(self, x, y):
        return {"ok": True, "x": x, "y": y}

    def scroll(self, x, y, delta, horizontal=False):
        return {"ok": True, "delta": delta}

    def drag(self, x1, y1, x2, y2, duration=0.4):
        return {"ok": True}

    def screenshot(self):
        return {"ok": True, "png_base64": "aGVsbG8="}

    def invoke_element(self, window_title, *, name=None, automation_id=None,
                       control_type=None):
        self.invoked.append(name or automation_id)
        return {"ok": True, "method": "invoke-pattern"}

    def set_element_value(self, window_title, value, *, name=None,
                          automation_id=None):
        self.typed = value
        return {"ok": True, "read_back": value}

    def read_element_text(self, window_title, *, name=None,
                          automation_id=None, control_type=None):
        return {"ok": True, "text": self.typed}


def make_runtime():
    runtime = ComputerUseRuntime(show_indicator=False)
    fake = FakeDesktop()
    runtime.uia = fake          # UIA preferred
    runtime.win32 = fake
    return runtime, fake


class RuntimeTests(unittest.TestCase):
    def test_observe_reports_windows_active_and_tree(self):
        runtime, _ = make_runtime()
        obs = runtime.observe(screenshot=True)
        self.assertEqual(obs.active_window.title, "Untitled - Notepad")
        self.assertEqual(obs.tree.children[0].automation_id, "TextBox")
        self.assertEqual(obs.to_dict()["screenshot_bytes"], 6)

    def test_action_observed_before_after_and_verified(self):
        runtime, fake = make_runtime()
        result = runtime.type_text("hello shayan")
        self.assertTrue(result.ok)
        self.assertIsNotNone(result.before)
        self.assertIsNotNone(result.after)
        verified = runtime.verify_window_contains("Notepad", "hello shayan")
        self.assertTrue(verified.ok)
        missing = runtime.verify_window_contains("Notepad", "not there")
        self.assertFalse(missing.ok)

    def test_focus_verification_uses_active_window(self):
        runtime, _ = make_runtime()
        self.assertTrue(runtime.focus_window("Notepad").verified)
        self.assertFalse(runtime.focus_window("Calculator").ok)

    def test_emergency_stop_blocks_actions_until_new_control(self):
        runtime, fake = make_runtime()
        runtime.emergency_stop()
        result = runtime.type_text("blocked")
        self.assertFalse(result.ok)
        self.assertEqual(fake.typed, "")
        runtime.begin_control()
        self.assertTrue(runtime.type_text("allowed").ok)
        runtime.end_control()

    def test_invoke_prefers_uia_pattern(self):
        runtime, fake = make_runtime()
        result = runtime.invoke_element("Notepad", name="Save")
        self.assertTrue(result.ok)
        self.assertEqual(result.detail["method"], "invoke-pattern")
        self.assertEqual(fake.invoked, ["Save"])

    def test_wait_for_window(self):
        runtime, _ = make_runtime()
        self.assertEqual(runtime.wait_for_window("Notepad", timeout=1).error, "")
        self.assertIn("not found",
                      runtime.wait_for_window("Nope", timeout=0.2).error)

    def test_backends_status_honest(self):
        runtime, _ = make_runtime()
        names = {b["name"] for b in runtime.backends_status()}
        self.assertEqual(names, {"fake-uia", "visual", "playwright"})


class VisualTests(unittest.TestCase):
    def test_coordinate_mapping_multi_monitor(self):
        screen = Rect(-1920, 0, 3840, 1080)  # two monitors, left is negative
        self.assertEqual(image_to_screen((960, 540), (1920, 1080), screen),
                         (0, 540))
        self.assertEqual(normalized_to_screen(500, 500, screen), (0, 540))
        self.assertEqual(normalized_to_screen(0, 0, screen), (-1920, 0))

    def test_visual_without_model_refuses_to_fake(self):
        backend = VisualBackend(grounding=None)
        result = backend.locate("the Save button")
        self.assertFalse(result["ok"])
        self.assertIn("vision", result["error"])


class IntegrationTests(unittest.TestCase):
    def test_tools_expose_computer_use_schemas_and_dispatch(self):
        names = {t["name"] for t in TOOL_SCHEMAS}
        for required in ("observe_desktop", "ui_tree", "invoke_element",
                         "set_element_value", "read_window_text",
                         "verify_window_contains", "scroll", "drag",
                         "move_mouse", "click_description", "wait_for_window"):
            self.assertIn(required, names)
        runtime, fake = make_runtime()
        tools = Tools(PermissionManager(Settings()), runtime=runtime)
        self.assertTrue(tools.dispatch(
            "type_text", {"text": "salam"})["ok"])
        self.assertTrue(tools.dispatch(
            "verify_window_contains",
            {"title_contains": "Notepad", "text": "salam"})["ok"])
        obs = tools.dispatch("observe_desktop", {})
        self.assertEqual(obs["active_window"]["title"], "Untitled - Notepad")

    def test_acceptance_refuses_to_fake_off_windows(self):
        if sys.platform == "win32":
            self.skipTest("acceptance drives the real desktop on Windows")
        report = run_acceptance()
        self.assertFalse(report["ok"])
        self.assertIn("Windows", report["error"])


if __name__ == "__main__":
    unittest.main()
