# PyInstaller spec - builds AcademicCopilot.exe
# Usage: pyinstaller installer/AcademicCopilot.spec

import sys
from pathlib import Path

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "installer" / "launcher.py")],
    pathex=[str(root)],
    datas=[(str(root / "playground"), "playground"),
           (str(root / "benchmark"), "benchmark"),
           (str(root / "website"), "website"),
           (str(root / "demo"), "demo")],
    hiddenimports=[],
)

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="AcademicCopilot",
    console=True,
)
