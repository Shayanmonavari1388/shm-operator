# Build Sh.M Operator for Windows: stripped release tree + PyInstaller exe
# + Inno Setup installer (license/info pages FA/EN, per-user, no admin).
# Run from the project root on Windows 11 with Python 3.11+:
#   powershell -ExecutionPolicy Bypass -File installer\build-windows.ps1
# Outputs:
#   dist\ShM-Operator\ShM-Operator.exe
#   dist\installer\ShM-Operator-Setup.exe   (needs Inno Setup 6)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

python -m pip install --upgrade pip
# pywebview: native desktop window (Edge WebView2) - the GUI shell.
python -m pip install pyinstaller pywinauto Pillow psutil playwright pywebview
python -m playwright install chromium

# Product icon: assets\icon.ico is committed; regenerate from the design
# in assets\icon.svg if it is ever missing.
if (-not (Test-Path "assets\icon.ico")) {
  python scripts\make_icons.py
}

# Release tree: comments/docstrings stripped, smoke-tested before building.
# The repository source stays readable; only the shipped artifact is stripped.
python scripts\obfuscate_release.py --check
if ($LASTEXITCODE -ne 0) { throw "obfuscate_release.py --check failed" }

$env:SHM_OPERATOR_SRC = Join-Path (Get-Location) "dist\release-src"
Remove-Item Env:SHM_OPERATOR_ONEFILE -ErrorAction SilentlyContinue
python -m PyInstaller --noconfirm --clean installer\operator.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Write-Host "Executable: dist\ShM-Operator\ShM-Operator.exe"

# Smoke tests (no display or API key needed): the CLI companion prints
# help; the GUI exe answers --version and exits without opening a window
# or a console. Start-Process -Wait is required for a GUI-subsystem exe:
# PowerShell does not wait for it and $LASTEXITCODE would be meaningless.
& "dist\ShM-Operator\ShM-Operator-CLI.exe" --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Built CLI exe failed --help smoke test" }
$gui = Start-Process "dist\ShM-Operator\ShM-Operator.exe" -ArgumentList "--version" -Wait -PassThru
if ($gui.ExitCode -ne 0) { throw "Built GUI exe failed --version smoke test" }
Write-Host "Smoke test OK: ShM-Operator.exe (GUI) + ShM-Operator-CLI.exe --help"

$iscc = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if (-not $iscc) {
  $candidate = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
  if (Test-Path $candidate) { $iscc = Get-Item $candidate }
}
if ($iscc) {
  & $iscc.Source "installer\operator.iss"
  if ($LASTEXITCODE -ne 0) { throw "Inno Setup compile failed" }
  Write-Host "Installer: dist\installer\ShM-Operator-Setup.exe"
} else {
  Write-Warning "Inno Setup (ISCC.exe) not found - exe built, installer skipped. Install Inno Setup 6 from https://jrsoftware.org/isinfo.php and re-run."
}
