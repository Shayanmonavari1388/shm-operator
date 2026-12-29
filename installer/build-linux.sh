#!/usr/bin/env bash
# Build universal Linux x86_64 releases for Sh.M Operator:
#   1. ShM-Operator-x86_64.AppImage        (preferred: one file, all distros)
#   2. ShM-Operator-linux-x86_64.tar.gz    (fallback: binary + .desktop + icon)
# No Python needed on the target machine; both contain the same
# single-file PyInstaller binary, built from the stripped release tree
# (scripts/obfuscate_release.py — comments/docstrings removed).
#
# Universality notes:
#   - Build on the OLDEST supported base (CI: ubuntu-22.04, glibc 2.35) so
#     the binary also runs on newer distros. Building on a newer distro
#     breaks older ones (Debian 12, Ubuntu 22.04, Mint 21, ...).
#   - x86_64 only. ARM64 (Raspberry Pi, Asahi, ARM laptops) needs a
#     separate build on an ARM runner; it cannot run this binary.
#   - AppImage needs FUSE on most distros; without FUSE run it with
#     ./ShM-Operator-x86_64.AppImage --appimage-extract-and-run
#     or use the tar.gz instead.
#   - Sh.M Operator is Windows-first: on Linux the interface, providers,
#     files and shell work; Windows UI Automation / desktop control does not.
# Usage (from the project root):  bash installer/build-linux.sh
#   REUSE_BINARY=1  skip PyInstaller if dist/ShM-Operator already exists
#   SKIP_APPIMAGE=1 build only the tar.gz
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/tmp && export TMPDIR="$PWD/build/tmp"

ARCH="$(uname -m)"
if [ "$ARCH" != "x86_64" ]; then
  echo "This script builds x86_64; you are on $ARCH." >&2
  echo "ARM64 needs its own build on an ARM machine/runner." >&2
  exit 1
fi

VERSION="$(python3 -c "import re;print(re.search(r'__version__ = \"([^\"]+)\"',open('shm_operator/__init__.py').read()).group(1))")"
echo "Building Sh.M Operator v$VERSION for Linux x86_64 (AppImage + tar.gz)"

# --- 1. Stripped release tree + single-file binary --------------------------
python3 scripts/obfuscate_release.py --check

if [ "${REUSE_BINARY:-0}" = "1" ] && [ -x dist/ShM-Operator ]; then
  echo "Reusing existing dist/ShM-Operator"
else
  # Build in a venv (Ubuntu's system Python is externally managed).
  python3 -m venv build/venv-linux
  build/venv-linux/bin/python -m pip install --upgrade pip --no-cache-dir \
    pyinstaller Pillow psutil
  SHM_OPERATOR_SRC="$PWD/dist/release-src" SHM_OPERATOR_ONEFILE=1 \
    build/venv-linux/bin/python -m PyInstaller --noconfirm --clean \
    installer/operator.spec
fi
test -x dist/ShM-Operator

# Smoke test: --help must run with no display, no API key, isolated HOME.
SMOKE_HOME="$(mktemp -d)"
HOME="$SMOKE_HOME" ./dist/ShM-Operator --help >/dev/null
echo "Smoke test OK: dist/ShM-Operator --help"

# --- 2. tar.gz fallback ------------------------------------------------------
STAGE="dist/ShM-Operator-linux-x86_64"
rm -rf "$STAGE"
mkdir -p "$STAGE"
cp dist/ShM-Operator "$STAGE/shm-operator"
chmod +x "$STAGE/shm-operator"
cp installer/shm-operator.desktop "$STAGE/"
cp assets/icon-256.png "$STAGE/shm-operator.png"
cp README.md LICENSE "$STAGE/" 2>/dev/null || true

cat > "$STAGE/install.sh" <<'EOF'
#!/usr/bin/env bash
# Per-user install (no root): binary, icon and launcher under ~/.local
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" \
         "$HOME/.local/share/icons/hicolor/256x256/apps"
install -m 755 shm-operator "$HOME/.local/bin/shm-operator"
install -m 644 shm-operator.png \
  "$HOME/.local/share/icons/hicolor/256x256/apps/shm-operator.png"
sed "s|^Exec=.*|Exec=$HOME/.local/bin/shm-operator|" shm-operator.desktop \
  > "$HOME/.local/share/applications/shm-operator.desktop"
echo "Installed. Launch Sh.M Operator from your app menu, or run: shm-operator"
EOF
chmod +x "$STAGE/install.sh"

cat > "$STAGE/README-linux.txt" <<EOF
Sh.M Operator v$VERSION — Linux x86_64 (all distros)
By Shayan Monavari (Sh.M) — https://shm.shayanmonavari.ir
Preferred download: ShM-Operator-x86_64.AppImage — one file, just run it:
  chmod +x ShM-Operator-x86_64.AppImage && ./ShM-Operator-x86_64.AppImage
  (No FUSE? add --appimage-extract-and-run, or use this tar.gz.)
This tar.gz: run without installing:  ./shm-operator
Install for your user:   bash install.sh
CLI task:                ./shm-operator task "your instruction"
Data: ~/.local/share/shm-operator/ (settings, memory, task history)
Note: Sh.M Operator is Windows-first. On Linux the app opens a
standalone app window via Chromium/Edge --app mode when available
(pywebview's GTK/WebKit backend cannot be bundled reliably), else the
browser UI. The interface, providers,
files and shell work; Windows UI Automation and desktop control stay
unavailable, and the Playwright browser backend is not bundled in this
build (run from source with playwright installed if you need it).
API keys come from environment variables on Linux (see the
README); Windows Credential Manager storage is Windows-only.
Requires: x86_64 CPU, glibc 2.35+ (Ubuntu 22.04 / Debian 12 or newer,
or any rolling distro). ARM64 machines need a separate ARM build.
EOF

tar -C dist -czf "dist/ShM-Operator-linux-x86_64.tar.gz" \
  "ShM-Operator-linux-x86_64"
echo "Done: dist/ShM-Operator-linux-x86_64.tar.gz"

# --- 3. AppImage (preferred, universal) --------------------------------------
if [ "${SKIP_APPIMAGE:-0}" = "1" ]; then
  echo "SKIP_APPIMAGE=1 — tar.gz only."
  ls -lh dist/ShM-Operator-linux-x86_64.tar.gz
  exit 0
fi

APPDIR="dist/ShM-Operator.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp dist/ShM-Operator "$APPDIR/usr/bin/shm-operator"
chmod +x "$APPDIR/usr/bin/shm-operator"
cp installer/shm-operator.desktop "$APPDIR/usr/share/applications/"
cp installer/shm-operator.desktop "$APPDIR/shm-operator.desktop"
cp assets/icon-256.png \
   "$APPDIR/usr/share/icons/hicolor/256x256/apps/shm-operator.png"
cp assets/icon-256.png "$APPDIR/shm-operator.png"
ln -sf shm-operator.png "$APPDIR/.DirIcon"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/shm-operator" "$@"
EOF
chmod +x "$APPDIR/AppRun"
chmod -R a+rX "$APPDIR"  # AppImages run as other users: world-readable

# appimagetool: use PATH if present, else download the official build.
APPIMAGETOOL="$(command -v appimagetool || true)"
if [ -z "$APPIMAGETOOL" ]; then
  mkdir -p build/cache
  APPIMAGETOOL="build/cache/appimagetool-x86_64.AppImage"
  if [ ! -x "$APPIMAGETOOL" ]; then
    echo "Downloading appimagetool..."
    curl -fL --retry 3 -o "$APPIMAGETOOL" \
      "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
    chmod +x "$APPIMAGETOOL"
  fi
fi

# --appimage-extract-and-run: CI runners have no FUSE.
ARCH=x86_64 "$APPIMAGETOOL" --appimage-extract-and-run \
  "$APPDIR" "dist/ShM-Operator-x86_64.AppImage"
chmod +x "dist/ShM-Operator-x86_64.AppImage"
echo "Done: dist/ShM-Operator-x86_64.AppImage"
ls -lh dist/ShM-Operator-x86_64.AppImage dist/ShM-Operator-linux-x86_64.tar.gz
