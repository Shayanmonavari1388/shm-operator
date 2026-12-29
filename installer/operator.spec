# PyInstaller spec for Sh.M Operator.
# Windows:  powershell -ExecutionPolicy Bypass -File installer\build-windows.ps1
#           -> dist\ShM-Operator\ShM-Operator.exe (GUI app, no console)
#              dist\ShM-Operator\ShM-Operator-CLI.exe (terminal commands)
#              + Inno Setup Setup
# Linux:    bash installer/build-linux.sh   (AppImage + tar.gz, onefile)
# macOS:    bash installer/build-macos.sh   (.app zip, unsigned/untested)
#
# Release builds compile the stripped tree in dist/release-src (comments
# and docstrings removed by scripts/obfuscate_release.py); the repository
# source stays readable. Set SHM_OPERATOR_SRC to override the source tree,
# SHM_OPERATOR_ONEFILE=1 for a single-file binary (Linux/macOS).
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
SRC = os.environ.get("SHM_OPERATOR_SRC") or os.path.join(ROOT, "dist", "release-src")
if not os.path.isdir(os.path.join(SRC, "shm_operator")):
    # Fall back to the readable source (e.g. a quick local build).
    SRC = ROOT
ONEFILE = os.environ.get("SHM_OPERATOR_ONEFILE") == "1"

if sys.platform == "darwin":
    # macOS needs an .icns (installer/build-macos.sh generates it).
    _icns = os.path.join(ROOT, "installer", "operator.icns")
    ICON = _icns if os.path.exists(_icns) else None
elif sys.platform == "win32":
    ICON = os.path.join(ROOT, "assets", "icon.ico")
else:
    ICON = None  # Linux uses the .desktop + hicolor icon instead.

# server.py resolves ui/index.html relative to the package parent, which is
# the PyInstaller bundle root (_MEIPASS) in both onefile and onedir builds.
_datas = [
    (os.path.join(SRC, "ui"), "ui"),
    (os.path.join(ROOT, "assets", "icon.png"), "assets"),
    (os.path.join(ROOT, "assets", "icon-256.png"), "assets"),
    (os.path.join(ROOT, "assets", "icon.ico"), "assets"),
]

_hidden = []
if sys.platform == "win32":
    # pywebview renders the interface in a native window (Edge WebView2);
    # its platform backend and pythonnet bridge load dynamically.
    _hidden += ["pywinauto", "pywinauto.application", "PIL.ImageGrab",
                "webview", "webview.platforms.edgechromium",
                "clr", "clr_loader"]
elif sys.platform == "darwin":
    _hidden += ["webview", "webview.platforms.cocoa"]

a = Analysis(
    # launcher.py imports the package properly; __main__.py alone would
    # fail on its relative imports when run as a top-level script.
    [os.path.join(ROOT, "installer", "launcher.py")],
    pathex=[SRC],
    binaries=[],
    datas=_datas,
    hiddenimports=_hidden,
    hookspath=[],
    runtime_hooks=[],
    # Playwright (and its browser download) ships only in the Windows
    # build; Linux/macOS builds stay small and the browser backend
    # reports itself unavailable there.
    excludes=[] if sys.platform == "win32" else ["playwright"],
    noarchive=False,
)
pyz = PYZ(a.pure)

if ONEFILE:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="ShM-Operator",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        # GUI application: double-click opens the desktop window, never
        # a terminal. (On Linux this flag is a no-op and the CLI flags
        # task/--server/--help keep working from a shell.)
        console=False,
        icon=ICON,
    )
else:
    # Windows onedir: the GUI app plus a console companion for the
    # terminal commands (task / acceptance / --server / --help), sharing
    # one _internal folder.
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="ShM-Operator",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        console=False,  # real desktop app window, no terminal
        icon=ICON,
    )
    cli_exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="ShM-Operator-CLI",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        console=True,  # terminal commands keep their console
        icon=ICON,
    )
    coll = COLLECT(
        exe,
        cli_exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=True,
        name="ShM-Operator",
    )

if sys.platform == "darwin" and ONEFILE:
    app = BUNDLE(
        exe,
        name="ShM-Operator.app",
        icon=ICON,
        bundle_identifier="ir.shayanmonavari.shm-operator",
    )
