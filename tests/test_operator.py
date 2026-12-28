"""Sh.M Operator test suite — no network, no API keys required."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shm_operator.config import ProviderConfig, Settings, default_providers
from shm_operator.engine import Engine
from shm_operator.memory import Store
from shm_operator.permissions import PermissionManager
from shm_operator.planner import LocalPlanner, parse_plan
from shm_operator.providers import ProviderAdapter, ProviderError, ProviderRouter
from shm_operator.secrets import SecretStore, redact
from shm_operator.tools import Tools


def fake_transport_factory(responses):
    calls = []

    def transport(url, payload, headers):
        calls.append({"url": url, "payload": payload, "headers": headers})
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    transport.calls = calls
    return transport


OPENAI_OK = {"choices": [{"message": {"content": "hello"}}]}


class ProviderCatalogTests(unittest.TestCase):
    def test_catalog_covers_required_providers_and_aggregators(self):
        ids = {p.id for p in default_providers()}
        for required in ("openrouter", "freellmapi", "groq", "together",
                         "fireworks", "deepseek", "gemini", "openai",
                         "anthropic", "ollama", "qwen", "custom"):
            self.assertIn(required, ids)

    def test_aggregators_marked(self):
        by_id = {p.id: p for p in default_providers()}
        self.assertEqual(by_id["openrouter"].category, "aggregator")
        self.assertEqual(by_id["freellmapi"].category, "aggregator")
        self.assertEqual(by_id["freellmapi"].base_url, "http://localhost:3001/v1")
        self.assertTrue(by_id["openrouter"].capabilities()["aggregator"])

    def test_unlimited_custom_providers(self):
        settings = Settings()
        for i in range(30):
            settings.add_provider(ProviderConfig(
                f"custom-{i}", f"Custom {i}", "openai-compatible",
                f"http://127.0.0.1:{9000 + i}/v1", "m", category="custom"))
        self.assertEqual(len(settings.providers), len(default_providers()) + 30)
        self.assertTrue(settings.remove_provider("custom-0"))
        self.assertIsNone(settings.provider("custom-0"))


class ProviderAdapterTests(unittest.TestCase):
    def setUp(self):
        self.secrets = SecretStore()
        self.secrets.set("openai", "sk-test-1234567890")

    def test_openai_compatible_chat_and_headers(self):
        cfg = next(p for p in default_providers() if p.id == "openrouter")
        self.secrets.set("openrouter", "sk-or-test")
        transport = fake_transport_factory([OPENAI_OK])
        adapter = ProviderAdapter(cfg, self.secrets, transport)
        result = adapter.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(result.text, "hello")
        call = transport.calls[0]
        self.assertTrue(call["url"].endswith("/chat/completions"))
        self.assertEqual(call["headers"]["X-Title"], "Sh.M Operator")

    def test_anthropic_and_gemini_shapes(self):
        anthropic = ProviderAdapter(
            next(p for p in default_providers() if p.id == "anthropic"),
            self.secrets,
            fake_transport_factory([{"content": [{"type": "text", "text": "salam"}]}]))
        self.secrets.set("anthropic", "sk-ant-test")
        self.assertEqual(anthropic.chat(
            [{"role": "system", "content": "s"},
             {"role": "user", "content": "hi"}]).text, "salam")

        gemini = ProviderAdapter(
            next(p for p in default_providers() if p.id == "gemini"),
            self.secrets,
            fake_transport_factory(
                [{"candidates": [{"content": {"parts": [{"text": "dorud"}]}}]}]))
        self.secrets.set("gemini", "AIza-test")
        self.assertEqual(gemini.chat(
            [{"role": "user", "content": "hi"}]).text, "dorud")

    def test_list_models_openai_compatible_and_ollama(self):
        cfg = next(p for p in default_providers() if p.id == "groq")
        self.secrets.set("groq", "gsk-test")
        adapter = ProviderAdapter(cfg, self.secrets, get_transport=lambda u, h: {
            "data": [{"id": "llama-3.3-70b-versatile"}, {"id": "mixtral"}]})
        self.assertEqual(adapter.list_models(),
                         ["llama-3.3-70b-versatile", "mixtral"])

        ollama = ProviderAdapter(
            next(p for p in default_providers() if p.id == "ollama"),
            self.secrets,
            get_transport=lambda u, h: {"models": [{"name": "qwen2.5:7b"}]})
        self.assertEqual(ollama.list_models(), ["qwen2.5:7b"])

    def test_fallback_preserves_context(self):
        settings = Settings()
        settings.active_provider = "openai"
        settings.fallback_order = ["openai", "groq"]
        self.secrets.set("groq", "gsk-test")
        transport = fake_transport_factory(
            [ProviderError("rate limited", rate_limited=True), OPENAI_OK])
        router = ProviderRouter(settings, self.secrets, transport)
        result = router.chat([{"role": "user", "content": "context"}])
        self.assertEqual(result.provider, "groq")
        self.assertEqual(transport.calls[1]["payload"]["messages"][0]["content"],
                         "context")

    def test_redact_keys(self):
        self.assertNotIn("sk-abcdef", redact("key sk-abcdef123456789"))
        self.assertNotIn("AIzaSy", redact("AIzaSy1234567890abcd"))


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.settings = Settings(allowed_dirs=[self.tmp])
        self.pm = PermissionManager(self.settings)

    def test_path_sandbox(self):
        self.assertTrue(self.pm.check_tool(
            "write_file", {"path": str(Path(self.tmp) / "a.txt")}).allowed)
        self.assertFalse(self.pm.check_tool(
            "write_file", {"path": "/etc/passwd"}).allowed)

    def test_destructive_and_privileged_need_approval(self):
        self.assertTrue(self.pm.check_tool(
            "delete_file", {"path": str(Path(self.tmp) / "a.txt")}).needs_approval)
        self.assertTrue(self.pm.check_command(
            "Remove-Item C:\\x -Recurse").needs_approval)
        self.assertTrue(self.pm.check_command(
            "winget install Git.Git").needs_approval)
        self.assertTrue(self.pm.check_command(
            "Disable-NetFirewallRule -All").needs_approval
            or self.pm.check_command("netsh advfirewall set allprofiles off")
            .needs_approval)
        self.assertTrue(self.pm.check_command("Get-Date").allowed)


class PlannerTests(unittest.TestCase):
    def test_local_planner_scenarios(self):
        planner = LocalPlanner()
        plan = planner.plan('Open Notepad and write "hello shayan"')
        self.assertEqual([s["tool"] for s in plan["steps"]],
                         ["open_app", "wait", "focus_window", "type_text", "screenshot",
                          "verify_window_contains"])
        plan = planner.plan("open https://shayanmonavari.ir")
        self.assertEqual(plan["steps"][0]["tool"], "open_url")
        plan = planner.plan('run command "Get-Date"')
        self.assertEqual(plan["steps"][0]["tool"], "run_command")

    def test_parse_model_plan(self):
        steps = parse_plan('```json {"steps":[{"tool":"open_app",'
                           '"args":{"app":"code"}}]} ```')
        self.assertEqual(steps[0]["tool"], "open_app")


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.settings = Settings(allowed_dirs=[self.tmp])
        self.store = Store(Path(self.tmp) / "test.db")
        # No provider reachable -> model planning fails, local planner runs.
        transport = fake_transport_factory([ProviderError("offline")] * 50)
        router = ProviderRouter(self.settings, SecretStore(), transport)
        self.engine = Engine(self.settings, self.store, router,
                             Tools(PermissionManager(self.settings)))

    def run_task(self, instruction):
        task = self.engine.submit(instruction)
        deadline = time.time() + 15
        while task.status not in ("completed", "failed", "cancelled"):
            if time.time() > deadline:
                self.fail(f"task stuck in {task.status}")
            time.sleep(0.05)
        return task

    def test_create_and_verify_file_scenario(self):
        target = str(Path(self.tmp) / "note.txt")
        task = self.run_task(f'create file {target} with "salam donya"')
        self.assertEqual(task.status, "completed")
        self.assertEqual(Path(target).read_text(), "salam donya")
        self.assertTrue(task.report["completed"])

    def test_run_command_scenario(self):
        task = self.run_task('run command "echo operator-ok"')
        self.assertEqual(task.status, "completed")
        self.assertIn("operator-ok", task.steps[0]["result"]["stdout"])

    def test_inspect_project_scenario(self):
        (Path(self.tmp) / "main.py").write_text("# TODO: fix bug\n")
        (Path(self.tmp) / "test_main.py").write_text("def test_x(): pass\n")
        task = self.run_task(f"inspect project {self.tmp}")
        self.assertEqual(task.status, "completed")
        result = task.steps[0]["result"]
        self.assertIn("test_main.py", result["tests"])
        self.assertTrue(any("TODO" in t for t in result["todos"]))

    def test_destructive_requires_approval_then_denied(self):
        target = Path(self.tmp) / "keep.txt"
        target.write_text("keep")
        # Direct tool dispatch must block without approval.
        result = self.engine.tools.dispatch("delete_file", {"path": str(target)})
        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_approval"])
        self.assertTrue(target.exists())

    def test_cancel_and_emergency_stop(self):
        task = self.engine.submit('run command "echo hi"')
        self.engine.cancel(task.id)
        self.engine.emergency_stop()
        deadline = time.time() + 10
        while task.status not in ("completed", "failed", "cancelled"):
            if time.time() > deadline:
                self.fail("cancel did not settle")
            time.sleep(0.05)
        self.assertIn(task.status, ("cancelled", "completed"))

    def test_memory_roundtrip(self):
        self.store.remember("project", "livdub", "path is C:/projects/livdub")
        rows = self.store.recall("project")
        self.assertEqual(rows[0]["key"], "livdub")
        self.assertTrue(self.store.forget("project", "livdub"))


class ServerTests(unittest.TestCase):
    def test_api_requires_token_and_serves_providers(self):
        import urllib.request
        from shm_operator.server import App, serve
        tmp = tempfile.mkdtemp()
        os.environ["SHM_OPERATOR_HOME"] = tmp
        app = App(settings=Settings(allowed_dirs=[tmp]),
                  store=Store(Path(tmp) / "srv.db"))
        server = serve(port=0, open_browser=False, app=app)
        port = server.server_address[1]
        import threading
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with self.assertRaises(Exception):
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/providers",
                                       timeout=5)
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/providers",
                headers={"X-Operator-Token": app.token})
            data = json.loads(urllib.request.urlopen(req, timeout=5).read())
            ids = {p["id"] for p in data["providers"]}
            self.assertIn("openrouter", ids)
            self.assertIn("freellmapi", ids)
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
