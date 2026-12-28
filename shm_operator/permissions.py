"""Permission management: destructive / install / privileged actions need
explicit approval. External content (web pages, files) is untrusted and can
never grant permission."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import shlex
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
        if tool == "mcp_call":
            if self.settings.require_approval_privileged:
                return Decision(False, needs_approval=True, reason=(
                    "calling an external MCP tool needs approval"))
            return Decision(True)
        if tool == "delegate_agent":
            if args.get("cwd"):
                decision = self.check_path(str(args["cwd"]))
                if not decision.allowed:
                    return decision
            if self.settings.require_approval_privileged:
                return Decision(False, needs_approval=True, reason=(
                    "delegating to another agent CLI (it can edit files "
                    "and run commands) needs approval"))
            return Decision(True)
        if tool == "run_command" and args.get("cwd"):
            decision = self.check_path(str(args["cwd"]))
            if not decision.allowed:
                return decision
        if tool in ("open_app", "close_app", "open_vscode"):
            decision = self.check_app(str(args.get("app") or ("code" if tool == "open_vscode" else "")))
            if not decision.allowed:
                return decision
        if tool == "open_app":
            app_name = Path(str(args.get("app", ""))).name.lower()
            if app_name in SHELL_APPS and \
                    self.settings.require_approval_privileged:
                return Decision(False, needs_approval=True, reason=(
                    f"launching a shell/interpreter ({app_name}) "
                    "needs approval"))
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
        return validate_command(command, self.settings)


# --- structured command validation ---------------------------------------
# Regexes alone are bypassable (aliases, backticks, caret escapes, encoded
# commands, nested shells). Validation therefore tokenizes the command,
# splits it into segments, normalizes executable names/aliases, decodes
# PowerShell -EncodedCommand payloads recursively, and classifies each
# segment by verb. Anything it cannot parse safely needs approval.
_PS_ALIASES = {
    "ri": "remove-item", "rm": "remove-item", "del": "remove-item",
    "erase": "remove-item", "rd": "remove-item", "rmdir": "remove-item",
    "iex": "invoke-expression", "iwr": "invoke-webrequest",
    "irm": "invoke-restmethod", "curl": "invoke-webrequest",
    "wget": "invoke-webrequest", "saps": "start-process",
    "start": "start-process", "spps": "stop-process",
    "kill": "stop-process", "clc": "clear-content",
    "sc": "set-content", "ac": "add-content", "cp": "copy-item",
    "mv": "move-item", "mi": "move-item", "ren": "rename-item",
    "gci": "get-childitem", "ls": "get-childitem", "dir": "get-childitem",
    "cat": "get-content", "gc": "get-content", "type": "get-content",
    "echo": "write-output", "ps": "get-process", "gps": "get-process",
}
_DESTRUCTIVE_VERBS = {
    "remove-item", "clear-content", "stop-process", "taskkill",
    "shutdown", "restart-computer", "stop-computer", "format",
    "format-volume", "clear-disk", "initialize-disk", "diskpart",
    "mkfs", "dd", "shred", "cipher", "sdelete", "del", "erase",
}
_PRIVILEGED_VERBS = {
    "mimikatz", "bcdedit", "runas", "takeown", "icacls", "reg",
    "regedit", "net", "netsh", "sc.exe", "vssadmin", "wmic",
    "set-executionpolicy", "disable-windowsoptionalfeature",
    "useradd", "usermod", "passwd", "visudo", "set-mppreference",
    "add-mppreference", "dism", "sfc", "chkdsk",
}
_INSTALL_VERBS = {"winget", "choco", "scoop", "msiexec", "pip", "pip3",
                  "npm", "yarn", "pnpm", "apt", "apt-get", "dnf", "yum",
                  "brew", "gem", "cargo"}
_SHELL_VERBS = {"powershell", "pwsh", "cmd", "command", "bash", "sh",
                "zsh", "wscript", "cscript", "mshta", "rundll32",
                "regsvr32", "python", "pythonw", "python3", "node",
                "perl", "ruby", "php"}
_DOWNLOAD_VERBS = {"invoke-webrequest", "invoke-restmethod", "curl",
                   "wget", "certutil", "bitsadmin", "aria2c",
                   "start-bitstransfer"}
# Apps that are themselves shells/interpreters: launching one is a
# privileged action, not a plain "open app".
SHELL_APPS = {v + ".exe" for v in _SHELL_VERBS} | {
    "powershell", "pwsh", "cmd", "wscript", "cscript", "mshta",
    "rundll32", "regsvr32", "regedit", "regedit.exe", "python",
    "pythonw", "node", "conhost", "conhost.exe", "windowsterminal",
    "wt", "wt.exe"}


def approval_fingerprint(tool: str, args: dict) -> str:
    """Bind an approval to the exact tool + arguments it was shown for."""
    payload = json.dumps({"tool": tool, "args": args}, sort_keys=True,
                         ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _normalize_command(command: str) -> str:
    # Strip PowerShell backtick escapes and cmd caret escapes used to
    # disguise verbs (Rem`ove-Item, d^el), and %VAR% indirection markers.
    out = command.replace("`", "").replace("^", "")
    out = re.sub(r"%([A-Za-z_][A-Za-z0-9_]*)%", r"\1", out)
    out = re.sub(r"\$env:([A-Za-z_][A-Za-z0-9_]*)", r"\1", out,
                 flags=re.IGNORECASE)
    return out


def _segments(command: str) -> list[str]:
    parts, buf, quote = [], [], None
    i = 0
    while i < len(command):
        ch = command[i]
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch in ";|\n" or command[i:i + 2] in ("&&", "||"):
            parts.append("".join(buf)); buf = []
            i += 1 if command[i:i + 2] in ("&&", "||") else 0
        else:
            buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _tokens(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=False)
    except ValueError:
        return segment.split()


def _verb(token: str) -> str:
    name = token.strip("\"'").replace("\\", "/").rsplit("/", 1)[-1]
    name = name.lower()
    if name.endswith((".exe", ".bat", ".cmd", ".ps1", ".com")):
        name = name.rsplit(".", 1)[0]
    return _PS_ALIASES.get(name, name)


def _decoded_payloads(command: str) -> list[str]:
    """PowerShell -EncodedCommand/-enc base64 (UTF-16LE) payloads."""
    out = []
    for match in re.finditer(
            r"(?i)-(?:encodedcommand|enc|e)\s+([A-Za-z0-9+/=]{16,})",
            command):
        try:
            raw = base64.b64decode(match.group(1), validate=False)
            out.append(raw.decode("utf-16-le", errors="ignore"))
            out.append(raw.decode("utf-8", errors="ignore"))
        except Exception:
            out.append("")  # undecodable encoded command: still flag it
    return out


def validate_command(command: str, settings: Settings,
                     _depth: int = 0) -> Decision:
    command = str(command or "")
    if not command.strip():
        return Decision(False, reason="empty command")
    if _depth > 3:
        return Decision(False, needs_approval=True,
                        reason="deeply nested command needs approval")
    normalized = _normalize_command(command)
    lowered = normalized.lower()

    def need(kind: str, reason: str) -> Decision:
        flag = {"privileged": settings.require_approval_privileged,
                "install": settings.require_approval_install,
                "destructive": settings.require_approval_destructive}[kind]
        if flag:
            return Decision(False, needs_approval=True, reason=reason)
        return Decision(True)

    # Encoded payloads are validated recursively; the wrapper itself is
    # privileged because its content is opaque at a glance.
    payloads = _decoded_payloads(normalized)
    if payloads:
        for payload in payloads:
            if payload.strip():
                inner = validate_command(payload, settings, _depth + 1)
                if not inner.allowed:
                    return inner
        return need("privileged",
                    "encoded command (-EncodedCommand) needs approval")
    # Download-and-execute in any spelling.
    if re.search(r"(invoke-expression|iex)\b", lowered) or \
            re.search(r"\|\s*(sh|bash|zsh|iex|invoke-expression|python\d?|node)\b",
                      lowered):
        return need("privileged",
                    "download-and-execute / Invoke-Expression needs approval")
    if re.search(r"(disable|stop|set)-\w*(firewall|defender|antivirus|"
                 r"mppreference)", lowered) or \
            re.search(r"netsh\s+advfirewall.*\boff\b", lowered) or \
            "lsass" in lowered or "mimikatz" in lowered:
        return need("privileged",
                    "security-control change needs approval")
    # Redirection that overwrites a file is destructive; >> appends and
    # 2>&1 / > $null are not.
    for match in re.finditer(r"(?<![>0-9&])>(?!>)([^|&;]+)", normalized):
        target = match.group(1).strip().strip("\"'").lower()
        if target and target not in ("$null", "nul", "/dev/null") and \
                not target.startswith("&"):
            return need("destructive",
                        "output redirection overwriting a file needs approval")
    if re.search(r">\s*/dev/(sd|nvme|hd)", lowered) or \
            re.search(r"\bdd\b[^|]*\bof=/dev/", lowered):
        return need("destructive", "raw disk write needs approval")

    segments = _segments(normalized)
    verbs = []
    for segment in segments:
        tokens = _tokens(segment)
        # Skip leading call operators / env assignments / sudo.
        while tokens and (tokens[0] in ("&", ".", "call", "sudo", "doas")
                          or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*",
                                          tokens[0])):
            if tokens[0] in ("sudo", "doas"):
                return need("privileged", "sudo needs approval")
            tokens = tokens[1:]
        if not tokens:
            continue
        verb = _verb(tokens[0])
        verbs.append(verb)
        args_text = " ".join(tokens[1:]).lower()
        if verb in _SHELL_VERBS:
            # Nested shell/interpreter: validate its inline payload when
            # present, and always treat the nesting itself as privileged
            # unless it is a plain script file with no inline code.
            inline = re.search(
                r"(?i)(?:-command|-c|/c|/k|-file)\s+(.+)$", segment)
            if inline and verb in ("powershell", "pwsh", "cmd", "bash",
                                   "sh", "zsh"):
                inner = validate_command(
                    inline.group(1).strip("\"'"), settings, _depth + 1)
                if not inner.allowed:
                    return inner
            return need("privileged",
                        f"nested shell/interpreter ({verb}) needs approval")
        if verb in _DESTRUCTIVE_VERBS:
            if verb == "dd" and "of=" not in args_text:
                pass
            elif verb in ("del", "erase", "remove-item") and not re.search(
                    r"(-recurse|-force|/s|/q|/f|-r\b|-rf\b)", args_text) \
                    and _depth == 0 and len(segments) == 1:
                # Single explicit file delete still needs approval: the
                # agent must not delete user files unasked.
                return need("destructive", f"{verb} needs approval")
            else:
                return need("destructive", f"{verb} needs approval")
        if verb in _PRIVILEGED_VERBS or verb.startswith("disable-"):
            return need("privileged", f"{verb} needs approval")
        if verb in _INSTALL_VERBS and re.search(
                r"\b(install|add|/i|-i)\b", args_text):
            return need("install", "installing software needs approval")
        if verb == "start-process" and re.search(
                r"(-verb\s+runas|powershell|pwsh|cmd|mshta|wscript|"
                r"cscript|rundll32)", args_text):
            return need("privileged",
                        "starting a shell/elevated process needs approval")
        if verb in _DOWNLOAD_VERBS and re.search(
                r"(-outfile|-o\s|/transfer|downloadfile|downloadstring|-urlcache)",
                args_text):
            return need("privileged",
                        "downloading a file from the network needs approval")
    # Legacy pattern net for anything the structured pass did not classify.
    for pat in PRIVILEGED_PATTERNS:
        if re.search(pat, normalized, re.IGNORECASE):
            return need("privileged", "privileged command needs approval")
    for pat in INSTALL_PATTERNS:
        if re.search(pat, normalized, re.IGNORECASE):
            return need("install", "installing software needs approval")
    for pat in DESTRUCTIVE_COMMAND_PATTERNS:
        if pat == r">\s*[^|]+$":
            continue  # handled structurally above (append/null exempt)
        if re.search(pat, normalized, re.IGNORECASE):
            return need("destructive", "destructive command needs approval")
    return Decision(True)
