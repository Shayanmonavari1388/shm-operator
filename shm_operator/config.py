"""Configuration and provider registry for Sh.M Operator."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

PROVIDER_KINDS = {"openai", "anthropic", "gemini", "ollama", "livedub",
                  "openai-compatible", "responses", "anthropic-compatible"}
PROVIDER_CATEGORIES = {"provider", "aggregator", "local", "custom"}
MODEL_ROLES = ("planning", "execution", "coding", "vision", "verification")
# Headers that carry credentials must never land in settings.json; keys live
# in Windows Credential Manager / env vars only.
_SENSITIVE_HEADERS = {"authorization", "x-api-key", "api-key", "cookie",
                      "x-goog-api-key", "proxy-authorization"}

APP_NAME = "Sh.M Operator"
BRAND = "Sh.M"


def data_dir() -> Path:
    override = os.environ.get("SHM_OPERATOR_HOME")
    if override:
        return Path(override)
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "ShM-Operator"


@dataclass
class ProviderConfig:
    id: str
    name: str
    kind: str  # openai | anthropic | gemini | ollama | openai-compatible
    base_url: str
    model: str
    api_key_env: str = ""
    enabled: bool = True
    supports_tools: bool = True
    supports_vision: bool = False
    supports_text: bool = True
    supports_streaming: bool = True
    context_tokens: int = 128000
    category: str = "provider"  # provider | aggregator | local | custom
    extra_headers: dict = field(default_factory=dict)
    notes: str = ""

    def __post_init__(self):
        self.id = str(self.id).strip()
        self.name = str(self.name).strip() or self.id
        self.kind = str(self.kind).strip().lower()
        self.base_url = str(self.base_url).strip().rstrip("/")
        self.model = str(self.model).strip()
        self.api_key_env = str(self.api_key_env or "").strip()
        self.category = str(self.category or "provider").strip().lower()
        if self.category not in PROVIDER_CATEGORIES:
            self.category = "custom"
        for flag in ("enabled", "supports_tools", "supports_vision",
                     "supports_text", "supports_streaming"):
            setattr(self, flag, bool(getattr(self, flag)))
        try:
            self.context_tokens = max(1024, int(self.context_tokens))
        except (TypeError, ValueError):
            self.context_tokens = 128000
        headers = self.extra_headers if isinstance(self.extra_headers, dict) else {}
        self.extra_headers = {
            str(k): str(v) for k, v in headers.items()
            if str(k).strip().lower() not in _SENSITIVE_HEADERS}

    def validate(self) -> list[str]:
        errors = []
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", self.id):
            errors.append("provider id must be 1-64 chars: letters, digits, "
                          "dot, dash or underscore")
        if self.kind not in PROVIDER_KINDS:
            errors.append(f"unknown provider kind: {self.kind!r} "
                          f"(use one of {sorted(PROVIDER_KINDS)})")
        parsed = urlparse(self.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            errors.append("base_url must be a full http(s) URL, "
                          "e.g. https://api.example.com/v1")
        if parsed.username or parsed.password:
            errors.append("base_url must not embed credentials; store the "
                          "key in Model Manager instead")
        host = (parsed.hostname or "").lower()
        loopback = host in ("localhost", "127.0.0.1", "::1") or \
            host.endswith(".local")
        if parsed.scheme == "http" and not loopback:
            errors.append("base_url must use https for non-local providers "
                          "(http would send the API key in plaintext)")
        if not self.model:
            errors.append("model id is required (pick from the live list or "
                          "type a model ID manually)")
        if self.api_key_env and not re.fullmatch(r"[A-Z_][A-Z0-9_]*",
                                                  self.api_key_env):
            errors.append("api_key_env must be an environment variable name "
                          "like MY_API_KEY")
        return errors

    def capabilities(self) -> dict:
        return {
            "text": self.supports_text,
            "tools": self.supports_tools,
            "vision": self.supports_vision,
            "streaming": self.supports_streaming,
            "context_tokens": self.context_tokens,
            "local": self.kind in ("ollama", "livedub")
                     or self.category == "local",
            "aggregator": self.category == "aggregator",
        }


def default_providers() -> list[ProviderConfig]:
    """Built-in catalog. The Provider Manager is unlimited: users can add,
    edit or remove any number of providers, including any OpenAI-compatible
    endpoint (LM Studio, vLLM, llama.cpp server, LiteLLM, gateways, ...)."""
    return [
        # --- Aggregators (one key, many models, built-in failover) ---
        ProviderConfig("openrouter", "OpenRouter", "openai-compatible",
                       "https://openrouter.ai/api/v1", "openrouter/auto",
                       "OPENROUTER_API_KEY", supports_vision=True,
                       category="aggregator",
                       extra_headers={"HTTP-Referer": "https://shayanmonavari.ir",
                                      "X-Title": "Sh.M Operator"},
                       notes="Aggregator: hundreds of models behind one key."),
        ProviderConfig("freellmapi", "FreeLLMAPI", "openai-compatible",
                       "http://localhost:3001/v1", "auto",
                       "FREELLMAPI_API_KEY", supports_vision=True,
                       category="aggregator",
                       notes="Local aggregator over free tiers; run FreeLLMAPI "
                             "locally and use its unified key."),
        # --- Direct providers ---
        ProviderConfig("openai", "OpenAI", "openai", "https://api.openai.com/v1",
                       "gpt-4o-mini", "OPENAI_API_KEY", supports_vision=True),
        ProviderConfig("anthropic", "Anthropic Claude", "anthropic",
                       "https://api.anthropic.com/v1", "claude-sonnet-4-5",
                       "ANTHROPIC_API_KEY", supports_vision=True, context_tokens=200000),
        ProviderConfig("gemini", "Google AI Studio (Gemini)", "gemini",
                       "https://generativelanguage.googleapis.com/v1beta",
                       "gemini-2.5-flash", "GEMINI_API_KEY", supports_vision=True,
                       context_tokens=1000000),
        ProviderConfig("groq", "Groq", "openai-compatible",
                       "https://api.groq.com/openai/v1",
                       "llama-3.3-70b-versatile", "GROQ_API_KEY"),
        ProviderConfig("together", "Together AI", "openai-compatible",
                       "https://api.together.xyz/v1",
                       "meta-llama/Llama-3.3-70B-Instruct-Turbo", "TOGETHER_API_KEY"),
        ProviderConfig("fireworks", "Fireworks AI", "openai-compatible",
                       "https://api.fireworks.ai/inference/v1",
                       "accounts/fireworks/models/llama-v3p3-70b-instruct",
                       "FIREWORKS_API_KEY"),
        ProviderConfig("deepseek", "DeepSeek", "openai-compatible",
                       "https://api.deepseek.com/v1", "deepseek-chat", "DEEPSEEK_API_KEY"),
        ProviderConfig("qwen", "Qwen (DashScope)", "openai-compatible",
                       "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
                       "qwen-plus", "DASHSCOPE_API_KEY"),
        # --- Local ---
        ProviderConfig("livedub", "LiveDub local models (no download)",
                       "livedub", "http://127.0.0.1:0/v1", "auto", "",
                       category="local", supports_tools=False,
                       context_tokens=8192,
                       notes="Reuses the GGUF language models Sh.M "
                             "LiveDub already installed in "
                             "~/.shm-livdub/models, served in place by "
                             "LiveDub's own llama-server. Same path, "
                             "no copy, no download. Model 'auto' picks "
                             "the largest installed model; or type a "
                             "LiveDub model id from the live list."),
        ProviderConfig("ollama", "Ollama (local)", "ollama", "http://127.0.0.1:11434",
                       "qwen2.5:7b", "", category="local", context_tokens=32768,
                       notes="Fully local; no key, no cloud."),
        # --- Agent platforms / coding agents ---
        ProviderConfig("claude", "Claude (Anthropic)", "anthropic",
                       "https://api.anthropic.com/v1", "claude-sonnet-4-5",
                       "ANTHROPIC_API_KEY", supports_vision=True,
                       context_tokens=200000,
                       notes="Claude models via the Anthropic Messages API. "
                             "Claude Code CLI can also be delegated to "
                             "with the delegate_agent tool."),
        ProviderConfig("codex", "Codex (OpenAI)", "responses",
                       "https://api.openai.com/v1", "gpt-5.3-codex",
                       "OPENAI_API_KEY", supports_vision=True,
                       notes="Codex coding models via the OpenAI API; pick "
                             "the current model from the live list. Codex "
                             "CLI can also be delegated to with the "
                             "delegate_agent tool."),
        ProviderConfig("muse", "Muse (Meta Model API)", "openai-compatible",
                       "https://api.meta.ai/v1", "muse-spark-1.3",
                       "MODEL_API_KEY", supports_vision=True,
                       context_tokens=1048576,
                       notes="Meta Muse Spark via the Model API "
                             "(OpenAI-compatible). Muse Code CLI can also "
                             "be delegated to with delegate_agent."),
        ProviderConfig("hermes", "Hermes (Nous Portal)", "openai-compatible",
                       "https://inference-api.nousresearch.com/v1",
                       "Hermes-4-70B", "NOUS_API_KEY",
                       context_tokens=131072,
                       notes="Nous Research Hermes models via Nous Portal "
                             "(OpenAI-compatible); also on OpenRouter as "
                             "nousresearch/hermes-4-405b."),
        ProviderConfig("openclaw", "OpenClaw (local gateway)",
                       "openai-compatible", "http://127.0.0.1:18789/v1",
                       "openclaw", "OPENCLAW_GATEWAY_TOKEN",
                       category="local",
                       notes="Self-hosted OpenClaw agent gateway. Enable "
                             "gateway.http.endpoints.chatCompletions in "
                             "OpenClaw config; model field routes to an "
                             "agent (openclaw, openclaw/<agentId>). Keep "
                             "the gateway on loopback/private network."),
        # --- More market providers (all OpenAI-compatible) ---
        ProviderConfig("xai", "xAI Grok", "openai-compatible",
                       "https://api.x.ai/v1", "grok-4", "XAI_API_KEY",
                       supports_vision=True),
        ProviderConfig("mistral", "Mistral AI", "openai-compatible",
                       "https://api.mistral.ai/v1", "mistral-large-latest",
                       "MISTRAL_API_KEY", supports_vision=True),
        ProviderConfig("cohere", "Cohere", "openai-compatible",
                       "https://api.cohere.com/compatibility/v1",
                       "command-a-03-2025", "COHERE_API_KEY"),
        ProviderConfig("perplexity", "Perplexity", "openai-compatible",
                       "https://api.perplexity.ai", "sonar-pro",
                       "PERPLEXITY_API_KEY"),
        ProviderConfig("cerebras", "Cerebras", "openai-compatible",
                       "https://api.cerebras.ai/v1", "llama-3.3-70b",
                       "CEREBRAS_API_KEY"),
        ProviderConfig("sambanova", "SambaNova", "openai-compatible",
                       "https://api.sambanova.ai/v1",
                       "Meta-Llama-3.3-70B-Instruct", "SAMBANOVA_API_KEY"),
        ProviderConfig("nvidia", "NVIDIA NIM", "openai-compatible",
                       "https://integrate.api.nvidia.com/v1",
                       "meta/llama-3.3-70b-instruct", "NVIDIA_API_KEY"),
        ProviderConfig("huggingface", "Hugging Face Router",
                       "openai-compatible",
                       "https://router.huggingface.co/v1",
                       "meta-llama/Llama-3.3-70B-Instruct", "HF_TOKEN",
                       category="aggregator"),
        ProviderConfig("github-models", "GitHub Models", "openai-compatible",
                       "https://models.github.ai/inference",
                       "openai/gpt-4o-mini", "GITHUB_TOKEN",
                       category="aggregator", supports_vision=True),
        ProviderConfig("moonshot", "Moonshot Kimi", "openai-compatible",
                       "https://api.moonshot.ai/v1", "kimi-k2-0711-preview",
                       "MOONSHOT_API_KEY"),
        ProviderConfig("zai", "Z.AI GLM", "openai-compatible",
                       "https://api.z.ai/api/paas/v4", "glm-4.6",
                       "ZAI_API_KEY"),
        ProviderConfig("minimax", "MiniMax", "openai-compatible",
                       "https://api.minimax.io/v1", "MiniMax-M2",
                       "MINIMAX_API_KEY"),
        ProviderConfig("deepinfra", "DeepInfra", "openai-compatible",
                       "https://api.deepinfra.com/v1/openai",
                       "meta-llama/Llama-3.3-70B-Instruct",
                       "DEEPINFRA_API_KEY", category="aggregator"),
        ProviderConfig("siliconflow", "SiliconFlow", "openai-compatible",
                       "https://api.siliconflow.com/v1",
                       "deepseek-ai/DeepSeek-V3", "SILICONFLOW_API_KEY",
                       category="aggregator"),
        ProviderConfig("nebius", "Nebius Token Factory", "openai-compatible",
                       "https://api.tokenfactory.nebius.com/v1",
                       "meta-llama/Llama-3.3-70B-Instruct",
                       "NEBIUS_API_KEY", category="aggregator"),
        ProviderConfig("ai21", "AI21 Labs", "openai-compatible",
                       "https://api.ai21.com/studio/v1", "jamba-large",
                       "AI21_API_KEY"),
        ProviderConfig("ollama-cloud", "Ollama Cloud", "openai-compatible",
                       "https://ollama.com/v1", "gpt-oss:120b",
                       "OLLAMA_API_KEY", category="aggregator"),
        ProviderConfig("lmstudio", "LM Studio (local)", "openai-compatible",
                       "http://127.0.0.1:1234/v1", "local-model", "",
                       category="local"),
        ProviderConfig("llamacpp", "llama.cpp server (local)",
                       "openai-compatible", "http://127.0.0.1:8080/v1",
                       "local-model", "", category="local"),
        ProviderConfig("vllm", "vLLM (local)", "openai-compatible",
                       "http://127.0.0.1:8000/v1", "local-model", "",
                       category="local"),
        ProviderConfig("litellm", "LiteLLM proxy (local)",
                       "openai-compatible", "http://127.0.0.1:4000/v1",
                       "gpt-4o-mini", "LITELLM_API_KEY", category="local"),
        ProviderConfig("muse-responses", "Muse (Meta, Responses API)",
                       "responses", "https://api.meta.ai/v1",
                       "muse-spark-1.3", "MODEL_API_KEY",
                       supports_vision=True, context_tokens=1048576,
                       notes="Meta Model API via the OpenAI Responses API."),
        ProviderConfig("anthropic-compatible",
                       "Custom Anthropic-compatible", "anthropic-compatible",
                       "https://api.anthropic.com/v1", "claude-sonnet-4-5",
                       "ANTHROPIC_API_KEY", supports_vision=True,
                       category="custom",
                       notes="Any Anthropic Messages-compatible endpoint "
                             "(gateways, Bedrock/Vertex proxies, LiteLLM)."),
        ProviderConfig("custom", "Custom OpenAI-compatible", "openai-compatible",
                       "http://127.0.0.1:1234/v1", "local-model", "",
                       enabled=False, category="custom",
                       notes="Template for LM Studio, vLLM, llama.cpp, LiteLLM "
                             "or any OpenAI-compatible endpoint. Edit freely; "
                             "add as many custom providers as you want."),
    ]

@dataclass
class Settings:
    providers: list[ProviderConfig] = field(default_factory=default_providers)
    active_provider: str = "livedub"
    fallback_order: list[str] = field(
        default_factory=lambda: ["livedub", "freellmapi", "openrouter",
                                 "ollama", "groq",
                                 "gemini", "openai", "anthropic", "deepseek",
                                 "together", "fireworks", "qwen"])
    allowed_dirs: list[str] = field(default_factory=lambda: [str(Path.home())])
    blocked_apps: list[str] = field(default_factory=list)
    require_approval_destructive: bool = True
    require_approval_install: bool = True
    require_approval_privileged: bool = True
    max_iterations: int = 25
    task_timeout_seconds: int = 1800
    screenshot_interval_seconds: float = 2.0
    vision_enabled: bool = False
    start_on_login: bool = False
    log_level: str = "INFO"
    language: str = "en"  # en | fa (UI language / direction)
    # Per-role model assignment: {"planning": {"provider": id, "model": id},
    # "execution": ..., "coding": ..., "vision": ..., "verification": ...}
    # Empty role = use the active provider/model.
    role_assignments: dict = field(default_factory=dict)
    max_retries: int = 2            # same-provider retries on 429/5xx
    retry_base_seconds: float = 1.0
    approval_timeout_seconds: int = 3600
    # MCP servers (stdio): {name: {command, args, env, cwd}} — connects
    # Operator to the global MCP ecosystem (Claude Code, Codex, Muse,
    # Hermes, OpenClaw and any MCP server).
    mcp_servers: dict = field(default_factory=dict)

    def provider(self, provider_id: str) -> ProviderConfig | None:
        return next((p for p in self.providers if p.id == provider_id), None)

    def role_assignment(self, role: str | None) -> dict:
        if not role:
            return {}
        raw = self.role_assignments.get(role) if isinstance(
            self.role_assignments, dict) else None
        if not isinstance(raw, dict) or not raw.get("provider"):
            return {}
        if self.provider(str(raw["provider"])) is None:
            return {}
        return {"provider": str(raw["provider"]),
                "model": str(raw.get("model") or "")}

    def set_role_assignment(self, role: str, provider_id: str,
                            model: str = "") -> None:
        if role not in MODEL_ROLES:
            raise ValueError(f"unknown model role: {role!r} "
                             f"(use one of {list(MODEL_ROLES)})")
        if not provider_id:
            self.role_assignments.pop(role, None)
            return
        if self.provider(provider_id) is None:
            raise ValueError(f"unknown provider for role {role}: {provider_id}")
        self.role_assignments[role] = {"provider": provider_id,
                                       "model": str(model or "").strip()}

    def add_provider(self, cfg: ProviderConfig) -> None:
        errors = cfg.validate()
        if errors:
            raise ValueError("; ".join(errors))
        existing = self.provider(cfg.id)
        if existing:
            self.providers[self.providers.index(existing)] = cfg
        else:
            self.providers.append(cfg)
        if cfg.id not in self.fallback_order:
            self.fallback_order.append(cfg.id)

    def remove_provider(self, provider_id: str) -> bool:
        cfg = self.provider(provider_id)
        if cfg is None:
            return False
        self.providers.remove(cfg)
        self.fallback_order = [p for p in self.fallback_order if p != provider_id]
        if self.active_provider == provider_id and self.providers:
            self.active_provider = self.providers[0].id
        self.role_assignments = {
            role: raw for role, raw in self.role_assignments.items()
            if not (isinstance(raw, dict)
                    and raw.get("provider") == provider_id)}
        return True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict) -> "Settings":
        raw = dict(raw or {})
        providers = []
        for item in raw.pop("providers", []) or []:
            if isinstance(item, dict):
                known_p = {f for f in ProviderConfig.__dataclass_fields__}
                providers.append(ProviderConfig(
                    **{k: v for k, v in item.items() if k in known_p}))
        known = {f for f in cls.__dataclass_fields__} - {"providers"}
        settings = cls(providers=providers or default_providers(),
                       **{k: v for k, v in raw.items() if k in known})
        if settings.provider("livedub") is None:
            preset = next(p for p in default_providers()
                          if p.id == "livedub")
            settings.providers.insert(0, preset)
            if "livedub" not in settings.fallback_order:
                settings.fallback_order.insert(0, "livedub")
        settings.sanitize()
        return settings

    def sanitize(self) -> "Settings":
        """Coerce/clamp every field; settings come from disk and from the
        local API, so a wrong type must never widen permissions (e.g.
        allowed_dirs as a string would iterate character by character)."""
        def str_list(value):
            if isinstance(value, (list, tuple)):
                return [str(v) for v in value if str(v).strip()]
            return []
        self.allowed_dirs = str_list(self.allowed_dirs) or [str(Path.home())]
        self.blocked_apps = str_list(self.blocked_apps)
        known_ids = {p.id for p in self.providers}
        self.fallback_order = [p for p in str_list(self.fallback_order)
                               if p in known_ids]
        if self.active_provider not in known_ids and self.providers:
            self.active_provider = self.providers[0].id
        for flag in ("require_approval_destructive", "require_approval_install",
                     "require_approval_privileged", "vision_enabled",
                     "start_on_login"):
            setattr(self, flag, bool(getattr(self, flag)))
        def clamp_int(value, low, high, default):
            try:
                return max(low, min(high, int(value)))
            except (TypeError, ValueError):
                return default
        self.max_iterations = clamp_int(self.max_iterations, 1, 200, 25)
        self.task_timeout_seconds = clamp_int(
            self.task_timeout_seconds, 10, 86400, 1800)
        self.max_retries = clamp_int(self.max_retries, 0, 5, 2)
        self.approval_timeout_seconds = clamp_int(
            self.approval_timeout_seconds, 30, 86400, 3600)
        try:
            self.retry_base_seconds = max(
                0.0, min(30.0, float(self.retry_base_seconds)))
        except (TypeError, ValueError):
            self.retry_base_seconds = 1.0
        try:
            self.screenshot_interval_seconds = max(
                0.2, min(60.0, float(self.screenshot_interval_seconds)))
        except (TypeError, ValueError):
            self.screenshot_interval_seconds = 2.0
        self.language = "fa" if str(self.language).lower().startswith("fa") else "en"
        roles = {}
        if isinstance(self.role_assignments, dict):
            for role, raw in self.role_assignments.items():
                if role in MODEL_ROLES and isinstance(raw, dict) \
                        and raw.get("provider") in known_ids:
                    roles[role] = {"provider": str(raw["provider"]),
                                   "model": str(raw.get("model") or "")}
        self.role_assignments = roles
        servers = {}
        if isinstance(self.mcp_servers, dict):
            for name, cfg in list(self.mcp_servers.items())[:64]:
                if isinstance(cfg, dict) and str(cfg.get("command", "")).strip():
                    servers[str(name)[:64]] = {
                        "command": str(cfg["command"])[:512],
                        "args": [str(a)[:1024] for a in cfg.get("args", [])
                                 if isinstance(a, (str, int, float))][:64]
                        if isinstance(cfg.get("args", []), list) else [],
                        "env": {str(k)[:128]: str(v)[:1024] for k, v in
                                (cfg.get("env") or {}).items()}
                        if isinstance(cfg.get("env"), dict) else {},
                        "cwd": str(cfg["cwd"])[:1024] if cfg.get("cwd") else "",
                    }
        self.mcp_servers = servers
        return self


class ConfigStore:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "settings.json")

    def load(self) -> Settings:
        if self.path.exists():
            try:
                return Settings.from_dict(json.loads(self.path.read_text(encoding="utf-8")))
            except (ValueError, TypeError):
                pass
        return Settings()

    def save(self, settings: Settings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(settings.to_dict(), indent=2, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(self.path)
