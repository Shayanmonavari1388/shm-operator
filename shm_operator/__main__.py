"""Sh.M Operator entry point.

Usage:
  python -m shm_operator                 start the desktop interface
  python -m shm_operator --port 8748     custom port
  python -m shm_operator --no-browser    do not open the browser
  python -m shm_operator task "..."      run one task from the terminal
  python -m shm_operator acceptance      Computer Use acceptance (Windows)
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from .server import App, serve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shm-operator", description="Sh.M Operator")
    parser.add_argument("--port", type=int, default=8748)
    parser.add_argument("--no-browser", action="store_true")
    sub = parser.add_subparsers(dest="command")
    task_parser = sub.add_parser("task", help="run one task and print the report")
    task_parser.add_argument("instruction")
    task_parser.add_argument("--provider", default=None)
    task_parser.add_argument("--model", default=None)
    sub.add_parser("acceptance", help="run Computer Use acceptance scenarios")
    args = parser.parse_args(argv)

    if args.command == "acceptance":
        from .computer_use.acceptance import main as acceptance_main
        return acceptance_main()

    if args.command == "task":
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

    server = serve(port=args.port, open_browser=not args.no_browser)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
