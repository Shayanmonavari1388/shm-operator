"""Acceptance scenarios for the Computer Use Runtime (run on real Windows).

    python -m shm_operator.computer_use.acceptance

1. Notepad: open it, type a sentence into the real GUI, screenshot,
   verify the text from the accessibility tree, report.
2. Native Windows Settings window: open, observe its UIA tree.
3. Browser: navigate and verify title through Playwright.

Nothing is simulated: every step drives the actual graphical interface and
each result is verified from observation.  On non-Windows it says so.
"""
from __future__ import annotations

import subprocess
import sys
import time

from .backend import IS_WINDOWS
from .runtime import ComputerUseRuntime

SENTENCE = "Sh.M Operator typed this sentence in Notepad."


def run_acceptance(runtime: ComputerUseRuntime | None = None,
                   sentence: str = SENTENCE) -> dict:
    runtime = runtime or ComputerUseRuntime()
    report: dict = {"platform": sys.platform, "steps": [],
                    "backends": runtime.backends_status()}
    if not IS_WINDOWS:
        report["ok"] = False
        report["error"] = ("acceptance needs a real Windows desktop; "
                           "run it on Windows 11")
        return report

    def record(name: str, result) -> bool:  # pragma: no cover - Windows
        data = result.to_dict(include_observations=False) \
            if hasattr(result, "to_dict") else result
        report["steps"].append({"step": name, **data})
        return bool(data.get("ok"))

    runtime.begin_control("Sh.M Operator acceptance test")  # pragma: no cover
    try:  # pragma: no cover - Windows
        # 1) Notepad — real GUI typing + accessibility verification.
        subprocess.Popen(["notepad.exe"])
        obs = runtime.wait_for_window("Notepad", timeout=15)
        report["steps"].append({"step": "notepad_window_appears",
                                "ok": not obs.error, "error": obs.error})
        record("focus_notepad", runtime.focus_window("Notepad"))
        # Fresh document so typing never pollutes the user's existing note.
        runtime.press_keys("ctrl+n")
        time.sleep(0.5)
        record("type_sentence", runtime.type_text(sentence))
        shot = runtime.screenshot()
        report["steps"].append({
            "step": "screenshot", "ok": shot.ok,
            "bytes": len(shot.detail.get("png_base64", "")) * 3 // 4})
        record("verify_text_in_accessibility_tree",
               runtime.verify_window_contains("Notepad", sentence))

        # 2) Native Settings window + its UIA tree.
        subprocess.Popen(["cmd", "/c", "start", "ms-settings:"])
        obs = runtime.wait_for_window("Settings", timeout=20)
        tree = runtime.observe(tree=True, window_title="Settings").tree
        tree_nodes = len(tree.flatten()) if tree else 0
        report["steps"].append({
            "step": "settings_window_and_tree",
            "ok": not obs.error and tree_nodes > 1,
            "tree_nodes": tree_nodes,
            "error": obs.error or ("" if tree_nodes > 1 else
                                   "Settings accessibility tree was empty")})

        # 3) Browser through Playwright.
        nav = runtime.browser.navigate("https://example.com")
        nav = {**nav, "ok": bool(nav.get("ok"))
               and "example" in str(nav.get("title", "")).lower()}
        report["steps"].append({"step": "browser_navigate", **nav})
        runtime.browser.close()

        # 4) Emergency stop really blocks input, then control can resume.
        runtime.emergency_stop()
        blocked = runtime.type_text("must not be typed")
        runtime.begin_control("Sh.M Operator acceptance test")
        report["steps"].append({
            "step": "emergency_stop_blocks_input", "ok": not blocked.ok,
            "error": blocked.error})
        report["cleanup_note"] = ("Notepad and Settings were left open for "
                                  "inspection; close them manually.")
    finally:  # pragma: no cover - Windows
        runtime.end_control()
    report["ok"] = all(step.get("ok") for step in report["steps"]) \
        and bool(report["steps"])  # pragma: no cover - Windows
    return report  # pragma: no cover - Windows


def main() -> int:
    import json
    report = run_acceptance()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
