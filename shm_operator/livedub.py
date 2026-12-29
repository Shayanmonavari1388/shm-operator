"""Reuse the local models Sh.M LiveDub already installed — same path,
no second download.

LiveDub keeps everything under ``~/.shm-livdub`` (override:
``LIVDUB_HOME``) with models in ``<home>/models`` (override:
``LIVDUB_MODELS``), one folder per model id, an ``installed.json``
index, and the engine programs in ``<models>/bin``. Operator reads that
exact layout read-only: it discovers the installed GGUF language models
(the translation models are instruct LLMs), starts LiveDub's own
``llama-server`` against the model file in place, and talks to it over
loopback. Nothing is copied and nothing is downloaded; if LiveDub or
its models are absent, this module reports that plainly instead of
fetching anything.
"""
from __future__ import annotations

import atexit
import json
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# Model folders LiveDub installs for speech/voice are not chat LLMs;
# only GGUF files are usable here, which already excludes them. A tiny
# GGUF (e.g. a VAD) must not be picked as the planner model either.
MIN_LLM_BYTES = 50 * 1024 * 1024


def livedub_home() -> Path:
    override = os.environ.get("LIVDUB_HOME")
    return Path(override) if override else Path.home() / ".shm-livdub"


def livedub_models_dir() -> Path:
    override = os.environ.get("LIVDUB_MODELS")
    return Path(override) if override else livedub_home() / "models"


def _read_installed(models_dir: Path) -> dict:
    try:
        data = json.loads(
            (models_dir / "installed.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def discover_models(models_dir: Path | None = None) -> list[dict]:
    """Installed LiveDub GGUF language models, largest first.

    Recognition is by the files on disk (like LiveDub's own repair
    pass), so a model counts even if ``installed.json`` is missing or
    stale. Read-only: this never writes into the LiveDub folder.
    """
    root = Path(models_dir) if models_dir else livedub_models_dir()
    if not root.is_dir():
        return []
    installed = _read_installed(root)
    found: dict[str, dict] = {}
    for path in sorted(root.glob("*/*.gguf")):
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size < MIN_LLM_BYTES:
            continue
        model_id = path.parent.name
        entry = installed.get(model_id) if isinstance(
            installed.get(model_id), dict) else {}
        found[str(path)] = {
            "id": model_id,
            "file": path.name,
            "path": str(path),
            "size_bytes": size,
            "installed_at": entry.get("installedAt", ""),
        }
    return sorted(found.values(), key=lambda m: -m["size_bytes"])


def find_llama_server(models_dir: Path | None = None) -> Path | None:
    """LiveDub's own llama-server inside <models>/bin (recursive)."""
    root = Path(models_dir) if models_dir else livedub_models_dir()
    bin_dir = root / "bin"
    names = ("llama-server.exe", "llama-server") if os.name == "nt" \
        else ("llama-server", "llama-server.exe")
    if bin_dir.is_dir():
        for name in names:
            hits = sorted(bin_dir.rglob(name))
            if hits:
                return hits[0]
    return None


def livedub_status(models_dir: Path | None = None) -> dict:
    root = Path(models_dir) if models_dir else livedub_models_dir()
    models = discover_models(root)
    server = find_llama_server(root)
    return {
        "models_dir": str(root),
        "present": root.is_dir(),
        "models": models,
        "llama_server": str(server) if server else "",
        "ready": bool(models and server),
    }


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class LiveDubServer:
    """One warm llama-server over an already-installed LiveDub model.

    Started on first use, reused after that, stopped at exit. The model
    file is opened in place from the LiveDub folder; Operator never
    copies or downloads a model.
    """

    def __init__(self, models_dir: Path | None = None, popen=None,
                 health_check=None, start_timeout: float = 180.0):
        self.models_dir = Path(models_dir) if models_dir else None
        self._popen = popen or subprocess.Popen
        self._health_check = health_check or self._http_health
        self.start_timeout = start_timeout
        self._lock = threading.Lock()
        self._proc = None
        self._port = None
        self._model_path = ""
        atexit.register(self.stop)

    @staticmethod
    def _http_health(port: int) -> bool:
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/health", timeout=2) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def pick_model(self, model_id: str = "") -> dict | None:
        models = discover_models(self.models_dir)
        if not models:
            return None
        if model_id and model_id != "auto":
            for model in models:
                if model_id in (model["id"], model["file"]):
                    return model
            return None
        return models[0]

    def base_url(self, model_id: str = "") -> str:
        """Loopback /v1 base URL of the warm server, starting it if
        needed. Raises RuntimeError with a plain reason when LiveDub
        models or its llama-server are not installed — never downloads.
        """
        model = self.pick_model(model_id)
        if model is None:
            raise RuntimeError(
                "no LiveDub language model found in "
                f"{livedub_models_dir() if not self.models_dir else self.models_dir} "
                "— install models in Sh.M LiveDub first; Operator reuses "
                "them from the same path and downloads nothing")
        with self._lock:
            if self._proc is not None and self._proc.poll() is None \
                    and self._model_path == model["path"] \
                    and self._port and self._health_check(self._port):
                return f"http://127.0.0.1:{self._port}/v1"
            self._stop_locked()
            program = find_llama_server(self.models_dir)
            if program is None:
                raise RuntimeError(
                    "LiveDub llama-server not found under "
                    f"{(self.models_dir or livedub_models_dir()) / 'bin'} "
                    "— run LiveDub setup once (prerequisites); Operator "
                    "downloads nothing itself")
            last_error = ""
            for extra in (["--jinja"], []):
                port = _free_port()
                args = [str(program), "--model", model["path"],
                        "--host", "127.0.0.1", "--port", str(port),
                        "--ctx-size", "8192", *extra]
                env = dict(os.environ)
                lib_dir = str(program.parent)
                if os.name != "nt":
                    key = "DYLD_LIBRARY_PATH" if os.uname().sysname == "Darwin" \
                        else "LD_LIBRARY_PATH"
                    env[key] = lib_dir + (os.pathsep + env[key]
                                          if env.get(key) else "")
                proc = self._popen(
                    args, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, env=env)
                deadline = time.time() + self.start_timeout
                while time.time() < deadline:
                    if proc.poll() is not None:
                        last_error = (f"llama-server exited "
                                      f"({proc.returncode})")
                        break
                    if self._health_check(port):
                        self._proc, self._port = proc, port
                        self._model_path = model["path"]
                        return f"http://127.0.0.1:{port}/v1"
                    time.sleep(0.4)
                else:
                    last_error = "llama-server did not become ready in time"
                try:
                    proc.terminate()
                except Exception:
                    pass
            raise RuntimeError(
                f"could not start LiveDub llama-server: {last_error}")

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        proc, self._proc, self._port, self._model_path = \
            self._proc, None, None, ""
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


_shared: LiveDubServer | None = None
_shared_lock = threading.Lock()


def shared_server() -> LiveDubServer:
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = LiveDubServer()
        return _shared
