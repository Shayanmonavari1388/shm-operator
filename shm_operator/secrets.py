"""Secret storage: Windows Credential Manager on Windows, env fallback elsewhere.

API keys are never written to logs or settings files. On non-Windows systems
keys are read from environment variables; storing is refused with a clear
message instead of silently writing plaintext.
"""
from __future__ import annotations

import os
import re
import sys

_SERVICE = "ShM-Operator"


_PATTERNS = [
    # PEM private keys (whole block).
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
    # Provider key shapes (OpenAI/OpenRouter/Anthropic/Groq/xAI/Google/
    # GitHub/AWS/Slack/HuggingFace/Perplexity/OAuth access tokens).
    r"sk-(?:ant-|or-|proj-)?[A-Za-z0-9_\-]{8,}",
    r"AIza[A-Za-z0-9_\-]{10,}",
    r"ya29\.[A-Za-z0-9_\-]+",
    r"gsk_[A-Za-z0-9_\-]{8,}",
    r"xai-[A-Za-z0-9_\-]{8,}",
    r"pplx-[A-Za-z0-9_\-]{8,}",
    r"hf_[A-Za-z0-9]{16,}",
    r"xox[baprs]-[A-Za-z0-9\-]{10,}",
    r"gh[pousr]_[A-Za-z0-9]{16,}",
    r"github_pat_[A-Za-z0-9_]{16,}",
    r"AKIA[A-Z0-9]{16}",
    # JWTs.
    r"eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{4,}",
    # Authorization headers / bearer & basic credentials.
    r"(?i)(authorization\s*[:=]\s*)(?:bearer|basic|token)\s+\S+",
    r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}",
    # key=value, key: value, "key": "value", 'key' = 'value' (JSON/env/CLI).
    r"(?i)([\"']?(?:api[_-]?key|x-api-key|x-goog-api-key|authorization|"
    r"password|passwd|secret|client[_-]?secret|access[_-]?token|"
    r"refresh[_-]?token|auth[_-]?token|token)[\"']?\s*[:=]\s*)"
    r"(?:\"[^\"]*\"|'[^']*'|\S+)",
    # CLI flags: --api-key VALUE / --token=VALUE.
    r"(?i)(--(?:api[-_]?key|token|password|secret)(?:=|\s+))\S+",
    # Credentials embedded in URLs: scheme://user:pass@host and ?key=...
    r"(?i)(://[^/@\s:]+:)[^/@\s]+(@)",
    r"(?i)([?&](?:key|api_key|access_token|token|password)=)[^&\s\"']+",
]
_COMPILED = [re.compile(p, re.DOTALL) for p in _PATTERNS]


def redact(text) -> str:
    """Remove anything that looks like a secret before it is logged,
    persisted, exported or shown. Applied to every persistent sink."""
    out = "" if text is None else str(text)
    for pat in _COMPILED:
        out = pat.sub(lambda m: (m.group(1) + "[redacted]" +
                                 (m.group(2) if m.lastindex and
                                  m.lastindex > 1 and m.group(2) else ""))
                      if m.lastindex else "[redacted]", out)
    return out


_SENSITIVE_KEY = re.compile(
    r"(?i)(api[_-]?key|authorization|password|passwd|secret|token|"
    r"credential|private[_-]?key)")


def deep_redact(value):
    """Redact secrets in nested dicts/lists; sensitive dict keys lose
    their whole value regardless of shape."""
    if isinstance(value, dict):
        return {k: ("[redacted]" if _SENSITIVE_KEY.search(str(k))
                    else deep_redact(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [deep_redact(v) for v in value]
    if isinstance(value, str):
        return redact(value)
    return value


class SecretStore:
    def __init__(self):
        self._memory: dict[str, str] = {}

    def get(self, provider_id: str, env_name: str = "") -> str:
        if provider_id in self._memory:
            return self._memory[provider_id]
        if sys.platform == "win32":
            value = _win_cred_read(f"{_SERVICE}/{provider_id}")
            if value:
                return value
        if env_name:
            return os.environ.get(env_name, "")
        return ""

    def set(self, provider_id: str, value: str) -> str:
        """Store a key. Returns where it was stored."""
        if sys.platform == "win32" and _win_cred_write(f"{_SERVICE}/{provider_id}", value):
            return "windows-credential-manager"
        # Session-only memory; never plaintext on disk.
        self._memory[provider_id] = value
        return "session-memory (set the provider env var for persistence)"

    def delete(self, provider_id: str) -> None:
        self._memory.pop(provider_id, None)
        if sys.platform == "win32":
            _win_cred_delete(f"{_SERVICE}/{provider_id}")


# --- Windows Credential Manager via ctypes (CredWriteW/CredReadW) ---
def _win_cred_write(target: str, secret: str) -> bool:  # pragma: no cover - Windows only
    try:
        import ctypes
        from ctypes import wintypes

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
                ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR),
            ]

        blob = secret.encode("utf-16-le")
        buf = (ctypes.c_byte * len(blob)).from_buffer_copy(blob)
        cred = CREDENTIAL()
        cred.Type = 1  # CRED_TYPE_GENERIC
        cred.TargetName = target
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = buf
        cred.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = "Sh.M Operator"
        return bool(ctypes.windll.advapi32.CredWriteW(ctypes.byref(cred), 0))
    except Exception:
        return False


def _win_cred_read(target: str) -> str:  # pragma: no cover - Windows only
    try:
        import ctypes
        from ctypes import wintypes

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
                ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR),
            ]

        ptr = ctypes.POINTER(CREDENTIAL)()
        if not ctypes.windll.advapi32.CredReadW(target, 1, 0, ctypes.byref(ptr)):
            return ""
        cred = ptr.contents
        raw = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
        ctypes.windll.advapi32.CredFree(ptr)
        return raw.decode("utf-16-le", errors="ignore")
    except Exception:
        return ""


def _win_cred_delete(target: str) -> None:  # pragma: no cover - Windows only
    try:
        import ctypes
        ctypes.windll.advapi32.CredDeleteW(target, 1, 0)
    except Exception:
        pass
