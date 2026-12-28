# Contributing to Sh.M Operator

Thanks for helping improve **Sh.M Operator** by Shayan Monavari (Sh.M).
Product site: https://shm.shayanmonavari.ir · Personal site:
https://shayanmonavari.ir

## Ground rules

- **Never commit real API keys, tokens or personal data.** Keys belong in
  Windows Credential Manager or your environment (see `.env.example`).
  If a key ever lands in a commit, revoke it first, then tell us.
- Security problems go through [SECURITY.md](SECURITY.md), not public
  issues.
- Keep the safety model intact: approval gates for destructive actions,
  allowed-directory file sandbox, localhost-only interface with a
  per-launch token, untrusted web/file content never treated as
  instructions, and no disabling of antivirus/firewall/Windows
  protections. A change that weakens any of these needs a very good
  reason, explained in the pull request.
- Report honestly: a task or feature is "done" only when it is verified.
  Label limitations (platform, model capability, untested paths) instead
  of hiding them.

## Development setup

Python 3.11+ is enough for the core (standard library only):

```bash
git clone https://github.com/shayanmonavari1388/shm-operator.git
cd shm-operator
python -m shm_operator                 # desktop interface
python -m unittest discover -s tests -v
```

Optional desktop extras (Windows UI Automation, screenshots, browser):

```bash
pip install -e ".[desktop]"
playwright install chromium            # only for the browser backend
python -m shm_operator acceptance      # Windows acceptance scenarios
```

## Making changes

1. Fork, branch from `main`, keep the change focused.
2. Add or update tests in `tests/` for behavior you change; the full
   suite must pass: `python -m unittest discover -s tests -v`.
3. Match the existing style: readable source with comments in the
   repository (release builds strip them automatically — do not strip
   them yourself), type hints, no new runtime dependency without a
   discussion first.
4. User-facing text is bilingual where the product already is
   (English + Persian); keep both sides in sync.
5. Update `CHANGELOG.md` under **Unreleased** and the README/docs when
   behavior, install steps or limitations change.
6. Open a pull request with the template filled in: what changed, how you
   tested it (exact commands and platform), and any honest limitations.

## Release builds (maintainers)

```powershell
powershell -ExecutionPolicy Bypass -File installer\build-windows.ps1
```

```bash
bash installer/build-linux.sh    # AppImage + tar.gz (x86_64)
bash installer/build-macos.sh    # macOS zip, untested/unsigned (on a Mac)
python scripts/obfuscate_release.py --check
```

Releases are versioned with `v*` tags; the Release workflow builds the
Windows Setup, Linux AppImage/tar.gz and a source zip. The version lives
in `pyproject.toml`, `shm_operator/__init__.py` and
`installer/operator.iss` — keep all three in sync.

## License

By contributing you agree that your contribution is licensed under the
MIT License (see [LICENSE](LICENSE)), copyright Shayan Monavari (Sh.M).
