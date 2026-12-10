#!/usr/bin/env python3
"""Open the launcher using the repository's installed environment."""

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    """Use the local virtual environment from any working directory."""
    environment = Path(__file__).resolve().parent / ".venv"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        print("Create .venv and install the GUI extra as described in README.md.", file=sys.stderr)
        return 1
    try:
        return subprocess.call([str(python), "-P", "-m", "design_suite.mcp", *(sys.argv[1:] or ["gui"])])
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
