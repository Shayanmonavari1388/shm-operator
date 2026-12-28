#!/usr/bin/env python3
"""Build the release source tree: comments and docstrings stripped.

The repository source stays readable. Published artifacts (Windows Setup,
Linux AppImage/tar.gz, macOS zip) are built from the stripped tree this
script writes to dist/release-src/, so the shipped bytecode carries no
comments, no docstrings and no original formatting. PyInstaller then
compiles that tree to bytecode inside the executable.

What it does, per .py file under shm_operator/:
  - parse with `ast`, remove module/class/function docstrings,
  - re-emit with `ast.unparse` (comments and blank-line layout are gone),
  - verify the result compiles.
ui/ and assets/ are copied as-is (the UI is a single self-contained page).

Usage:
    python scripts/obfuscate_release.py            # write dist/release-src
    python scripts/obfuscate_release.py --check    # also smoke-test it:
                                                   # import + `--help` run
                                                   # from the stripped tree
Exit code is non-zero if any file fails to transform or the smoke test
fails, so build scripts can rely on it.
"""
from __future__ import annotations

import argparse
import ast
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "dist" / "release-src"


def strip_source(source: str, filename: str) -> str:
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                node.body = body[1:] or [ast.Pass()]
    ast.fix_missing_locations(tree)
    out = ast.unparse(tree) + "\n"
    compile(out, filename, "exec")  # must still be valid Python
    return out


def build(out_dir: Path) -> list[Path]:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    written: list[Path] = []
    src_pkg = ROOT / "shm_operator"
    for py in sorted(src_pkg.rglob("*.py")):
        rel = py.relative_to(ROOT)
        dest = out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(strip_source(py.read_text(encoding="utf-8"), str(rel)),
                        encoding="utf-8")
        written.append(dest)
    for extra in ("ui", "assets"):
        src = ROOT / extra
        if src.is_dir():
            shutil.copytree(src, out_dir / extra,
                            ignore=shutil.ignore_patterns("__pycache__"))
    return written


def check(out_dir: Path) -> None:
    """Smoke-test the stripped tree: it must import and run `--help`."""
    env = {"PYTHONPATH": str(out_dir), "PYTHONDONTWRITEBYTECODE": "1"}
    import os
    full_env = {**os.environ, **env}
    r = subprocess.run(
        [sys.executable, "-c",
         "import shm_operator, shm_operator.computer_use; "
         "print(shm_operator.__version__)"],
        cwd=out_dir, env=full_env, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise SystemExit(f"smoke import failed:\n{r.stdout}\n{r.stderr}")
    print(f"smoke import OK (version {r.stdout.strip()})")
    r = subprocess.run(
        [sys.executable, "-m", "shm_operator", "--help"],
        cwd=out_dir, env=full_env, capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or "shm-operator" not in r.stdout:
        raise SystemExit(f"smoke --help failed:\n{r.stdout}\n{r.stderr}")
    print("smoke --help OK")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT,
                    help="output directory (default: dist/release-src)")
    ap.add_argument("--check", action="store_true",
                    help="smoke-test the stripped tree after building")
    args = ap.parse_args(argv)
    written = build(args.out)
    print(f"Stripped {len(written)} Python files -> {args.out}")
    if args.check:
        check(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
