# Sh.M Operator — Architecture

Brand: **Sh.M**. Target: Windows 11 (Ryzen 5 7235HS, RTX 3050 6GB, 24GB RAM).
Cloud/aggregator models are first-class so the app never requires a big GPU;
Ollama covers fully local use with small models.

## Components

```
ui/index.html            Desktop interface (Dashboard, Chat, Model Manager,
                         Computer, Memory, Settings) — single self-contained
                         page, no external requests, dark warm theme.
shm_operator/
  server.py              Localhost-only HTTP API + per-launch token auth.
  engine.py              Task queue, execution loop, pause/resume/cancel,
                         emergency stop, approvals, recovery, honest reports.
  planner.py             ModelPlanner (any provider, JSON step plans) and a
                         deterministic LocalPlanner for common requests.
  providers.py           Provider adapters + router with fallback:
                           - openai / openai-compatible (OpenAI, OpenRouter,
                             FreeLLMAPI, Groq, Together, Fireworks, DeepSeek,
                             Qwen, any custom endpoint)
                           - anthropic (Messages API)
                           - gemini (Google AI Studio generateContent)
                           - ollama (native /api/chat, /api/tags)
                         Live model listing per provider; capability flags.
  desktop.py             Native GUI window (pywebview/WebView2; Edge
                         app-mode fallback on Linux). No terminal.
  tools.py               Tool registry + JSON schemas + guarded dispatch.
  computer.py            Apps, shell (PowerShell/CMD), VS Code.
  computer_use/          Computer Use Runtime (independent, Sky-like):
    runtime.py             One provider-independent interface; observe
                           before/after every action, explicit verification,
                           wait-for-window, action log, emergency stop.
    uia_backend.py         Preferred: Windows UI Automation via pywinauto —
                           accessibility trees, Invoke/Value/Text patterns.
    win32_backend.py       Documented user32 via ctypes: window enumeration
                           (title/class/pid/rect/state), focus, cursor,
                           mouse/scroll/drag, SendInput Unicode typing,
                           multi-monitor screenshots.
    visual_backend.py      Screenshot grounding by the selected vision model
                           only when accessibility is insufficient; maps
                           normalized/image points to virtual-screen coords.
    browser_backend.py     Playwright persistent browser session.
    indicator.py           Always-on-top "controlling" banner + STOP button,
                           Ctrl+Alt+Esc emergency hotkey.
    acceptance.py          Real GUI acceptance: Notepad type+screenshot+
                           accessibility verify, Settings tree, browser.
  permissions.py         Allowed directories, blocked apps, approval gates
                         for destructive / install / privileged actions.
  memory.py              SQLite: memory (scope/key/value), task history,
                         audit log. Local only.
  secrets.py             Windows Credential Manager (ctypes CredWrite/Read);
                         env fallback; log redaction. No plaintext keys.
  config.py              Settings + unlimited provider catalog (aggregators,
                         direct providers, local, custom templates).
installer/
  build-windows.ps1      PyInstaller exe + Inno Setup installer build.
  operator.iss           Installer: shortcuts, AppUserModelID ShM.Operator,
                         optional desktop/startup shortcuts, per-user install.
tests/test_operator.py   Provider shapes, catalog, fallback, permissions,
                         planner, engine scenarios, memory, API auth.
```

## Execution flow

1. Instruction arrives (UI or CLI) → queued task.
2. Planner: with a configured provider key, the selected model produces
   JSON steps from real tool schemas (local planner as fallback). With
   no key configured, the deterministic local planner runs first — it
   recognizes natural Persian/English desktop requests with no network
   attempt — and only unrecognized instructions try keyless local
   endpoints (Ollama/FreeLLMAPI).
3. Each step passes the permission gate; destructive/install/privileged
   steps pause for explicit user approval.
4. Tool executes; result is observed and logged; verification steps
   (`verify_file_contains`, `list_dir`, command output) confirm outcomes.
5. On failure: one recovery attempt (retry transient UI actions, or ask the
   model for alternative steps). Remaining failures are reported, never
   hidden. A task is `completed` only when every step succeeded.
6. Report + history + audit entries are persisted locally.

## Provider independence

Adapters share one interface: `chat(messages, tools, model)` and
`list_models()`. The router tries the per-task provider first, then the
user's fallback order, preserving messages/context across switches.
Aggregators (OpenRouter, FreeLLMAPI) are ordinary catalog entries with
category `aggregator`; FreeLLMAPI defaults to its local
`http://localhost:3001/v1` endpoint with model `auto`. Adding a provider is
data, not code — unlimited entries, each with base URL, model, key env var,
extra headers, and capability flags.

## Security model

- Approval gates + path sandbox + blocked apps (permissions.py).
- Secrets only in Credential Manager / environment; redacted from logs.
- UI/API on 127.0.0.1 with a per-launch token; no remote access in v0.1.
- External content (web pages, files) is untrusted data in planner prompts.
- Emergency stop cancels every task; audit log records submissions,
  approvals, steps and finishes.

## Future extension points

Voice I/O, wake word, multi-agent collaboration, scheduled tasks, secure
remote access, Telegram integration and app-specific plugins attach at the
engine/tool layer without changing providers or permissions.

## Computer Use Runtime

Native desktop control is independent of the selected LLM: models only see
`Observation` (windows, active window, cursor, accessibility tree, optional
screenshot) and `ActionResult` (before/after observations, verified flag).
Backend preference is UIA → Win32 → visual grounding → Playwright (browser).
Every action is observed before and after; text verification reads the real
accessibility tree. While controlling, a visible banner with a STOP button
is shown and Ctrl+Alt+Esc stops immediately. Built only on documented
Windows technologies — no proprietary runtime or undocumented APIs.

Acceptance on real Windows: `python -m shm_operator acceptance`
(Notepad sentence + screenshot + tree verification, Settings window tree,
browser navigation). It refuses to fake results on non-Windows.

## Release packaging

Repository source stays readable. Published artifacts are built from a
stripped tree (`scripts/obfuscate_release.py --check` removes comments and
docstrings into `dist/release-src/` and smoke-tests it) compiled by
PyInstaller via `installer/operator.spec` + `installer/launcher.py`:

- Windows: `installer/build-windows.ps1` -> onedir exe + Inno Setup
  `ShM-Operator-Setup.exe` (`installer/operator.iss`, FA/EN license/info,
  per-user, AppUserModelID `ShM.Operator`).
- Linux x86_64: `installer/build-linux.sh` -> onefile binary packaged as
  `ShM-Operator-x86_64.AppImage` and `ShM-Operator-linux-x86_64.tar.gz`
  (`.desktop`, hicolor icon, per-user `install.sh`). Playwright is not
  bundled on Linux/macOS.
- macOS: `installer/build-macos.sh` -> `ShM-Operator-macos.zip`,
  untested/unsigned until verified on a real Mac.
- CI (`.github/workflows/ci.yml`) tests on Windows + Linux; a `v*` tag
  runs `.github/workflows/release.yml` to build and publish the Windows
  Setup, Linux AppImage/tar.gz and a source zip.
