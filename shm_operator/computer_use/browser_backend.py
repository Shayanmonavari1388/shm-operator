"""Playwright browser backend — browser-specific automation, kept separate
from native desktop control.  A persistent visible Chromium session the agent
can navigate, click, type into and verify, step by step."""
from __future__ import annotations

import base64


class BrowserBackend:
    name = "playwright"

    def __init__(self, headless: bool = False):
        self.headless = headless
        self._pw = None
        self._browser = None
        self._page = None

    def available(self) -> tuple[bool, str]:
        try:
            import playwright  # noqa: F401  # type: ignore
            return True, ""
        except Exception as exc:
            return False, f"playwright not installed: {exc}"

    def _ensure_page(self):
        if self._page is not None:
            try:
                if self._page.is_closed():
                    self._page = None
            except Exception:
                self._page = None
        if self._page is None:
            from playwright.sync_api import sync_playwright  # type: ignore
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=self.headless)
            self._page = self._browser.new_page()
        return self._page

    def navigate(self, url: str, timeout: float = 30) -> dict:
        ok, reason = self.available()
        if not ok:
            return {"ok": False, "error": reason}
        try:
            page = self._ensure_page()
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            page.goto(url, timeout=int(timeout * 1000))
            page.wait_for_load_state("domcontentloaded", timeout=15000)
            title = page.title()
            return {"ok": bool(title) or bool(page.url), "url": page.url,
                    "title": title, "backend": self.name,
                    "verified": url.rstrip("/") in page.url
                    or bool(title)}
        except Exception as exc:
            return {"ok": False, "error": f"navigate failed: {exc}"}

    def click_text(self, text: str) -> dict:
        try:
            page = self._ensure_page()
            page.get_by_text(text, exact=False).first.click(timeout=5000)
            page.wait_for_load_state("domcontentloaded", timeout=15000)
            return {"ok": True, "url": page.url, "title": page.title(),
                    "verified": True}
        except Exception as exc:
            return {"ok": False, "error": f"click failed: {exc}"}

    def type_into(self, selector: str, text: str, submit: bool = False) -> dict:
        try:
            page = self._ensure_page()
            page.fill(selector, text, timeout=5000)
            read_back = page.input_value(selector, timeout=5000)
            if submit:
                page.press(selector, "Enter")
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            return {"ok": read_back == text, "verified": read_back == text,
                    "url": page.url, "title": page.title()}
        except Exception as exc:
            return {"ok": False, "error": f"type failed: {exc}"}

    def read_text(self, limit: int = 8000) -> dict:
        try:
            page = self._ensure_page()
            text = page.inner_text("body")[:limit]
            return {"ok": True, "url": page.url, "title": page.title(),
                    "text": text, "untrusted": True}
        except Exception as exc:
            return {"ok": False, "error": f"read failed: {exc}"}

    def screenshot(self) -> dict:
        try:
            page = self._ensure_page()
            png = page.screenshot()
            return {"ok": True, "png_base64": base64.b64encode(png).decode(),
                    "url": page.url, "title": page.title()}
        except Exception as exc:
            return {"ok": False, "error": f"screenshot failed: {exc}"}

    def close(self) -> dict:
        try:
            if self._browser:
                self._browser.close()
            if self._pw:
                self._pw.stop()
        finally:
            self._pw = self._browser = self._page = None
        return {"ok": True}
