# Changelog

All notable changes to **Sh.M Operator** by Shayan Monavari (Sh.M) are
documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-12-28

### Added

- **Real desktop application window.** Launching Sh.M Operator now opens
  its own GUI window (Edge WebView2 on Windows, WKWebView on macOS via
  pywebview; Chromium/Edge app-mode window on Linux) — no terminal, no
  browser tab, no URL or token printed. The Windows build is a GUI
  executable (`console=False`) with the product icon and taskbar
  identity; terminal commands moved to the companion
  `ShM-Operator-CLI.exe`. Closing the window stops the local server
  (asking first while a task runs); a second launch reuses the running
  instance; `--browser` and `--server` keep the old modes explicitly.
- **Local work with no provider.** With no API key configured, planning
  goes to the expanded local planner first — no network attempt, no
  "planning failed". Natural Persian and English instructions are
  recognized: open/close apps («ماشین حساب رو باز کن»), Notepad writing
  («نوت‌پد رو باز کن و بنویس سلام»), sites («گوگل رو باز کن»),
  screenshots, window lists, files/folders, commands
  («دستور ipconfig رو اجرا کن»), clipboard, memory, greetings and help.
  Chat answers locally too, the UI shows "local · no provider key"
  instead of a phantom provider, and unrecognized instructions get
  friendly bilingual guidance with examples instead of a raw provider
  error.
- **LiveDub local models reused, no download.** Operator discovers the
  GGUF language models Sh.M LiveDub already installed in
  `~/.shm-livdub/models` (same path, read-only, recognised from the
  files even without `installed.json`) and serves the largest one in
  place with LiveDub's own `llama-server` from `<models>/bin` as the
  default local provider (`livedub`, model `auto`). Chat and free-form
  planning work offline with no copy and no second download; known
  local requests still run instantly through the local planner. When
  LiveDub or its models are absent the provider is skipped with a plain
  reason — Operator downloads nothing.

- Professional Windows installer (Inno Setup): FA/EN license and welcome
  pages, per-user install without admin rights, desktop shortcut on by
  default, optional start-with-Windows, Start-menu shortcuts,
  `ShM.Operator` AppUserModelID, uninstaller, version info.
- Universal Linux x86_64 builds: `ShM-Operator-x86_64.AppImage` and
  `ShM-Operator-linux-x86_64.tar.gz` (binary + `.desktop` + hicolor icon +
  per-user `install.sh`).
- macOS build script producing `ShM-Operator-macos.zip`
  (untested/unsigned until verified on a real Mac).
- Release pipeline: stripped release tree (comments/docstrings removed,
  smoke-tested) via `scripts/obfuscate_release.py`; repository source
  stays readable.
- Product icon set (`assets/icon.svg`, `icon.png`, `icon-256.png`,
  multi-size `icon.ico`) and `scripts/make_icons.py` to regenerate it.
- Bilingual README (English + Persian), product page in `docs/`
  (GitHub Pages), CONTRIBUTING, SECURITY, issue/PR templates, CI
  (Windows + Linux) and tag-driven Release workflow.

## [0.1.1] - 2026-12-28

### Security (full audit remediation — docs/AUDIT-2026-12-28.md)
- Header-only API auth (no query-string tokens), Origin/Sec-Fetch and
  strict Host checks, CSP/security headers, body size/type validation.
- Structured command validation: aliases, obfuscation, encoded
  commands and nested shells need approval; shell apps gated.
- Schema-only tool dispatch, delete_file refuses directories, symlink
  revalidation, comprehensive secret redaction on every output path.
- Approval bound to exact tool+args fingerprint, single-use; durable
  per-step checkpoints with safe resume; cancel/emergency-stop kills
  running commands and interrupts typing/waits.
- Local planner preserves exact user casing/Unicode (EN + FA).

### Global AI ecosystem & compatibility
- Presets for Claude, Codex (Responses API), Muse (Meta Model API),
  Hermes (Nous Portal), OpenClaw gateway, xAI, Mistral, Cohere,
  Perplexity, Cerebras, SambaNova, NVIDIA NIM, Hugging Face, GitHub
  Models, Kimi, GLM, MiniMax and more, plus unlimited custom
  OpenAI/Anthropic-compatible endpoints; Responses API adapter.
- delegate_agent tool: Claude Code, Muse and Muse Code CLIs
  (approval-gated) — Muse can do real work on Windows via Operator.
- MCP client (stdio): mcp_list_tools / mcp_list_resources / mcp_call.
- Inbound OpenAI-compatible /v1 endpoint and A2A agent card so other
  agents can connect to Operator.

## [0.1.0] - 2026-12-28

### Added

- Universal AI computer agent for Windows: natural-language tasks,
  planning, desktop operation, verification, failure recovery and honest
  reporting.
- Computer Use Runtime: live desktop observation, Windows UI Automation
  first, Win32 input next, vision-model screenshot grounding only when
  accessibility is insufficient, Playwright for browser work, visible
  STOP banner and Ctrl+Alt+Esc emergency stop.
- Unlimited providers and aggregators: OpenRouter, FreeLLMAPI, OpenAI,
  Anthropic Claude, Google AI Studio (Gemini), Groq, Together AI,
  Fireworks AI, DeepSeek, Qwen, Ollama, and any OpenAI-compatible
  endpoint. Per-task provider/model selection, ordered fallback, live
  model catalogs, capability flags.
- Local interface on `127.0.0.1:8748` with a per-launch token; Model
  Manager with keys in Windows Credential Manager.
- Task queue, pause/resume/cancel, emergency stop, step log, execution
  history, persistent memory, audit log, approval gates for destructive
  actions, allowed-directory file sandbox.
- Deterministic local planner for common requests with no API key
  (honestly labeled).
- Windows acceptance command: `python -m shm_operator acceptance`.

[Unreleased]: https://github.com/shayanmonavari1388/shm-operator/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/shayanmonavari1388/shm-operator/releases/tag/v0.2.0
[0.1.0]: https://github.com/shayanmonavari1388/shm-operator/releases/tag/v0.1.0
