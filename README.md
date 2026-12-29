<div align="center">

<img src="assets/icon.svg" width="112" alt="Sh.M Operator icon">

# Sh.M Operator

**Universal AI computer agent for Windows — by Shayan Monavari (Sh.M)**

[Website](https://shm.shayanmonavari.ir) · [Shayan Monavari](https://shayanmonavari.ir) · [Releases](https://github.com/shayanmonavari1388/shm-operator/releases) · [Product page](https://shayanmonavari1388.github.io/shm-operator/)

</div>

Tell it what to do in natural language. It plans the steps, operates the
desktop (apps, windows, mouse, keyboard, files, PowerShell, browser,
VS Code), verifies the result, recovers from failures, and reports honestly.
It is not tied to any single AI provider: bring an aggregator, a direct API,
a local model, or your own endpoint.

## Download, install, run

### Windows (main platform)

1. Download **`ShM-Operator-Setup.exe`** from the
   [Releases](https://github.com/shayanmonavari1388/shm-operator/releases)
   page and run it. Accept the license (English/Persian), read the welcome
   page, choose the desktop shortcut (on by default) and the optional
   "start with Windows" entry (off by default). It installs per-user —
   no administrator rights needed — with Start-menu shortcuts and an
   uninstaller.
2. Launch **Sh.M Operator** from the desktop or Start menu. It opens as a
   real desktop application window — no terminal, no browser tab. (Under
   the hood the interface is served locally on `127.0.0.1` with a
   per-launch token that never appears in a URL; closing the window stops
   it. Terminal commands live in the companion `ShM-Operator-CLI.exe`.)
3. **No API key? It still works.** Local tasks run with no provider at
   all, in Persian or English: «ماشین حساب رو باز کن», «نوت‌پد رو باز کن و
   بنویس سلام», «گوگل رو باز کن», «اسکرین‌شات بگیر», "open calculator",
   "take a screenshot", file/folder and command tasks, clipboard and
   memory. For free-form model planning, open **Model Manager**, pick a
   provider or aggregator, paste your API key (stored in Windows
   Credential Manager, never in a plain-text file), start Ollama for a
   fully local model, or just keep **Sh.M LiveDub** installed: Operator
   reuses the language models LiveDub already downloaded in
   `~/.shm-livdub/models` from the same path — no copy and no second
   download — then press **Test**.
4. Type a task in natural language and watch it work. Destructive actions,
   software installs and privileged commands ask for your approval first;
   the STOP banner and **Ctrl+Alt+Esc** give you instant control back.

### Linux (x86_64, universal)

Download from [Releases](https://github.com/shayanmonavari1388/shm-operator/releases):

```bash
chmod +x ShM-Operator-x86_64.AppImage
./ShM-Operator-x86_64.AppImage
# No FUSE?  ./ShM-Operator-x86_64.AppImage --appimage-extract-and-run
```

Or the tar.gz fallback (same binary, plus `.desktop`, icon and a per-user
`install.sh` that installs into `~/.local` without root):

```bash
tar -xzf ShM-Operator-linux-x86_64.tar.gz
cd ShM-Operator-linux-x86_64
./shm-operator            # run without installing
bash install.sh           # or install for your user
```

Requires an x86_64 CPU and glibc 2.35+ (Ubuntu 22.04 / Debian 12 or newer,
or any rolling distro). ARM64 needs a separate ARM build. On Linux the
interface, providers, files and shell work; Windows desktop control does
not (see Limitations), the Playwright browser backend is not bundled, and
API keys come from environment variables.

### macOS (untested / unsigned)

`ShM-Operator-macos.zip` is built by `installer/build-macos.sh` but has
**not been tested on a real Mac yet** and is not code-signed or notarized:
unzip, drag `ShM-Operator.app` to Applications, then right-click → Open →
Open on first launch. Expect the interface, providers, files and shell to
work; Windows desktop control does not.

### Run from source (any platform, Python 3.11+)

```bash
git clone https://github.com/shayanmonavari1388/shm-operator.git
cd shm-operator
python -m shm_operator                                  # desktop app window
python -m shm_operator --browser                        # interface in browser
python -m shm_operator --server                         # headless local server
python -m shm_operator task "Open Notepad and write hello"
python -m shm_operator acceptance                       # Windows acceptance
python -m unittest discover -s tests -v                 # test suite
```

The core needs only the Python standard library. Optional extras
(`pip install -e ".[desktop]"` or `requirements.txt`) add the native
desktop window (`pywebview`: Edge WebView2 on Windows, WKWebView on
macOS; Linux falls back to a Chromium/Edge app-mode window), UI
Automation (`pywinauto`, Windows), screenshots (`Pillow`), resource
stats (`psutil`) and browser automation (`playwright`).

## Providers & aggregators — unlimited

Built-in catalog, all editable, plus unlimited custom providers:

| Type | Built in |
|---|---|
| Agents | **Claude** (Anthropic), **Codex** (OpenAI Responses API), **Muse** (Meta Model API), **Hermes** (Nous Portal), **OpenClaw** (local gateway `127.0.0.1:18789/v1`) |
| Aggregators | **OpenRouter**, **FreeLLMAPI** (local, `http://localhost:3001/v1`, model `auto`), Hugging Face Router, GitHub Models, DeepInfra, SiliconFlow, Nebius |
| Direct | OpenAI, Anthropic, Google AI Studio (Gemini), Groq, Together AI, Fireworks AI, DeepSeek, Qwen, xAI Grok, Mistral, Cohere, Perplexity, Cerebras, SambaNova, NVIDIA NIM, Moonshot Kimi, Z.AI GLM, MiniMax, AI21 |
| Local | **LiveDub local models** (reuses `~/.shm-livdub/models` in place, no download), Ollama, LM Studio, llama.cpp server, vLLM, LiteLLM |
| Custom | Any OpenAI-compatible **or Anthropic-compatible** endpoint, unlimited |

Wire formats: OpenAI Chat Completions, OpenAI Responses, Anthropic
Messages, Gemini generateContent and Ollama native — streaming, vision,
tool calling, live model lists, per-role models (planning / execution /
coding / vision / verification) and fallback with context preserved.

**Global ecosystem, both directions:**

- **Delegate to agent CLIs** (`delegate_agent`, approval-gated):
  Claude Code (`claude -p`), Muse (`codex exec`) and **Muse Code**
  (`muse exec`) run headless in an allowed folder — install the CLI,
  sign in there once, then ask Operator to delegate; on Windows this is
  how Muse does real work through Operator, with results verified after.
- **MCP client:** configure any stdio MCP server in settings
  (`mcp_servers`) and Operator lists/calls its tools
  (`mcp_list_tools`, approval-gated `mcp_call`) — the same protocol
  Claude Code, Codex, Muse, Hermes and OpenClaw speak.
- **Connect to Operator:** OpenAI-compatible `GET /v1/models` and
  `POST /v1/chat/completions` (Bearer token from the local UI session;
  model `shm-operator-task` submits a real computer task) plus an
  A2A-style agent card at `/.well-known/agent-card.json`.

- Per-task provider **and** model selection.
- Automatic fallback across your ordered provider list on failure or rate
  limit, with task context preserved.
- Live model catalog per provider (**Models** button) from the provider's
  own `/models` (or Ollama `/api/tags`) endpoint.
- Capability flags (tools / vision / context) per provider; vision is only
  claimed for models marked as supporting it.
- Keys via environment variables (see `.env.example`) or the Model Manager
  (Windows Credential Manager). Keys never appear in logs or settings files.

## What it can do

- **Computer Use Runtime** (independent, native): observe the live desktop
  (windows, active window, cursor, accessibility tree, screenshot), control
  native apps through Windows UI Automation patterns first, Win32 input
  (mouse/scroll/drag/Unicode typing) next, and vision-model screenshot
  grounding only when accessibility is insufficient. Playwright handles
  browser-specific work. Every action is observed before/after and verified;
  a visible banner + STOP button and Ctrl+Alt+Esc give instant control back.
- Open/close apps, focus windows, click real elements, type (Unicode),
  press key combinations, VS Code.
- Acceptance test on Windows: `python -m shm_operator acceptance`
  (Notepad type + screenshot + accessibility verification, Settings tree,
  browser).
- Read/write/create/delete files inside allowed directories, inspect coding
  projects (files, tests, TODO/FIXME), run PowerShell/CMD, install software
  with `winget` after approval.
- Task queue, pause/resume/cancel, emergency stop, step log, execution
  history, persistent project/user memory, audit log.
- Works with no API key for common requests through a deterministic local
  planner (honestly labeled); full natural-language planning uses your
  chosen model.
- Reuses Sh.M LiveDub's installed local models from the same path
  (`~/.shm-livdub/models`, served in place by LiveDub's own
  `llama-server`) — chat and free-form planning work offline with no
  second download.

## Security

- Destructive actions, software installs and privileged commands require
  explicit approval in the UI.
- File access is limited to allowed directories; blocked-app list supported.
- The interface binds to `127.0.0.1` only and requires a per-launch token.
- API keys live in Windows Credential Manager (or your environment), are
  redacted from logs, and are sent only to the provider you selected.
- Web/file content is treated as untrusted data, never as instructions.
- It never disables antivirus, firewall or Windows protections.
- Found a vulnerability? See [SECURITY.md](SECURITY.md).

## Build the release artifacts yourself

Release builds compile a stripped tree (comments and docstrings removed by
`scripts/obfuscate_release.py`, smoke-tested before building); the
repository source stays readable.

```powershell
# Windows: dist\ShM-Operator\ShM-Operator.exe + dist\installer\ShM-Operator-Setup.exe
powershell -ExecutionPolicy Bypass -File installer\build-windows.ps1
```

```bash
bash installer/build-linux.sh   # dist/ShM-Operator-x86_64.AppImage + .tar.gz
bash installer/build-macos.sh   # dist/ShM-Operator-macos.zip (untested/unsigned, on a Mac)
python scripts/obfuscate_release.py --check   # stripped tree + smoke test only
python scripts/make_icons.py                  # regenerate icon.png/.ico from the design
```

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Product page:
[مشاهده](https://shayanmonavari1388.github.io/shm-operator/) ·
[shm.shayanmonavari.ir](https://shm.shayanmonavari.ir)

## Known limitations (honest)

- Windows is the main platform. Windows UI Automation, keyboard/mouse
  injection and the installer must be verified on a real Windows 11
  machine; the core engine, providers, permissions, memory and interface
  are covered by the test suite anywhere.
- Linux builds run the interface, providers, files and shell, but not
  Windows desktop control, and do not bundle the Playwright browser
  backend. The macOS build is untested and unsigned.
- Vision planning is opt-in and depends on the selected model's real
  capability.
- Voice, wake word, multi-agent collaboration, scheduling, remote access
  and Telegram are designed for (see architecture) but not in this release.

## License

MIT — Shayan Monavari (Sh.M). See [LICENSE](LICENSE).

---

<div dir="rtl" align="right">

# Sh.M Operator — فارسی

**ایجنت هوش مصنوعی کنترل کامپیوتر ویندوز، ساخته شایان منوری (Sh.M)**

[سایت محصولات Sh.M](https://shm.shayanmonavari.ir) · [سایت شخصی شایان منوری](https://shayanmonavari.ir) · [دانلود نسخه‌ها](https://github.com/shayanmonavari1388/shm-operator/releases) · [مشاهده صفحه محصول](https://shayanmonavari1388.github.io/shm-operator/)

با زبان طبیعی دستور می‌دهی؛ خودش برنامه‌ریزی می‌کند، روی دسکتاپ کار انجام
می‌دهد (برنامه‌ها، پنجره‌ها، موس، کیبورد، فایل‌ها، PowerShell، مرورگر،
VS Code)، نتیجه را بررسی می‌کند، از خطاها برمی‌گردد و صادقانه گزارش می‌دهد.
به هیچ ارائه‌دهنده خاصی وابسته نیست: Aggregator، API مستقیم، مدل محلی یا
سرویس خودت را وصل کن.

## دانلود، نصب و اجرا

### ویندوز (پلتفرم اصلی)

۱. فایل **`ShM-Operator-Setup.exe`** را از بخش
[Releases](https://github.com/shayanmonavari1388/shm-operator/releases)
دانلود و اجرا کن. لایسنس فارسی/انگلیسی را بپذیر، صفحه معرفی را بخوان،
میان‌بر دسکتاپ (پیش‌فرض روشن) و گزینه اختیاری «اجرا همراه ویندوز»
(پیش‌فرض خاموش) را انتخاب کن. نصب برای کاربر خودت است و به دسترسی مدیر
نیاز ندارد؛ میان‌بر منوی استارت و حذف‌کننده (uninstaller) هم دارد.

۲. **Sh.M Operator** را از دسکتاپ یا منوی استارت اجرا کن؛ مثل یک نرم‌افزار
واقعی با پنجره گرافیکی خودش باز می‌شود، نه ترمینال و نه تب مرورگر. بستن
پنجره برنامه را متوقف می‌کند و دستورهای ترمینالی در فایل همراه
`ShM-Operator-CLI.exe` هستند.

۳. **بدون کلید API هم کار می‌کند:** کارهای محلی با دستور فارسی یا انگلیسی
انجام می‌شوند؛ مثل «ماشین حساب رو باز کن»، «نوت‌پد رو باز کن و بنویس سلام»،
«گوگل رو باز کن»، «اسکرین‌شات بگیر»، ساخت فایل و اجرای دستور. برای
برنامه‌ریزی آزاد با مدل، در **Model Manager** یک Provider انتخاب کن و کلید
API را وارد کن (در Windows Credential Manager ذخیره می‌شود، نه در فایل
متنی) یا Ollama را برای مدل کاملاً محلی روشن کن؛ یا اگر **Sh.M LiveDub**
نصب است، Operator همان مدل‌های زبانی دانلودشده LiveDub را از همان مسیر
`~/.shm-livdub/models` استفاده می‌کند — بدون کپی و بدون دانلود دوباره —
بعد دکمه **Test** را بزن.

۴. کارت را با زبان طبیعی بنویس و تماشا کن. کارهای مخرب، نصب نرم‌افزار و
دستورهای حساس اول از تو تأیید می‌گیرند؛ بنر STOP و کلید **Ctrl+Alt+Esc**
کنترل را فوراً به تو برمی‌گردانند.

### لینوکس (x86_64، همه توزیع‌ها)

از بخش [Releases](https://github.com/shayanmonavari1388/shm-operator/releases)
دانلود کن:

</div>

```bash
chmod +x ShM-Operator-x86_64.AppImage
./ShM-Operator-x86_64.AppImage
# بدون FUSE:  ./ShM-Operator-x86_64.AppImage --appimage-extract-and-run
```

<div dir="rtl" align="right">

یا فایل tar.gz (همان باینری، همراه فایل `.desktop` و آیکن و اسکریپت
`install.sh` برای نصب کاربری در `~/.local` بدون root):

</div>

```bash
tar -xzf ShM-Operator-linux-x86_64.tar.gz
cd ShM-Operator-linux-x86_64
./shm-operator            # اجرا بدون نصب
bash install.sh           # یا نصب برای کاربر خودت
```

<div dir="rtl" align="right">

پردازنده x86_64 و glibc نسخه 2.35 یا بالاتر لازم است (اوبونتو 22.04 /
دبیان 12 یا جدیدتر، یا هر توزیع rolling). برای ARM64 بیلد جداگانه لازم
است. در لینوکس رابط کاربری، Providerها، فایل‌ها و شل کار می‌کنند؛ کنترل
دسکتاپ ویندوز کار نمی‌کند، بک‌اند مرورگر Playwright داخل این بیلد نیست و
کلیدهای API از متغیرهای محیطی خوانده می‌شوند.

### مک (تست‌نشده / بدون امضا)

فایل `ShM-Operator-macos.zip` با اسکریپت `installer/build-macos.sh` ساخته
می‌شود اما **هنوز روی مک واقعی تست نشده** و امضا و notarize نشده است: از
حالت فشرده خارج کن، `ShM-Operator.app` را به Applications بکش و در اجرای
اول راست‌کلیک ← Open ← Open را بزن. رابط کاربری، Providerها، فایل‌ها و شل
باید کار کنند؛ کنترل دسکتاپ ویندوز کار نمی‌کند.

### اجرا از سورس (هر پلتفرم، پایتون 3.11 به بالا)

</div>

```bash
git clone https://github.com/shayanmonavari1388/shm-operator.git
cd shm-operator
python -m shm_operator                                  # رابط کاربری
python -m shm_operator task "Open Notepad and write hello"
python -m shm_operator acceptance                       # تست پذیرش ویندوز
python -m unittest discover -s tests -v                 # تست‌ها
```

<div dir="rtl" align="right">

هسته برنامه فقط با کتابخانه استاندارد پایتون کار می‌کند. افزونه‌های
اختیاری (`pip install -e ".[desktop]"` یا `requirements.txt`) قابلیت‌های
UI Automation (در ویندوز)، اسکرین‌شات، آمار منابع و خودکارسازی مرورگر را
اضافه می‌کنند.

## Providerها و Aggregatorها — نامحدود

کاتالوگ داخلی، همه قابل ویرایش، به‌علاوه Provider دلخواه نامحدود:

- **ایجنت‌ها:** Claude، Codex، Muse (Meta)، Hermes (Nous Portal) و
  OpenClaw (گیت‌وی محلی)
- **Aggregatorها:** OpenRouter، FreeLLMAPI، Hugging Face، GitHub Models
  و بقیه
- **مستقیم:** OpenAI، Anthropic، Gemini، Groq، Together، Fireworks،
  DeepSeek، Qwen، xAI Grok، Mistral، Cohere، Perplexity، Cerebras،
  SambaNova، NVIDIA NIM، Kimi، GLM، MiniMax
- **محلی:** مدل‌های محلی LiveDub (استفاده از همان مسیر `~/.shm-livdub/models` بدون دانلود)، Ollama، LM Studio، llama.cpp، vLLM، LiteLLM
- **دلخواه:** هر سرویس OpenAI-compatible یا Anthropic-compatible، نامحدود
- **اکوسیستم جهانی:** واگذاری کار به CLIهای Claude Code و Codex و
  **Muse Code** با تأیید تو (Muse در ویندوز از راه Operator کار واقعی
  انجام می‌دهد)، کلاینت MCP برای هر سرور MCP، و API سازگار با OpenAI
  روی `/v1` به‌همراه Agent Card تا بقیه ایجنت‌ها به Operator وصل شوند

انتخاب Provider و مدل برای هر کار جداگانه است؛ اگر یکی خطا بدهد یا به
سقف نرخ بخورد، خودکار سراغ بعدی در فهرست تو می‌رود و زمینه کار حفظ
می‌شود. فهرست مدل‌های هر Provider زنده از خود سرویس خوانده می‌شود.
کلیدها از متغیر محیطی (فایل `.env.example`) یا Model Manager (در
Windows Credential Manager) می‌آیند و هرگز در لاگ یا فایل تنظیمات
دیده نمی‌شوند.

## چه کارهایی می‌کند؟

- **Computer Use Runtime** مستقل و بومی: دسکتاپ زنده را مشاهده می‌کند
  (پنجره‌ها، پنجره فعال، نشانگر، درخت دسترس‌پذیری، اسکرین‌شات)، برنامه‌های
  بومی را اول با الگوهای Windows UI Automation، بعد با ورودی Win32
  (موس/اسکرول/درگ/تایپ یونیکد) و فقط وقتی دسترس‌پذیری کافی نیست با
  مدل بینایی روی اسکرین‌شات کنترل می‌کند. کار مرورگر با Playwright است.
  هر اقدام قبل و بعد مشاهده و بررسی می‌شود؛ بنر قابل مشاهده و دکمه STOP
  و Ctrl+Alt+Esc کنترل را فوراً برمی‌گردانند.
- باز و بسته‌کردن برنامه‌ها، فوکوس پنجره، کلیک روی عنصر واقعی، تایپ
  یونیکد، ترکیب کلیدها، VS Code.
- تست پذیرش روی ویندوز: `python -m shm_operator acceptance`
- خواندن/نوشتن/ساختن/حذف فایل داخل پوشه‌های مجاز، بررسی پروژه‌های
  کدنویسی، اجرای PowerShell/CMD، نصب نرم‌افزار با `winget` بعد از تأیید تو.
- صف کار، توقف/ادامه/لغو، توقف اضطراری، لاگ مراحل، تاریخچه اجرا، حافظه
  پایدار پروژه و کاربر، لاگ حسابرسی.
- بدون کلید API هم برای درخواست‌های رایج با برنامه‌ریز محلی قطعی کار
  می‌کند (صادقانه برچسب می‌خورد)؛ برنامه‌ریزی کامل زبان طبیعی با مدل
  انتخابی خودت است.

## امنیت

- کارهای مخرب، نصب نرم‌افزار و دستورهای حساس فقط با تأیید صریح تو در
  رابط کاربری انجام می‌شوند.
- دسترسی فایل به پوشه‌های مجاز محدود است و فهرست برنامه‌های مسدود
  پشتیبانی می‌شود.
- رابط فقط روی `127.0.0.1` گوش می‌دهد و توکن مخصوص هر اجرا می‌خواهد.
- کلیدهای API در Windows Credential Manager (یا محیط خودت) می‌مانند، از
  لاگ حذف می‌شوند و فقط به Provider انتخابی تو فرستاده می‌شوند.
- محتوای وب و فایل داده غیرقابل اعتماد است، هرگز دستور نیست.
- هرگز آنتی‌ویروس، فایروال یا حفاظت‌های ویندوز را خاموش نمی‌کند.
- آسیب‌پذیری پیدا کردی؟ فایل [SECURITY.md](SECURITY.md) را ببین.

## ساخت خروجی انتشار توسط خودت

بیلد انتشار از درخت پاک‌شده ساخته می‌شود (کامنت‌ها و docstringها با
`scripts/obfuscate_release.py` حذف و قبل از بیلد smoke-test می‌شوند)؛
سورس ریپو خوانا می‌ماند.

</div>

```powershell
# Windows: dist\ShM-Operator\ShM-Operator.exe + dist\installer\ShM-Operator-Setup.exe
powershell -ExecutionPolicy Bypass -File installer\build-windows.ps1
```

```bash
bash installer/build-linux.sh   # AppImage + tar.gz
bash installer/build-macos.sh   # zip مک (تست‌نشده/بدون امضا، روی مک)
python scripts/obfuscate_release.py --check
python scripts/make_icons.py
```

<div dir="rtl" align="right">

## معماری

فایل [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) را ببین. صفحه محصول:
[مشاهده](https://shayanmonavari1388.github.io/shm-operator/) ·
[shm.shayanmonavari.ir](https://shm.shayanmonavari.ir)

## محدودیت‌های شناخته‌شده (صادقانه)

- ویندوز پلتفرم اصلی است. UI Automation، تزریق موس/کیبورد و نصب‌کننده
  باید روی ویندوز 11 واقعی بررسی شوند؛ موتور اصلی، Providerها، مجوزها،
  حافظه و رابط کاربری در هر سیستمی با تست‌ها پوشش داده شده‌اند.
- بیلد لینوکس رابط کاربری، Providerها، فایل‌ها و شل را اجرا می‌کند اما
  کنترل دسکتاپ ویندوز را نه، و بک‌اند مرورگر Playwright داخلش نیست.
  بیلد مک تست‌نشده و بدون امضاست.
- برنامه‌ریزی بینایی اختیاری است و به توان واقعی مدل انتخابی بستگی دارد.
- صدا، کلمه بیدارباش، همکاری چندایجنت، زمان‌بندی، دسترسی راه دور و
  تلگرام در معماری پیش‌بینی شده‌اند اما در این نسخه نیستند.

## مجوز

MIT — شایان منوری (Sh.M). فایل [LICENSE](LICENSE) را ببین.

</div>
