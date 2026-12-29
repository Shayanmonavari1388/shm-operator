"""Sh.M Operator entry point.

Usage:
  python -m shm_operator                 open the desktop app window
  python -m shm_operator --port 8748     custom local port
  python -m shm_operator --browser       interface in the default browser
  python -m shm_operator --server        headless server (prints the URL)
  python -m shm_operator task "..."      run one task from the terminal
  python -m shm_operator acceptance      Computer Use acceptance (Windows)

The installed app (ShM-Operator.exe) is a GUI program: double-clicking it
opens the desktop window with no terminal. The companion
ShM-Operator-CLI.exe keeps the terminal commands above.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import __version__
from .server import App, serve


def _attach_console() -> None:
    """The GUI build has no console; if a terminal command is run from
    it anyway (ShM-Operator.exe task ...), reattach to the parent
    console so output and prompts have somewhere to go."""
    if os.name != "nt" or sys.stdout is not None:
        return
    try:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):  # parent console
            sys.stdout = open("CONOUT$", "w", encoding="utf-8",
                              errors="replace")
            sys.stderr = open("CONOUT$", "w", encoding="utf-8",
                              errors="replace")
            sys.stdin = open("CONIN$", "r", encoding="utf-8",
                             errors="replace")
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shm-operator",
                                     description="Sh.M Operator")
    parser.add_argument("--version", action="version",
                        version=f"Sh.M Operator {__version__}")
    parser.add_argument("--port", type=int, default=8748)
    parser.add_argument("--browser", action="store_true",
                        help="open the interface in the default browser "
                             "instead of the desktop app window")
    parser.add_argument("--server", action="store_true",
                        help="run the local server only (no window); "
                             "prints the URL, stop with Ctrl+C")
    parser.add_argument("--no-browser", action="store_true",
                        help="deprecated alias for --server")
    sub = parser.add_subparsers(dest="command")
    task_parser = sub.add_parser("task", help="run one task and print the report")
    task_parser.add_argument("instruction")
    task_parser.add_argument("--provider", default=None)
    task_parser.add_argument("--model", default=None)
    sub.add_parser("acceptance", help="run Computer Use acceptance scenarios")
    args = parser.parse_args(argv)

    if args.command == "acceptance":
        _attach_console()
        from .computer_use.acceptance import main as acceptance_main
        return acceptance_main()

    if args.command == "task":
        _attach_console()
        app = App()
        task = app.engine.submit(args.instruction, args.provider, args.model)
        while task.status not in ("completed", "failed", "cancelled"):
            if task.pending_approval:
                print("Approval needed:", json.dumps(task.pending_approval))
                answer = input("Approve? [y/N] ").strip().lower()
                app.engine.approve(task.id, answer == "y")
            time.sleep(0.3)
        print(json.dumps(task.public(), indent=2, ensure_ascii=False))
        return 0 if task.status == "completed" else 1

    if args.server or args.no_browser:
        _attach_console()
        server = serve(port=args.port, open_browser=False)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.shutdown()
        return 0

    if args.browser:
        _attach_console()
        server = serve(port=args.port, open_browser=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.shutdown()
        return 0

    # Default: the real desktop application window (no terminal).
    from .desktop import run_desktop, show_error
    try:
        return run_desktop(port=args.port)
    except Exception as exc:  # GUI build has no console to crash into
        show_error(f"Sh.M Operator could not start: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
