import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

scripts = Path(SPECPATH)
analysis = Analysis(
    [str(scripts / "bundle_entry.py")],
    datas=collect_data_files("design_suite") + [(str(scripts.parent / "LICENSE"), ".")],
    hiddenimports=collect_submodules("design_suite.modules") + [
        "uvicorn.lifespan.on",
        "uvicorn.loops.asyncio",
        "uvicorn.protocols.http.h11_impl",
    ],
)
pyz = PYZ(analysis.pure)
executables = [EXE(pyz, analysis.scripts, exclude_binaries=True, name="DesignMCP", console=True)]
if sys.platform == "win32":
    executables.append(EXE(
        pyz, analysis.scripts, exclude_binaries=True, name="DesignMCP-Launcher", console=False
    ))
COLLECT(*executables, analysis.binaries, analysis.datas, name="DesignMCP")
