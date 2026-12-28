# Changelog

All notable changes to **Sh.M Operator** by Shayan Monavari (Sh.M) are
documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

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

[Unreleased]: https://github.com/shayanmonavari1388/shm-operator/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/shayanmonavari1388/shm-operator/releases/tag/v0.1.0
