"""Model Context Protocol (MCP) client — global AI ecosystem integration.

Operator connects to any MCP server over stdio (the transport Claude Code,
Codex, Muse, Hermes, OpenClaw and the wider ecosystem speak), lists its
tools/resources/prompts and calls tools through the same permission and
approval gate as native tools. Servers are configured in settings:

    "mcp_servers": {
      "filesystem": {"command": "npx",
                     "args": ["-y", "@modelcontextprotocol/server-filesystem",
                              "C:/Users/me/Documents"]},
      "github": {"command": "docker", "args": ["run", "-i", "--rm",
                 "ghcr.io/github/github-mcp-server"],
                 "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": "..."}}
    }

Environment values in settings may reference the process environment with
${VAR} so secrets need not be written to settings.json. Server output is
untrusted data. Each call spawns the server, performs the MCP initialize
handshake (protocol 2025-03-26, falling back gracefully), runs one
request and shuts it down — no long-lived child processes to leak.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading

PROTOCOL_VERSION = "2025-03-26"


class MCPError(RuntimeError):
    pass


def _expand_env(env: dict) -> dict:
    out = {}
    for key, value in (env or {}).items():
        out[str(key)] = re.sub(
            r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}",
            lambda m: os.environ.get(m.group(1), ""), str(value))
    return out


class MCPClient:
    def __init__(self, name: str, config: dict):
        self.name = name
        self.command = str(config.get("command", "")).strip()
        self.args = [str(a) for a in config.get("args", [])]
        self.env = _expand_env(config.get("env", {}))
        self.cwd = config.get("cwd") or None
        if not self.command:
            raise MCPError(f"MCP server {name!r} has no command")

    def _request(self, method: str, params: dict | None = None,
                 timeout: float = 60, cancel_event=None):
        env = {**os.environ, **self.env}
        try:
            proc = subprocess.Popen(
                [self.command, *self.args], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                errors="replace", env=env, cwd=self.cwd)
        except OSError as exc:
            raise MCPError(f"cannot start MCP server {self.name!r} "
                           f"({self.command}): {exc}") from exc

        def send(payload: dict) -> None:
            proc.stdin.write(json.dumps(payload) + "\n")
            proc.stdin.flush()

        result: dict = {}
        error: list[str] = []

        def reader() -> None:
            try:
                send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {
                          "protocolVersion": PROTOCOL_VERSION,
                          "capabilities": {},
                          "clientInfo": {"name": "Sh.M Operator",
                                         "version": "0.1.1"}}})
                pending = {1: "initialize", 2: method}
                sent_request = False
                for line in proc.stdout:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue  # server banner/log noise, not JSON-RPC
                    if msg.get("id") == 1 and not sent_request:
                        if "error" in msg:
                            error.append(str(msg["error"]))
                            return
                        send({"jsonrpc": "2.0",
                              "method": "notifications/initialized"})
                        send({"jsonrpc": "2.0", "id": 2, "method": method,
                              "params": params or {}})
                        sent_request = True
                    elif msg.get("id") == 2:
                        if "error" in msg:
                            error.append(str(msg["error"]))
                        else:
                            result.update(msg.get("result") or {})
                        return
            except (OSError, ValueError) as exc:
                error.append(str(exc))

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive() or (cancel_event is not None
                                 and cancel_event.is_set()):
            proc.kill()
            raise MCPError(f"MCP server {self.name!r} timed out or was "
                           "cancelled")
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        if error:
            raise MCPError(f"MCP server {self.name!r}: {error[0][:500]}")
        return result

    def list_tools(self, timeout: float = 60, cancel_event=None) -> list[dict]:
        result = self._request("tools/list", {}, timeout, cancel_event)
        return result.get("tools", [])

    def call_tool(self, tool: str, arguments: dict,
                  timeout: float = 300, cancel_event=None) -> dict:
        return self._request(
            "tools/call", {"name": tool, "arguments": arguments or {}},
            timeout, cancel_event)

    def list_resources(self, timeout: float = 60,
                       cancel_event=None) -> list[dict]:
        result = self._request("resources/list", {}, timeout, cancel_event)
        return result.get("resources", [])

    def list_prompts(self, timeout: float = 60,
                     cancel_event=None) -> list[dict]:
        result = self._request("prompts/list", {}, timeout, cancel_event)
        return result.get("prompts", [])


def mcp_clients(settings) -> dict[str, MCPClient]:
    servers = getattr(settings, "mcp_servers", {}) or {}
    clients = {}
    if isinstance(servers, dict):
        for name, config in servers.items():
            if isinstance(config, dict):
                try:
                    clients[str(name)] = MCPClient(str(name), config)
                except MCPError:
                    continue
    return clients
