"""LiveDub installed models are reused from the same path, no download."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shm_operator.config import Settings
from shm_operator.livedub import (LiveDubServer, discover_models,
                                   find_llama_server, livedub_status)
from shm_operator.providers import ProviderRouter
from shm_operator.secrets import SecretStore


def make_livedub(root: Path, with_index=True, with_bin=True):
    models = root / "models"
    qwen = models / "qwen2.5-1.5b-instruct-q4"
    qwen.mkdir(parents=True)
    (qwen / "Qwen2.5-1.5B-Instruct-Q4_K_M.gguf").write_bytes(
        b"\0" * (60 * 1024 * 1024))
    tiny = models / "tinyasr-en-fa"
    tiny.mkdir()
    (tiny / "model.onnx").write_bytes(b"\0" * 1024)
    if with_index:
        (models / "installed.json").write_text(json.dumps({
            "qwen2.5-1.5b-instruct-q4": {
                "file": "Qwen2.5-1.5B-Instruct-Q4_K_M.gguf",
                "installedAt": "2026-12-28T00:00:00Z"}}))
    if with_bin:
        bin_dir = models / "bin" / "llama"
        bin_dir.mkdir(parents=True)
        name = "llama-server.exe" if os.name == "nt" else "llama-server"
        (bin_dir / name).write_bytes(b"fake")
    return models


class FakeProc:
    def __init__(self):
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.returncode = -9


class LiveDubDiscoveryTests(unittest.TestCase):
    def test_discovers_installed_gguf_same_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = make_livedub(Path(tmp))
            found = discover_models(models)
            self.assertEqual([m["id"] for m in found],
                             ["qwen2.5-1.5b-instruct-q4"])
            self.assertTrue(found[0]["path"].startswith(str(models)))
            self.assertTrue(livedub_status(models)["ready"])
            self.assertIsNotNone(find_llama_server(models))

    def test_recognised_without_installed_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = make_livedub(Path(tmp), with_index=False)
            self.assertEqual(len(discover_models(models)), 1)

    def test_missing_livedub_is_plain_not_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = livedub_status(Path(tmp) / "nope")
            self.assertFalse(status["ready"])
            self.assertEqual(status["models"], [])

    def test_server_starts_in_place_and_is_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = make_livedub(Path(tmp))
            calls = []

            def fake_popen(args, **kw):
                calls.append(args)
                return FakeProc()

            server = LiveDubServer(models, popen=fake_popen,
                                   health_check=lambda port: True)
            url1 = server.base_url("auto")
            url2 = server.base_url("auto")
            self.assertEqual(url1, url2)
            self.assertEqual(len(calls), 1)  # warm, started once
            args = calls[0]
            model_arg = args[args.index("--model") + 1]
            # Same path LiveDub installed it in; nothing copied.
            self.assertTrue(model_arg.startswith(str(models)))
            self.assertTrue(Path(model_arg).exists())
            server.stop()

    def test_no_model_no_download_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = LiveDubServer(Path(tmp) / "models",
                                   health_check=lambda port: True)
            with self.assertRaises(RuntimeError) as ctx:
                server.base_url("auto")
            self.assertIn("downloads nothing", str(ctx.exception))


class LiveDubProviderTests(unittest.TestCase):
    def test_preset_is_default_local_provider(self):
        settings = Settings()
        cfg = settings.provider("livedub")
        self.assertIsNotNone(cfg)
        self.assertEqual(cfg.kind, "livedub")
        self.assertEqual(cfg.validate(), [])
        self.assertEqual(settings.active_provider, "livedub")
        self.assertEqual(settings.fallback_order[0], "livedub")

    def test_old_settings_gain_livedub_preset(self):
        settings = Settings.from_dict({"providers": [
            {"id": "ollama", "name": "Ollama", "kind": "ollama",
             "base_url": "http://127.0.0.1:11434", "model": "qwen2.5:7b"}],
            "fallback_order": ["ollama"]})
        self.assertIsNotNone(settings.provider("livedub"))
        self.assertIn("livedub", settings.fallback_order)

    def test_chat_uses_installed_model_via_warm_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = make_livedub(Path(tmp))
            server = LiveDubServer(models, popen=lambda a, **k: FakeProc(),
                                   health_check=lambda port: True)
            seen = {}

            def transport(url, payload, headers):
                seen["url"], seen["payload"] = url, payload
                return {"choices": [{"message": {"content": "سلام"}}]}

            router = ProviderRouter(Settings(), SecretStore(),
                                    transport=transport,
                                    livedub_server=server)
            result = router.chat([{"role": "user", "content": "سلام"}],
                                 provider_id="livedub")
            self.assertEqual(result.text, "سلام")
            self.assertEqual(result.provider, "livedub")
            self.assertEqual(result.model, "qwen2.5-1.5b-instruct-q4")
            self.assertTrue(seen["url"].endswith("/v1/chat/completions"))
            self.assertEqual(seen["payload"]["model"],
                             "qwen2.5-1.5b-instruct-q4")
            server.stop()

    def test_model_list_comes_from_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = make_livedub(Path(tmp))
            with mock.patch.dict(os.environ,
                                 {"LIVDUB_MODELS": str(models)}):
                router = ProviderRouter(Settings(), SecretStore())
                listed = router.adapter("livedub").list_models()
            self.assertEqual(listed, ["qwen2.5-1.5b-instruct-q4"])

    def test_router_skips_livedub_when_not_installed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ,
                                 {"LIVDUB_MODELS": str(Path(tmp) / "none")}):
                router = ProviderRouter(Settings(), SecretStore())
                errors = []
                cfg = router.settings.provider("livedub")
                self.assertFalse(router._usable(cfg, [], None, errors))
                self.assertIn("downloads nothing", errors[0])
                self.assertFalse(router.has_configured_provider())


if __name__ == "__main__":
    unittest.main()
