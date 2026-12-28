"""Permission management: destructive / install / privileged actions need
explicit approval. External content (web pages, files) is untrusted and can
never grant permission."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .config import Settings

DESTRUCTIVE_TOOLS = {"delete_file", "overwrite_file", "close_app", "kill_process", "close_window"}
INSTALL_TOOLS = {"install_software"}
PRIVILEGED_PATTERNS = [
    r"mimikatz", r"lsass", r"reg\s+save\s+HKLM\\SAM",
    r"vssadmin\s+delete\s+shadows", r"\bbcdedit\b",
    r"net\s+localgroup\s+administrators\s+\S+\s+/add",
    r"\b(useradd|usermod)\b", r"chmod\s+(-R\s+)?777\s+/",
    r"(curl|wget|Invoke-WebRequest|iwr)\b[^|]*\|\s*(sh|bash|iex|Invoke-Expression)",
    r"Invoke-Expression\s*\(?\s*(Invoke-WebRequest|iwr|curl)",
    r"\brunas\b", r"\bnet\s+user\b", r"\bsc\s+(config|delete|stop)\b",
    r"\breg\s+(add|delete)\b", r"\bformat\b", r"\bdiskpart\b",
    r"\bSet-ExecutionPolicy\b", r"\bDisable-\w*(Firewall|Defender|Antivirus)",
    r"\bnetsh\s+advfirewall\s+set.*\boff\b", r"\btakeown\b", r"\bicacls\b.*/grant",
]
DESTRUCTIVE_COMMAND_PATTERNS = [
    r"\bdd\s+.*\bof=/dev/", r"\bmkfs\b", r">\s*/dev/(sd|nvme|hd)",
    r"\brm\s+-rf\b", r"\bRemove-Item\b.*-Recurse", r"\bdel\s+/[sq]\b",
    r"\brmdir\s+/s\b", r"\bClear-Content\b", r">\s*[^|]+$", r"\bshutdown\b",
    r"\bStop-Process\b", r"\btaskkill\b",
]
INSTALL_PATTERNS = [r"\bwinget\s+install\b", r"\bchoco\s+install\b",
                    r"\bmsiexec\b", r"\bpip\s+install\b", r"\bnpm\s+install\s+-g\b"]


@dataclass
class Decision:
    allowed: bool
    needs_approval: bool = False
    reason: str = ""


class PermissionManager:
    def __init__(self, settings: Settings):
        self.settings = settings

    def check_path(self, path: str) -> Decision:
        target = Path(path).expanduser().resolve()
        for allowed in self.settings.allowed_dirs:
            base = Path(allowed).expanduser().resolve()
            if target == base or base in target.parents:
                return Decision(True)
        return Decision(False, reason=f"path outside allowed directories: {target}")

    def check_app(self, app: str) -> Decision:
        name = Path(app).name.lower()
        if any(name == b.lower() or name == Path(b).name.lower()
               for b in self.settings.blocked_apps):
            return Decision(False, reason=f"application is blocked: {app}")
        return Decision(True)

    def check_url(self, url: str) -> Decision:
        if not re.match(r"^https?://[^\s/]+", str(url), re.IGNORECASE):
            return Decision(False, reason=f"only http(s) URLs are allowed: {url}")
        return Decision(True)

    def check_tool(self, tool: str, args: dict) -> Decision:
        if not isinstance(args, dict):
            return Decision(False, reason="tool arguments must be an object")
        if tool in ("open_url", "browser_navigate"):
            url = str(args.get("url", ""))
            if url and "://" in url:
                decision = self.check_url(url)
                if not decision.allowed:
                    return decision
        if tool == "install_software":
            package = str(args.get("package", ""))
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", package):
                return Decision(False, reason=(
                    "invalid package id (letters, digits, dot, dash, "
                    f"underscore, plus only): {package!r}"))
        if tool in ("write_file", "read_file", "create_folder", "delete_file",
                    "overwrite_file", "list_dir", "inspect_project",
                    "verify_file_contains", "open_vscode"):
            path = args.get("path") or args.get("folder") or ""
            if path:
                decision = self.check_path(path)
                if not decision.allowed:
                    return decision
                if tool == "write_file" and Path(path).expanduser().exists():
                    tool = "overwrite_file"
        if tool == "run_command" and args.get("cwd"):
            decision = self.check_path(str(args["cwd"]))
            if not decision.allowed:
                return decision
        if tool in ("open_app", "close_app", "open_vscode"):
            decision = self.check_app(str(args.get("app") or ("code" if tool == "open_vscode" else "")))
            if not decision.allowed:
                return decision
        if tool == "run_command":
            return self.check_command(str(args.get("command", "")))
        if tool in DESTRUCTIVE_TOOLS and self.settings.require_approval_destructive:
            return Decision(False, needs_approval=True,
                            reason=f"{tool} is destructive and needs approval")
        if tool in INSTALL_TOOLS and self.settings.require_approval_install:
            return Decision(False, needs_approval=True,
                            reason="installing software needs approval")
        return Decision(True)

    def check_command(self, command: str) -> Decision:
        for pat in PRIVILEGED_PATTERNS:
            if re.search(pat, command, re.IGNORECASE):
                if self.settings.require_approval_privileged:
                    return Decision(False, needs_approval=True,
                                    reason="privileged command needs approval")
                return Decision(True)
        for pat in INSTALL_PATTERNS:
            if re.search(pat, command, re.IGNORECASE):
                if self.settings.require_approval_install:
                    return Decision(False, needs_approval=True,
                                    reason="installing software needs approval")
                return Decision(True)
        for pat in DESTRUCTIVE_COMMAND_PATTERNS:
            if re.search(pat, command, re.IGNORECASE):
                if self.settings.require_approval_destructive:
                    return Decision(False, needs_approval=True,
                                    reason="destructive command needs approval")
                return Decision(True)
        return Decision(True)
