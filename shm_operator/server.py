"""Local desktop interface server.

Binds to 127.0.0.1 only and requires a per-launch token, so other programs
or websites cannot drive the agent. The UI is a single self-contained page
(no external requests).
"""
from __future__ import annotations

import json
import secrets as pysecrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from .config import MODEL_ROLES, ConfigStore, ProviderConfig, Settings
from .computer import Computer
from .computer_use import ComputerUseRuntime
from .engine import Engine
from .livedub import livedub_status
from .memory import Store
from .permissions import PermissionManager
from .providers import ProviderError, ProviderRouter, make_grounding
from .secrets import SecretStore
from .tools import Tools

UI_PATH = Path(__file__).resolve().parent.parent / "ui" / "index.html"
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


class App:
    def __init__(self, settings: Settings | None = None, store: Store | None = None):
        self.config_store = ConfigStore()
        self.settings = settings or self.config_store.load()
        self.store = store or Store()
        self.secrets = SecretStore()
        self.router = ProviderRouter(self.settings, self.secrets)
        self.runtime = ComputerUseRuntime()
        self._wire_grounding()
        tools = Tools(PermissionManager(self.settings), runtime=self.runtime,
                      store=self.store)
        self.engine = Engine(self.settings, self.store, self.router, tools)
        self.computer = Computer()
        self.token = pysecrets.token_urlsafe(24)

    def _wire_grounding(self) -> None:
        """Visual grounding uses the vision-role model; it is attached
        only when the user enabled vision or assigned a vision model."""
        if self.settings.vision_enabled or \
                self.settings.role_assignment("vision"):
            self.runtime.set_grounding(make_grounding(self.router))
        else:
            self.runtime.set_grounding(None)

    def save_settings(self) -> None:
        self.settings.sanitize()
        self.config_store.save(self.settings)
        self.router.settings = self.settings
        self.engine.settings = self.settings
        self.engine.tools.permissions.settings = self.settings
        self._wire_grounding()


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):  # keep console clean, audit log instead
            pass

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "connect-src 'self'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data) -> None:
            self._send(code, json.dumps(data, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")

        def _authorized(self, query: dict | None = None) -> bool:
            # Header only. Tokens in query strings leak into history,
            # logs and Referer headers and are never accepted.
            token = self.headers.get("X-Operator-Token") or ""
            return bool(token) and pysecrets.compare_digest(token, app.token)

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            hostname = host.rsplit(":", 1)[0] if host.count(":") == 1 \
                else host
            return hostname in ("127.0.0.1", "localhost", "[::1]")

        def _origin_ok(self) -> bool:
            """Block cross-site requests from local websites (CSRF /
            DNS-rebinding style attacks on the loopback API)."""
            origin = self.headers.get("Origin")
            if origin:
                parsed = urlparse(origin)
                return parsed.scheme == "http" and \
                    (parsed.hostname or "").lower() in \
                    ("127.0.0.1", "localhost", "::1")
            site = (self.headers.get("Sec-Fetch-Site") or "").lower()
            if site and site not in ("same-origin", "same-site", "none"):
                return False
            return True

        def _body(self) -> dict:
            raw_length = self.headers.get("Content-Length")
            try:
                length = int(raw_length or 0)
            except ValueError:
                return {"_error": "invalid Content-Length"}
            if length < 0:
                return {"_error": "invalid Content-Length"}
            if not length:
                return {}
            if length > 1_000_000:
                self.close_connection = True
                return {"_error": "request body too large"}
            ctype = (self.headers.get("Content-Type") or "").lower()
            if "application/json" not in ctype:
                self.close_connection = True
                return {"_error": "Content-Type must be application/json"}
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return {"_error": "invalid JSON body"}
            return data if isinstance(data, dict) else \
                {"_error": "body must be an object"}

        def do_GET(self):
            if not self._host_ok():
                return self._json(403, {"error": "forbidden host"})
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if parsed.path in ("/icon.png", "/favicon.ico",
                               "/apple-touch-icon.png"):
                name = "icon.ico" if parsed.path.endswith(".ico") \
                    else "icon-256.png"
                icon = ASSETS_DIR / name
                if icon.exists():
                    ctype = "image/x-icon" if name.endswith(".ico") \
                        else "image/png"
                    self._send(200, icon.read_bytes(), ctype)
                    return
                return self._json(404, {"error": "icon not found"})
            if parsed.path in ("/", "/index.html"):
                if not self._origin_ok():
                    return self._json(403, {"error": "forbidden origin"})
                html = UI_PATH.read_text(encoding="utf-8") \
                    if UI_PATH.exists() else "<h1>Sh.M Operator</h1>"
                # Token is injected into the page served on loopback with
                # a valid Host; it never travels in a URL. Cross-origin
                # pages cannot read this response (no CORS headers).
                html = html.replace("__OPERATOR_TOKEN__", app.token)
                self._send(200, html.encode(), "text/html; charset=utf-8")
                return
            if parsed.path in ("/.well-known/agent-card.json",
                               "/.well-known/agent.json"):
                # A2A-style agent card: other agents (OpenClaw, Hermes,
                # Muse, Codex, Claude Code) can discover Operator.
                # No secrets; the API itself still requires the token.
                return self._json(200, {
                    "name": "Sh.M Operator",
                    "description": "Universal AI computer agent by "
                                   "Shayan Monavari (Sh.M): operates the "
                                   "Windows desktop, files, browser and "
                                   "shell with approval-gated safety.",
                    "version": __version__,
                    "provider": {"organization": "Sh.M",
                                 "url": "https://shm.shayanmonavari.ir"},
                    "capabilities": {"streaming": False,
                                     "computerUse": True, "mcpClient": True,
                                     "openAICompatible": True},
                    "defaultInputModes": ["text/plain"],
                    "defaultOutputModes": ["text/plain"],
                    "skills": [
                        {"id": "computer-use", "name": "Windows computer use",
                         "description": "Observe and operate the desktop "
                                        "via UI Automation"},
                        {"id": "coding", "name": "Coding workflows",
                         "description": "Inspect projects, edit files, run "
                                        "tests, delegate to agent CLIs"},
                        {"id": "mcp", "name": "MCP ecosystem",
                         "description": "Call tools on configured MCP "
                                        "servers"}],
                    "endpoints": {"openaiCompatible": "/v1",
                                  "api": "/api"}})
            if not self._origin_ok():
                return self._json(403, {"error": "forbidden origin"})
            # OpenAI-compatible surface also accepts Bearer auth so other
            # agents/tools can connect with a standard client.
            bearer = self.headers.get("Authorization") or ""
            if bearer.startswith("Bearer "):
                self.headers.replace_header(
                    "X-Operator-Token", bearer[7:].strip()) \
                    if "X-Operator-Token" in self.headers else \
                    self.headers.add_header("X-Operator-Token",
                                            bearer[7:].strip())
            if not self._authorized(query):
                return self._json(401, {"error": "unauthorized"})
            route = parsed.path
            if route == "/v1/models":
                return self._json(200, {"object": "list", "data": [
                    {"id": "shm-operator", "object": "model",
                     "owned_by": "Sh.M"},
                    {"id": "shm-operator-task", "object": "model",
                     "owned_by": "Sh.M"}]})
            if route == "/api/ecosystem":
                from .mcp import mcp_clients
                return self._json(200, {
                    "providers": [c.id for c in app.settings.providers],
                    "mcp_servers": sorted(mcp_clients(app.settings)),
                    "agent_clis": ["claude", "codex", "muse"],
                    "openai_compatible_endpoint": "/v1",
                    "agent_card": "/.well-known/agent-card.json"})
            if route == "/api/status":
                active = app.engine.active_task()
                cfg = app.settings.provider(app.settings.active_provider)
                return self._json(200, {
                    "version": __version__, "active_task": active,
                    "provider": app.settings.active_provider,
                    "provider_configured":
                        app.router.has_configured_provider(),
                    "livedub": livedub_status(),
                    "model": cfg.model if cfg else "",
                    "system": app.computer.system_info(),
                    "queue": app.engine.queue_snapshot(),
                    "emergency_stopped": app.runtime.stopped,
                    "language": app.settings.language,
                    "window": app.computer.active_window()})
            if route == "/api/tasks":
                live = [t.public() for t in app.engine.tasks.values()]
                live_ids = {t["id"] for t in live}
                history = [t for t in app.store.tasks() if t["id"] not in live_ids]
                return self._json(200, {"tasks": live + history})
            if route.startswith("/api/tasks/"):
                task = app.engine.tasks.get(route.rsplit("/", 1)[-1])
                if task:
                    return self._json(200, task.public())
                return self._json(404, {"error": "task not found"})
            if route == "/api/providers":
                out = []
                for cfg in app.settings.providers:
                    item = {**cfg.__dict__, "capabilities": cfg.capabilities(),
                            "has_key": bool(app.secrets.get(cfg.id, cfg.api_key_env))
                            or cfg.kind in ("ollama", "livedub")}
                    out.append(item)
                return self._json(200, {
                    "providers": out,
                    "active": app.settings.active_provider,
                    "fallback_order": app.settings.fallback_order,
                    "role_assignments": app.settings.role_assignments,
                    "roles": list(MODEL_ROLES)})
            if route == "/api/memory":
                return self._json(200, {"memory": app.store.recall(),
                                        "stats": app.store.stats()})
            if route == "/api/memory/export":
                return self._json(200, app.store.export_memory())
            if route == "/api/audit":
                return self._json(200, {"audit": app.store.audit_log()})
            if route == "/api/settings":
                data = app.settings.to_dict()
                return self._json(200, data)
            if route == "/api/screenshot":
                result = app.computer.screenshot()
                return self._json(200 if result.get("ok") else 500, result)
            if route == "/api/windows":
                return self._json(200, app.computer.list_windows())
            if route == "/api/chat":
                return self._json(200, {"messages": app.store.chat_history()})
            if route == "/api/computer":
                obs = app.runtime.observe(tree=False)
                return self._json(200, {
                    "backends": app.runtime.backends_status(),
                    "emergency_stopped": app.runtime.stopped,
                    "active_window": obs.active_window.to_dict()
                    if obs.active_window else None,
                    "windows": [w.to_dict() for w in obs.windows],
                    "screen": obs.screen.to_dict(),
                    "error": obs.error})
            return self._json(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok():
                return self._json(403, {"error": "forbidden host"})
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if not self._origin_ok():
                return self._json(403, {"error": "forbidden origin"})
            bearer = self.headers.get("Authorization") or ""
            if bearer.startswith("Bearer ") and \
                    not self.headers.get("X-Operator-Token"):
                self.headers.add_header("X-Operator-Token",
                                        bearer[7:].strip())
            if not self._authorized(query):
                return self._json(401, {"error": "unauthorized"})
            body = self._body()
            if body.get("_error"):
                return self._json(400, {"error": body["_error"]})
            route = parsed.path
            try:
                if route == "/v1/chat/completions":
                    # Inbound OpenAI-compatible endpoint: Hermes, OpenClaw,
                    # Muse, Codex, Claude Code or any OpenAI client can
                    # talk to Operator. Model "shm-operator-task" submits
                    # a real computer task; anything else is chat.
                    messages = body.get("messages")
                    if not isinstance(messages, list) or not messages:
                        return self._json(400, {"error": {
                            "message": "messages is required",
                            "type": "invalid_request_error"}})
                    text = ""
                    for message in reversed(messages):
                        if isinstance(message, dict) and \
                                message.get("role") == "user":
                            content = message.get("content", "")
                            text = content if isinstance(content, str) else \
                                " ".join(str(part.get("text", ""))
                                         for part in content
                                         if isinstance(part, dict))
                            break
                    if not text.strip():
                        return self._json(400, {"error": {
                            "message": "a user message is required",
                            "type": "invalid_request_error"}})
                    model = str(body.get("model") or "shm-operator")
                    if model == "shm-operator-task":
                        task = app.engine.submit(text)
                        reply = (f"Task {task.id} submitted "
                                 f"(status: {task.status}). Poll "
                                 f"/api/tasks/{task.id} for the verified "
                                 "report.")
                    else:
                        reply = app.engine.chat(text)["reply"]
                    return self._json(200, {
                        "id": "chatcmpl-shm-operator",
                        "object": "chat.completion",
                        "model": model,
                        "choices": [{"index": 0, "message": {
                            "role": "assistant", "content": reply},
                            "finish_reason": "stop"}]})
                if route == "/api/chat":
                    message = str(body.get("message", "")).strip()
                    if not message:
                        return self._json(400, {"error": "message is required"})
                    return self._json(200, app.engine.chat(
                        message, body.get("provider") or None,
                        body.get("model") or None))
                if route == "/api/chat/clear":
                    app.store.clear_chat()
                    return self._json(200, {"ok": True})
                if route == "/api/computer/observe":
                    obs = app.runtime.observe(
                        screenshot=bool(body.get("screenshot")),
                        tree=True,
                        window_title=body.get("window_title") or None)
                    return self._json(200, obs.to_dict(
                        include_screenshot=bool(body.get("screenshot"))))
                if route == "/api/tasks":
                    instruction = str(body.get("instruction", "")).strip()
                    if not instruction:
                        return self._json(400, {"error": "instruction is required"})
                    task = app.engine.submit(
                        instruction, body.get("provider") or None,
                        body.get("model") or None)
                    return self._json(202, task.public())
                if route.startswith("/api/tasks/"):
                    parts = route.strip("/").split("/")
                    task_id, action = parts[2], parts[3] if len(parts) > 3 else ""
                    actions = {
                        "cancel": lambda: app.engine.cancel(task_id),
                        "pause": lambda: app.engine.pause(task_id),
                        "resume": lambda: app.engine.resume(task_id),
                        "approve": lambda: app.engine.approve(
                            task_id, bool(body.get("approved", True)),
                            str(body.get("fingerprint") or "") or None),
                        "resume-checkpoint": lambda: bool(
                            app.engine.resume_interrupted(task_id)),
                    }
                    if action in actions:
                        return self._json(200, {"ok": actions[action]()})
                    return self._json(404, {"error": "unknown action"})
                if route == "/api/emergency-stop":
                    app.engine.emergency_stop()
                    return self._json(200, {"ok": True})
                if route == "/api/providers":
                    cfg = ProviderConfig(**{k: body[k] for k in
                                            ProviderConfig.__dataclass_fields__
                                            if k in body})
                    app.settings.add_provider(cfg)
                    if body.get("api_key"):
                        where = app.secrets.set(cfg.id, str(body["api_key"]))
                    else:
                        where = ""
                    app.save_settings()
                    return self._json(200, {"ok": True, "key_stored": where})
                if route == "/api/providers/active":
                    pid = str(body.get("provider", ""))
                    if not app.settings.provider(pid):
                        return self._json(400, {"error": "unknown provider"})
                    app.settings.active_provider = pid
                    if body.get("model"):
                        app.settings.provider(pid).model = str(body["model"])
                    app.save_settings()
                    return self._json(200, {"ok": True})
                if route == "/api/providers/delete":
                    ok = app.settings.remove_provider(str(body.get("provider", "")))
                    app.secrets.delete(str(body.get("provider", "")))
                    app.save_settings()
                    return self._json(200, {"ok": ok})
                if route == "/api/providers/models":
                    pid = str(body.get("provider") or app.settings.active_provider)
                    detailed = app.router.adapter(pid).list_models_detailed()
                    return self._json(200, {
                        "provider": pid,
                        "models": [m["id"] for m in detailed],
                        "detailed": detailed})
                if route == "/api/providers/model":
                    # Set a provider's model (manual ID allowed) without
                    # making it the active provider.
                    pid = str(body.get("provider", ""))
                    cfg = app.settings.provider(pid)
                    model = str(body.get("model", "")).strip()
                    if cfg is None:
                        return self._json(400, {"error": "unknown provider"})
                    if not model:
                        return self._json(400, {"error": "model is required"})
                    cfg.model = model
                    for flag, key in (("supports_vision", "vision"),
                                      ("supports_tools", "tools"),
                                      ("supports_streaming", "streaming"),
                                      ("supports_text", "text")):
                        if key in body:
                            setattr(cfg, flag, bool(body[key]))
                    app.save_settings()
                    return self._json(200, {"ok": True, "provider": pid,
                                            "model": model})
                if route == "/api/providers/roles":
                    assignments = body.get("role_assignments") or {}
                    if not isinstance(assignments, dict):
                        return self._json(400, {"error": "role_assignments must be an object"})
                    for role, raw in assignments.items():
                        if isinstance(raw, dict):
                            app.settings.set_role_assignment(
                                str(role), str(raw.get("provider") or ""),
                                str(raw.get("model") or ""))
                        else:
                            app.settings.set_role_assignment(str(role), "")
                    app.save_settings()
                    return self._json(200, {
                        "ok": True,
                        "role_assignments": app.settings.role_assignments})
                if route == "/api/providers/fallback":
                    order = [str(x) for x in body.get("order", [])]
                    known = {c.id for c in app.settings.providers}
                    app.settings.fallback_order = [x for x in order if x in known]
                    app.save_settings()
                    return self._json(200, {"ok": True,
                                            "order": app.settings.fallback_order})
                if route == "/api/providers/test":
                    pid = str(body.get("provider") or app.settings.active_provider)
                    return self._json(200, app.router.adapter(pid)
                                      .test_connection(body.get("model") or None))
                if route == "/api/memory":
                    app.store.remember(str(body.get("scope", "user")),
                                       str(body["key"]), str(body["value"]))
                    return self._json(200, {"ok": True})
                if route == "/api/memory/import":
                    return self._json(200, {"ok": True, "imported":
                        app.store.import_memory(body)})
                if route == "/api/memory/clear":
                    return self._json(200, {"ok": True, "deleted":
                        app.store.clear_memory(body.get("scope") or None)})
                if route == "/api/memory/delete":
                    ok = app.store.forget(str(body.get("scope", "user")),
                                          str(body["key"]))
                    return self._json(200, {"ok": ok})
                if route == "/api/settings":
                    for key, value in body.items():
                        if key not in Settings.__dataclass_fields__ or \
                                key == "providers":
                            continue
                        if key in ("allowed_dirs", "blocked_apps",
                                   "fallback_order") and not (
                                isinstance(value, list) and all(
                                    isinstance(v, str) for v in value)):
                            return self._json(400, {
                                "error": f"{key} must be a list of strings"})
                        if key.startswith("require_approval") and not \
                                isinstance(value, bool):
                            return self._json(400, {
                                "error": f"{key} must be a boolean"})
                        setattr(app.settings, key, value)
                    app.save_settings()
                    return self._json(200, {"ok": True})
            except ProviderError as exc:
                return self._json(502, {"ok": False, "error": str(exc)})
            except (KeyError, TypeError, ValueError) as exc:
                return self._json(400, {"ok": False, "error": str(exc)})
            return self._json(404, {"error": "not found"})

    return Handler


def serve(port: int = 8748, open_browser: bool = True,
          app: App | None = None, quiet: bool = False) -> ThreadingHTTPServer:
    app = app or App()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    if not quiet:
        # Server/terminal mode only. The desktop app (desktop.py) runs
        # quiet: no console, no URL or token ever printed.
        print(f"Sh.M Operator {__version__} — {url}")
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    return server
