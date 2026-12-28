"""PyInstaller entry point for Sh.M Operator release builds.

The package entry (shm_operator/__main__.py) uses relative imports, which
only work when it runs as part of the package (`python -m shm_operator`).
PyInstaller runs its entry script as a top-level module, so release builds
start here instead and import the package properly.
"""
import sys

from shm_operator.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
