#!/usr/bin/env bash
# Build the macOS release zip: ShM-Operator-macos.zip containing
# ShM-Operator.app and a short readme.
#
# STATUS: UNTESTED / UNSIGNED. This script has not been run on a real Mac
# yet, and the app is not code-signed or notarized. Sh.M Operator is
# Windows-first: on macOS the interface, providers, files and shell are
# expected to work; Windows UI Automation and desktop control do not.
# Verify on a real Mac before publishing this artifact as supported.
#
# Usage (from the project root, on a Mac):  bash installer/build-macos.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/tmp && export TMPDIR="$PWD/build/tmp"
VERSION="$(python3 -c "import re;print(re.search(r'__version__ = \"([^\"]+)\"',open('shm_operator/__init__.py').read()).group(1))")"
echo "Building Sh.M Operator v$VERSION for macOS ($(uname -m)) — UNTESTED/UNSIGNED"

# Stripped release tree (comments/docstrings removed), smoke-tested.
python3 scripts/obfuscate_release.py --check

# Generate the .icns app icon from the bundled PNG.
ICONSET="$(mktemp -d)/operator.iconset"
mkdir -p "$ICONSET"
for size in 16 32 64 128 256 512; do
  sips -z "$size" "$size" assets/icon.png \
    --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" assets/icon.png \
    --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o installer/operator.icns

python3 -m venv build/venv-macos
build/venv-macos/bin/python -m pip install --upgrade pip --no-cache-dir \
  pyinstaller Pillow psutil pywebview  # pywebview: native WKWebView window
SHM_OPERATOR_SRC="$PWD/dist/release-src" SHM_OPERATOR_ONEFILE=1 \
  build/venv-macos/bin/python -m PyInstaller --noconfirm --clean \
  installer/operator.spec
test -d "dist/ShM-Operator.app"

cat > dist/README-macos.txt <<EOF
Sh.M Operator v$VERSION — macOS (UNTESTED / UNSIGNED)
By Shayan Monavari (Sh.M) — https://shm.shayanmonavari.ir
1. Unzip and drag ShM-Operator.app to Applications.
2. The app is not code-signed/notarized yet, so the first launch needs:
   right-click the app -> Open -> Open. (Or: System Settings -> Privacy
   & Security -> Open Anyway.)
Data: ~/.local/share/shm-operator/ (settings, memory, task history)
Note: Sh.M Operator is Windows-first and this macOS build is untested.
The interface, providers, files and shell are expected to work; Windows
UI Automation and desktop control stay unavailable, and the Playwright
browser backend is not bundled in this build. API keys come from
environment variables on macOS (see the README).
EOF

STAGE="dist/ShM-Operator-macos"
rm -rf "$STAGE" && mkdir -p "$STAGE"
cp -R "dist/ShM-Operator.app" "$STAGE/"
cp dist/README-macos.txt "$STAGE/"
ditto -c -k --keepParent "$STAGE" "dist/ShM-Operator-macos.zip"
echo "Done: dist/ShM-Operator-macos.zip (untested/unsigned)"
