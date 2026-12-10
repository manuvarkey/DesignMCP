"""Build the native Design MCP desktop distribution on the current host."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
            "--distpath", str(ROOT / "dist"),
            "--workpath", str(ROOT / "build" / "pyinstaller"),
            str(ROOT / "scripts" / "DesignMCP.spec"),
        ],
        cwd=ROOT, check=True,
    )
