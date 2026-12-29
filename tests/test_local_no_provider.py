"""No-provider operation: with no API key configured, local tasks must
run (Persian and English), chat must answer locally, and unrecognized
instructions must get friendly guidance — never "planning failed"."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("SHM_OPERATOR_HOME",
                      tempfile.mkdtemp(prefix="shm-operator-local-"))

from shm_operator.config import Settings
from shm_operator.engine import Engine
from shm_operator.memory import Store
from shm_operator.permissions import PermissionManager
from shm_operator.planner import LocalPlanner, local_chat_reply
from shm_operator.providers import ProviderError, ProviderRouter
from shm_operator.secrets import SecretStore
from shm_operator.tools import Tools


def steps_of(instruction):
    plan = LocalPlanner().plan(instruction)
    return [(s["tool"], s["args"]) for s in plan["steps"]]


class PersianLocalPlannerTests(unittest.TestCase):
    def test_open_apps_in_persian(self):
        self.assertEqual(steps_of("ماشین حساب رو باز کن"),
                         [("open_app", {"app": "calc"})])
        self.assertEqual(steps_of("مرورگر رو باز کن"),
                         [("open_app", {"app": "msedge"})])
        self.assertEqual(steps_of("لطفا تنظیمات رو باز کن"),
                         [("open_app", {"app": "ms-settings:"})])
        self.assertEqual(steps_of("برنامه نوت‌پد رو ببند"),
                         [("close_app", {"app": "notepad"})])

    def test_notepad_persian_phrasings(self):
        for instruction in ("نوت‌پد رو باز کن و بنویس سلام شایان",
                            "نوت پد را باز کن و سلام بنویس",
                            "نوت‌پد را باز کن و بنویس سلام دنیا"):
            plan = LocalPlanner().plan(instruction)
            texts = [s["args"].get("text") for s in plan["steps"]
                     if s["tool"] == "type_text"]
            self.assertEqual(len(texts), 1, instruction)
            self.assertIn("سلام", texts[0])

    def test_sites_and_folders_in_persian(self):
        self.assertEqual(steps_of("گوگل رو باز کن"),
                         [("open_url", {"url": "https://www.google.com"})])
        self.assertEqual(steps_of("دانلودها رو باز کن"),
                         [("open_app", {"app": "~/Downloads"})])
        self.assertEqual(steps_of("پوشه Downloads رو باز کن"),
                         [("open_app", {"app": "~/Downloads"})])

    def test_observe_and_command_in_persian(self):
        self.assertEqual(steps_of("اسکرین‌شات بگیر")[0][0], "screenshot")
        self.assertEqual(steps_of("پنجره‌های باز رو نشون بده")[0][0],
                         "list_windows")
        self.assertEqual(steps_of("دستور ipconfig رو اجرا کن"),
                         [("run_command", {"command": "ipconfig"})])
        self.assertEqual(steps_of("این دستور رو اجرا کن: dir"),
                         [("run_command", {"command": "dir"})])

    def test_files_in_persian(self):
        self.assertEqual(steps_of("فایل test.txt رو بساز"),
                         [("write_file", {"path": "test.txt", "content": ""})])
        plan = steps_of("یه فایل به اسم note.txt بساز و توش بنویس سلام")
        self.assertEqual(plan[0], ("write_file",
                                   {"path": "note.txt", "content": "سلام"}))
        self.assertEqual(steps_of("فایل note.txt رو بخون")[0][0], "read_file")
        self.assertEqual(steps_of("پوشه test رو بساز")[0][0], "create_folder")

    def test_greeting_and_help_are_replies_not_failures(self):
        for instruction in ("سلام", "کمک", "hello", "help"):
            plan = LocalPlanner().plan(instruction)
            self.assertEqual(plan["steps"], [])
            self.assertTrue(plan["reply"])

    def test_unrecognized_gets_friendly_persian_guidance(self):
        with self.assertRaises(ProviderError) as ctx:
            LocalPlanner().plan("یه شعر درباره بهار بنویس")
        message = str(ctx.exception)
        self.assertIn("Model Manager", message)
        self.assertIn("ماشین حساب رو باز کن", message)
        self.assertNotIn("all providers failed", message)


class NoProviderEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.settings = Settings(allowed_dirs=[self.tmp])
        self.store = Store(Path(self.tmp) / "local.db")
        # Transport that must never be called for recognized local work:
        # no key is configured, so planning goes local first.
        self.calls = []

        def transport(*args, **kwargs):
            self.calls.append(args)
            raise ProviderError("offline")

        router = ProviderRouter(self.settings, SecretStore(), transport)
        self.engine = Engine(self.settings, self.store, router,
                             Tools(PermissionManager(self.settings)))

    def run_task(self, instruction):
        task = self.engine.submit(instruction)
        deadline = time.time() + 15
        while task.status not in ("completed", "failed", "cancelled"):
            if time.time() > deadline:
                self.fail(f"task did not settle: {instruction}")
            time.sleep(0.05)
        return task

    def test_persian_local_task_runs_without_key_or_network(self):
        target = Path(self.tmp) / "note.txt"
        task = self.run_task(
            f"یه فایل به اسم {target} بساز و توش بنویس سلام شایان")
        self.assertEqual(task.status, "completed", task.report)
        self.assertEqual(target.read_text(encoding="utf-8"), "سلام شایان")
        self.assertEqual(task.provider, "local")
        self.assertEqual(self.calls, [])  # no provider was even tried

    def test_greeting_task_completes_with_reply(self):
        task = self.run_task("سلام")
        self.assertEqual(task.status, "completed", task.report)
        self.assertIn("سلام شایان", task.report["summary"])
        self.assertEqual(self.calls, [])

    def test_unrecognized_task_fails_with_friendly_message(self):
        task = self.run_task("یه شعر درباره بهار بنویس")
        self.assertEqual(task.status, "failed")
        self.assertIn("Model Manager", task.report["summary"])
        self.assertNotIn("planning failed", task.report["summary"])
        self.assertNotIn("all providers failed", task.report["summary"])

    def test_chat_answers_locally_without_provider(self):
        result = self.engine.chat("سلام")
        self.assertEqual(result["provider"], "local")
        self.assertIn("سلام شایان", result["reply"])
        result = self.engine.chat("چیکار میتونی بکنی؟")
        self.assertIn("Model Manager", result["reply"])

    def test_router_reports_no_configured_provider(self):
        self.assertFalse(self.engine.router.has_configured_provider())


class LocalChatReplyTests(unittest.TestCase):
    def test_replies_match_language(self):
        self.assertIn("سلام", local_chat_reply("سلام"))
        self.assertIn("Hello", local_chat_reply("hello"))
        self.assertIn("Model Manager", local_chat_reply("provider نداری؟"))


if __name__ == "__main__":
    unittest.main()
